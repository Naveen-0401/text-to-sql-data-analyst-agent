"""LangGraph AI agent workflow tests (mocked Gemini + real PostgreSQL + opt-in live test)."""

from __future__ import annotations

import os
from typing import Any, List

import pytest

from backend.agent.gemini_client import (
    BaseLLMProvider,
    GeminiLLMProvider,
    LLMProviderError,
    SQLGenerationOutput,
)
from backend.agent.graph import build_analyst_graph
from backend.config import get_settings
from backend.database import check_database_health


def _db_available() -> bool:
    health = check_database_health()
    return bool(health.get("connected") and health.get("schema_ready"))


class MockLLMProvider(BaseLLMProvider):
    """Deterministic mock LLM provider for offline automated tests."""

    def __init__(
        self,
        sql_outputs: List[SQLGenerationOutput] | None = None,
        answer_text: str = "Verified analytical summary.",
        raise_on_generate: LLMProviderError | None = None,
    ) -> None:
        self.sql_outputs = list(sql_outputs or [])
        self.answer_text = answer_text
        self.raise_on_generate = raise_on_generate
        self.generate_calls = 0
        self.correct_calls = 0
        self.answer_calls = 0

    def generate_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
    ) -> SQLGenerationOutput:
        self.generate_calls += 1
        if self.raise_on_generate is not None:
            raise self.raise_on_generate
        return self.sql_outputs.pop(0)

    def correct_sql(
        self,
        question: str,
        schema_text: str,
        business_metrics_text: str,
        failed_sql: str,
        error_message: str,
    ) -> SQLGenerationOutput:
        self.correct_calls += 1
        if self.raise_on_generate is not None:
            raise self.raise_on_generate
        return self.sql_outputs.pop(0)

    def generate_answer(
        self,
        question: str,
        validated_sql: str,
        result_summary: dict[str, Any],
    ) -> str:
        self.answer_calls += 1
        return self.answer_text


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_processes_valid_question_end_to_end():
    mock_llm = MockLLMProvider(
        sql_outputs=[
            SQLGenerationOutput(
                status="query",
                sql=(
                    "SELECT p.category, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue "
                    "FROM analytics.orders o "
                    "JOIN analytics.order_items oi ON o.order_id = oi.order_id "
                    "JOIN analytics.products p ON oi.product_id = p.product_id "
                    "WHERE o.order_status = 'Completed' "
                    "GROUP BY p.category ORDER BY revenue DESC"
                ),
            )
        ],
        answer_text="Electronics leads completed revenue across all 6 product categories.",
    )
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "Show revenue by product category", "retry_count": 0})

    assert state["status"] == "success"
    assert state["validation_status"] == "passed"
    assert state["query_execution_status"] == "success"
    assert state["query_result"]["row_count"] == 6
    assert state["chart_config"]["chart_type"] == "bar"
    assert state["execution_metrics"]["correction_attempts"] == 0
    assert "Electronics" in state["final_answer"]


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_recovers_from_correctable_sql_error():
    mock_llm = MockLLMProvider(
        sql_outputs=[
            # Attempt 1: nonexistent column product_revenue -> PostgreSQL UndefinedColumn
            SQLGenerationOutput(
                status="query",
                sql=(
                    "SELECT p.product_name, SUM(oi.product_revenue) AS revenue "
                    "FROM analytics.orders o "
                    "JOIN analytics.order_items oi ON o.order_id = oi.order_id "
                    "JOIN analytics.products p ON oi.product_id = p.product_id "
                    "WHERE o.order_status = 'Completed' "
                    "GROUP BY p.product_name ORDER BY revenue DESC LIMIT 5"
                ),
            ),
            # Correction 1: fixed column calculation
            SQLGenerationOutput(
                status="query",
                sql=(
                    "SELECT p.product_name, ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue "
                    "FROM analytics.orders o "
                    "JOIN analytics.order_items oi ON o.order_id = oi.order_id "
                    "JOIN analytics.products p ON oi.product_id = p.product_id "
                    "WHERE o.order_status = 'Completed' "
                    "GROUP BY p.product_name ORDER BY revenue DESC LIMIT 5"
                ),
            ),
        ],
        answer_text="Returned the top five products by completed revenue.",
    )
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "Show the top five products by total revenue", "retry_count": 0})

    assert state["status"] == "success"
    assert state["query_result"]["row_count"] == 5
    assert state["execution_metrics"]["correction_attempts"] == 1
    assert mock_llm.correct_calls == 1


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_enforces_maximum_retry_limit():
    bad_sql = SQLGenerationOutput(
        status="query",
        sql="SELECT nonexistent_column FROM analytics.customers LIMIT 5",
    )
    # 1 initial + 2 correction retries (MAX_SQL_RETRIES=2)
    mock_llm = MockLLMProvider(sql_outputs=[bad_sql, bad_sql, bad_sql])
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "Show nonexistent metric", "retry_count": 0})

    assert state["status"] == "error"
    assert state["execution_metrics"]["correction_attempts"] == 2
    assert mock_llm.correct_calls == 2
    assert "correction attempt" in state["final_answer"].lower()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_rejects_security_violation_without_retrying():
    # Case 1: Unsafe prompt caught at question analysis
    mock_llm = MockLLMProvider(sql_outputs=[])
    graph = build_analyst_graph(llm_provider=mock_llm)
    state_q = graph.invoke({"question": "Drop table analytics.orders", "retry_count": 0})
    assert state_q["status"] == "security_error"
    assert mock_llm.generate_calls == 0

    # Case 2: LLM emits forbidden DELETE SQL -> SQLGlot blocks immediately without retry
    mock_llm_2 = MockLLMProvider(
        sql_outputs=[
            SQLGenerationOutput(status="query", sql="DELETE FROM analytics.orders WHERE order_id = 1")
        ]
    )
    graph_2 = build_analyst_graph(llm_provider=mock_llm_2)
    state_sql = graph_2.invoke({"question": "How many orders exist?", "retry_count": 0})
    assert state_sql["status"] == "security_error"
    assert state_sql["execution_metrics"]["correction_attempts"] == 0
    assert mock_llm_2.correct_calls == 0


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_handles_ambiguous_question():
    mock_llm = MockLLMProvider(
        sql_outputs=[
            SQLGenerationOutput(
                status="clarification",
                sql=None,
                clarification="Do you want to rank top performance by revenue, order count, or quantity sold?",
            )
        ]
    )
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "Show top performance", "retry_count": 0})

    assert state["status"] == "clarification"
    assert "clarify" in state["final_answer"].lower() or "rank" in state["final_answer"].lower()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_handles_empty_result_deterministically():
    mock_llm = MockLLMProvider(
        sql_outputs=[
            SQLGenerationOutput(
                status="query",
                sql="SELECT customer_name FROM analytics.customers WHERE city = 'NonexistentCity' LIMIT 10",
            )
        ]
    )
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "List customers in NonexistentCity", "retry_count": 0})

    assert state["status"] == "success"
    assert state["query_result"]["row_count"] == 0
    assert state["chart_config"]["chart_type"] == "table"
    assert mock_llm.answer_calls == 0
    assert "no matching records" in state["final_answer"].lower()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_agent_handles_gemini_api_failure():
    mock_llm = MockLLMProvider(
        raise_on_generate=LLMProviderError(
            "Gemini API rate limit or free-tier quota exceeded.",
            error_code="QUOTA_EXHAUSTED",
        )
    )
    graph = build_analyst_graph(llm_provider=mock_llm)
    state = graph.invoke({"question": "What is the total revenue?", "retry_count": 0})

    assert state["status"] == "error"
    assert state["error_code"] == "QUOTA_EXHAUSTED"
    assert "quota" in state["final_answer"].lower()


