import re
import time
import logging
import dataclasses
import enum
import typing

from neo4j.exceptions import CypherSyntaxError, Neo4jError


class ValidationStatus(str, enum.Enum):
    SAFE = "SAFE"
    UNSAFE = "UNSAFE"
    NEEDS_REWRITE = "NEEDS_REWRITE"


@dataclasses.dataclass
class ValidationResult:
    status: ValidationStatus
    reason_code: str = ""
    detail: str = ""
    estimated_cost: int = 0
    rewrite_hint: str = ""


@dataclasses.dataclass
class ValidatorConfig:
    max_estimated_rows: int = 100_000
    warn_estimated_rows: int = 10_000
    max_hop_depth: int = 6
    max_match_clauses: int = 8
    require_limit: bool = True
    max_limit_value: int = 500
    max_param_string_len: int = 256
    max_param_list_len: int = 50
    explain_timeout_ms: int = 3_000


_WRITE_PATTERN = re.compile(
    r"\b(?:DETACH\s+DELETE|DELETE|CREATE|MERGE|SET|REMOVE|DROP|CALL\s+apoc\.periodic|LOAD\s+CSV|CALL\s+db\.|CALL\s+dbms\.)\b",
    flags=re.IGNORECASE,
)
_COMMENT_PATTERN = re.compile(r"/\*.*?\*/", flags=re.DOTALL)
_UNION_PATTERN = re.compile(r"\bUNION\b", flags=re.IGNORECASE)
_UNBOUNDED_PATH = re.compile(r"\[:[^\]]+\*\s*(?:\d+\s*\.\.\s*)?\]")
_MATCH_PATTERN = re.compile(r"\b(?:OPTIONAL\s+MATCH|MATCH)\b", flags=re.IGNORECASE)
_HOP_RANGE_PATTERN = re.compile(r"\*\s*(\d+)\s*\.\.\s*(\d+)")
_LIMIT_PATTERN = re.compile(r"\bLIMIT\s+(\d+)\b", flags=re.IGNORECASE)
_INJECTION_PATTERN = re.compile(r"""['"\\]|--|\bMATCH\b|\bWHERE\b""", flags=re.IGNORECASE)


def _lexical_check(cypher: str) -> ValidationResult | None:
    stripped = _COMMENT_PATTERN.sub("", cypher)

    if _WRITE_PATTERN.search(stripped):
        return ValidationResult(
            status=ValidationStatus.UNSAFE,
            reason_code="WRITE_OPERATION",
            detail="Write or administrative operations are not allowed.",
        )

    if _UNION_PATTERN.search(stripped):
        return ValidationResult(
            status=ValidationStatus.UNSAFE,
            reason_code="UNION_CLAUSE",
            detail="UNION is not allowed in read-only query mode.",
        )

    if _UNBOUNDED_PATH.search(stripped):
        return ValidationResult(
            status=ValidationStatus.NEEDS_REWRITE,
            reason_code="UNBOUNDED_PATH",
            detail="Variable-length path is missing an upper bound.",
            rewrite_hint="Add upper bound e.g. [:REL*1..4]",
        )

    return None


def _structural_check(cypher: str, cfg: ValidatorConfig) -> ValidationResult | None:
    match_count = len(re.findall(_MATCH_PATTERN, cypher))
    if match_count > cfg.max_match_clauses:
        return ValidationResult(
            status=ValidationStatus.NEEDS_REWRITE,
            reason_code="TOO_MANY_MATCH_CLAUSES",
            detail=f"Found {match_count} MATCH/OPTIONAL MATCH clauses; max allowed is {cfg.max_match_clauses}.",
        )

    hop_ranges = _HOP_RANGE_PATTERN.findall(cypher)
    if hop_ranges:
        max_hop = max(int(upper) for _, upper in hop_ranges)
        if max_hop > cfg.max_hop_depth:
            return ValidationResult(
                status=ValidationStatus.NEEDS_REWRITE,
                reason_code="HOP_DEPTH_EXCEEDED",
                detail=f"Max hop depth {max_hop} exceeds allowed {cfg.max_hop_depth}.",
            )

    limit_match = re.search(_LIMIT_PATTERN, cypher)
    if limit_match is None and cfg.require_limit:
        return ValidationResult(
            status=ValidationStatus.NEEDS_REWRITE,
            reason_code="MISSING_LIMIT",
            detail="Query must include LIMIT.",
        )

    if limit_match is not None:
        limit_value = int(limit_match.group(1))
        if limit_value > cfg.max_limit_value:
            return ValidationResult(
                status=ValidationStatus.NEEDS_REWRITE,
                reason_code="LIMIT_TOO_HIGH",
                detail=f"LIMIT {limit_value} exceeds max allowed {cfg.max_limit_value}.",
                rewrite_hint=f"Use LIMIT <= {cfg.max_limit_value}.",
            )

    return None


