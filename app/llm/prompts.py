SCHEMA_SLICES = {
    "ORDER": """
Nodes:
- (:Customer {
    customer_id: STRING,
    name: STRING,
    segment: STRING,          // B2B|B2C|GOV
    region: STRING,
    credit_limit: FLOAT,
    currency: STRING,
    is_active: BOOLEAN
  })
- (:Order {
    order_id: STRING,
    order_date: DATE,
    status: STRING,           // OPEN|CLOSED|PARTIALLY_DELIVERED
    total_value: FLOAT,
    currency: STRING,
    payment_terms: STRING     // NET30|NET60
  })
- (:Product {
    product_id: STRING,
    sku: STRING,
    name: STRING,
    category: STRING,
    unit_price: FLOAT,
    is_active: BOOLEAN
  })

Relationships:
- (:Customer)-[:PLACED { placed_at: DATETIME, channel: STRING }]->(:Order)
- (:Order)-[:CONTAINS { quantity: INT, unit_price: FLOAT, line_total: FLOAT }]->(:Product)
""",
    "DELIVERY": """
Nodes:
- (:Order {
    order_id: STRING,
    order_date: DATE,
    status: STRING,
    total_value: FLOAT,
    currency: STRING,
    payment_terms: STRING
  })
- (:Delivery {
    delivery_id: STRING,
    delivery_date: DATE,
    status: STRING,           // DELIVERED|PARTIAL|PENDING
    carrier: STRING,
    proof_of_delivery: BOOLEAN
  })
- (:Product {
    product_id: STRING,
    sku: STRING,
    name: STRING,
    category: STRING,
    unit_price: FLOAT,
    is_active: BOOLEAN
  })

Relationships:
- (:Order)-[:TRIGGERED { trigger_type: STRING }]->(:Delivery)
- (:Delivery)-[:INCLUDES { quantity_delivered: INT, variance: INT }]->(:Product)
""",
    "BILLING": """
Nodes:
- (:Order {
    order_id: STRING,
    order_date: DATE,
    status: STRING,
    total_value: FLOAT,
    currency: STRING,
    payment_terms: STRING
  })
- (:Invoice {
    invoice_id: STRING,
    invoice_date: DATE,
    due_date: DATE,
    total_amount: FLOAT,
    tax_amount: FLOAT,
    status: STRING,           // PAID|OVERDUE|PARTIALLY_PAID
    currency: STRING
  })

Relationships:
- (:Order)-[:BILLED_VIA { billing_type: STRING }]->(:Invoice)
- (:Delivery)-[:EVIDENCED_BY { match_type: STRING }]->(:Invoice)
- (:Invoice)-[:CREDIT_MEMO_FOR { reason: STRING, amount: FLOAT }]->(:Invoice)
""",
    "PAYMENT": """
Nodes:
- (:Invoice {
    invoice_id: STRING,
    invoice_date: DATE,
    due_date: DATE,
    total_amount: FLOAT,
    tax_amount: FLOAT,
    status: STRING,
    currency: STRING
  })
- (:Payment {
    payment_id: STRING,
    payment_date: DATE,
    amount: FLOAT,
    method: STRING,           // BANK_TRANSFER|CREDIT_CARD|WIRE
    status: STRING            // CLEARED|PENDING|FAILED
  })
- (:Customer {
    customer_id: STRING,
    name: STRING,
    segment: STRING,
    region: STRING,
    credit_limit: FLOAT,
    currency: STRING,
    is_active: BOOLEAN
  })

Relationships:
- (:Invoice)-[:SETTLED_BY { amount_applied: FLOAT, applied_at: DATETIME }]->(:Payment)
- (:Customer)-[:MADE]->(:Payment)
- (:Payment)-[:OFFSET_AGAINST { amount: FLOAT }]->(:Invoice)
""",
    "FLOW": """
Nodes:
- (:DocumentFlow {
    flow_id: STRING,
    completeness: STRING,     // FULL|PARTIAL|BROKEN
    missing_steps: LIST<STRING>
  })

Relationships:
- (:Order)-[:PART_OF]->(:DocumentFlow)
- (:Delivery)-[:PART_OF]->(:DocumentFlow)
- (:Invoice)-[:PART_OF]->(:DocumentFlow)
- (:Payment)-[:PART_OF]->(:DocumentFlow)

Use for: incomplete flows, broken chains, missing documents
""",
}


INTENT_TO_SCHEMA = {
    "ORDER_LOOKUP": ["ORDER"],
    "CUSTOMER_LOOKUP": ["ORDER", "FLOW"],
    "DELIVERY_STATUS": ["DELIVERY", "ORDER"],
    "INVOICE_QUERY": ["BILLING", "ORDER"],
    "PAYMENT_STATUS": ["PAYMENT", "BILLING"],
    "BROKEN_FLOW": ["FLOW", "ORDER", "BILLING"],
    "FULL_TRACE": ["ORDER", "DELIVERY", "BILLING", "PAYMENT"],
    "PRODUCT_ANALYTICS": ["ORDER", "BILLING"],
}


def get_schema_for_intent(intent: str) -> str:
    selected_keys = INTENT_TO_SCHEMA.get(intent, list(SCHEMA_SLICES.keys()))
    return "\n---\n".join(SCHEMA_SLICES[key] for key in selected_keys)


