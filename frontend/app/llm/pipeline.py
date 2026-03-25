import json
import logging
import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from groq import Groq
from groq import APIError as GroqAPIError, RateLimitError as GroqRateLimitError

from app.config import settings
from app.llm.prompts import (
    CORRECTION_PROMPT_TEMPLATE,
    GENERATION_PROMPT_TEMPLATE,
    SYNTHESIS_PROMPT_TEMPLATE,
    get_schema_for_intent,
)
from app.validators.query_validator import QuerySafetyValidator, ValidationStatus


@dataclass
class TurnContext:
    user_query: str
    cypher: str
    result_summary: str


@dataclass
class ConversationState:
    session_id: str
    turns: list[TurnContext] = field(default_factory=list)
    max_turns: int = 4

    def add_turn(self, turn: TurnContext) -> None:
        self.turns.append(turn)
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns :]

    def as_prompt_context(self) -> str:
        if not self.turns:
            return ""

        chunks = []
        for idx, turn in enumerate(self.turns, start=1):
            chunks.append(
                (
                    f"Turn {idx}:\n"
                    f"- User: {turn.user_query}\n"
                    f"- Cypher: {turn.cypher}\n"
                    f"- Result: {turn.result_summary}"
                )
            )
        return "\n\n".join(chunks)


