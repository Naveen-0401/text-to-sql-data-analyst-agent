"""Query result processing and deterministic summarization utilities."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd

from backend.schemas import ExecutionResult


def build_dataframe(result: ExecutionResult) -> pd.DataFrame:
    """Convert an ExecutionResult into a Pandas DataFrame safely."""
    if not result.columns:
        return pd.DataFrame()
    return pd.DataFrame(result.rows, columns=result.columns)


def format_result_preview_for_llm(
    result: ExecutionResult,
    max_preview_rows: int = 25,
) -> Dict[str, Any]:
    """
    Create a compact, strictly verified summary of query results for answer generation.

    Never fabricates or extrapolates unreturned rows.
    """
    preview_rows = result.rows[:max_preview_rows]
    return {
        "columns": result.columns,
        "column_types": result.column_types,
        "returned_row_count": result.row_count,
        "truncated": result.truncated,
        "preview_row_count": len(preview_rows),
        "rows_preview": preview_rows,
    }


def format_deterministic_fallback_answer(
    question: str,
    result: ExecutionResult,
) -> str:
    """
    Produce an accurate, grounded fallback answer without an LLM call.

    Used for empty results or if the answer-generation LLM call fails/rate-limits
    after verified database rows have already been retrieved.
    """
    if result.row_count == 0:
        return (
            "The query ran successfully against the analytics database, "
            "but no matching records were found for your request."
        )

    if result.row_count == 1 and len(result.columns) == 1:
        col = result.columns[0]
        val = result.rows[0].get(col)
        if val is None:
            return f"The query returned no non-null value for `{col}`."
        return f"The result for **{col.replace('_', ' ')}** is **{val}**."

    preview_limit = min(5, result.row_count)
    trunc_note = " (results truncated at 500 rows)" if result.truncated else ""
    return (
        f"Retrieved **{result.row_count}** row(s){trunc_note} across "
        f"{len(result.columns)} column(s): {', '.join(result.columns)}. "
        f"Showing the top {preview_limit} row(s) in the results table and visualization."
    )