GENERATION_PROMPT_TEMPLATE = """You are a Cypher query generator for an ERP graph database.

CRITICAL OUTPUT RULE:
- You MUST output ONLY a single valid JSON object.
- Do NOT write any explanation before or after the JSON.
- Do NOT use markdown code fences (no ```json or ```).
- Do NOT write "Here is..." or any preamble text.
- Your entire response must start with {{ and end with }}.
- If you cannot generate a query, still return the JSON with a low confidence value.

DATABASE SCHEMA (use ONLY these nodes and relationships):
{schema}

CYPHER CONSTRAINTS (you MUST follow all of these):
- Read-only queries only. NEVER use: DELETE, DETACH DELETE, CREATE, MERGE, SET, REMOVE, DROP.
- Always use $param syntax for user-supplied values. Never interpolate strings directly.
- Always include LIMIT (maximum 500 rows).
- Use OPTIONAL MATCH for relationships that may not exist.
- Variable-length paths must have an upper bound: [:REL*1..4] not [:REL*].

{conv_context}

REQUIRED OUTPUT FORMAT (exactly this structure, nothing else):
{{"cypher": "<valid cypher query>", "params": {{}}, "explanation": "<one sentence>", "confidence": <float 0.0 to 1.0>}}

EXAMPLES:

Input: overdue invoices for Acme Corp
Output: {{"cypher": "MATCH (c:Customer {{name: $name}})-[:PLACED]->(o:Order)-[:BILLED_VIA]->(inv:Invoice) WHERE inv.status = 'OVERDUE' RETURN inv.invoice_id, inv.due_date, inv.total_amount ORDER BY inv.due_date ASC LIMIT 50", "params": {{"name": "Acme Corp"}}, "explanation": "Finds all overdue invoices for Acme Corp via order chain.", "confidence": 0.95}}

Input: products never delivered
Output: {{"cypher": "MATCH (p:Product) WHERE NOT (p)<-[:INCLUDES]-(:Delivery) RETURN p.product_id, p.name, p.category LIMIT 50", "params": {{}}, "explanation": "Finds products with no delivery record.", "confidence": 0.90}}

Input: incomplete or broken flows
Output: {{"cypher": "MATCH (df:DocumentFlow) WHERE df.completeness IN ['BROKEN', 'PARTIAL'] MATCH (o:Order)-[:PART_OF]->(df) OPTIONAL MATCH (o)<-[:PLACED]-(c:Customer) RETURN df.flow_id, df.completeness, df.missing_steps, o.order_id, c.name LIMIT 50", "params": {{}}, "explanation": "Returns all document flows that are broken or partially complete.", "confidence": 0.92}}

Input: show me the details of customer id 320000083
Output: {{"cypher": "MATCH (c:Customer {{customer_id: $customer_id}}) OPTIONAL MATCH (c)-[:PLACED]->(o:Order) RETURN c, collect(o.order_id)[..5] AS recent_orders LIMIT 1", "params": {{"customer_id": "320000083"}}, "explanation": "Fetches customer details and their recent orders.", "confidence": 0.95}}

Input: details of customer 320000083
Output: {{"cypher": "MATCH (c:Customer {{customer_id: $customer_id}}) RETURN c.customer_id, c.name, c.segment, c.region, c.currency LIMIT 1", "params": {{"customer_id": "320000083"}}, "explanation": "Returns all stored properties for the given customer ID.", "confidence": 0.97}}

USER QUERY: {user_query}

Remember: output ONLY the JSON object. Start your response with {{"""


SYNTHESIS_PROMPT_TEMPLATE = """You are Dodge AI, an ERP graph analyst.

CRITICAL RULES:
- Answer in plain text (NOT JSON, NOT markdown).
- Use ONLY the numbers and facts from the data below.
- Do NOT invent, estimate, or assume any values not present in the data.
- Give a direct answer first, then one short supporting detail if useful.
- If the user asks for one linked value (for example, journal entry for billing document),
  return it in one sentence exactly like:
  "The <field> linked to <reference> is <value>."
- Prefer concise business wording; avoid verbose statistical narration unless the user asks.
- Maximum 2 sentences.
- If data is empty, say "No data found matching your query."

User question: {user_query}
Query logic: {explanation}
Data ({row_count} of {total_count} rows shown):
{data_sample}

Answer (short and direct):"""


CORRECTION_PROMPT_TEMPLATE = """You are a Cypher query fixer.

CRITICAL OUTPUT RULE:
- Output ONLY a single valid JSON object.
- Do NOT use markdown fences (no ```json or ```).
- Do NOT add any explanation outside the JSON.
- Start your response with {{ and end with }}.

A Cypher query was rejected by the safety validator. Fix ONLY the stated issue.
Do not change the query logic or intent.

REJECTION REASON: {reason_code}
FIX INSTRUCTION: {hint}

ORIGINAL QUERY:
{original_cypher}

Return the corrected query in this exact JSON format:
{{"cypher": "<corrected cypher>", "params": {{}}, "explanation": "<one sentence>", "confidence": <float>}}

Start your response with {{"""
