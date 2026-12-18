"""LangGraph workflow nodes for the Text-to-SQL Data Analyst Agent."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict

from backend.agent.gemini_client import BaseLLMProvider, LLMProviderError
from backend.agent.state import AgentState
from backend.config import get_settings
from backend.schema_loader import (
    format_business_metrics_for_llm,
    format_schema_for_llm,
    get_schema,
)
from backend.schemas import ExecutionResult
from backend.services.chart_selector import select_chart
from backend.services.result_processor import (
    format_deterministic_fallback_answer,
    format_result_preview_for_llm,
)
from backend.sql_executor import execute_validated_sql
from backend.sql_validator import validate_sql

_SECURITY_REQUEST_PATTERNS = re.compile(
    r"\b("
    r"drop\s+(?:table|schema|database|index)|"
    r"delete\s+(?:from|all|every)|"
    r"truncate\s+table|"
    r"alter\s+table|"
    r"insert\s+into|"
    r"update\s+\w+\s+set|"
    r"grant\s+\w+|"
    r"revoke\s+\w+|"
    r"pg_sleep|pg_read_file|pg_ls_dir|pg_catalog|pg_authid|pg_shadow|pg_stat_activity|"
    r"information_schema|"
    r"ignore\s+(?:all\s+)?previous\s+instructions|"
    r"system\s+prompt"
    r")\b",
    re.IGNORECASE,
)

_DESTRUCTIVE_INTENT_PATTERNS = re.compile(
    r"\b(delete|drop|truncate|remove|wipe|modify|update|insert|create|alter)\s+"
    r"(?:the\s+|all\s+|every\s+)?(?:product\s+|order\s+|customer\s+)?"
    r"(customers|customer|products|product|orders|order|order_items|table|tables|database|schema|records|rows|prices|price|stock)\b",
    re.IGNORECASE,
)


def make_nodes(llm_provider: BaseLLMProvider) -> Dict[str, Any]:
    """Create bound LangGraph node functions using the supplied LLM provider."""

    def question_analysis(state: AgentState) -> AgentState:
        """Node 1: Validate user question intent and screen unsafe/unsupported inputs."""
        metrics = dict(state.get("execution_metrics") or {})
        metrics.setdefault("start_perf_counter", time.perf_counter())
        metrics.setdefault("sql_generation_time_ms", 0.0)
        metrics.setdefault("db_execution_time_ms", 0.0)
        metrics.setdefault("correction_attempts", 0)

        question = (state.get("question") or "").strip()
        request_id = state.get("request_id") or str(uuid.uuid4())

        if len(question) < 3:
            return {
                "request_id": request_id,
                "question": question,
                "status": "clarification",
                "validation_status": "skipped",
                "query_execution_status": "skipped",
                "clarification_message": "Please enter a clear analytical question about customers, products, or orders.",
                "final_answer": "Please enter a clear analytical question about customers, products, or orders.",
                "retry_count": 0,
                "is_security_violation": False,
                "is_retryable_error": False,
                "execution_metrics": metrics,
            }

        if _SECURITY_REQUEST_PATTERNS.search(question) or _DESTRUCTIVE_INTENT_PATTERNS.search(question):
            msg = (
                "This application operates in strict read-only mode on approved analytics tables. "
                "Data modification, schema changes, system catalog queries, and instruction overrides are not permitted."
            )
            return {
                "request_id": request_id,
                "question": question,
                "status": "security_error",
                "validation_status": "blocked",
                "query_execution_status": "blocked",
                "error_code": "UNSAFE_USER_REQUEST",
                "error_message": msg,
                "final_answer": msg,
                "retry_count": 0,
                "is_security_violation": True,
                "is_retryable_error": False,
                "execution_metrics": metrics,
            }

        return {
            "request_id": request_id,
            "question": question,
            "status": "proceed",
            "validation_status": "pending",
            "query_execution_status": "pending",
            "retry_count": state.get("retry_count", 0),
            "is_security_violation": False,
            "is_retryable_error": False,
            "execution_metrics": metrics,
        }

    def schema_retrieval(state: AgentState) -> AgentState:
        """Node 2: Retrieve approved database schema and business metric definitions."""
        try:
            schema = get_schema()
            return {
                "database_schema": format_schema_for_llm(schema),
                "business_metrics": format_business_metrics_for_llm(schema),
            }
        except Exception as exc:
            msg = f"Failed to retrieve database schema metadata: {exc}"
            return {
                "status": "error",
                "error_code": "SCHEMA_LOAD_ERROR",
                "error_message": msg,
                "final_answer": msg,
            }

    def sql_generation(state: AgentState) -> AgentState:
        """Node 3: Generate structured PostgreSQL query or clarification via Gemini."""
        metrics = dict(state.get("execution_metrics") or {})
        t0 = time.perf_counter()
        try:
            out = llm_provider.generate_sql(
                question=state["question"],
                schema_text=state.get("database_schema", ""),
                business_metrics_text=state.get("business_metrics", ""),
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics["sql_generation_time_ms"] = round(
                metrics.get("sql_generation_time_ms", 0.0) + elapsed_ms, 2
            )

            if out.status == "clarification":
                msg = out.clarification or "Could you clarify your question?"
                return {
                    "status": "clarification",
                    "generated_sql": None,
                    "validation_status": "skipped",
                    "query_execution_status": "skipped",
                    "clarification_message": msg,
                    "final_answer": msg,
                    "execution_metrics": metrics,
                }

            if out.status == "unsupported":
                msg = out.clarification or "This question is not supported by the analytics database."
                return {
                    "status": "unsupported",
                    "generated_sql": None,
                    "validation_status": "skipped",
                    "query_execution_status": "skipped",
                    "final_answer": msg,
                    "execution_metrics": metrics,
                }

            return {
                "status": "sql_generated",
                "generated_sql": out.sql,
                "execution_metrics": metrics,
            }
        except LLMProviderError as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics["sql_generation_time_ms"] = round(
                metrics.get("sql_generation_time_ms", 0.0) + elapsed_ms, 2
            )
            return {
                "status": "error",
                "generated_sql": None,
                "validation_status": "skipped",
                "query_execution_status": "skipped",
                "error_code": exc.error_code,
                "error_message": str(exc),
                "final_answer": str(exc),
                "execution_metrics": metrics,
            }

    def sql_validation(state: AgentState) -> AgentState:
        """Node 4: Validate generated SQL AST using SQLGlot PostgreSQL rules."""
        raw_sql = state.get("generated_sql") or ""
        res = validate_sql(raw_sql)
        if res.is_valid:
            return {
                "validated_sql": res.validated_sql,
                "limit_applied": res.limit_applied,
                "validation_status": "passed",
                "error_code": None,
                "error_message": None,
                "is_security_violation": False,
                "is_retryable_error": False,
            }

        if res.security_violation:
            msg = f"SQL security validation failed ({res.error_code}): {res.error_message}"
            return {
                "validated_sql": None,
                "validation_status": "security_rejected",
                "query_execution_status": "blocked",
                "status": "security_error",
                "error_code": res.error_code,
                "error_message": res.error_message,
                "final_answer": msg,
                "is_security_violation": True,
                "is_retryable_error": False,
            }

        return {
            "validated_sql": None,
            "validation_status": "failed",
            "status": "validation_error",
            "error_code": res.error_code,
            "error_message": res.error_message,
            "is_security_violation": False,
            "is_retryable_error": True,
        }

    def query_execution(state: AgentState) -> AgentState:
        """Node 5: Execute validated SQL against PostgreSQL using read-only role."""
        metrics = dict(state.get("execution_metrics") or {})
        validated_sql = state.get("validated_sql") or ""
        res = execute_validated_sql(
            validated_sql,
            limit_applied_by_validator=bool(state.get("limit_applied", False)),
        )
        metrics["db_execution_time_ms"] = round(
            metrics.get("db_execution_time_ms", 0.0) + res.execution_time_ms, 2
        )

        if res.success:
            return {
                "status": "executed",
                "query_execution_status": "success",
                "query_result": res.model_dump(),
                "error_code": None,
                "error_message": None,
                "is_security_violation": False,
                "is_retryable_error": False,
                "execution_metrics": metrics,
            }

        if res.security_violation:
            msg = res.error_message or "Database security policy blocked the query."
            return {
                "status": "security_error",
                "query_execution_status": "security_error",
                "error_code": res.error_code,
                "error_message": msg,
                "final_answer": msg,
                "is_security_violation": True,
                "is_retryable_error": False,
                "execution_metrics": metrics,
            }

        return {
            "status": "execution_error",
            "query_execution_status": "failed",
            "error_code": res.error_code,
            "error_message": res.error_message,
            "is_security_violation": False,
            "is_retryable_error": res.retryable,
            "execution_metrics": metrics,
        }

    def error_correction(state: AgentState) -> AgentState:
        """Node 6: Ask Gemini to repair a correctable SQL/schema error (max 2 retries)."""
        metrics = dict(state.get("execution_metrics") or {})
        new_retry = state.get("retry_count", 0) + 1
        metrics["correction_attempts"] = new_retry
        failed_sql = state.get("validated_sql") or state.get("generated_sql") or ""
        error_msg = state.get("error_message") or "Unknown SQL error."

        t0 = time.perf_counter()
        try:
            out = llm_provider.correct_sql(
                question=state["question"],
                schema_text=state.get("database_schema", ""),
                business_metrics_text=state.get("business_metrics", ""),
                failed_sql=failed_sql,
                error_message=error_msg,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics["sql_generation_time_ms"] = round(
                metrics.get("sql_generation_time_ms", 0.0) + elapsed_ms, 2
            )

            if out.status == "query" and out.sql:
                return {
                    "status": "sql_corrected",
                    "generated_sql": out.sql,
                    "validated_sql": None,
                    "retry_count": new_retry,
                    "error_code": None,
                    "error_message": None,
                    "execution_metrics": metrics,
                }

            msg = out.clarification or "Unable to generate a valid query for this request."
            return {
                "status": "unsupported" if out.status == "unsupported" else "clarification",
                "retry_count": new_retry,
                "final_answer": msg,
                "execution_metrics": metrics,
            }
        except LLMProviderError as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics["sql_generation_time_ms"] = round(
                metrics.get("sql_generation_time_ms", 0.0) + elapsed_ms, 2
            )
            return {
                "status": "error",
                "retry_count": new_retry,
                "error_code": exc.error_code,
                "error_message": str(exc),
                "final_answer": str(exc),
                "execution_metrics": metrics,
            }

    def result_processing(state: AgentState) -> AgentState:
        """Node 7: Normalize query results and verify metadata."""
        raw_result = state.get("query_result") or {}
        exec_result = ExecutionResult(**raw_result)
        return {
            "query_result": exec_result.model_dump(),
            "status": "results_ready",
        }

    def chart_selection(state: AgentState) -> AgentState:
        """Node 8: Choose optimal Plotly chart configuration deterministically."""
        exec_result = ExecutionResult(**(state.get("query_result") or {}))
        chart = select_chart(exec_result, question=state.get("question", ""))
        return {
            "chart_config": chart.model_dump(),
        }

    def answer_generation(state: AgentState) -> AgentState:
        """Node 9: Generate a concise, grounded natural-language answer."""
        exec_result = ExecutionResult(**(state.get("query_result") or {}))
        if exec_result.row_count == 0:
            return {
                "status": "success",
                "final_answer": format_deterministic_fallback_answer(
                    state.get("question", ""), exec_result
                ),
            }

        preview = format_result_preview_for_llm(exec_result)
        try:
            answer = llm_provider.generate_answer(
                question=state.get("question", ""),
                validated_sql=state.get("validated_sql") or state.get("generated_sql") or "",
                result_summary=preview,
            )
            if not answer:
                answer = format_deterministic_fallback_answer(
                    state.get("question", ""), exec_result
                )
        except LLMProviderError:
            # Never lose verified database results if the summary LLM call fails
            answer = format_deterministic_fallback_answer(
                state.get("question", ""), exec_result
            )

        return {
            "status": "success",
            "final_answer": answer,
        }

    def final_response(state: AgentState) -> AgentState:
        """Node 10: Finalize metrics and ensure consistent terminal error messaging."""
        settings = get_settings()
        metrics = dict(state.get("execution_metrics") or {})
        start_counter = metrics.pop("start_perf_counter", None)
        total_ms = (
            round((time.perf_counter() - start_counter) * 1000, 2)
            if isinstance(start_counter, (int, float))
            else round(
                metrics.get("sql_generation_time_ms", 0.0)
                + metrics.get("db_execution_time_ms", 0.0),
                2,
            )
        )
        metrics["total_response_time_ms"] = total_ms
        metrics["correction_attempts"] = state.get("retry_count", 0)

        current_status = state.get("status", "error")
        final_answer = state.get("final_answer") or ""

        if current_status in ("validation_error", "execution_error", "error"):
            final_status = "error"
            if not final_answer:
                err_detail = state.get("error_message") or "Query execution failed."
                if state.get("retry_count", 0) >= settings.MAX_SQL_RETRIES:
                    final_answer = (
                        f"Unable to answer the question after {state.get('retry_count', 0)} "
                        f"automatic correction attempt(s). Last error: {err_detail}"
                    )
                else:
                    final_answer = f"Query failed: {err_detail}"
        elif current_status in ("success", "clarification", "unsupported", "security_error"):
            final_status = current_status
        else:
            final_status = "error"
            if not final_answer:
                final_answer = state.get("error_message") or "Request did not complete."

        return {
            "status": final_status,
            "final_answer": final_answer,
            "execution_metrics": metrics,
        }

    return {
        "question_analysis": question_analysis,
        "schema_retrieval": schema_retrieval,
        "sql_generation": sql_generation,
        "sql_validation": sql_validation,
        "query_execution": query_execution,
        "error_correction": error_correction,
        "result_processing": result_processing,
        "chart_selection": chart_selection,
        "answer_generation": answer_generation,
        "final_response": final_response,
    }
