import logging

from app.db.neo4j_client import get_neo4j_client
from app.services.data_loader import read_chunks

logger = logging.getLogger("loader.relationships_1")

BATCH_SIZE = 500


def link_in_batches(cypher: str, label: str) -> int:
    client = get_neo4j_client()
    total = 0
    offset = 0

    with client._driver.session() as session:
        while True:
            paginated = cypher + f" SKIP {offset} LIMIT {BATCH_SIZE}"
            result = session.run(paginated)
            summary = result.consume()
            created = summary.counters.relationships_created
            if created == 0 and offset > 0:
                break
            total += created
            offset += BATCH_SIZE
            logger.info(f"  {label}: {total} relationships created so far...")
            if created < BATCH_SIZE:
                break
    return total


def create_customer_order_links() -> int:
    cypher = """
MATCH (o:Order)
WHERE o.customer_id IS NOT NULL
WITH o SKIP $skip LIMIT $limit
MATCH (c:Customer {customer_id: o.customer_id})
MERGE (c)-[:PLACED {channel: coalesce(o.source_channel, 'UNKNOWN')}]->(o)
"""
    client = get_neo4j_client()
    total_linked = 0
    offset = 0

    with client._driver.session() as session:
        while True:
            result = session.run(cypher, {"skip": offset, "limit": BATCH_SIZE})
            summary = result.consume()
            rels = summary.counters.relationships_created
            total_linked += rels
            logger.info(f"  Customer→Order links: {total_linked} created...")
            offset += BATCH_SIZE
            if rels < BATCH_SIZE:
                break

    logger.info(f"Completed Customer→Order linking: {total_linked} relationships created.")
    return total_linked


def create_order_product_links() -> int:
    cypher = """
UNWIND $rows AS row
MATCH (o:Order {order_id: row.order_id})
MATCH (p:Product {product_id: row.product_id})
MERGE (o)-[:CONTAINS {
  quantity: toInteger(coalesce(row.quantity, '1')),
  unit_price: toFloat(coalesce(row.unit_price, '0')),
  source: 'sales_order_items'
}]->(p)
"""
    client = get_neo4j_client()
    total_linked = 0

    with client._driver.session() as session:
        for chunk in read_chunks("sales_order_items", BATCH_SIZE):
            rows = []
            for raw in chunk:
                order_id = raw.get("salesOrder")
                product_id = raw.get("material")
                if not order_id or not product_id:
                    continue
                rows.append(
                    {
                        "order_id": str(order_id),
                        "product_id": str(product_id),
                        "quantity": str(raw.get("requestedQuantity") or "1"),
                        "unit_price": str(raw.get("netAmount") or "0"),
                    }
                )
            if not rows:
                continue
            result = session.run(cypher, {"rows": rows})
            summary = result.consume()
            rels = summary.counters.relationships_created
            total_linked += rels
            logger.info(f"  Order→Product links: {total_linked} created...")

    logger.info(f"Completed Order→Product linking: {total_linked} relationships created.")
    return total_linked


if __name__ == "__main__":
    logger.info("=== Creating Customer→Order relationships ===")
    n1 = create_customer_order_links()
    logger.info(f"Customer→Order: {n1} relationships created.")

    logger.info("=== Creating Order→Product relationships ===")
    n2 = create_order_product_links()
    logger.info(f"Order→Product: {n2} relationships created.")