class NLQueryPipeline:
    MAX_RETRIES = 2
    MIN_CONFIDENCE = 0.70
    FALLBACK_CONFIDENCE = 0.35

    def __init__(self, neo4j_client, validator: QuerySafetyValidator):
        self._client = Groq(api_key=settings.groq_api_key)
        self._neo4j = neo4j_client
        self._validator = validator
        self._model = settings.llm_model
        self._logger = logging.getLogger(__name__)

    def run(self, user_query: str, conversation: ConversationState) -> dict:
        intent = self._classify(user_query)
        self._logger.info(
            "intent_classification %s",
            {
                "session_id": conversation.session_id,
                "intent": intent,
                "query_length": len(user_query),
            },
        )
        generated = self._generate_with_retry(user_query, intent, conversation)
        if generated is None:
            return self._low_confidence_response()

        result = self._validate_and_correct(generated)
        if result is None:
            return self._low_confidence_response()

        cypher, params, rows = result
        response_text = self._synthesize(user_query, rows, generated.explanation)
        insights = self._build_actionable_insights(intent=generated.intent, user_query=user_query)
        conversation.add_turn(TurnContext(user_query, cypher, f"Returned {len(rows)} rows"))

        return {
            "cypher": cypher,
            "result": rows,
            "response": response_text,
            "intent": generated.intent,
            "confidence": generated.confidence,
            "source": "live",
            "explanation": generated.explanation,
            "insights": insights,
        }

    def _classify(self, query: str) -> str:
        _INTENT_KEYWORDS = {
            "BROKEN_FLOW": ["incomplete", "missing", "broken", "no invoice",
                            "no delivery", "stuck", "not delivered", "no payment"],
            "PAYMENT_STATUS": ["payment", "paid", "overdue", "outstanding",
                               "balance", "unpaid", "pending payment", "cleared"],
            "INVOICE_QUERY": ["invoice", "billing", "bill", "billed", "credit memo"],
            "DELIVERY_STATUS": ["delivery", "delivered", "shipped", "carrier",
                                "tracking", "shipment"],
            "FULL_TRACE": ["trace", "full flow", "end to end", "lifecycle",
                           "history", "journey"],
            "PRODUCT_ANALYTICS": ["product", "sku", "category", "top product", "item"],
            "ORDER_LOOKUP": ["order", "placed", "purchase", "bought"],
            "CUSTOMER_LOOKUP": ["customer", "client", "business partner",
                                "customer id", "details of customer",
                                "show me customer", "customer details",
                                "who is customer", "customer info"],
        }

        normalized = query.lower()
        scores = {
            intent: sum(1 for term in terms if term in normalized)
            for intent, terms in _INTENT_KEYWORDS.items()
        }
        best_intent = max(scores, key=scores.get)
        if scores[best_intent] == 0:
            return "ORDER_LOOKUP"
        return best_intent

    def _generate_with_retry(self, user_query, intent, conversation, attempt=0):
        if attempt > self.MAX_RETRIES:
            return None

        prompt = GENERATION_PROMPT_TEMPLATE.format(
            schema=get_schema_for_intent(intent),
            conv_context=conversation.as_prompt_context(),
            user_query=user_query,
        )
        logger = self._logger
        try:
            raw = self._call_llm(prompt)
        except RuntimeError as e:
            logger.warning("llm_call_failed_retry", extra={"attempt": attempt, "error": str(e)})
            if attempt < self.MAX_RETRIES:
                return self._generate_with_retry(user_query, intent, conversation, attempt + 1)
            return None
        try:
            parsed = self._extract_json(raw)
        except (ValueError, KeyError) as e:
            logger.warning("llm_json_parse_failure", extra={"attempt": attempt, "error": str(e)})
            return self._generate_with_retry(user_query, intent, conversation, attempt + 1)
        parsed = self._parse_generation_json(parsed, intent)

        if parsed is None:
            return self._generate_with_retry(user_query, intent, conversation, attempt + 1)

        self._logger.info(
            "confidence_score %s",
            {"confidence": parsed.confidence, "threshold": self.MIN_CONFIDENCE},
        )
        if parsed.confidence < self.MIN_CONFIDENCE and attempt < self.MAX_RETRIES:
            return self._generate_with_retry(user_query, intent, conversation, attempt + 1)

        if parsed.confidence < self.FALLBACK_CONFIDENCE:
            return None

        return parsed

    def _validate_and_correct(self, gen, max_corrections=2):
        attempts = 0
        while attempts <= max_corrections:
            validation = self._validator.validate(gen.cypher, gen.params)
            self._logger.info(
                "validation_outcome %s",
                {
                    "status": validation.status.value,
                    "reason_code": validation.reason_code,
                    "attempt": attempts,
                },
            )
            if validation.status == ValidationStatus.SAFE:
                rows = self._neo4j.run_query(gen.cypher, gen.params)
                return gen.cypher, gen.params, rows

            if validation.status == ValidationStatus.NEEDS_REWRITE and attempts < max_corrections:
                gen = self._correct_query(gen, validation)
                attempts += 1
                continue
            return None
        return None

    def _correct_query(self, gen, validation_result):
        prompt = CORRECTION_PROMPT_TEMPLATE.format(
            reason_code=validation_result.reason_code,
            hint=validation_result.rewrite_hint or validation_result.detail,
            original_cypher=gen.cypher,
        )
        raw = self._call_llm(prompt)
        try:
            parsed = self._extract_json(raw)
        except ValueError:
            return gen
        corrected = self._parse_generation_json(parsed, gen.intent)
        if corrected is None:
            return gen

        corrected.confidence = float(gen.confidence) * 0.9
        if not corrected.params:
            corrected.params = gen.params
        if not corrected.explanation:
            corrected.explanation = gen.explanation
        return corrected

    def _synthesize(self, user_query, rows, explanation) -> str:
        if not rows:
            return "No data found matching your query."

        total_count = len(rows)
        sampled_rows = rows[:12]
        row_count = len(sampled_rows)
        overflow_note = ""
        if total_count > row_count:
            overflow_note = f"\nNote: showing first {row_count} of {total_count} rows."

        prompt = SYNTHESIS_PROMPT_TEMPLATE.format(
            user_query=user_query,
            explanation=explanation,
            row_count=row_count,
            total_count=total_count,
            data_sample=json.dumps(sampled_rows, default=str) + overflow_note,
        )
        logger = self._logger
        try:
            return self._clean_synthesis_response(self._call_llm(prompt))
        except RuntimeError as e:
            logger.error("synthesis_llm_failed", extra={"error": str(e)})
            return f"I retrieved {len(rows)} records but could not generate a summary. Please try again."

    def _clean_synthesis_response(self, text: str) -> str:
        if not text:
            return ""
        cleaned = re.sub(r"\s+", " ", text).strip()
        # Keep responses short and readable in the chat bubble.
        sentence_chunks = re.split(r"(?<=[.!?])\s+", cleaned)
        trimmed = " ".join(sentence_chunks[:2]).strip()
        return trimmed or cleaned

    def _build_actionable_insights(self, intent: str, user_query: str) -> list[str]:
        if intent != "PAYMENT_STATUS":
            return []
        try:
            return self._payment_insight_snapshot(user_query)
        except Exception as exc:
            self._logger.warning("payment_insight_snapshot_failed", extra={"error": str(exc)})
            return []

    def _payment_insight_snapshot(self, user_query: str) -> list[str]:
        normalized = user_query.lower()
        pending_statuses = ["PENDING", "OPEN", "UNPAID", "OVERDUE"]
        insights: list[str] = []

        top_customers = self._neo4j.run_query(
            """
            MATCH (c:Customer)-[:MADE]->(p:Payment)
            WHERE toUpper(coalesce(p.status, '')) IN $statuses
            RETURN c.customer_id AS customer_id, coalesce(c.name, c.customer_id) AS customer_name,
                   sum(toFloat(coalesce(p.amount, 0))) AS pending_amount
            ORDER BY pending_amount DESC
            LIMIT 5
            """,
            {"statuses": pending_statuses},
        )
        if top_customers:
            compact = ", ".join(
                f"{row.get('customer_name')} ({float(row.get('pending_amount', 0.0)):.0f})"
                for row in top_customers
            )
            insights.append(f"Top 5 customers by pending amount: {compact}.")

        aging_rows = self._neo4j.run_query(
            """
            MATCH (inv:Invoice)-[:SETTLED_BY]->(p:Payment)
            WHERE toUpper(coalesce(p.status, '')) IN $statuses
            WITH duration.between(date(coalesce(toString(inv.due_date), toString(date()))), date()).days AS days_overdue,
                 toFloat(coalesce(p.amount, 0)) AS amount
            WITH CASE
                WHEN days_overdue <= 30 THEN '0-30'
                WHEN days_overdue <= 60 THEN '31-60'
                ELSE '60+'
            END AS bucket,
            amount
            RETURN bucket, count(*) AS tx_count, round(sum(amount), 2) AS total_amount
            ORDER BY bucket
            """,
            {"statuses": pending_statuses},
        )
        if aging_rows:
            compact = ", ".join(
                f"{row.get('bucket')}: {int(row.get('tx_count', 0))} tx / {float(row.get('total_amount', 0.0)):.0f}"
                for row in aging_rows
            )
            insights.append(f"Payment aging buckets -> {compact}.")

        if "overdue" in normalized:
            overdue_rows = self._neo4j.run_query(
                """
                MATCH (inv:Invoice)-[:SETTLED_BY]->(p:Payment)
                WHERE toUpper(coalesce(p.status, '')) IN $statuses
                WITH inv, p, duration.between(date(coalesce(toString(inv.due_date), toString(date()))), date()).days AS days_overdue
                WHERE days_overdue > 0
                RETURN p.payment_id AS payment_id, inv.invoice_id AS invoice_id, days_overdue
                ORDER BY days_overdue DESC
                LIMIT 5
                """,
                {"statuses": pending_statuses},
            )
            if overdue_rows:
                compact = ", ".join(
                    f"{row.get('payment_id')} ({int(row.get('days_overdue', 0))}d)"
                    for row in overdue_rows
                )
                insights.append(f"Most overdue payments: {compact}.")

        return insights

    def _extract_json(self, raw: str) -> dict:
        """
        Robustly extract a JSON object from LLM output.
        Handles these cases:
          1. Pure JSON string
          2. JSON wrapped in ```json ... ``` fences
          3. JSON wrapped in ``` ... ``` fences
          4. JSON object embedded somewhere in a larger text string
        Raises ValueError if no valid JSON object can be found.
        """
        import json
        import re

        # Case 1: Try direct parse first (fastest path)
        try:
            return json.loads(raw.strip())
        except json.JSONDecodeError:
            pass

        # Case 2 & 3: Strip markdown code fences
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, re.IGNORECASE)
        if fence_match:
            try:
                return json.loads(fence_match.group(1).strip())
            except json.JSONDecodeError:
                pass

        # Case 4: Find the first { ... } block in the string
        brace_match = re.search(r"\{[\s\S]*\}", raw)
        if brace_match:
            try:
                return json.loads(brace_match.group(0))
            except json.JSONDecodeError:
                pass

        raise ValueError(f"No valid JSON found in LLM response. Raw output was:\n{raw[:300]}")

    def _call_llm(self, prompt: str) -> str:
        """
        Call Groq API using chat completions.
        Returns the raw string content of the first message choice.
        Raises RuntimeError on API failure.
        """
        logger = self._logger
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                temperature=0,
                max_tokens=1000,
                messages=[
                    {"role": "user", "content": prompt}
                ],
            )
            return response.choices[0].message.content
        except GroqRateLimitError as e:
            logger.warning("groq_rate_limit_hit", extra={"error": str(e)})
            raise RuntimeError("Groq rate limit reached. Please retry in a moment.") from e
        except GroqAPIError as e:
            logger.error("groq_api_error", extra={"status_code": e.status_code, "error": str(e)})
            raise RuntimeError(f"Groq API error {e.status_code}: {str(e)}") from e
        except Exception as e:
            logger.error("groq_unexpected_error", extra={"error": str(e)})
            raise RuntimeError(f"Unexpected LLM error: {str(e)}") from e

    def _parse_generation_json(self, parsed: dict[str, Any], intent: str):
        cypher = parsed.get("cypher")
        if not isinstance(cypher, str) or not cypher.strip():
            return None

        params = parsed.get("params", {})
        if not isinstance(params, dict):
            params = {}

        explanation = parsed.get("explanation", "")
        if not isinstance(explanation, str):
            explanation = str(explanation)

        confidence_raw = parsed.get("confidence", 0.0)
        try:
            confidence = float(confidence_raw)
        except (TypeError, ValueError):
            confidence = 0.0

        parsed_intent = parsed.get("intent", intent)
        if not isinstance(parsed_intent, str):
            parsed_intent = intent

        return SimpleNamespace(
            cypher=cypher.strip(),
            params=params,
            explanation=explanation.strip(),
            confidence=confidence,
            intent=parsed_intent,
        )

    def _low_confidence_response(self) -> dict:
        return {
            "cypher": None,
            "result": [],
            "source": "fallback",
            "response": (
                "I wasn't able to generate a reliable query for this. Try rephrasing, "
                "or ask about a specific order, invoice, customer, or product."
            ),
        }
