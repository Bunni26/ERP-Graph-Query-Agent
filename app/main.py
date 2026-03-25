from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db.neo4j_client import Neo4jClient
from app.llm.pipeline import NLQueryPipeline
from app.middleware import setup_middleware
from app.routes.query import router as query_router
from app.services.graph_service import GraphService
from app.validators.query_validator import QuerySafetyValidator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


def _parse_cors_origins(raw: str) -> list[str]:
    if not raw:
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.neo4j = None
    app.state.pipeline = None
    app.state.graph_service = None

    try:
        client = Neo4jClient(
            uri=settings.neo4j_uri,
            user=settings.neo4j_username,
            password=settings.neo4j_password,
        )
        client.verify_connectivity()
        validator = QuerySafetyValidator(client._driver)
        pipeline = NLQueryPipeline(client, validator)
        graph_service = GraphService(client)

        app.state.neo4j = client
        app.state.pipeline = pipeline
        app.state.graph_service = graph_service
        print("Neo4j connected.")
    except Exception as exc:
        print(f"Neo4j connection failed: {exc}")

    print("ERP Graph API started")
    try:
        yield
    finally:
        neo4j_client = getattr(app.state, "neo4j", None)
        if neo4j_client is not None:
            neo4j_client.close()


app = FastAPI(title="ERP Graph Query API", lifespan=lifespan)
setup_middleware(app)

cors_origins = _parse_cors_origins(settings.cors_origins)
allow_credentials = "*" not in cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}


app.include_router(query_router, prefix="/api")
