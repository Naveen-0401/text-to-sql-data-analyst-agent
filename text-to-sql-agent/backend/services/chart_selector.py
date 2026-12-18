"""Deterministic Plotly chart selection based on query result structure."""

from __future__ import annotations

import re
from typing import Dict, List, Literal, Optional

from backend.schemas import ChartConfig, ExecutionResult

ChartType = Literal["bar", "line", "pie", "scatter", "kpi", "table"]

_DATE_NAME_HINTS = ("date", "month", "year", "week", "day", "quarter", "period", "time")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?([T ]\d{2}:\d{2}.*)?$")
_PART_TO_WHOLE_HINTS = (
    "share",
    "distribution",
    "breakdown",
    "proportion",
    "percentage",
    "percent",
    "payment method",
    "order status",
    "compare completed and cancelled",
    "split",
)
_ID_COLUMN_RE = re.compile(r"(^id$|_id$)", re.IGNORECASE)


def _is_date_like_column(
    col_name: str,
    declared_type: str,
    rows: List[Dict],
) -> bool:
    """Detect date/time columns including formatted YYYY-MM or YYYY-MM-DD strings."""
    if declared_type == "date":
        return True
    lower_name = col_name.lower()
    has_name_hint = any(hint in lower_name for hint in _DATE_NAME_HINTS)
    samples = [r.get(col_name) for r in rows[:10] if r.get(col_name) is not None]
    if not samples:
        return has_name_hint and declared_type != "number"
    if all(isinstance(v, str) and bool(_ISO_DATE_RE.match(v.strip())) for v in samples):
        return True
    # E.g. integer year/month columns like 2026 or month strings with clear date column name
    if has_name_hint and declared_type in ("string", "date"):
        return True
    return False


def _is_non_negative_numeric(col_name: str, rows: List[Dict]) -> bool:
    vals = [r.get(col_name) for r in rows if r.get(col_name) is not None]
    if not vals:
        return False
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in vals)


def _clean_title(question: str, fallback: str) -> str:
    q = (question or "").strip().rstrip("?.!")
    if not q:
        return fallback
    return q[:90] + ("..." if len(q) > 90 else "")


