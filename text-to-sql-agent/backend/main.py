"""FastAPI REST API application for Text-to-SQL Data Analyst Agent."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import List

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware

from backend.agent.graph import build_analyst_graph
from backend.config import get_settings
from backend.database import check_database_health, close_db_pool, init_db_pool
from backend.schema_loader import get_schema
from backend.schemas import (
    ChartConfig,
    ExampleQuestion,
    HealthResponse,
    QueryRequest,
    QueryResponse,
    SchemaResponse,
)

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

EXAMPLE_QUESTIONS: List[ExampleQuestion] = [
    ExampleQuestion(category="Date Analytics", question="What is the total revenue this month?"),
    ExampleQuestion(category="Multi-Table JOIN", question="Which five products generated the highest revenue?"),
    ExampleQuestion(category="Date Analytics", question="Show monthly sales trends."),
    ExampleQuestion(category="GROUP BY", question="Which city has the highest number of customers?"),
    ExampleQuestion(category="Aggregates", question="What is the average order value?"),
    ExampleQuestion(category="GROUP BY", question="Show revenue by product category."),
    ExampleQuestion(category="Multi-Table JOIN", question="Which customers have spent the most money?"),
    ExampleQuestion(category="GROUP BY", question="Compare completed and cancelled orders."),
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and cleanly tear down database resources."""
    try:
        init_db_pool()
    except Exception as exc:
        logger.warning("Database pool init deferred/failed on startup: %s", exc)
    yield
    close_db_pool()


app = FastAPI(
    title="Text-to-SQL Data Analyst Agent API",
    description=(
        "AI-powered natural-language to PostgreSQL analytics backend with "
        "LangGraph orchestration, SQLGlot AST validation, and read-only execution."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8501", "http://localhost:8501"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check() -> HealthResponse:
    """Return application health and read-only PostgreSQL connectivity status."""
    db_status = check_database_health()
    api_key = settings.GEMINI_API_KEY.strip()
    gemini_ready = bool(api_key and "your_gemini_api_key" not in api_key)

    overall_ok = bool(db_status["connected"] and db_status["schema_ready"])
    message = (
        "All systems operational."
        if overall_ok
        else f"Database check issue: {db_status.get('error') or 'Schema tables missing.'}"
    )

    return HealthResponse(
        status="ok" if overall_ok else "degraded",
        database_connected=bool(db_status["connected"]),
        database_role=db_status.get("role"),
        schema_ready=bool(db_status["schema_ready"]),
        gemini_configured=gemini_ready,
        message=message,
    )


@app.get("/api/schema", response_model=SchemaResponse, tags=["Schema"])
def get_database_schema(
    refresh: bool = Query(default=False, description="Force refresh cached schema metadata."),
) -> SchemaResponse:
    """Return approved analytics schema metadata, relationships, and business rules."""
    try:
        return get_schema(force_refresh=refresh)
    except Exception as exc:
        logger.exception("Failed to load database schema")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Unable to retrieve database schema: {exc}",
        ) from exc


@app.get("/api/examples", response_model=List[ExampleQuestion], tags=["Examples"])
def get_example_questions() -> List[ExampleQuestion]:
    """Return curated analytical demonstration questions."""
    return EXAMPLE_QUESTIONS


@app.post("/api/query", response_model=QueryResponse, tags=["Analytics"])
def run_analytical_query(payload: QueryRequest) -> QueryResponse:
    """Convert a plain-English question into validated SQL, execute safely, and return insights."""
    request_id = str(uuid.uuid4())
    graph = build_analyst_graph()

    initial_state = {
        "request_id": request_id,
        "question": payload.question.strip(),
        "retry_count": 0,
    }

    final_state = graph.invoke(initial_state)

    query_result = final_state.get("query_result") or {}
    metrics = final_state.get("execution_metrics") or {}
    raw_chart = final_state.get("chart_config")
    chart_config = ChartConfig(**raw_chart) if raw_chart else None

    display_sql = final_state.get("validated_sql") or final_state.get("generated_sql")

    return QueryResponse(
        request_id=final_state.get("request_id", request_id),
        status=final_state.get("status", "error"),
        question=final_state.get("question", payload.question.strip()),
        generated_sql=display_sql,
        validation_status=final_state.get("validation_status", "unknown"),
        answer=final_state.get("final_answer", ""),
        columns=query_result.get("columns", []),
        column_types=query_result.get("column_types", {}),
        rows=query_result.get("rows", []),
        row_count=query_result.get("row_count", 0),
        truncated=query_result.get("truncated", False),
        chart_config=chart_config,
        sql_generation_time_ms=float(metrics.get("sql_generation_time_ms", 0.0)),
        db_execution_time_ms=float(metrics.get("db_execution_time_ms", 0.0)),
        total_response_time_ms=float(metrics.get("total_response_time_ms", 0.0)),
        correction_attempts=int(metrics.get("correction_attempts", 0)),
        error_message=final_state.get("error_message"),
    )
