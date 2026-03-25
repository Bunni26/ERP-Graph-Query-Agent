import logging

from app.db.neo4j_client import get_neo4j_client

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
MATCH (o:Order)
WHERE o.product_id IS NOT NULL
WITH o SKIP $skip LIMIT $limit
MATCH (p:Product {product_id: o.product_id})
MERGE (o)-[:CONTAINS {quantity: coalesce(o.quantity, '1'), unit_price: coalesce(o.unit_price, '0')}]->(p)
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
            logger.info(f"  Order→Product links: {total_linked} created...")
            offset += BATCH_SIZE
            if rels < BATCH_SIZE:
                break

    logger.info(f"Completed Order→Product linking: {total_linked} relationships created.")
    return total_linked


if __name__ == "__main__":
    logger.info("=== Creating Customer→Order relationships ===")
    n1 = create_customer_order_links()
    logger.info(f"Customer→Order: {n1} relationships created.")

    logger.info("=== Creating Order→Product relationships ===")
    n2 = create_order_product_links()
    logger.info(f"Order→Product: {n2} relationships created.")
