from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.llm.pipeline import ConversationState, NLQueryPipeline
from app.services.graph_service import GraphFilterOptions


router = APIRouter()


class NLQueryRequest(BaseModel):
    user_query: str
    session_id: str = "default"


class NLQueryResponse(BaseModel):
    response: str
    cypher: str | None
    result: list
    intent: str
    confidence: float = 0.0
    source: str
    explanation: str | None = None
    insights: list[str] = Field(default_factory=list)


class GraphQueryRequest(BaseModel):
    entity_type: str
    entity_id: str


sessions: dict[str, ConversationState] = {}


@router.post("/query/nl", response_model=NLQueryResponse)
def query_nl(
    payload: NLQueryRequest,
    request: Request,
):
    try:
        pipeline: NLQueryPipeline | None = getattr(request.app.state, "pipeline", None)
        if pipeline is None:
            raise HTTPException(status_code=503, detail="Query pipeline is unavailable.")

        conversation = sessions.get(payload.session_id)
        if conversation is None:
            conversation = ConversationState(session_id=payload.session_id)
            sessions[payload.session_id] = conversation

        result_payload = pipeline.run(payload.user_query, conversation)
        return NLQueryResponse(
            response=result_payload.get("response", ""),
            cypher=result_payload.get("cypher"),
            result=result_payload.get("result", []),
            intent=result_payload.get("intent", "ORDER_LOOKUP"),
            confidence=float(result_payload.get("confidence", 0.0)),
            source=result_payload.get("source", "fallback"),
            explanation=result_payload.get("explanation"),
            insights=result_payload.get("insights", []),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/graph/full")
def get_full_graph(
    request: Request,
    payment_status: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    min_amount: float | None = Query(default=None, ge=0),
    search: str | None = Query(default=None),
    limit: int = Query(default=400, ge=50, le=1500),
    offset: int = Query(default=0, ge=0),
):
    graph_service = getattr(request.app.state, "graph_service", None)
    if graph_service is None:
        raise HTTPException(status_code=503, detail="Graph service is unavailable.")
    return graph_service.get_full_graph(
        GraphFilterOptions(
            payment_status=payment_status,
            date_from=date_from,
            date_to=date_to,
            min_amount=min_amount,
            search=search,
            limit=limit,
            offset=offset,
        )
    )


@router.get("/graph/entity/{entity_type}/{entity_id}")
def get_entity_graph(entity_type: str, entity_id: str, request: Request):
    graph_service = getattr(request.app.state, "graph_service", None)
    if graph_service is None:
        raise HTTPException(status_code=503, detail="Graph service is unavailable.")
    return graph_service.get_subgraph(entity_type, entity_id)


@router.delete("/query/session/{session_id}")
def clear_session(session_id: str, request: Request):
    _ = request
    sessions.pop(session_id, None)
    return {"cleared": True}
