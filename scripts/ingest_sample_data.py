import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import settings
from app.db.neo4j_client import Neo4jClient, get_neo4j_client


CONSTRAINT_QUERIES = [
    "CREATE CONSTRAINT IF NOT EXISTS FOR (c:Customer) REQUIRE c.customer_id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (o:Order) REQUIRE o.order_id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (p:Product) REQUIRE p.product_id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Delivery) REQUIRE d.delivery_id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (inv:Invoice) REQUIRE inv.invoice_id IS UNIQUE",
    "CREATE CONSTRAINT IF NOT EXISTS FOR (pay:Payment) REQUIRE pay.payment_id IS UNIQUE",
]


INGEST_CYPHER = """
// Customers
MERGE (c1:Customer {customer_id: 'CUST-001', name: 'Acme Corp', segment: 'B2B', region: 'North', credit_limit: 50000.0, currency: 'USD', is_active: true})
MERGE (c2:Customer {customer_id: 'CUST-002', name: 'Beta Ltd', segment: 'B2C', region: 'South', credit_limit: 10000.0, currency: 'USD', is_active: true})
MERGE (c3:Customer {customer_id: 'CUST-003', name: 'Gamma Inc', segment: 'GOV', region: 'East', credit_limit: 100000.0, currency: 'USD', is_active: true})

// Products
MERGE (p1:Product {product_id: 'PROD-001', sku: 'SKU-A1', name: 'Industrial Pump', category: 'Hardware', unit_price: 1200.0, is_active: true})
MERGE (p2:Product {product_id: 'PROD-002', sku: 'SKU-B2', name: 'Control Unit', category: 'Electronics', unit_price: 450.0, is_active: true})
MERGE (p3:Product {product_id: 'PROD-003', sku: 'SKU-C3', name: 'Safety Valve', category: 'Hardware', unit_price: 300.0, is_active: true})

// Orders
MERGE (o1:Order {order_id: 'ORD-001', order_date: date('2024-01-10'), status: 'CLOSED', total_value: 3600.0, currency: 'USD', payment_terms: 'NET30'})
MERGE (o2:Order {order_id: 'ORD-002', order_date: date('2024-02-15'), status: 'OPEN', total_value: 900.0, currency: 'USD', payment_terms: 'NET60'})
MERGE (o3:Order {order_id: 'ORD-003', order_date: date('2024-01-20'), status: 'PARTIALLY_DELIVERED', total_value: 2400.0, currency: 'USD', payment_terms: 'NET30'})
MERGE (o4:Order {order_id: 'ORD-004', order_date: date('2024-03-01'), status: 'OPEN', total_value: 1500.0, currency: 'USD', payment_terms: 'NET30'})

// Deliveries
MERGE (d1:Delivery {delivery_id: 'DEL-001', delivery_date: date('2024-01-15'), status: 'DELIVERED', carrier: 'FedEx', proof_of_delivery: true})
MERGE (d2:Delivery {delivery_id: 'DEL-002', delivery_date: date('2024-02-20'), status: 'PARTIAL', carrier: 'UPS', proof_of_delivery: false})
MERGE (d3:Delivery {delivery_id: 'DEL-003', delivery_date: date('2024-01-25'), status: 'DELIVERED', carrier: 'DHL', proof_of_delivery: true})

// Invoices
MERGE (inv1:Invoice {invoice_id: 'INV-001', invoice_date: date('2024-01-16'), due_date: date('2024-02-15'), total_amount: 3600.0, tax_amount: 360.0, status: 'PAID', currency: 'USD'})
MERGE (inv2:Invoice {invoice_id: 'INV-002', invoice_date: date('2024-02-21'), due_date: date('2024-03-22'), total_amount: 900.0, tax_amount: 90.0, status: 'OVERDUE', currency: 'USD'})
MERGE (inv3:Invoice {invoice_id: 'INV-003', invoice_date: date('2024-01-26'), due_date: date('2024-02-25'), total_amount: 1200.0, tax_amount: 120.0, status: 'PARTIALLY_PAID', currency: 'USD'})

// Payments
MERGE (pay1:Payment {payment_id: 'PAY-001', payment_date: date('2024-02-10'), amount: 3600.0, method: 'BANK_TRANSFER', status: 'CLEARED'})
MERGE (pay2:Payment {payment_id: 'PAY-002', payment_date: date('2024-02-26'), amount: 600.0, method: 'CREDIT_CARD', status: 'CLEARED'})

// DocumentFlow nodes
MERGE (df1:DocumentFlow {flow_id: 'FLOW-001', completeness: 'FULL', missing_steps: []})
MERGE (df2:DocumentFlow {flow_id: 'FLOW-002', completeness: 'BROKEN', missing_steps: ['INVOICE', 'PAYMENT']})
MERGE (df3:DocumentFlow {flow_id: 'FLOW-003', completeness: 'PARTIAL', missing_steps: ['PAYMENT']})
MERGE (df4:DocumentFlow {flow_id: 'FLOW-004', completeness: 'BROKEN', missing_steps: ['DELIVERY', 'INVOICE', 'PAYMENT']})

// Relationships
MERGE (c1)-[:PLACED {placed_at: datetime('2024-01-10T09:00:00'), channel: 'EDI'}]->(o1)
MERGE (c2)-[:PLACED {placed_at: datetime('2024-02-15T11:00:00'), channel: 'PORTAL'}]->(o2)
MERGE (c1)-[:PLACED {placed_at: datetime('2024-01-20T14:00:00'), channel: 'MANUAL'}]->(o3)
MERGE (c3)-[:PLACED {placed_at: datetime('2024-03-01T08:00:00'), channel: 'EDI'}]->(o4)
MERGE (o1)-[:CONTAINS {quantity: 3, unit_price: 1200.0, line_total: 3600.0}]->(p1)
MERGE (o2)-[:CONTAINS {quantity: 2, unit_price: 450.0, line_total: 900.0}]->(p2)
MERGE (o3)-[:CONTAINS {quantity: 4, unit_price: 300.0, line_total: 1200.0}]->(p3)
MERGE (o4)-[:CONTAINS {quantity: 1, unit_price: 1200.0, line_total: 1200.0}]->(p1)
MERGE (o1)-[:TRIGGERED {trigger_type: 'AUTO'}]->(d1)
MERGE (o2)-[:TRIGGERED {trigger_type: 'MANUAL'}]->(d2)
MERGE (o3)-[:TRIGGERED {trigger_type: 'AUTO'}]->(d3)
MERGE (d1)-[:INCLUDES {quantity_delivered: 3, variance: 0}]->(p1)
MERGE (d2)-[:INCLUDES {quantity_delivered: 1, variance: 1}]->(p2)
MERGE (d3)-[:INCLUDES {quantity_delivered: 2, variance: 2}]->(p3)
MERGE (o1)-[:BILLED_VIA {billing_type: 'FULL'}]->(inv1)
MERGE (o3)-[:BILLED_VIA {billing_type: 'PARTIAL'}]->(inv3)
MERGE (d1)-[:EVIDENCED_BY {match_type: 'AUTO'}]->(inv1)
MERGE (d3)-[:EVIDENCED_BY {match_type: 'MANUAL'}]->(inv3)
MERGE (inv1)-[:SETTLED_BY {amount_applied: 3600.0, applied_at: datetime('2024-02-10T10:00:00')}]->(pay1)
MERGE (inv3)-[:SETTLED_BY {amount_applied: 600.0, applied_at: datetime('2024-02-26T15:00:00')}]->(pay2)
MERGE (c1)-[:MADE]->(pay1)
MERGE (c1)-[:MADE]->(pay2)
MERGE (o1)-[:PART_OF]->(df1)
MERGE (d1)-[:PART_OF]->(df1)
MERGE (inv1)-[:PART_OF]->(df1)
MERGE (pay1)-[:PART_OF]->(df1)
MERGE (o2)-[:PART_OF]->(df2)
MERGE (o3)-[:PART_OF]->(df3)
MERGE (d3)-[:PART_OF]->(df3)
MERGE (inv3)-[:PART_OF]->(df3)
MERGE (o4)-[:PART_OF]->(df4)
"""


def clear_database(session) -> None:
    session.run("MATCH (n) DETACH DELETE n")


def create_constraints(session) -> None:
    for cypher in CONSTRAINT_QUERIES:
        session.run(cypher)


def ingest_data(session) -> None:
    session.run(INGEST_CYPHER)


def main() -> None:
    client: Neo4jClient = get_neo4j_client()
    try:
        with client._driver.session() as session:
            clear_database(session)
            create_constraints(session)
            ingest_data(session)
        print("Ingestion complete.")
    finally:
        client.close()


if __name__ == "__main__":
    # Accessed once to ensure environment-backed settings are loaded.
    _ = settings.environment
    main()
