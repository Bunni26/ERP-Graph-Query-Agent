import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.customers")


MERGE_CUSTOMER = """
UNWIND $rows AS row
MERGE (c:Customer {customer_id: row.customer_id})
ON CREATE SET
    c.name         = row.name,
    c.segment      = row.segment,
    c.region       = row.region,
    c.credit_limit = toFloat(coalesce(row.credit_limit, '0')),
    c.currency     = row.currency,
    c.is_active    = (row.is_active = 'true' OR row.is_active = '1' OR row.is_active = 'True'),
    c.created_at   = row.created_at,
    c.ingested_at  = datetime()
ON MATCH SET
    c.name         = coalesce(row.name, c.name),
    c.segment      = coalesce(row.segment, c.segment),
    c.region       = coalesce(row.region, c.region),
    c.updated_at   = datetime()
"""


def transform_customer(row: dict) -> dict | None:
    # Uncomment to inspect raw keys during debugging:
    logger.debug(f"[customers] Raw row keys: {list(row.keys())}")

    mapped = {
        # Try camelCase SAP keys first, fall back to snake_case
        "customer_id":   (
                            row.get("businessPartner") or
                            row.get("BusinessPartner") or
                            row.get("KUNNR") or
                            row.get("customer_id")
                         ),
        "name":          (
                            row.get("businessPartnerFullName") or
                            row.get("BusinessPartnerFullName") or
                            row.get("fullName") or
                            row.get("NAME1") or
                            row.get("name")
                         ),
        "segment":       (
                            row.get("businessPartnerGrouping") or
                            row.get("BusinessPartnerGrouping") or
                            row.get("customerGroup") or
                            row.get("KDGRP") or
                            row.get("segment")
                         ),
        "region":        (
                            row.get("region") or
                            row.get("Region") or
                            row.get("REGIO")
                         ),
        "credit_limit":  (
                            row.get("creditLimit") or
                            row.get("CreditLimit") or
                            row.get("KLIMK") or
                            row.get("credit_limit")
                         ),
        "currency":      (
                            row.get("currency") or
                            row.get("Currency") or
                            row.get("transactionCurrency") or
                            row.get("WAERK")
                         ),
        "is_active":     (
                            row.get("isActive") or
                            row.get("IsActive") or
                            row.get("is_active", "true")
                         ),
        "created_at":    (
                            row.get("creationDate") or
                            row.get("CreationDate") or
                            row.get("ERDAT") or
                            row.get("created_at")
                         ),
    }

    # Log mapped result before returning, to confirm values are non-null
    logger.debug(f"[customers] Mapped: customer_id={mapped.get('customer_id')}, name={mapped.get('name')}")

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "customer_id"}

    if not mapped.get("customer_id"):
        logger.warning(f"[customers] Skipping row — no customer_id found. Available keys: {list(row.keys())}")
        return None

    return mapped


def load_customers(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_CUSTOMER,
        folder_name="business_partners",
        label="Customers",
        chunk_size=chunk_size,
        transform_fn=transform_customer,
    )


if __name__ == "__main__":
    count = load_customers()
    print(f"Customer ingestion complete. Total: {count}")
