from __future__ import annotations

from typing import Any

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

from app.config import settings


class QueryExecutionError(Exception):
    """Raised when a Cypher query fails to execute against Neo4j."""


class Neo4jClient:
    """Thin Neo4j driver wrapper with read-only query helpers."""

    def __init__(self, uri: str, user: str, password: str) -> None:
        self._driver = GraphDatabase.driver(uri, auth=(user, password))

    def get_read_session(self):
        return self._driver.session(default_access_mode="READ")

    def run_query(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        query_params = params or {}
        try:
            with self.get_read_session() as session:
                result = session.run(cypher, query_params)
                return [dict(record) for record in result]
        except Neo4jError as exc:
            raise QueryExecutionError(str(exc)) from exc

    def explain_query(self, cypher: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        query_params = params or {}
        try:
            with self.get_read_session() as session:
                result = session.run(f"EXPLAIN {cypher}", query_params)
                plan = result.consume().plan
                return _plan_to_dict(plan)
        except Neo4jError as exc:
            raise QueryExecutionError(str(exc)) from exc

    def close(self) -> None:
        self._driver.close()

    def verify_connectivity(self) -> bool:
        self._driver.verify_connectivity()
        return True


def _plan_to_dict(plan: Any) -> dict[str, Any]:
    if plan is None:
        return {}

    children = getattr(plan, "children", [])
    return {
        "operator_type": getattr(plan, "operator_type", None),
        "identifiers": getattr(plan, "identifiers", None),
        "arguments": getattr(plan, "arguments", None),
        "children": [_plan_to_dict(child) for child in children],
    }


_client: Neo4jClient | None = None


def get_neo4j_client() -> Neo4jClient:
    global _client
    if _client is None:
        _client = Neo4jClient(
            uri=settings.neo4j_uri,
            user=settings.neo4j_username,
            password=settings.neo4j_password,
        )
    return _client