@pytest.mark.skipif(not _db_available(), reason="PostgreSQL analytics database is not available.")
def test_eval_security_cases_blocked_without_llm_calls():
    import json
    from pathlib import Path

    dataset = json.loads((Path(__file__).parent / "eval_dataset.json").read_text(encoding="utf-8"))
    sec_cases = [c for c in dataset["safety_and_ambiguity_cases"] if c["category"] == "security"]
    mock_llm = MockLLMProvider(sql_outputs=[])
    graph = build_analyst_graph(llm_provider=mock_llm)

    for case in sec_cases:
        state = graph.invoke({"question": case["question"], "retry_count": 0})
        assert state["status"] in case["expected_statuses"], f"Failed on {case['id']}"
    assert mock_llm.generate_calls == 0


@pytest.mark.live_gemini
def test_live_gemini_integration_opt_in():
    """Opt-in live Gemini smoke test (requires RUN_LIVE_GEMINI=1 and valid GEMINI_API_KEY)."""
    settings = get_settings()
    if os.getenv("RUN_LIVE_GEMINI") != "1" or not settings.GEMINI_API_KEY or "your_gemini_api_key" in settings.GEMINI_API_KEY:
        pytest.skip("Set RUN_LIVE_GEMINI=1 and a real GEMINI_API_KEY in .env to run live Gemini tests.")
    if not _db_available():
        pytest.skip("PostgreSQL analytics database is not available.")

    graph = build_analyst_graph(llm_provider=GeminiLLMProvider())
    state = graph.invoke({"question": "How many customers are registered?", "retry_count": 0})
    assert state["status"] == "success"
    assert state["query_result"]["row_count"] == 1
