import os
import sys
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
os.environ.setdefault("NEO4J_USER", "neo4j")
os.environ.setdefault("NEO4J_PASSWORD", "your_password")
os.environ.setdefault("GROQ_API_KEY", "test_key")

from app.llm.pipeline import NLQueryPipeline
from app.validators.query_validator import QuerySafetyValidator, ValidationStatus


def _build_mock_driver():
    mock_driver = MagicMock()
    mock_session_cm = MagicMock()
    mock_session = MagicMock()
    mock_session.run.side_effect = RuntimeError("EXPLAIN disabled in tests")
    mock_session_cm.__enter__.return_value = mock_session
    mock_session_cm.__exit__.return_value = False
    mock_driver.session.return_value = mock_session_cm
    return mock_driver


def test_write_operation_rejected():
    mock_driver = _build_mock_driver()
    validator = QuerySafetyValidator(mock_driver)

    result = validator.validate("DELETE (n) WHERE n.id = '1'", {})

    assert result.status == ValidationStatus.UNSAFE
    assert result.reason_code == "WRITE_OPERATION"


def test_missing_limit_needs_rewrite():
    mock_driver = _build_mock_driver()
    validator = QuerySafetyValidator(mock_driver)

    result = validator.validate("MATCH (o:Order) RETURN o", {})

    assert result.status == ValidationStatus.NEEDS_REWRITE
    assert result.reason_code == "MISSING_LIMIT"


def test_param_injection_detected():
    mock_driver = _build_mock_driver()
    validator = QuerySafetyValidator(mock_driver)

    result = validator.validate("MATCH (o:Order {name: $n}) RETURN o LIMIT 10", {"n": "x' MATCH (n)"})

    assert result.status == ValidationStatus.UNSAFE
    assert result.reason_code == "PARAM_INJECTION"


def test_clean_query_passes_stages_1_to_3():
    mock_driver = _build_mock_driver()
    validator = QuerySafetyValidator(mock_driver)

    result = validator.validate(
        "MATCH (c:Customer {customer_id: $id})-[:PLACED]->(o:Order) RETURN o LIMIT 10",
        {"id": "CUST-001"},
    )

    assert result.reason_code not in ["WRITE_OPERATION", "MISSING_LIMIT", "PARAM_INJECTION"]


def make_pipeline():
    """Create a pipeline instance with mocked Neo4j and Groq clients."""
    mock_neo4j = MagicMock()
    mock_validator = MagicMock()
    mock_validator.validate.return_value = MagicMock(
        status=MagicMock(value="SAFE"), reason_code="OK"
    )
    with patch("app.llm.pipeline.Groq"):
        pipeline = NLQueryPipeline(mock_neo4j, mock_validator)
    return pipeline


def test_extract_json_pure():
    """_extract_json handles clean JSON string."""
    p = make_pipeline()
    result = p._extract_json('{"cypher": "MATCH (n) RETURN n", "params": {}, "explanation": "test", "confidence": 0.9}')
    assert result["cypher"] == "MATCH (n) RETURN n"
    assert result["confidence"] == 0.9


def test_extract_json_with_markdown_fence():
    """_extract_json strips ```json ... ``` fences from Groq output."""
    p = make_pipeline()
    raw = '```json\n{"cypher": "MATCH (n) RETURN n LIMIT 10", "params": {}, "explanation": "test", "confidence": 0.85}\n```'
    result = p._extract_json(raw)
    assert result["cypher"] == "MATCH (n) RETURN n LIMIT 10"


def test_extract_json_with_preamble():
    """_extract_json finds JSON object even with preamble text."""
    p = make_pipeline()
    raw = 'Here is the generated query:\n{"cypher": "MATCH (o:Order) RETURN o LIMIT 5", "params": {}, "explanation": "all orders", "confidence": 0.7}'
    result = p._extract_json(raw)
    assert "MATCH" in result["cypher"]


def test_extract_json_raises_on_no_json():
    """_extract_json raises ValueError when no JSON is present."""
    p = make_pipeline()
    with pytest.raises(ValueError):
        p._extract_json("I cannot generate a query for that request.")


def test_call_llm_uses_groq_completions():
    """_call_llm calls chat.completions.create with correct params."""
    mock_neo4j = MagicMock()
    mock_validator = MagicMock()

    mock_groq_instance = MagicMock()
    mock_groq_instance.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content='{"cypher":"MATCH (n) RETURN n LIMIT 1","params":{},"explanation":"test","confidence":0.9}'))]
    )

    with patch("app.llm.pipeline.Groq", return_value=mock_groq_instance):
        pipeline = NLQueryPipeline(mock_neo4j, mock_validator)
        result = pipeline._call_llm("test prompt")

    mock_groq_instance.chat.completions.create.assert_called_once()
    call_kwargs = mock_groq_instance.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == "llama3-8b-8192"
    assert call_kwargs["temperature"] == 0
    assert call_kwargs["messages"][0]["role"] == "user"
    assert result.startswith('{"cypher"')