def _validate_params(params: dict, cfg: ValidatorConfig) -> ValidationResult | None:
    allowed_types = (str, int, float, bool, list, type(None))

    for key, value in params.items():
        if not isinstance(value, allowed_types):
            return ValidationResult(
                status=ValidationStatus.UNSAFE,
                reason_code="PARAM_TYPE_INVALID",
                detail=f"Parameter '{key}' has unsupported type {type(value).__name__}.",
            )

        if isinstance(value, str):
            if len(value) > cfg.max_param_string_len:
                return ValidationResult(
                    status=ValidationStatus.NEEDS_REWRITE,
                    reason_code="PARAM_STRING_TOO_LONG",
                    detail=f"Parameter '{key}' exceeds max string length {cfg.max_param_string_len}.",
                )
            if re.search(_INJECTION_PATTERN, value):
                return ValidationResult(
                    status=ValidationStatus.UNSAFE,
                    reason_code="PARAM_INJECTION",
                    detail=f"Parameter '{key}' contains suspicious query-like syntax.",
                )

        if isinstance(value, list) and len(value) > cfg.max_param_list_len:
            return ValidationResult(
                status=ValidationStatus.NEEDS_REWRITE,
                reason_code="PARAM_LIST_TOO_LONG",
                detail=f"Parameter '{key}' list length exceeds {cfg.max_param_list_len}.",
            )

    return None


def _extract_max_rows(plan, depth: int = 0) -> int:
    if plan is None or depth > 20:
        return 0

    max_rows = 0
    if isinstance(plan, dict):
        args = plan.get("arguments", {})
        children = plan.get("children", [])
    else:
        args = getattr(plan, "arguments", {}) or {}
        children = getattr(plan, "children", []) or []

    estimated = args.get("EstimatedRows")
    if estimated is not None:
        try:
            max_rows = max(max_rows, int(float(estimated)))
        except (TypeError, ValueError):
            pass

    for child in children:
        max_rows = max(max_rows, _extract_max_rows(child, depth + 1))
    return max_rows


def _explain_check(cypher, params, session, cfg) -> ValidationResult:
    try:
        result = session.run(
            "EXPLAIN " + cypher,
            params,
            timeout=cfg.explain_timeout_ms / 1000.0,
        )
        plan = result.consume().plan
        max_rows = _extract_max_rows(plan)

        if max_rows > cfg.max_estimated_rows:
            return ValidationResult(
                status=ValidationStatus.UNSAFE,
                reason_code="COST_TOO_HIGH",
                detail=f"Estimated rows {max_rows} exceed max allowed {cfg.max_estimated_rows}.",
                estimated_cost=max_rows,
            )

        return ValidationResult(
            status=ValidationStatus.SAFE,
            reason_code="OK",
            estimated_cost=max_rows,
            detail="Query passed EXPLAIN safety checks.",
        )
    except CypherSyntaxError as exc:
        return ValidationResult(
            status=ValidationStatus.NEEDS_REWRITE,
            reason_code="SYNTAX_ERROR",
            detail=str(exc),
        )
    except Exception as exc:
        if isinstance(exc, Neo4jError):
            detail = str(exc)
        else:
            detail = f"{type(exc).__name__}: {exc}"
        return ValidationResult(
            status=ValidationStatus.UNSAFE,
            reason_code="EXPLAIN_FAILED",
            detail=detail,
        )


class QuerySafetyValidator:
    def __init__(self, neo4j_driver, config=None):
        self._driver = neo4j_driver
        self._config = config or ValidatorConfig()
        self._logger = logging.getLogger(__name__)

    def validate(self, cypher: str, params: dict = {}) -> ValidationResult:
        start = time.perf_counter()
        safe_params = params or {}

        stage_start = time.perf_counter()
        lexical_result = _lexical_check(cypher)
        if lexical_result is not None:
            self._audit(cypher, safe_params, lexical_result, time.perf_counter() - stage_start)
            return lexical_result
        self._audit(
            cypher,
            safe_params,
            ValidationResult(status=ValidationStatus.SAFE, reason_code="LEXICAL_OK"),
            time.perf_counter() - stage_start,
        )

        stage_start = time.perf_counter()
        structural_result = _structural_check(cypher, self._config)
        if structural_result is not None:
            self._audit(cypher, safe_params, structural_result, time.perf_counter() - stage_start)
            return structural_result
        self._audit(
            cypher,
            safe_params,
            ValidationResult(status=ValidationStatus.SAFE, reason_code="STRUCTURAL_OK"),
            time.perf_counter() - stage_start,
        )

        stage_start = time.perf_counter()
        param_result = _validate_params(safe_params, self._config)
        if param_result is not None:
            self._audit(cypher, safe_params, param_result, time.perf_counter() - stage_start)
            return param_result
        self._audit(
            cypher,
            safe_params,
            ValidationResult(status=ValidationStatus.SAFE, reason_code="PARAMS_OK"),
            time.perf_counter() - stage_start,
        )

        stage_start = time.perf_counter()
        with self._driver.session(default_access_mode="READ") as session:
            explain_result = _explain_check(cypher, safe_params, session, self._config)
        self._audit(cypher, safe_params, explain_result, time.perf_counter() - stage_start)

        if explain_result.status == ValidationStatus.SAFE and explain_result.estimated_cost >= self._config.warn_estimated_rows:
            self._logger.warning(
                "High-cost query warning: %s",
                {
                    "estimated_cost": explain_result.estimated_cost,
                    "warn_threshold": self._config.warn_estimated_rows,
                    "cypher_hash": hash(cypher),
                    "elapsed_ms": int((time.perf_counter() - start) * 1000),
                },
            )

        return explain_result

    def _audit(self, cypher, params, result, elapsed):
        payload: typing.Dict[str, typing.Any] = {
            "status": result.status.value,
            "reason_code": result.reason_code,
            "estimated_cost": result.estimated_cost,
            "elapsed_ms": int(elapsed * 1000),
            "cypher_hash": hash(cypher),
            "param_keys": sorted(list(params.keys())),
        }
        self._logger.info("query_validation_audit %s", payload)
