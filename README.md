# ERP Graph Query System — Backend

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your Neo4j credentials and Groq API key
```

## Start Neo4j (Docker)

```bash
docker run -d \
  --name neo4j-erp \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/your_password \
  neo4j:5.18
```

## Ingest sample data

```bash
cd backend
python scripts/ingest_sample_data.py
```

## Run backend

```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

For local development (PowerShell):

```powershell
$env:PORT=8000
uvicorn app.main:app --host 0.0.0.0 --port $env:PORT
```

## Run frontend

```bash
cd frontend
npm install
npm run dev
```

## Test the API

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/api/query/nl \
  -H "Content-Type: application/json" \
  -d '{"user_query": "Show me all overdue invoices", "session_id": "test"}'
```