def select_chart(
    result: ExecutionResult,
    question: str = "",
) -> ChartConfig:
    """
    Select the best chart configuration deterministically from actual query results.

    Rules:
    - Empty results -> table
    - Single row with a single meaningful numeric value -> kpi
    - Date/time column + numeric metric(s) (>= 2 rows) -> line
    - Categorical column + numeric metric(s) (>= 2 rows) -> pie (small non-negative
      part-to-whole) or bar
    - Two+ meaningful numeric columns (no date/categorical axis, >= 3 rows) -> scatter
    - Otherwise -> table
    """
    title = _clean_title(question, "Query Results")
    trunc_note = (
        f"Note: Query output was capped at {result.row_count} rows."
        if result.truncated
        else None
    )

    if not result.success or result.row_count == 0 or not result.columns:
        return ChartConfig(
            chart_type="table",
            available_types=["table"],
            title=title,
            notes="No rows returned to visualize." if result.success else "No data available.",
        )

    cols = result.columns
    col_types = result.column_types
    rows = result.rows

    date_cols: List[str] = []
    numeric_cols: List[str] = []
    categorical_cols: List[str] = []

    for col in cols:
        dtype = col_types.get(col, "string")
        if _is_date_like_column(col, dtype, rows):
            date_cols.append(col)
        elif dtype == "number":
            numeric_cols.append(col)
        else:
            categorical_cols.append(col)

    # Separate real analytical metrics from primary/foreign key ID columns
    non_id_numeric_cols = [c for c in numeric_cols if not _ID_COLUMN_RE.search(c)]

    # 1. KPI card: single row with 1 metric (or 1 row with 1 column that is numeric)
    if result.row_count == 1:
        if len(cols) == 1 and numeric_cols:
            val_col = numeric_cols[0]
            return ChartConfig(
                chart_type="kpi",
                available_types=["kpi", "table"],
                title=title,
                value_column=val_col,
                label_column=val_col,
                notes=trunc_note,
            )
        if len(non_id_numeric_cols) == 1 and len(cols) <= 2:
            val_col = non_id_numeric_cols[0]
            lbl_col = categorical_cols[0] if categorical_cols else (date_cols[0] if date_cols else val_col)
            return ChartConfig(
                chart_type="kpi",
                available_types=["kpi", "table"],
                title=title,
                value_column=val_col,
                label_column=lbl_col,
                notes=trunc_note,
            )
        return ChartConfig(
            chart_type="table",
            available_types=["table"],
            title=title,
            notes=trunc_note,
        )

    # Detailed wide record listings (e.g. SELECT customer_id, name, city, ...) -> table
    if len(cols) > 6 or not non_id_numeric_cols:
        return ChartConfig(
            chart_type="table",
            available_types=["table"],
            title=title,
            notes=trunc_note,
        )

    # 2. Time-series: date/time column + numeric metric(s)
    if date_cols and non_id_numeric_cols and result.row_count >= 2:
        x_col = date_cols[0]
        y_col = non_id_numeric_cols[0]
        color_col = categorical_cols[0] if len(categorical_cols) == 1 else None
        available: List[ChartType] = ["line", "bar", "table"]
        return ChartConfig(
            chart_type="line",
            available_types=available,
            title=title,
            x_column=x_col,
            y_column=y_col,
            y_columns=non_id_numeric_cols[:3],
            color_column=color_col,
            notes=trunc_note,
        )

    # 3. Categorical + numeric metric(s) -> Pie/Donut or Bar
    if categorical_cols and non_id_numeric_cols and result.row_count >= 2:
        x_col = categorical_cols[0]
        y_col = non_id_numeric_cols[0]
        color_col = categorical_cols[1] if len(categorical_cols) > 1 else None

        if result.row_count > 30:
            return ChartConfig(
                chart_type="table",
                available_types=["bar", "table"] if result.row_count <= 50 else ["table"],
                title=title,
                x_column=x_col,
                y_column=y_col,
                y_columns=non_id_numeric_cols[:3],
                color_column=color_col,
                notes=trunc_note,
            )

        q_lower = (question or "").lower()
        can_pie = (
            2 <= result.row_count <= 8
            and len(non_id_numeric_cols) == 1
            and color_col is None
            and _is_non_negative_numeric(y_col, rows)
        )
        prefers_pie = can_pie and (
            result.row_count <= 6
            and any(hint in q_lower for hint in _PART_TO_WHOLE_HINTS)
        )

        available_types: List[ChartType] = (
            ["pie", "bar", "table"] if prefers_pie else (["bar", "pie", "table"] if can_pie else ["bar", "table"])
        )
        if len(non_id_numeric_cols) >= 2 and "scatter" not in available_types:
            available_types = ["bar", "scatter", "table"]

        return ChartConfig(
            chart_type="pie" if prefers_pie else "bar",
            available_types=available_types,
            title=title,
            x_column=x_col,
            y_column=y_col,
            y_columns=non_id_numeric_cols[:3],
            color_column=color_col,
            notes=trunc_note,
        )

    # 4. Two numerical variables -> Scatter
    if len(non_id_numeric_cols) >= 2 and result.row_count >= 3:
        return ChartConfig(
            chart_type="scatter",
            available_types=["scatter", "bar", "table"],
            title=title,
            x_column=non_id_numeric_cols[0],
            y_column=non_id_numeric_cols[1],
            y_columns=non_id_numeric_cols[:2],
            notes=trunc_note,
        )

    # 5. Fallback: Detailed records table
    return ChartConfig(
        chart_type="table",
        available_types=["table"],
        title=title,
        notes=trunc_note,
    )
