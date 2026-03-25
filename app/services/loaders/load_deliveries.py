import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.deliveries")


MERGE_DELIVERY = """
UNWIND $rows AS row
MERGE (d:Delivery {delivery_id: row.delivery_id})
ON CREATE SET
    d.delivery_date     = row.delivery_date,
    d.status            = coalesce(row.status, 'UNKNOWN'),
    d.carrier           = row.carrier,
    d.tracking_number   = row.tracking_number,
    d.warehouse_id      = row.warehouse_id,
    d.proof_of_delivery = (
        row.proof_of_delivery IS NOT NULL AND
        row.proof_of_delivery <> 'false' AND
        row.proof_of_delivery <> '0'
    ),
    d.order_id          = row.order_id,
    d.ingested_at       = datetime()
ON MATCH SET
    d.status            = coalesce(row.status, d.status),
    d.delivery_date     = coalesce(row.delivery_date, d.delivery_date),
    d.updated_at        = datetime()
"""


def transform_delivery(row: dict) -> dict | None:
    logger.debug(f"[deliveries] Raw row keys: {list(row.keys())}")

    mapped = {
        "delivery_id":       (
                                 row.get("outboundDelivery") or
                                 row.get("OutboundDelivery") or
                                 row.get("deliveryDocument") or
                                 row.get("DeliveryDocument") or
                                 row.get("VBELN") or
                                 row.get("delivery_id")
                             ),
        "order_id":          (
                                 row.get("salesOrder") or
                                 row.get("SalesOrder") or
                                 row.get("referenceSDDocument") or
                                 row.get("VGBEL") or
                                 row.get("order_id")
                             ),
        "delivery_date":     (
                                 row.get("actualGoodsMovementDate") or
                                 row.get("ActualGoodsMovementDate") or
                                 row.get("plannedGoodsIssueDate") or
                                 row.get("deliveryDate") or
                                 row.get("LFDAT") or
                                 row.get("delivery_date")
                             ),
        "status":            (
                                 row.get("overallGoodsMovementStatus") or
                                 row.get("OverallGoodsMovementStatus") or
                                 row.get("overallDeliveryStatus") or
                                 row.get("WBSTK") or
                                 row.get("status", "UNKNOWN")
                             ),
        "carrier":           (
                                 row.get("shippingServiceProvider") or
                                 row.get("ShippingServiceProvider") or
                                 row.get("carrier") or
                                 row.get("TDLNR")
                             ),
        "tracking_number":   (
                                 row.get("externalIdentification") or
                                 row.get("ExternalIdentification") or
                                 row.get("trackingNumber") or
                                 row.get("TRAID") or
                                 row.get("tracking_number")
                             ),
        "warehouse_id":      (
                                 row.get("warehouse") or
                                 row.get("Warehouse") or
                                 row.get("storageLocation") or
                                 row.get("LGORT") or
                                 row.get("warehouse_id")
                             ),
        "proof_of_delivery": (
                                 row.get("proofOfDeliveryDate") or
                                 row.get("ProofOfDeliveryDate") or
                                 row.get("proof_of_delivery", "false")
                             ),
    }

    logger.debug(
        f"[deliveries] Mapped: delivery_id={mapped.get('delivery_id')}, "
        f"order_id={mapped.get('order_id')}, "
        f"status={mapped.get('status')}"
    )

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "delivery_id"}
    if not mapped.get("delivery_id"):
        logger.warning(f"[deliveries] Skipping row — no delivery_id. Available keys: {list(row.keys())}")
        return None

    if not mapped.get("order_id"):
        logger.warning(
            f"[deliveries] Delivery {mapped['delivery_id']} has no order_id — "
            f"Order→Delivery relationship will not be created."
        )

    return mapped


def load_deliveries(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_DELIVERY,
        folder_name="outbound_delivery_headers",
        label="Deliveries",
        chunk_size=chunk_size,
        transform_fn=transform_delivery,
    )


if __name__ == "__main__":
    count = load_deliveries()
    print(f"Delivery ingestion complete. Total: {count}")
