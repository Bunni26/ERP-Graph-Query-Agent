import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import logging

from app.db.neo4j_client import get_neo4j_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("validate_ingestion")


def count_nodes(session, label: str) -> int:
    result = session.run(f"MATCH (n:{label}) RETURN count(n) AS cnt")
    return int(result.single()["cnt"])


def count_relationships(session, rel_type: str) -> int:
    result = session.run(f"MATCH ()-[r:{rel_type}]->() RETURN count(r) AS cnt")
    return int(result.single()["cnt"])


def check_orphaned_orders(session) -> int:
    result = session.run(
        """
MATCH (o:Order) WHERE NOT (:Customer)-[:PLACED]->(o)
RETURN count(o) AS cnt
"""
    )
    return int(result.single()["cnt"])


def check_unpaid_overdue(session) -> list:
    result = session.run(
        """
MATCH (inv:Invoice) WHERE inv.status = 'OVERDUE'
OPTIONAL MATCH (inv)-[:SETTLED_BY]->(pay:Payment)
WITH inv, count(pay) AS payment_count
WHERE payment_count = 0
RETURN inv.invoice_id AS invoice_id, inv.due_date AS due_date, inv.total_amount AS total_amount
LIMIT 10
"""
    )
    return [dict(record) for record in result]


def check_broken_flows(session) -> dict:
    result = session.run(
        """
MATCH (df:DocumentFlow)
RETURN df.completeness AS completeness, count(df) AS cnt
"""
    )
    summary = {}
    for record in result:
        summary[str(record["completeness"])] = int(record["cnt"])
    return summary


if __name__ == "__main__":
    client = get_neo4j_client()
    try:
        with client.get_read_session() as session:
            node_counts = {
                "Customer": count_nodes(session, "Customer"),
                "Order": count_nodes(session, "Order"),
                "Product": count_nodes(session, "Product"),
                "Delivery": count_nodes(session, "Delivery"),
                "Invoice": count_nodes(session, "Invoice"),
                "Payment": count_nodes(session, "Payment"),
                "DocumentFlow": count_nodes(session, "DocumentFlow"),
            }
            relationship_counts = {
                "PLACED": count_relationships(session, "PLACED"),
                "CONTAINS": count_relationships(session, "CONTAINS"),
                "TRIGGERED": count_relationships(session, "TRIGGERED"),
                "EVIDENCED_BY": count_relationships(session, "EVIDENCED_BY"),
                "BILLED_VIA": count_relationships(session, "BILLED_VIA"),
                "SETTLED_BY": count_relationships(session, "SETTLED_BY"),
                "MADE": count_relationships(session, "MADE"),
                "PART_OF": count_relationships(session, "PART_OF"),
            }
            orphaned_orders = check_orphaned_orders(session)
            unpaid_overdue = check_unpaid_overdue(session)
            flow_status = check_broken_flows(session)

        print("=== NEO4J INGESTION VALIDATION REPORT ===")
        print()
        print("NODE COUNTS:")
        print(f"  Customer    : {node_counts['Customer']}")
        print(f"  Order       : {node_counts['Order']}")
        print(f"  Product     : {node_counts['Product']}")
        print(f"  Delivery    : {node_counts['Delivery']}")
        print(f"  Invoice     : {node_counts['Invoice']}")
        print(f"  Payment     : {node_counts['Payment']}")
        print(f"  DocumentFlow: {node_counts['DocumentFlow']}")
        print()
        print("RELATIONSHIP COUNTS:")
        print(f"  PLACED        : {relationship_counts['PLACED']}")
        print(f"  CONTAINS      : {relationship_counts['CONTAINS']}")
        print(f"  TRIGGERED     : {relationship_counts['TRIGGERED']}")
        print(f"  EVIDENCED_BY  : {relationship_counts['EVIDENCED_BY']}")
        print(f"  BILLED_VIA    : {relationship_counts['BILLED_VIA']}")
        print(f"  SETTLED_BY    : {relationship_counts['SETTLED_BY']}")
        print(f"  MADE          : {relationship_counts['MADE']}")
        print(f"  PART_OF       : {relationship_counts['PART_OF']}")
        print()
        print("DATA QUALITY:")
        print(f"  Orders without Customer link : {orphaned_orders}")
        print(f"  Overdue invoices (no payment): {len(unpaid_overdue)} (showing first 10)")
        for row in unpaid_overdue:
            print(f"    - {row}")
        print()
        print("DOCUMENT FLOW STATUS:")
        print(f"  FULL    : {flow_status.get('FULL', 0)}")
        print(f"  PARTIAL : {flow_status.get('PARTIAL', 0)}")
        print(f"  BROKEN  : {flow_status.get('BROKEN', 0)}")
        print()
        print("=== END REPORT ===")

        if node_counts["Customer"] == 0:
            print("WARNING: No customers found. Check your data/ folder and column mappings.")
        if node_counts["Order"] > 0 and orphaned_orders > (0.1 * node_counts["Order"]):
            print("WARNING: More than 10% of orders have no Customer link.")
    finally:
        client.close()
