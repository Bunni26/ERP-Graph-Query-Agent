import logging

from app.db.neo4j_client import get_neo4j_client
from app.services.data_loader import read_chunks

logger = logging.getLogger("loader.relationships_2")

BATCH_SIZE = 500


def _run_paginated_relationship_query(
    cypher: str,
    count_cypher: str,
    label: str,
) -> int:
    client = get_neo4j_client()
    total_created = 0

    with client._driver.session() as session:
        total_candidates = session.run(count_cypher).single()["cnt"]
        for offset in range(0, int(total_candidates), BATCH_SIZE):
            result = session.run(cypher, {"skip": offset, "limit": BATCH_SIZE})
            summary = result.consume()
            rels = summary.counters.relationships_created
            total_created += rels
            logger.info(f"  {label}: {total_created} relationships created so far...")

    return total_created


def create_order_delivery_links() -> int:
    cypher = """
UNWIND $rows AS row
MATCH (o:Order {order_id: row.order_id})
MATCH (d:Delivery {delivery_id: row.delivery_id})
MERGE (o)-[:TRIGGERED {trigger_type: 'AUTO', source: 'delivery_items'}]->(d)
"""
    client = get_neo4j_client()
    total_created = 0
    with client._driver.session() as session:
        for chunk in read_chunks("outbound_delivery_items", BATCH_SIZE):
            rows = []
            for raw in chunk:
                order_id = raw.get("referenceSdDocument")
                delivery_id = raw.get("deliveryDocument")
                if not order_id or not delivery_id:
                    continue
                rows.append({"order_id": str(order_id), "delivery_id": str(delivery_id)})
            if not rows:
                continue
            result = session.run(cypher, {"rows": rows})
            created = result.consume().counters.relationships_created
            total_created += created
            logger.info(f"  Order→Delivery: {total_created} relationships created so far...")
    return total_created


def create_delivery_invoice_links() -> int:
    delivery_invoice_cypher = """
UNWIND $rows AS row
MATCH (inv:Invoice {invoice_id: row.invoice_id})
MATCH (d:Delivery {delivery_id: row.reference_doc})
MERGE (d)-[:EVIDENCED_BY {match_type: 'ITEM_REF', source: 'billing_items'}]->(inv)
"""
    order_invoice_cypher = """
UNWIND $rows AS row
MATCH (inv:Invoice {invoice_id: row.invoice_id})
MATCH (o:Order {order_id: row.order_id})
MERGE (o)-[:BILLED_VIA {billing_type: 'ITEM_REF', source: 'billing_items'}]->(inv)
"""

    client = get_neo4j_client()
    total = 0
    with client._driver.session() as session:
        for chunk in read_chunks("billing_document_items", BATCH_SIZE):
            delivery_rows = []
            order_rows = []
            for raw in chunk:
                invoice_id = raw.get("billingDocument")
                reference_doc = raw.get("referenceSdDocument")
                if not invoice_id or not reference_doc:
                    continue
                invoice_str = str(invoice_id)
                reference_str = str(reference_doc)
                delivery_rows.append({"invoice_id": invoice_str, "reference_doc": reference_str})
                order_rows.append({"invoice_id": invoice_str, "order_id": reference_str})
            if delivery_rows:
                total += session.run(delivery_invoice_cypher, {"rows": delivery_rows}).consume().counters.relationships_created
            if order_rows:
                total += session.run(order_invoice_cypher, {"rows": order_rows}).consume().counters.relationships_created
    return total


def create_invoice_payment_links() -> int:
    settled_by_cypher = """
MATCH (inv:Invoice)
WHERE inv.accounting_document IS NOT NULL
MATCH (pay:Payment)
WHERE toString(inv.accounting_document) = toString(pay.payment_id)
MERGE (inv)-[:SETTLED_BY {
    amount_applied: toFloat(coalesce(pay.amount, '0')),
    applied_at: coalesce(pay.payment_date, toString(datetime())),
    source: 'accounting_document'
}]->(pay)
"""
    customer_payment_cypher = """
MATCH (pay:Payment)
WHERE pay.customer_id IS NOT NULL
WITH pay SKIP $skip LIMIT $limit
MATCH (c:Customer {customer_id: pay.customer_id})
MERGE (c)-[:MADE]->(pay)
"""
    customer_payment_count = """
MATCH (pay:Payment)
WHERE pay.customer_id IS NOT NULL
RETURN count(pay) AS cnt
"""

    total = 0
    client = get_neo4j_client()
    with client._driver.session() as session:
        total += session.run(settled_by_cypher).consume().counters.relationships_created
    total += _run_paginated_relationship_query(
        customer_payment_cypher,
        customer_payment_count,
        "Customer→Payment",
    )
    return total


def create_document_flows() -> int:
    cypher = """
MATCH (o:Order)
WHERE o.order_id IS NOT NULL
WITH o SKIP $skip LIMIT $limit
OPTIONAL MATCH (o)-[:TRIGGERED]->(d:Delivery)
OPTIONAL MATCH (o)-[:BILLED_VIA]->(inv:Invoice)
OPTIONAL MATCH (inv)-[:SETTLED_BY]->(pay:Payment)
WITH o,
     count(d)   AS has_delivery,
     count(inv) AS has_invoice,
     count(pay) AS has_payment
WITH o,
     CASE
       WHEN has_delivery > 0 AND has_invoice > 0 AND has_payment > 0 THEN 'FULL'
       WHEN has_delivery = 0 AND has_invoice = 0 AND has_payment = 0 THEN 'BROKEN'
       ELSE 'PARTIAL'
     END AS completeness,
     [x IN ['DELIVERY', 'INVOICE', 'PAYMENT']
      WHERE (x = 'DELIVERY' AND has_delivery = 0)
         OR (x = 'INVOICE'  AND has_invoice  = 0)
         OR (x = 'PAYMENT'  AND has_payment  = 0)] AS missing_steps
MERGE (df:DocumentFlow {flow_id: 'FLOW-' + o.order_id})
ON CREATE SET
    df.completeness  = completeness,
    df.missing_steps = missing_steps,
    df.created_at    = datetime()
ON MATCH SET
    df.completeness  = completeness,
    df.missing_steps = missing_steps,
    df.updated_at    = datetime()
MERGE (o)-[:PART_OF]->(df)
"""

    client = get_neo4j_client()
    total_materialized = 0

    with client._driver.session() as session:
        total_orders = session.run("MATCH (o:Order) RETURN count(o) AS cnt").single()["cnt"]
        for offset in range(0, int(total_orders), BATCH_SIZE):
            session.run(cypher, {"skip": offset, "limit": BATCH_SIZE}).consume()
            batch_size = min(BATCH_SIZE, int(total_orders) - offset)
            total_materialized += batch_size
            logger.info(f"  DocumentFlow: {total_materialized} orders materialized so far...")

    return total_materialized


if __name__ == "__main__":
    logger.info("=== Order→Delivery ===")
    n1 = create_order_delivery_links()
    logger.info(f"Order→Delivery: {n1} created.")

    logger.info("=== Delivery→Invoice and Order→Invoice ===")
    n2 = create_delivery_invoice_links()
    logger.info(f"Invoice links: {n2} created.")

    logger.info("=== Invoice→Payment and Customer→Payment ===")
    n3 = create_invoice_payment_links()
    logger.info(f"Payment links: {n3} created.")

    logger.info("=== DocumentFlow nodes ===")
    n4 = create_document_flows()
    logger.info(f"DocumentFlow: {n4} nodes materialized.")
