"""Read-only PostgreSQL query execution with timeouts, serialization, and error categorization."""

from __future__ import annotations

import datetime
import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List

import psycopg
from psycopg import errors as pg_errors

from backend.config import get_settings
from backend.database import get_readonly_connection
from backend.schemas import ExecutionResult


def _serialize_value(val: Any) -> Any:
    """Convert PostgreSQL / Python native values into JSON-safe types."""
    if val is None:
        return None
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()
    if isinstance(val, datetime.timedelta):
        return str(val)
    if isinstance(val, uuid.UUID):
        return str(val)
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace")
    return val


def _infer_column_type(values: List[Any], pg_type_code: int | None = None) -> str:
    """Infer a friendly column type label ('number', 'date', 'boolean', 'string') for charts/UI."""
    non_null = [v for v in values if v is not None]
    if non_null:
        sample = non_null[0]
        if isinstance(sample, bool):
            return "boolean"
        if isinstance(sample, (int, float, Decimal)):
            return "number"
        if isinstance(sample, (datetime.date, datetime.datetime)):
            return "date"
        return "string"

    # Fallback on common PostgreSQL OIDs if all returned values are NULL
    numeric_oids = {20, 21, 23, 700, 701, 1700}
    date_oids = {1082, 1083, 1114, 1184}
    bool_oids = {16}
    if pg_type_code in numeric_oids:
        return "number"
    if pg_type_code in date_oids:
        return "date"
    if pg_type_code in bool_oids:
        return "boolean"
    return "string"


def _sanitize_pg_error(exc: Exception) -> str:
    """Extract a clean, safe diagnostic message without credentials or file paths."""
    if isinstance(exc, psycopg.Error) and getattr(exc, "diag", None):
        primary = exc.diag.message_primary or str(exc).splitlines()[0]
        detail = exc.diag.message_detail
        hint = exc.diag.message_hint
        parts = [primary]
        if detail:
            parts.append(f"Detail: {detail}")
        if hint:
            parts.append(f"Hint: {hint}")
        return " | ".join(parts)
    return str(exc).splitlines()[0]


def execute_validated_sql(
    validated_sql: str,
    limit_applied_by_validator: bool = False,
) -> ExecutionResult:
    """
    Execute a SQLGlot-validated query in a read-only PostgreSQL transaction.

    Enforces statement_timeout, lock_timeout, read-only transaction mode,
    and MAX_RESULT_ROWS bounds. Categorizes errors into retryable vs non-retryable.
    """
    settings = get_settings()
    max_rows = settings.MAX_RESULT_ROWS
    start = time.perf_counter()

    try:
        with get_readonly_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(validated_sql)
                if cur.description is None:
                    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
                    return ExecutionResult(
                        success=False,
                        execution_time_ms=elapsed_ms,
                        error_code="NO_RESULT_SET",
                        error_message="Query did not return a result set.",
                        retryable=False,
                        security_violation=True,
                    )

                columns = [desc.name for desc in cur.description]
                type_codes = [desc.type_code for desc in cur.description]
                raw_rows = cur.fetchmany(max_rows + 1)

        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

        truncated = len(raw_rows) > max_rows
        if truncated:
            raw_rows = raw_rows[:max_rows]
        elif limit_applied_by_validator and len(raw_rows) == max_rows:
            truncated = True

        col_samples: Dict[str, List[Any]] = {col: [] for col in columns}
        serialized_rows: List[Dict[str, Any]] = []
        for row in raw_rows:
            row_dict: Dict[str, Any] = {}
            for idx, col in enumerate(columns):
                raw_val = row[idx]
                col_samples[col].append(raw_val)
                row_dict[col] = _serialize_value(raw_val)
            serialized_rows.append(row_dict)

        column_types = {
            col: _infer_column_type(col_samples[col], type_codes[idx])
            for idx, col in enumerate(columns)
        }

        return ExecutionResult(
            success=True,
            columns=columns,
            column_types=column_types,
            rows=serialized_rows,
            row_count=len(serialized_rows),
            truncated=truncated,
            execution_time_ms=elapsed_ms,
        )

    except (pg_errors.InsufficientPrivilege, pg_errors.ReadOnlySqlTransaction) as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ExecutionResult(
            success=False,
            execution_time_ms=elapsed_ms,
            error_code=type(exc).__name__,
            error_message=f"Database security policy blocked the query: {_sanitize_pg_error(exc)}",
            retryable=False,
            security_violation=True,
        )

    except (pg_errors.QueryCanceled, pg_errors.LockNotAvailable) as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ExecutionResult(
            success=False,
            execution_time_ms=elapsed_ms,
            error_code=type(exc).__name__,
            error_message=(
                f"Query exceeded the {settings.QUERY_TIMEOUT_SECONDS}s execution timeout "
                "or lock wait limit."
            ),
            retryable=False,
            security_violation=False,
        )

    except (
        pg_errors.UndefinedColumn,
        pg_errors.UndefinedTable,
        pg_errors.SyntaxError,
        pg_errors.GroupingError,
        pg_errors.DatatypeMismatch,
        pg_errors.UndefinedFunction,
        pg_errors.AmbiguousColumn,
        pg_errors.InvalidTextRepresentation,
        pg_errors.DivisionByZero,
    ) as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ExecutionResult(
            success=False,
            execution_time_ms=elapsed_ms,
            error_code=type(exc).__name__,
            error_message=_sanitize_pg_error(exc),
            retryable=True,
            security_violation=False,
        )

    except psycopg.Error as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        return ExecutionResult(
            success=False,
            execution_time_ms=elapsed_ms,
            error_code=type(exc).__name__,
            error_message=_sanitize_pg_error(exc),
            retryable=False,
            security_violation=False,
        )
