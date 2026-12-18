"""LangGraph agent state definition."""

from __future__ import annotations

from typing import Any, Dict, Optional, TypedDict


class AgentState(TypedDict, total=False):
    """State passed across the LangGraph Text-to-SQL workflow nodes."""

    request_id: str
    question: str
    database_schema: str
    business_metrics: str

    generated_sql: Optional[str]
    validated_sql: Optional[str]
    limit_applied: bool

    validation_status: str
    query_execution_status: str
    query_result: Optional[Dict[str, Any]]

    error_message: Optional[str]
    error_code: Optional[str]
    is_retryable_error: bool
    is_security_violation: bool
    retry_count: int

    status: str  # "success" | "clarification" | "unsupported" | "security_error" | "error"
    clarification_message: Optional[str]
    final_answer: str
    chart_config: Optional[Dict[str, Any]]
    execution_metrics: Dict[str, Any]
