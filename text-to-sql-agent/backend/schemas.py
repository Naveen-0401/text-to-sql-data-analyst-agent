"""Pydantic request, response, and internal data schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database_connected: bool
    database_role: Optional[str] = None
    schema_ready: bool = False
    gemini_configured: bool = False
    message: str


class ColumnMetadata(BaseModel):
    name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: Optional[str] = None


class ForeignKeyMetadata(BaseModel):
    column_name: str
    referenced_table: str
    referenced_column: str


class TableMetadata(BaseModel):
    schema_name: str
    table_name: str
    columns: List[ColumnMetadata]
    primary_keys: List[str]
    foreign_keys: List[ForeignKeyMetadata]


class RelationshipMetadata(BaseModel):
    from_table: str
    from_column: str
    to_table: str
    to_column: str
    relationship_type: str = "many-to-one"


class BusinessMetricRule(BaseModel):
    name: str
    definition: str
    sql_rule: str
    notes: str = ""


class SchemaResponse(BaseModel):
    schema_name: str
    tables: List[TableMetadata]
    relationships: List[RelationshipMetadata]
    business_metrics: List[BusinessMetricRule]
    dataset_notice: str
    cached: bool = False


class ValidationResult(BaseModel):
    is_valid: bool
    validated_sql: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    limit_applied: bool = False
    security_violation: bool = False


class ExecutionResult(BaseModel):
    success: bool
    columns: List[str] = Field(default_factory=list)
    column_types: Dict[str, str] = Field(default_factory=dict)
    rows: List[Dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    execution_time_ms: float = 0.0
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    retryable: bool = False
    security_violation: bool = False


class ChartConfig(BaseModel):
    chart_type: Literal["bar", "line", "pie", "scatter", "kpi", "table"]
    available_types: List[Literal["bar", "line", "pie", "scatter", "kpi", "table"]] = Field(
        default_factory=list
    )
    title: str
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    y_columns: List[str] = Field(default_factory=list)
    color_column: Optional[str] = None
    value_column: Optional[str] = None
    label_column: Optional[str] = None
    notes: Optional[str] = None


class QueryRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Plain-English analytical business question.",
    )


class QueryResponse(BaseModel):
    request_id: str
    status: Literal[
        "success",
        "clarification",
        "unsupported",
        "security_error",
        "error",
    ]
    question: str
    generated_sql: Optional[str] = None
    validation_status: str
    answer: str
    columns: List[str] = Field(default_factory=list)
    column_types: Dict[str, str] = Field(default_factory=dict)
    rows: List[Dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    chart_config: Optional[ChartConfig] = None
    sql_generation_time_ms: float = 0.0
    db_execution_time_ms: float = 0.0
    total_response_time_ms: float = 0.0
    correction_attempts: int = 0
    error_message: Optional[str] = None


class ExampleQuestion(BaseModel):
    category: str
    question: str
