"""FastAPI REST endpoint integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend import main as backend_main
from backend.agent.gemini_client import SQLGenerationOutput
from backend.agent.graph import build_analyst_graph
from backend.database import check_database_health
from tests.test_agent import MockLLMProvider


client = TestClient(backend_main.app)


def _db_available() -> bool:
    health = check_database_health()
    return bool(health.get("connected") and health.get("schema_ready"))


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "database_connected" in body
    assert "schema_ready" in body
    if _db_available():
        assert body["status"] == "ok"
        assert body["database_role"] == "analyst_reader"


def test_examples_endpoint():
    resp = client.get("/api/examples")
    assert resp.status_code == 200
    examples = resp.json()
    assert isinstance(examples, list)
    assert len(examples) >= 8
    assert all("category" in e and "question" in e for e in examples)


def test_schema_endpoint():
    if not _db_available():
        return
    resp = client.get("/api/schema")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema_name"] == "analytics"
    assert len(body["tables"]) == 4
    assert len(body["business_metrics"]) >= 5


def test_query_endpoint_with_mocked_llm(monkeypatch):
    if not _db_available():
        return
    mock_llm = MockLLMProvider(
        sql_outputs=[
            SQLGenerationOutput(
                status="query",
                sql=(
                    "SELECT ROUND(SUM(oi.quantity * oi.unit_price), 2) AS total_revenue "
                    "FROM analytics.orders o "
                    "JOIN analytics.order_items oi ON o.order_id = oi.order_id "
                    "WHERE o.order_status = 'Completed'"
                ),
            )
        ],
        answer_text="Total completed revenue is ₹88,868,894.61.",
    )
    monkeypatch.setattr(
        backend_main,
        "build_analyst_graph",
        lambda: build_analyst_graph(llm_provider=mock_llm),
    )

    resp = client.post("/api/query", json={"question": "What is the total revenue?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["row_count"] == 1
    assert body["chart_config"]["chart_type"] == "kpi"
    assert body["correction_attempts"] == 0
    assert body["generated_sql"] is not None


def test_query_endpoint_rejects_empty_question():
    resp = client.post("/api/query", json={"question": ""})
    assert resp.status_code == 422
