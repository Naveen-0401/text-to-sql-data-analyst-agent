"""LangGraph StateGraph orchestration with conditional edges and bounded retries."""

from __future__ import annotations

from typing import Optional

from langgraph.graph import END, START, StateGraph

from backend.agent.gemini_client import BaseLLMProvider, get_llm_provider
from backend.agent.nodes import make_nodes
from backend.agent.state import AgentState
from backend.config import get_settings


def _route_after_question_analysis(state: AgentState) -> str:
    if state.get("status") in ("clarification", "unsupported", "security_error", "error"):
        return "final_response"
    return "schema_retrieval"


def _route_after_schema_retrieval(state: AgentState) -> str:
    if state.get("status") == "error":
        return "final_response"
    return "sql_generation"


def _route_after_sql_generation(state: AgentState) -> str:
    if state.get("status") == "sql_generated" and state.get("generated_sql"):
        return "sql_validation"
    return "final_response"


def _route_after_sql_validation(state: AgentState) -> str:
    settings = get_settings()
    if state.get("validation_status") == "passed":
        return "query_execution"
    if state.get("is_security_violation"):
        return "final_response"
    if (
        state.get("is_retryable_error")
        and state.get("retry_count", 0) < settings.MAX_SQL_RETRIES
    ):
        return "error_correction"
    return "final_response"


def _route_after_query_execution(state: AgentState) -> str:
    settings = get_settings()
    if state.get("query_execution_status") == "success":
        return "result_processing"
    if state.get("is_security_violation"):
        return "final_response"
    if (
        state.get("is_retryable_error")
        and state.get("retry_count", 0) < settings.MAX_SQL_RETRIES
    ):
        return "error_correction"
    return "final_response"


def _route_after_error_correction(state: AgentState) -> str:
    if state.get("status") == "sql_corrected" and state.get("generated_sql"):
        return "sql_validation"
    return "final_response"


def build_analyst_graph(llm_provider: Optional[BaseLLMProvider] = None):
    """Compile and return the LangGraph Text-to-SQL StateGraph workflow."""
    provider = llm_provider or get_llm_provider()
    nodes = make_nodes(provider)

    builder = StateGraph(AgentState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)

    builder.add_edge(START, "question_analysis")
    builder.add_conditional_edges(
        "question_analysis",
        _route_after_question_analysis,
        {
            "schema_retrieval": "schema_retrieval",
            "final_response": "final_response",
        },
    )
    builder.add_conditional_edges(
        "schema_retrieval",
        _route_after_schema_retrieval,
        {
            "sql_generation": "sql_generation",
            "final_response": "final_response",
        },
    )
    builder.add_conditional_edges(
        "sql_generation",
        _route_after_sql_generation,
        {
            "sql_validation": "sql_validation",
            "final_response": "final_response",
        },
    )
    builder.add_conditional_edges(
        "sql_validation",
        _route_after_sql_validation,
        {
            "query_execution": "query_execution",
            "error_correction": "error_correction",
            "final_response": "final_response",
        },
    )
    builder.add_conditional_edges(
        "query_execution",
        _route_after_query_execution,
        {
            "result_processing": "result_processing",
            "error_correction": "error_correction",
            "final_response": "final_response",
        },
    )
    builder.add_conditional_edges(
        "error_correction",
        _route_after_error_correction,
        {
            "sql_validation": "sql_validation",
            "final_response": "final_response",
        },
    )
    builder.add_edge("result_processing", "chart_selection")
    builder.add_edge("chart_selection", "answer_generation")
    builder.add_edge("answer_generation", "final_response")
    builder.add_edge("final_response", END)

    return builder.compile()
