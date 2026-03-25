# ERP Graph Query System

> Ask natural language questions about your ERP data. Get accurate, graph-backed answers.
---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [System Architecture](#2-system-architecture)
3. [Data Flow](#3-data-flow)
4. [Architecture Decisions](#4-architecture-decisions)
5. [LLM Pipeline Design](#5-llm-pipeline-design)
6. [Guardrails & Safety](#6-guardrails--safety)
7. [Key Features](#7-key-features)
8. [Tech Stack](#8-tech-stack)
9. [Setup Instructions](#9-setup-instructions)
10. [Example Queries](#10-example-queries)
11. [Challenges & Solutions](#11-challenges--solutions)
12. [Future Improvements](#12-future-improvements)

---

## 1. Project Overview

### The Problem

Enterprise ERP systems (SAP, Oracle) store critical business data — orders, invoices, payments, deliveries — in deeply relational structures. Querying this data traditionally requires:

- Knowledge of complex SQL or proprietary query languages
- Understanding of table joins across dozens of schemas
- Access to BI tools that require setup and training

Business users, analysts, and operations teams cannot self-serve answers from this data. They depend on engineers or BI teams for even simple questions like *"Which customers have unpaid overdue invoices?"*

### The Solution

This system bridges that gap by allowing users to ask questions in plain English and receive accurate, data-backed answers — powered by a graph database and an LLM query pipeline.

**Why graph + LLM?**

- **Graph database (Neo4j):** ERP data is fundamentally relational — orders link to customers, deliveries link to invoices, invoices link to payments. A graph database models these relationships natively, making multi-hop traversals fast and intuitive.
- **LLM (Large Language Model):** Cypher (Neo4j's query language) is readable and structured — ideal for LLM generation. The model translates natural language into precise, validated Cypher queries without requiring users to know the schema.

---

## 2. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                          FRONTEND                               │
│                                                                 │
│   ┌──────────────────────┐     ┌───────────────────────────┐   │
│   │    Graph Explorer    │     │      Chat Interface       │   │
│   │  (React + D3 Force)  │     │  (NL Query + Responses)   │   │
│   └──────────┬───────────┘     └─────────────┬─────────────┘   │
└──────────────┼───────────────────────────────┼─────────────────┘
               │  REST                         │  REST / WebSocket
┌──────────────▼───────────────────────────────▼─────────────────┐
│                    API GATEWAY  (FastAPI)                       │
│                                                                 │
│   POST /api/query/nl    GET /api/graph/full    GET /health      │
│   JWT Auth · Rate Limiting · CORS · Error Handling             │
└──────┬──────────────────────────┬──────────────────────────────┘
       │                          │
┌──────▼──────────┐    ┌──────────▼──────────┐
│  NL Query       │    │  Graph Service      │
│  Pipeline       │    │                     │
│                 │    │  - Subgraph fetch   │
│  1. Classify    │    │  - Full graph load  │
│  2. Generate    │    │  - Entity lookup    │
│  3. Validate    │    └──────────┬──────────┘
│  4. Execute     │               │
│  5. Synthesize  │               │
└──────┬──────────┘               │
       │                          │
┌──────▼──────────────────────────▼──────────┐
│               NEO4J CLUSTER                │
│                                            │
│   Core-1 (Write)  Core-2  Core-3           │
│   Read-Replica-1  Read-Replica-2           │
│                                            │
│   All LLM queries → Read Replicas only     │
└────────────────────────────────────────────┘
       │
┌──────▼──────────────────┐   ┌────────────────────────┐
│   LLM SERVICE (Groq)    │   │   OBSERVABILITY        │
│                         │   │                        │
│   - LLaMA3 8B           │   │  - Structured logging  │
│   - Intent classifier   │   │  - Query audit trail   │
│   - Query generator     │   │  - Confidence metrics  │
│   - Response synth.     │   │  - Ingestion log       │
└─────────────────────────┘   └────────────────────────┘
```

### Component Responsibilities

| Component | Responsibility |
|---|---|
| **React Frontend** | Graph visualization, chat UI, result highlighting |
| **FastAPI Gateway** | Auth, routing, CORS, error handling, lifespan management |
| **NL Query Pipeline** | Full LLM orchestration: classify → generate → validate → execute → synthesize |
| **Graph Service** | Direct Neo4j queries for graph exploration (non-LLM path) |
| **QuerySafetyValidator** | Multi-stage Cypher safety enforcement before any DB execution |
| **Neo4j Cluster** | Graph storage, relationship traversal, read/write separation |
| **Groq / LLaMA3** | Intent classification, Cypher generation, response synthesis |

---

## 3. Data Flow

A complete request lifecycle from user input to response:

```
Step 1  User types: "Show me all overdue invoices for Acme Corp"
           │
Step 2  API Gateway authenticates request, applies rate limiting
           │
Step 3  Intent Classifier → INVOICE_QUERY
        Schema slice selected: BILLING + ORDER (not full schema)
           │
Step 4  LLM (Groq / LLaMA3) generates:
        {
          "cypher": "MATCH (c:Customer {name: $name})-[:PLACED]->
                     (o:Order)-[:BILLED_VIA]->(inv:Invoice)
                     WHERE inv.status = 'OVERDUE'
                     RETURN inv.invoice_id, inv.due_date,
                            inv.total_amount
                     ORDER BY inv.due_date ASC LIMIT 50",
          "params": {"name": "Acme Corp"},
          "confidence": 0.94
        }
           │
Step 5  QuerySafetyValidator (4 stages):
        ✓ Lexical check   — no write operations detected
        ✓ Structural check — LIMIT present, hop depth within bounds
        ✓ Parameter check  — no injection patterns in param values
        ✓ EXPLAIN check    — estimated rows within threshold
           │
Step 6  Query executed on Neo4j READ REPLICA
        → Returns 3 invoice records
           │
Step 7  Response Synthesizer (second LLM call):
        "Acme Corp has 3 overdue invoices totalling $14,200.
         The oldest is INV-4421, due 47 days ago for $6,800."
           │
Step 8  Response streamed back to chat UI
        Graph highlights the 3 invoice nodes in gold
```

---

## 4. Architecture Decisions

### Why Neo4j Instead of PostgreSQL?

The core query pattern in ERP analytics is **multi-hop traversal**: *trace an order through delivery → invoice → payment*. In a relational database, this requires 4–5 JOINs with CTEs, and the query planner has no native concept of "follow this relationship." Neo4j uses **index-free adjacency** — each node directly references its neighbors in memory, making traversal O(1) per hop regardless of dataset size.

Additionally, the schema evolves frequently in ERP migrations. Adding a new relationship type in Neo4j requires no `ALTER TABLE` — it is a schema-free addition.

| Concern | Neo4j | PostgreSQL |
|---|---|---|
| Multi-hop traversal | Native, fast | Multiple JOINs, expensive |
| Schema flexibility | Add nodes/edges freely | Schema migrations required |
| LLM query generation | Cypher is readable, easier to generate | SQL joins obscure semantics |
| Graph visualization | Returns graph structures natively | Requires post-processing |
| Aggregation / OLAP | Limited | Stronger with window functions |

**Decision:** Neo4j for relationship-heavy queries and graph visualization. A reporting database (PostgreSQL) could complement it for pure aggregations in a future iteration.

### Why LLM for Query Generation?

Writing Cypher requires schema knowledge that business users don't have. The LLM acts as a **schema-aware translator** — given the relevant schema slice and few-shot examples, it reliably generates parameterized, syntactically valid Cypher. Key design choices:

- **Schema slicing:** Only the relevant schema subset is injected per query, reducing token cost by ~60% and improving generation accuracy.
- **Parameterized output:** The LLM is instructed to always use `$param` syntax — user values never appear as string literals in queries.
- **Confidence scoring:** Low-confidence outputs trigger retries or fallback responses rather than silent failures.

### Why FastAPI?

- **Async-native:** Handles concurrent LLM API calls and Neo4j queries without blocking.
- **Pydantic models:** Request/response validation is enforced at the framework level.
- **Lifespan management:** Database connections are opened at startup and cleanly closed at shutdown — no connection leaks.
- **Auto-generated docs:** `/docs` provides immediate API exploration during development.

### Why Read Replica Separation?

All LLM-generated queries execute on **read replicas only**. This design:

- Prevents a runaway or expensive LLM-generated query from degrading write throughput on core nodes.
- Enforces read-only access at the driver level — even if the validator misses a write keyword, the connection will reject it.
- Allows independent scaling of read capacity as query volume grows.

### Why Separate Pipeline Stages?

The five-stage pipeline (Classify → Generate → Validate → Execute → Synthesize) is intentionally decoupled:

- Each stage can fail independently with a specific error code — useful for debugging and observability.
- The validation stage sits between generation and execution — **the database is never touched with unvalidated Cypher.**
- The synthesis stage is a separate LLM call — generation and summarization use different prompt contexts, preventing the model from confusing "generate Cypher" with "explain results."

---

## 5. LLM Pipeline Design

```
User Query
    │
    ▼
┌─────────────────────┐
│  Intent Classifier  │  Keyword-based scoring → INVOICE_QUERY,
│                     │  ORDER_LOOKUP, BROKEN_FLOW, etc.
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Schema Selector    │  Maps intent → relevant schema slice
│                     │  Injects only what the model needs
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Query Generator    │  LLM Call 1: NL → Cypher (JSON output)
│  (Groq LLaMA3 8B)   │  Includes few-shot examples + constraints
│                     │  Outputs: cypher, params, explanation,
│                     │           confidence score
└────────┬────────────┘
         │  confidence < 0.70 → retry (max 2x)
         ▼
┌─────────────────────┐
│  Safety Validator   │  4-stage validation (see Section 6)
│                     │  NEEDS_REWRITE → correction loop (max 2x)
│                     │  UNSAFE → reject immediately
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Neo4j Executor     │  Read-only session on replica
│                     │  Row limit enforced at connection level
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│  Response           │  LLM Call 2: raw results → natural language
│  Synthesizer        │  Max 20 rows sent to model (rest summarized)
│                     │  Highlights anomalies, patterns, totals
└─────────────────────┘
```

### Conversation Context

The pipeline maintains a rolling 4-turn conversation window per session. Follow-up queries like *"now filter by region"* resolve correctly against the prior query context without requiring the user to repeat themselves.

### Self-Healing Correction Loop

When the validator returns `NEEDS_REWRITE` (e.g., missing LIMIT, unbounded path), the broken query is sent back to the LLM with the specific error code and fix instruction. The model corrects only the stated issue — query logic is preserved. This loop runs a maximum of 2 times before falling back to a user-friendly error message.

---

## 6. Guardrails & Safety

The `QuerySafetyValidator` enforces a **four-stage, defense-in-depth** validation pipeline. Every LLM-generated query must pass all four stages before touching the database.

### Stage 1 — Lexical Check (~0.1ms)

Pure string matching on the cleaned query (comments stripped first to prevent obfuscation):

```
Blocked keywords: DETACH DELETE, DELETE, CREATE, MERGE, SET, REMOVE,
                  DROP, LOAD CSV, CALL db.*, CALL dbms.*,
                  CALL apoc.periodic.*
Blocked patterns: UNION (data exfiltration prevention)
                  [:REL*] without upper bound (traversal bomb prevention)
                  Unsafe CALL to non-allowlisted procedures
```

### Stage 2 — Structural Check (~0.5ms)

Parses query structure without executing it:

- **MATCH clause count** — rejects queries with more than 8 MATCH/OPTIONAL MATCH clauses
- **Hop depth** — rejects variable-length paths exceeding depth 6 (e.g., `[:REL*1..7]`)
- **LIMIT enforcement** — rejects any query without a LIMIT clause; caps maximum at 500 rows
- **LIMIT value check** — if LIMIT > 500, returns `NEEDS_REWRITE` with correction hint

### Stage 3 — Parameter Validation (~0.1ms)

Validates all user-supplied parameter values:

- Type allowlist: `str, int, float, bool, list, None` only
- String length cap: 256 characters
- Injection detection: rejects params containing Cypher syntax characters (`'`, `"`, `--`, `MATCH`, `WHERE`)
- List length cap: 50 items

### Stage 4 — EXPLAIN Cost Check (~50ms)

Runs Neo4j's `EXPLAIN` (never `PROFILE` — zero execution cost) and walks the query plan tree:

- Extracts `EstimatedRows` from every operator in the plan
- Rejects queries where any operator exceeds **100,000 estimated rows**
- Warns (but allows) queries between 10,000 and 100,000 rows
- Catches `CypherSyntaxError` from Neo4j → returns `NEEDS_REWRITE` with the syntax error message

### Validation Decision Table

| Query | Decision | Reason |
|---|---|---|
| `MATCH (c:Customer {name: $n}) RETURN c LIMIT 10` | ✅ SAFE | Clean read query |
| `MATCH (o:Order) WHERE o.status='OVERDUE' RETURN o LIMIT 50` | ✅ SAFE | Valid filter |
| `DELETE (n) WHERE n.id = '1'` | ❌ UNSAFE | Write operation |
| `MATCH (n)-[:REL*]->(m) RETURN n LIMIT 10` | ⚠️ REWRITE | Unbounded path |
| `MATCH (o:Order) RETURN o` | ⚠️ REWRITE | Missing LIMIT |
| `MATCH (n) RETURN n LIMIT 10` where est. rows = 500,000 | ❌ UNSAFE | Cost too high |

---

## 7. Key Features

- **Natural Language Querying** — Ask questions in plain English; receive accurate, data-backed answers without writing Cypher.
- **Graph Visualization** — Interactive force-directed graph explorer with color-coded node types, directional relationship arrows, and click-to-inspect property panels.
- **Query Highlighting** — When a query returns results, the relevant nodes in the graph are highlighted in gold automatically.
- **Explainable Responses** — Every chat response includes a collapsible panel showing the exact Cypher query that was generated and executed.
- **Confidence Indicators** — A color-coded confidence badge (green / yellow / red) on every response signals how reliably the LLM understood the query.
- **Broken Flow Detection** — The system identifies incomplete business flows (orders without invoices, invoices without payments) using materialized `DocumentFlow` nodes.
- **Multi-turn Conversations** — Follow-up queries resolve against prior context within a session.
- **Safe Query Execution** — All LLM-generated queries pass a 4-stage validator before execution. The database connection is read-only at the driver level.
- **Incremental Data Ingestion** — SAP O2C JSONL data is loaded in configurable chunks with full progress logging and re-run safety via MERGE semantics.

---

## 8. Tech Stack

### Backend
| Tool | Version | Purpose |
|---|---|---|
| Python | 3.11+ | Runtime |
| FastAPI | 0.111 | API framework |
| Uvicorn | 0.29 | ASGI server |
| Neo4j Python Driver | 5.20 | Database client |
| Groq Python SDK | 0.9 | LLM client |
| Pandas | 2.x | Data ingestion / transformation |
| Pydantic | 2.7 | Request/response validation |

### Frontend
| Tool | Version | Purpose |
|---|---|---|
| React | 18 | UI framework |
| Vite | 5.x | Build tool / dev server |
| react-force-graph-2d | 1.25 | Graph visualization |
| Axios | 1.6 | HTTP client |

### Database
| Tool | Purpose |
|---|---|
| Neo4j 5.18 | Primary graph database |
| Docker | Local Neo4j deployment |

### LLM & AI
| Tool | Purpose |
|---|---|
| Groq API | LLM inference (low latency) |
| LLaMA3 8B (8192 ctx) | Query generation + response synthesis |

---

## 9. Setup Instructions

### Prerequisites

```bash
node --version    # 18+
python --version  # 3.10+
docker --version  # Docker Desktop running
```

### Step 1 — Clone the repository

```bash
git clone https://github.com/your-username/erp-graph-query-system.git
cd erp-graph-query-system
```

### Step 2 — Start Neo4j

```bash
docker run -d \
  --name neo4j-erp \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/your_password \
  neo4j:5.18
```

Wait ~20 seconds, then verify at `http://localhost:7474`

### Step 3 — Backend setup

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
pip install pandas groq
```

### Step 4 — Configure environment

```bash
cp .env.example .env
```

Edit `backend/.env`:

```env
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password
GROQ_API_KEY=gsk_your_groq_key_here
LLM_MODEL=llama3-8b-8192
ENVIRONMENT=development
```

> Get your free Groq API key at [console.groq.com](https://console.groq.com)

### Step 5 — Load data

Place your SAP O2C JSONL files in `backend/data/` with this structure:

```
backend/data/
  business_partners/
  sales_order_headers/
  products/
  outbound_delivery_headers/
  billing_document_headers/
  payments_accounts_receivable/
```

```bash
# Inspect your data first
python scripts/inspect_data.py

# Load nodes
python load_data.py --steps nodes_only --chunk-size 1000

# Validate
python scripts/validate_ingestion.py

# Load relationships
python load_data.py --steps rels_only

# Final validation
python scripts/validate_ingestion.py
```

### Step 6 — Start the backend

```bash
uvicorn app.main:app --reload --port 8000
```

Verify: `curl http://localhost:8000/health`

### Step 7 — Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`

---

## 10. Example Queries

The following queries can be typed directly into the chat interface:

```
# Customer queries
Show me the details of customer 320000083
Which customers have overdue invoices?
Show me all orders placed by Acme Corp

# Invoice & payment queries
Which invoices are overdue and unpaid?
Show me partially paid invoices
What is the total outstanding balance across all customers?

# Delivery & order queries
Which orders have been delivered but not invoiced?
Show me deliveries with partial quantities

# Broken flow detection
Which orders are missing invoices?
Show me all incomplete or broken document flows
Which customers have stuck orders older than 30 days?

# Full traceability
Trace the full flow of invoice INV-4421
Show me the complete order-to-payment journey for order 5000012345
```

---

## 11. Challenges & Solutions

### Challenge 1 — SAP DateTime Objects Stored as Nested JSON

**Problem:** SAP JSONL exports represent dates as Python objects like `{"_DateTime_date": {"_Date_ordinal": 739697, "_Date_year": 2026 ...}}` rather than ISO strings. Neo4j cannot natively handle these.

**Solution:** Extended `clean_row()` in the data loader to detect and flatten this pattern, extracting year/month/day components and converting to `"YYYY-MM-DD"` strings before any value reaches the database.

### Challenge 2 — camelCase vs snake_case Field Mismatch

**Problem:** SAP exports use camelCase field names (`businessPartner`, `salesOrder`, `soldToParty`) while the original loader expected snake_case (`customer_id`, `order_id`). This caused 0 rows to be inserted despite correct file reading.

**Solution:** Each `transform_*` function was updated to use OR-chained lookups, trying camelCase, PascalCase, SAP uppercase (e.g., `KUNNR`), and snake_case variants in order. A `discover_keys.py` utility script was added to print all field names from the first row of each file before ingestion.

### Challenge 3 — LLM Returning FALLBACK for Valid Queries

**Problem:** Queries like *"show me the details of customer id 320000083"* were classified as low-confidence and returned a fallback response, despite being perfectly valid.

**Solution:** Added a `CUSTOMER_LOOKUP` intent with relevant keywords, added matching few-shot examples to the generation prompt, and lowered the `FALLBACK_CONFIDENCE` threshold from 0.50 to 0.35. The few-shot examples are the most impactful lever — the model follows examples far more reliably than instructions alone.

### Challenge 4 — Graph Rendering as One Collapsed Cluster

**Problem:** All 204 nodes rendered as a single dense ball with no visible structure.

**Solution:** Tuned D3 force simulation parameters — increased charge repulsion strength to `-120`, set link distance to `80`, and extended `cooldownTicks` to `300`. Also capped the initial render at 150 nodes to prevent browser freeze on large datasets.

### Challenge 5 — Duplicate Records on Re-ingestion

**Problem:** Re-running the ingestion pipeline after a data fix caused duplicate nodes.

**Solution:** All node creation uses `MERGE` on the primary business key (`customer_id`, `order_id`, etc.) with `ON CREATE SET` for immutable fields and `ON MATCH SET` for mutable fields only. The pipeline is fully idempotent — re-running it updates stale data without creating duplicates.

### Challenge 6 — LLM Wrapping JSON Output in Markdown Fences

**Problem:** LLaMA3 occasionally wraps its JSON response in ` ```json ... ``` ` fences, causing `json.loads()` to fail and triggering unnecessary retries.

**Solution:** Replaced all `json.loads()` calls in the pipeline with a `_extract_json()` method that handles four cases: pure JSON, fenced JSON, JSON with preamble text, and embedded JSON objects — in that order, cheapest-first.

---

## 12. Future Improvements

### LLM & Query Quality
- **Schema-aware fine-tuning** — Fine-tune a smaller model on domain-specific Cypher examples for faster inference and higher accuracy on ERP-specific queries.
- **Vector similarity retrieval** — Store past successful (query, cypher) pairs and retrieve the most similar examples dynamically for few-shot prompting, rather than using static examples.
- **Multi-step reasoning** — For complex queries requiring aggregation + filtering, decompose into a chain of simpler Cypher queries and merge results.

### Performance & Scalability
- **Semantic query cache** — Embed user queries and cache results by cosine similarity. Semantically identical queries (different wording, same intent) hit the cache rather than the LLM.
- **Neo4j query result cache** — Cache expensive Cypher results in Redis with TTL invalidation triggered by ingestion events.
- **Async LLM calls** — Pipeline stages 1 (classify) and 2 (generate) can run partially in parallel with schema loading.

### Security & Reliability
- **JWT authentication** — Per-user session management with role-based query scope restrictions.
- **Circuit breaker on LLM API** — Automatic fallback to a template-based query system when Groq API is unavailable or slow.
- **Query audit log** — Persistent store of every generated query, confidence score, and execution result for compliance and debugging.

### User Experience
- **Proactive alerts** — Background job that detects broken flows or overdue invoices and pushes WebSocket notifications to active sessions.
- **Export results** — Download query results as CSV directly from the chat interface.
- **Query history** — Per-session query history with one-click re-run.

---

## Project Structure

```
erp-graph-query-system/
├── backend/
│   ├── app/
│   │   ├── main.py                   # FastAPI app + lifespan
│   │   ├── config.py                 # Pydantic settings
│   │   ├── routes/
│   │   │   └── query.py              # API endpoints
│   │   ├── services/
│   │   │   ├── data_loader.py        # Core ingestion utilities
│   │   │   ├── graph_service.py      # Direct Neo4j graph queries
│   │   │   └── loaders/              # Per-entity ingestion modules
│   │   ├── llm/
│   │   │   ├── pipeline.py           # NLQueryPipeline
│   │   │   └── prompts.py            # Prompt templates + schema slices
│   │   ├── validators/
│   │   │   └── query_validator.py    # QuerySafetyValidator (4 stages)
│   │   └── db/
│   │       └── neo4j_client.py       # Neo4j driver wrapper
│   ├── scripts/
│   │   ├── inspect_data.py           # Preview CSV/JSONL files
│   │   ├── discover_keys.py          # Print all field names from data
│   │   └── validate_ingestion.py     # Post-ingestion Neo4j audit
│   ├── data/                         # SAP O2C JSONL files (gitignored)
│   ├── load_data.py                  # Master ingestion runner
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── ChatPanel.jsx         # Chat UI with confidence badges
│   │   │   └── GraphViewer.jsx       # Force-graph visualization
│   │   ├── hooks/
│   │   │   └── useQuery.js           # Graph state + query result handling
│   │   ├── api/
│   │   │   └── client.js             # Axios API client
│   │   └── App.jsx                   # Split-pane layout
│   └── package.json
└── README.md
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

*Built as a production-grade demonstration of LLM-powered graph analytics on enterprise ERP data.*