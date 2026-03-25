import logging

from app.services.data_loader import ingest_file

logger = logging.getLogger("loader.payments")


MERGE_PAYMENT = """
UNWIND $rows AS row
MERGE (pay:Payment {payment_id: row.payment_id})
ON CREATE SET
    pay.payment_date     = row.payment_date,
    pay.amount           = toFloat(coalesce(row.amount, '0')),
    pay.method           = coalesce(row.method, 'UNKNOWN'),
    pay.reference_number = row.reference_number,
    pay.status           = coalesce(row.status, 'PENDING'),
    pay.invoice_id       = row.invoice_id,
    pay.customer_id      = row.customer_id,
    pay.ingested_at      = datetime()
ON MATCH SET
    pay.status           = coalesce(row.status, pay.status),
    pay.amount           = toFloat(coalesce(row.amount, '0')),
    pay.updated_at       = datetime()
"""


def transform_payment(row: dict) -> dict | None:
    logger.debug(f"[payments] Raw row keys: {list(row.keys())}")

    mapped = {
        "payment_id":       (
                                row.get("accountingDocument") or
                                row.get("AccountingDocument") or
                                row.get("paymentDocument") or
                                row.get("PaymentDocument") or
                                row.get("BELNR") or
                                row.get("payment_id")
                            ),
        "invoice_id":       (
                                row.get("billingDocument") or
                                row.get("BillingDocument") or
                                row.get("clearingDocument") or
                                row.get("invoiceReference") or
                                row.get("REBZG") or
                                row.get("invoice_id")
                            ),
        "customer_id":      (
                                row.get("customer") or
                                row.get("Customer") or
                                row.get("businessPartner") or
                                row.get("BusinessPartner") or
                                row.get("KUNNR") or
                                row.get("customer_id")
                            ),
        "payment_date":     (
                                row.get("postingDate") or
                                row.get("PostingDate") or
                                row.get("clearingDate") or
                                row.get("ClearingDate") or
                                row.get("BUDAT") or
                                row.get("payment_date")
                            ),
        "amount":           (
                                row.get("amountInTransactionCurrency") or
                                row.get("AmountInTransactionCurrency") or
                                row.get("paymentAmount") or
                                row.get("DMBTR") or
                                row.get("amount")
                            ),
        "method":           (
                                row.get("paymentMethod") or
                                row.get("PaymentMethod") or
                                row.get("ZLSCH") or
                                row.get("method", "UNKNOWN")
                            ),
        "reference_number": (
                                row.get("paymentReference") or
                                row.get("PaymentReference") or
                                row.get("documentReferenceID") or
                                row.get("KIDNO") or
                                row.get("reference_number")
                            ),
        "status":           (
                                row.get("clearingStatus") or
                                row.get("ClearingStatus") or
                                row.get("documentStatus") or
                                row.get("AUGST") or
                                row.get("status", "PENDING")
                            ),
    }

    logger.debug(
        f"[payments] Mapped: payment_id={mapped.get('payment_id')}, "
        f"invoice_id={mapped.get('invoice_id')}, "
        f"amount={mapped.get('amount')}"
    )

    mapped = {k: v for k, v in mapped.items() if v is not None or k == "payment_id"}
    if not mapped.get("payment_id"):
        logger.warning(f"[payments] Skipping row — no payment_id. Available keys: {list(row.keys())}")
        return None

    if not mapped.get("invoice_id"):
        logger.warning(
            f"[payments] Payment {mapped['payment_id']} has no invoice_id — "
            f"Invoice→Payment relationship will not be created."
        )

    return mapped


def load_payments(chunk_size: int = 1000) -> int:
    return ingest_file(
        cypher_template=MERGE_PAYMENT,
        folder_name="payments_accounts_receivable",
        label="Payments",
        chunk_size=chunk_size,
        transform_fn=transform_payment,
    )


if __name__ == "__main__":
    count = load_payments()
    print(f"Payment ingestion complete. Total: {count}")
