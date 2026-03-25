import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.invoices")


MERGE_INVOICE = """
UNWIND $rows AS row
MERGE (inv:Invoice {invoice_id: row.invoice_id})
ON CREATE SET
    inv.invoice_date  = row.invoice_date,
    inv.due_date      = row.due_date,
    inv.total_amount  = toFloat(coalesce(row.total_amount, '0')),
    inv.tax_amount    = toFloat(coalesce(row.tax_amount, '0')),
    inv.status        = coalesce(row.status, 'ISSUED'),
    inv.currency      = coalesce(row.currency, 'USD'),
    inv.accounting_document = row.accounting_document,
    inv.order_id      = row.order_id,
    inv.delivery_id   = row.delivery_id,
    inv.ingested_at   = datetime()
ON MATCH SET
    inv.status        = coalesce(row.status, inv.status),
    inv.total_amount  = toFloat(coalesce(row.total_amount, '0')),
    inv.due_date      = coalesce(row.due_date, inv.due_date),
    inv.updated_at    = datetime()
"""


def transform_invoice(row: dict) -> dict | None:
    logger.debug(f"[invoices] Raw row keys: {list(row.keys())}")

    mapped = {
        "invoice_id":    (
                             row.get("billingDocument") or
                             row.get("BillingDocument") or
                             row.get("invoiceId") or
                             row.get("VBELN") or
                             row.get("invoice_id")
                         ),
        "order_id":      (
                             row.get("salesOrder") or
                             row.get("SalesOrder") or
                             row.get("referenceSDDocument") or
                             row.get("AUBEL") or
                             row.get("order_id")
                         ),
        "delivery_id":   (
                             row.get("outboundDelivery") or
                             row.get("OutboundDelivery") or
                             row.get("deliveryDocument") or
                             row.get("VGBEL") or
                             row.get("delivery_id")
                         ),
        "invoice_date":  (
                             row.get("billingDocumentDate") or
                             row.get("BillingDocumentDate") or
                             row.get("creationDate") or
                             row.get("FKDAT") or
                             row.get("invoice_date")
                         ),
        "due_date":      (
                             row.get("paymentDueDate") or
                             row.get("PaymentDueDate") or
                             row.get("netDueDate") or
                             row.get("ZFBDT") or
                             row.get("due_date")
                         ),
        "total_amount":  (
                             row.get("totalGrossAmount") or
                             row.get("TotalGrossAmount") or
                             row.get("netAmount") or
                             row.get("NETWR") or
                             row.get("total_amount")
                         ),
        "tax_amount":    (
                             row.get("taxAmount") or
                             row.get("TaxAmount") or
                             row.get("MWSBK") or
                             row.get("tax_amount")
                         ),
        "status":        (
                             row.get("billingDocumentProcessingStatus") or
                             row.get("BillingDocumentProcessingStatus") or
                             row.get("overallBillingStatus") or
                             row.get("FKSTK") or
                             row.get("status", "ISSUED")
                         ),
        "currency":      (
                             row.get("transactionCurrency") or
                             row.get("TransactionCurrency") or
                             row.get("currency") or
                             row.get("WAERK")
                         ),
        "accounting_document": (
                             row.get("accountingDocument") or
                             row.get("AccountingDocument") or
                             row.get("accounting_document")
                         ),
    }

    logger.debug(
        f"[invoices] Mapped: invoice_id={mapped.get('invoice_id')}, "
        f"order_id={mapped.get('order_id')}, "
        f"total_amount={mapped.get('total_amount')}"
    )

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "invoice_id"}
    if not mapped.get("invoice_id"):
        logger.warning(f"[invoices] Skipping row — no invoice_id. Available keys: {list(row.keys())}")
        return None

    if not mapped.get("order_id") and not mapped.get("delivery_id"):
        logger.warning(
            f"[invoices] Invoice {mapped['invoice_id']} has no order_id or delivery_id — "
            f"will be an orphaned node."
        )

    return mapped


def load_invoices(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_INVOICE,
        folder_name="billing_document_headers",
        label="Invoices",
        chunk_size=chunk_size,
        transform_fn=transform_invoice,
    )


if __name__ == "__main__":
    count = load_invoices()
    print(f"Invoice ingestion complete. Total: {count}")
