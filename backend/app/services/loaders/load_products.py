import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.products")


MERGE_PRODUCT = """
UNWIND $rows AS row
MERGE (p:Product {product_id: row.product_id})
ON CREATE SET
    p.sku             = row.sku,
    p.name            = row.name,
    p.category        = row.category,
    p.unit_price      = toFloat(coalesce(row.unit_price, '0')),
    p.unit_of_measure = row.unit_of_measure,
    p.is_active       = (row.is_active = 'true' OR row.is_active = '1' OR row.is_active = 'True'),
    p.ingested_at     = datetime()
ON MATCH SET
    p.name            = coalesce(row.name, p.name),
    p.category        = coalesce(row.category, p.category),
    p.unit_price      = toFloat(coalesce(row.unit_price, '0')),
    p.updated_at      = datetime()
"""


def transform_product(row: dict) -> dict | None:
    logger.debug(f"[products] Raw row keys: {list(row.keys())}")

    mapped = {
        "product_id":      (
                               row.get("product") or
                               row.get("Product") or
                               row.get("productId") or
                               row.get("ProductId") or
                               row.get("MATNR") or
                               row.get("product_id")
                           ),
        "sku":             (
                               row.get("productExternalID") or
                               row.get("ProductExternalID") or
                               row.get("externalProductID") or
                               row.get("BISMT") or
                               row.get("sku")
                           ),
        "name":            (
                               row.get("productDescription") or
                               row.get("ProductDescription") or
                               row.get("baseUnitDescription") or
                               row.get("MAKTX") or
                               row.get("name")
                           ),
        "category":        (
                               row.get("productGroup") or
                               row.get("ProductGroup") or
                               row.get("division") or
                               row.get("Division") or
                               row.get("MATKL") or
                               row.get("category")
                           ),
        "unit_price":      (
                               row.get("netAmount") or
                               row.get("NetAmount") or
                               row.get("unitPrice") or
                               row.get("NETPR") or
                               row.get("unit_price")
                           ),
        "unit_of_measure": (
                               row.get("baseUnit") or
                               row.get("BaseUnit") or
                               row.get("orderQuantityUnit") or
                               row.get("MEINS") or
                               row.get("unit_of_measure")
                           ),
        "is_active":       (
                               row.get("isActive") or
                               row.get("IsActive") or
                               row.get("is_active", "true")
                           ),
    }

    logger.debug(f"[products] Mapped: product_id={mapped.get('product_id')}, name={mapped.get('name')}")

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "product_id"}
    if not mapped.get("product_id"):
        logger.warning(f"[products] Skipping row — no product_id found. Available keys: {list(row.keys())}")
        return None

    return mapped


def load_products(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_PRODUCT,
        folder_name="products",
        label="Products",
        chunk_size=chunk_size,
        transform_fn=transform_product,
    )


if __name__ == "__main__":
    count = load_products()
    print(f"Product ingestion complete. Total: {count}")
