from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class GraphFilterOptions:
    payment_status: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    min_amount: float | None = None
    search: str | None = None
    limit: int = 400
    offset: int = 0


class GraphService:
    def __init__(self, neo4j_client):
        self._neo4j = neo4j_client

    def get_subgraph(self, entity_type: str, entity_id: str) -> dict[str, list[dict[str, Any]]]:
        property_map = {
            "Customer": "customer_id",
            "Order": "order_id",
            "Product": "product_id",
            "Invoice": "invoice_id",
            "Delivery": "delivery_id",
            "Payment": "payment_id",
        }
        entity_id_prop = property_map.get(entity_type)
        if entity_id_prop is None:
            return {"nodes": [], "links": []}

        cypher = (
            f"MATCH (n:{entity_type} {{{entity_id_prop}: $id}}) "
            "OPTIONAL MATCH (n)-[r]-(neighbor) "
            "RETURN n, r, neighbor"
        )
        rows = self._neo4j.run_query(cypher, {"id": entity_id})
        return self._rows_to_graph(rows)

    def get_full_graph(self, options: GraphFilterOptions | None = None) -> dict[str, Any]:
        opts = options or GraphFilterOptions()
        limit = max(50, min(int(opts.limit), 1500))
        offset = max(0, int(opts.offset))

        rows = self._neo4j.run_query(
            "MATCH (n) OPTIONAL MATCH (n)-[r]->(m) RETURN n, r, m SKIP $skip LIMIT $limit",
            {"skip": offset, "limit": limit},
        )
        graph = self._rows_to_graph(rows)
        filtered = self._apply_filters(graph, opts)
        return {
            **filtered,
            "meta": {
                "limit": limit,
                "offset": offset,
                "has_more": len(rows) >= limit,
            },
        }

    def _rows_to_graph(self, rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        nodes_by_id: dict[str, dict[str, Any]] = {}
        links: list[dict[str, Any]] = []
        seen_links: set[tuple[str, str, str]] = set()

        for row in rows:
            for key in ("n", "neighbor", "m"):
                node = row.get(key)
                normalized = self._normalize_node(node)
                if normalized is None:
                    continue
                nodes_by_id[normalized["id"]] = normalized

            relationship = row.get("r")
            if relationship is None:
                continue

            source = self._relationship_endpoint_id(relationship, "start")
            target = self._relationship_endpoint_id(relationship, "end")
            rel_type = getattr(relationship, "type", None) or ""

            if not source or not target:
                continue

            link_key = (source, target, str(rel_type))
            if link_key in seen_links:
                continue
            seen_links.add(link_key)
            links.append({"source": source, "target": target, "type": str(rel_type)})

        return {"nodes": list(nodes_by_id.values()), "links": links}

    def _normalize_node(self, node: Any) -> dict[str, Any] | None:
        if node is None:
            return None
        node_id = getattr(node, "element_id", None)
        labels = list(getattr(node, "labels", []))
        if node_id is None:
            return None
        return {
            "id": str(node_id),
            "label": labels[0] if labels else "Node",
            "properties": dict(node),
        }

    def _apply_filters(
        self,
        graph: dict[str, list[dict[str, Any]]],
        options: GraphFilterOptions,
    ) -> dict[str, list[dict[str, Any]]]:
        nodes = graph.get("nodes", [])
        links = graph.get("links", [])
        if not nodes:
            return {"nodes": [], "links": []}

        status_filter = (options.payment_status or "").strip().upper()
        search_filter = (options.search or "").strip().lower()
        date_from = self._safe_date(options.date_from)
        date_to = self._safe_date(options.date_to)
        min_amount = options.min_amount if options.min_amount is not None else None

        kept_ids: set[str] = set()
        for node in nodes:
            if self._matches_filters(
                node=node,
                status_filter=status_filter,
                search_filter=search_filter,
                date_from=date_from,
                date_to=date_to,
                min_amount=min_amount,
            ):
                kept_ids.add(str(node["id"]))

        # Keep graph context by retaining neighbors one hop away from kept nodes.
        if kept_ids:
            neighbor_ids: set[str] = set()
            for link in links:
                src = str(link.get("source"))
                tgt = str(link.get("target"))
                if src in kept_ids or tgt in kept_ids:
                    neighbor_ids.add(src)
                    neighbor_ids.add(tgt)
            kept_ids.update(neighbor_ids)
        else:
            # No node matched filters: return empty graph.
            return {"nodes": [], "links": []}

        filtered_nodes = [node for node in nodes if str(node["id"]) in kept_ids]
        filtered_links = [
            link
            for link in links
            if str(link.get("source")) in kept_ids and str(link.get("target")) in kept_ids
        ]
        return {"nodes": filtered_nodes, "links": filtered_links}

    def _matches_filters(
        self,
        node: dict[str, Any],
        status_filter: str,
        search_filter: str,
        date_from: datetime | None,
        date_to: datetime | None,
        min_amount: float | None,
    ) -> bool:
        props = node.get("properties", {}) or {}
        label = str(node.get("label", ""))

        if status_filter:
            if label == "Payment":
                node_status = str(props.get("status", "")).upper()
                if status_filter == "PENDING":
                    if node_status not in {"PENDING", "UNPAID", "OPEN", "OVERDUE"}:
                        return False
                elif status_filter == "COMPLETED":
                    if node_status not in {"CLEARED", "PAID", "COMPLETED"}:
                        return False
                elif node_status != status_filter:
                    return False

        if min_amount is not None:
            amount_candidates = [
                props.get("amount"),
                props.get("total_value"),
                props.get("total_amount"),
            ]
            numeric_amount = self._first_float(amount_candidates)
            if numeric_amount is None or numeric_amount < min_amount:
                return False

        if date_from or date_to:
            date_candidates = [
                props.get("payment_date"),
                props.get("order_date"),
                props.get("invoice_date"),
                props.get("delivery_date"),
                props.get("due_date"),
            ]
            parsed = None
            for value in date_candidates:
                parsed = self._safe_date(value)
                if parsed is not None:
                    break
            if parsed is None:
                return False
            if date_from and parsed < date_from:
                return False
            if date_to and parsed > date_to:
                return False

        if search_filter:
            haystack = " ".join(
                [
                    str(node.get("id", "")),
                    str(label),
                    str(props.get("customer_id", "")),
                    str(props.get("order_id", "")),
                    str(props.get("invoice_id", "")),
                    str(props.get("payment_id", "")),
                    str(props.get("name", "")),
                ]
            ).lower()
            if search_filter not in haystack:
                return False

        return True

    def _safe_date(self, value: Any) -> datetime | None:
        if value in (None, ""):
            return None
        if isinstance(value, datetime):
            return value
        text = str(value)
        # Handles "2026-04-02", "2026-04-02T00:00:00.000Z", and neo4j-ish dict strings.
        for token in (text, text[:10]):
            try:
                return datetime.fromisoformat(token.replace("Z", "+00:00"))
            except ValueError:
                continue
        return None

    def _first_float(self, values: list[Any]) -> float | None:
        for value in values:
            try:
                if value is not None and str(value) != "":
                    return float(value)
            except (TypeError, ValueError):
                continue
        return None

    def _relationship_endpoint_id(self, relationship: Any, side: str) -> str | None:
        if side == "start":
            candidate = getattr(relationship, "start_node_element_id", None)
            if candidate:
                return str(candidate)
            start_node = getattr(relationship, "start_node", None)
            return str(getattr(start_node, "element_id", "")) or None

        candidate = getattr(relationship, "end_node_element_id", None)
        if candidate:
            return str(candidate)
        end_node = getattr(relationship, "end_node", None)
        return str(getattr(end_node, "element_id", "")) or None
