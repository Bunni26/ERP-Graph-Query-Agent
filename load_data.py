import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import argparse
import logging
import time

from app.db.neo4j_client import get_neo4j_client
from app.services.loaders.load_customers import load_customers
from app.services.loaders.load_products import load_products
from app.services.loaders.load_orders import load_orders
from app.services.loaders.load_deliveries import load_deliveries
from app.services.loaders.load_invoices import load_invoices
from app.services.loaders.load_payments import load_payments
from app.services.loaders.load_relationships_1 import (
    create_customer_order_links,
    create_order_product_links,
)
from app.services.loaders.load_relationships_2 import (
    create_order_delivery_links,
    create_delivery_invoice_links,
    create_invoice_payment_links,
    create_document_flows,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("ingestion.log", mode="a")
    ]
)
logger = logging.getLogger("load_data")


def verify_neo4j_connection() -> bool:
    try:
        get_neo4j_client().verify_connectivity()
        logger.info("Neo4j connection verified.")
        return True
    except Exception as e:
        logger.error("Neo4j connection failed: %s", e)
        return False


def run_step(name: str, fn: callable, chunk_size: int) -> dict:
    logger.info(f"\n{'='*50}\nSTEP: {name}\n{'='*50}")
    start = time.time()
    try:
        result = fn(chunk_size=chunk_size)
        elapsed = time.time() - start
        logger.info("Step %s completed: %s rows in %.1fs", name, result, elapsed)
        return {"step": name, "status": "OK", "count": result, "elapsed_s": elapsed}
    except Exception as e:
        logger.exception("Step %s failed", name)
        return {"step": name, "status": "FAILED", "error": str(e)}


STEPS = {
    "customers": load_customers,
    "products": load_products,
    "orders": load_orders,
    "deliveries": load_deliveries,
    "invoices": load_invoices,
    "payments": load_payments,
    "rel_customer_order": lambda chunk_size: create_customer_order_links(),
    "rel_order_product": lambda chunk_size: create_order_product_links(),
    "rel_order_delivery": lambda chunk_size: create_order_delivery_links(),
    "rel_delivery_invoice": lambda chunk_size: create_delivery_invoice_links(),
    "rel_invoice_payment": lambda chunk_size: create_invoice_payment_links(),
    "document_flows": lambda chunk_size: create_document_flows(),
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SAP O2C data ingestion runner")
    parser.add_argument(
        "--steps", nargs="+",
        choices=list(STEPS.keys()) + ["all", "nodes_only", "rels_only"],
        default=["all"],
        help="Which steps to run. Use 'all' for full ingestion."
    )
    parser.add_argument("--chunk-size", type=int, default=1000)
    parser.add_argument("--dry-run", action="store_true",
                        help="Print steps that would run without executing them.")
    args = parser.parse_args()

    if not verify_neo4j_connection():
        sys.exit(1)

    if "all" in args.steps:
        steps_to_run = list(STEPS.keys())
    elif "nodes_only" in args.steps:
        steps_to_run = ["customers", "products", "orders", "deliveries", "invoices", "payments"]
    elif "rels_only" in args.steps:
        steps_to_run = [k for k in STEPS if k.startswith("rel_") or k == "document_flows"]
    else:
        steps_to_run = args.steps

    if args.dry_run:
        print("DRY RUN — steps that would execute:")
        for s in steps_to_run:
            print(f"  • {s}")
        sys.exit(0)

    results = []
    total_start = time.time()
    for step_name in steps_to_run:
        result = run_step(step_name, STEPS[step_name], args.chunk_size)
        results.append(result)

    logger.info("\n" + "="*50)
    logger.info("INGESTION SUMMARY")
    logger.info("="*50)
    for r in results:
        status_icon = "✓" if r["status"] == "OK" else "✗"
        count_str = str(r.get("count", "N/A"))
        elapsed_str = f"{r.get('elapsed_s', 0):.1f}s"
        logger.info(f"  {status_icon} {r['step']:30s} {count_str:>8} rows  {elapsed_str}")

    failed = [r for r in results if r["status"] == "FAILED"]
    if failed:
        logger.error(f"\n{len(failed)} step(s) failed: {[r['step'] for r in failed]}")
        sys.exit(1)
    else:
        total_elapsed = time.time() - total_start
        logger.info(f"\nAll steps completed successfully in {total_elapsed:.1f}s")
        logger.info("Ingestion log saved to: ingestion.log")
