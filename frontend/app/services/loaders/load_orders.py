import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.orders")


MERGE_ORDER = """
UNWIND $rows AS row
MERGE (o:Order {order_id: row.order_id})
ON CREATE SET
    o.order_date     = row.order_date,
    o.status         = coalesce(row.status, 'OPEN'),
    o.total_value    = toFloat(coalesce(row.total_value, '0')),
    o.currency       = coalesce(row.currency, 'USD'),
    o.payment_terms  = row.payment_terms,
    o.source_channel = coalesce(row.source_channel, 'UNKNOWN'),
    o.customer_id    = row.customer_id,
    o.ingested_at    = datetime()
ON MATCH SET
    o.status         = coalesce(row.status, o.status),
    o.total_value    = toFloat(coalesce(row.total_value, '0')),
    o.customer_id    = coalesce(row.customer_id, o.customer_id),
    o.updated_at     = datetime()
"""


def transform_order(row: dict) -> dict | None:
    logger.debug(f"[orders] Raw row keys: {list(row.keys())}")

    mapped = {
        "order_id":       (
                              row.get("salesOrder") or
                              row.get("SalesOrder") or
                              row.get("salesOrderId") or
                              row.get("VBELN") or
                              row.get("order_id")
                          ),
        "customer_id":    (
                              row.get("soldToParty") or
                              row.get("SoldToParty") or
                              row.get("customerID") or
                              row.get("businessPartner") or
                              row.get("KUNNR") or
                              row.get("customer_id")
                          ),
        "order_date":     (
                              row.get("salesOrderDate") or
                              row.get("SalesOrderDate") or
                              row.get("creationDate") or
                              row.get("CreationDate") or
                              row.get("ERDAT") or
                              row.get("order_date")
                          ),
        "status":         (
                              row.get("salesOrderOverallStatus") or
                              row.get("SalesOrderOverallStatus") or
                              row.get("overallStatus") or
                              row.get("GBSTK") or
                              row.get("status", "OPEN")
                          ),
        "total_value":    (
                              row.get("totalNetAmount") or
                              row.get("TotalNetAmount") or
                              row.get("netAmount") or
                              row.get("NETWR") or
                              row.get("total_value")
                          ),
        "currency":       (
                              row.get("transactionCurrency") or
                              row.get("TransactionCurrency") or
                              row.get("currency") or
                              row.get("WAERK")
                          ),
        "payment_terms":  (
                              row.get("paymentTerms") or
                              row.get("PaymentTerms") or
                              row.get("customerPaymentTerms") or
                              row.get("ZTERM") or
                              row.get("payment_terms")
                          ),
        "source_channel": (
                              row.get("distributionChannel") or
                              row.get("DistributionChannel") or
                              row.get("salesOrganization") or
                              row.get("VKORG") or
                              row.get("source_channel", "UNKNOWN")
                          ),
    }

    logger.debug(
        f"[orders] Mapped: order_id={mapped.get('order_id')}, "
        f"customer_id={mapped.get('customer_id')}, "
        f"status={mapped.get('status')}"
    )

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "order_id"}
    if not mapped.get("order_id"):
        logger.warning(f"[orders] Skipping row — no order_id found. Available keys: {list(row.keys())}")
        return None

    if not mapped.get("customer_id"):
        logger.warning(
            f"[orders] Order {mapped['order_id']} has no customer_id — "
            f"Customer→Order relationship will not be created."
        )

    return mapped


def load_orders(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_ORDER,
        folder_name="sales_order_headers",
        label="Orders",
        chunk_size=chunk_size,
        transform_fn=transform_order,
    )


if __name__ == "__main__":
    count = load_orders()
    print(f"Order ingestion complete. Total: {count}")
