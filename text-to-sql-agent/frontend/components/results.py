"""Reusable Streamlit result rendering components."""

from __future__ import annotations

from typing import Any, Dict

import pandas as pd
import streamlit as st

from components.charts import render_visualization


def inject_custom_css() -> None:
    """Apply clean, minimal BI dashboard styling (dark navy, blue & teal accents)."""
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #0B1220;
            color: #E2E8F0;
        }
        .bi-card {
            background-color: #131C2E;
            border: 1px solid #1E293B;
            border-radius: 10px;
            padding: 1.1rem 1.25rem;
            margin-bottom: 1rem;
        }
        .bi-answer-card {
            background-color: #131C2E;
            border: 1px solid #1E293B;
            border-left: 4px solid #14B8A6;
            border-radius: 10px;
            padding: 1.1rem 1.25rem;
            margin-bottom: 1rem;
            font-size: 1.02rem;
            line-height: 1.55;
        }
        .bi-kpi-card {
            background-color: #131C2E;
            border: 1px solid #1E293B;
            border-top: 3px solid #3B82F6;
            border-radius: 10px;
            padding: 1.4rem 1.6rem;
            margin-bottom: 1rem;
        }
        .bi-kpi-label {
            color: #94A3B8;
            font-size: 0.85rem;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            margin-bottom: 0.35rem;
        }
        .bi-kpi-value {
            color: #F8FAFC;
            font-size: 2.1rem;
            font-weight: 700;
        }
        .bi-badge {
            display: inline-block;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            background-color: rgba(20, 184, 166, 0.14);
            color: #2DD4BF;
            border: 1px solid rgba(45, 212, 191, 0.3);
        }
        div[data-testid="stMetric"] {
            background-color: #131C2E;
            border: 1px solid #1E293B;
            border-radius: 8px;
            padding: 0.65rem 0.85rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_query_result(result: Dict[str, Any], key_prefix: str = "active") -> None:
    """Render answer, metrics, visualization, interactive table, CSV download, and SQL."""
    status = result.get("status", "error")
    answer = result.get("answer") or ""
    generated_sql = result.get("generated_sql")
    validation_status = result.get("validation_status", "unknown")
    rows = result.get("rows") or []
    columns = result.get("columns") or []
    row_count = int(result.get("row_count", 0))
    truncated = bool(result.get("truncated", False))
    db_ms = float(result.get("db_execution_time_ms", 0.0))
    total_ms = float(result.get("total_response_time_ms", 0.0))
    retries = int(result.get("correction_attempts", 0))

    # 1. Status & Answer Section
    if status == "success":
        st.markdown(
            f'<div class="bi-answer-card"><strong>Analytical Insight</strong><br/>{answer}</div>',
            unsafe_allow_html=True,
        )
    elif status == "clarification":
        st.info(f"**Clarification Needed:** {answer}")
    elif status == "security_error":
        st.error(f"**Security Policy Blocked Request:** {answer}")
    elif status == "unsupported":
        st.warning(f"**Unsupported Request:** {answer}")
    else:
        st.error(f"**Execution Error:** {answer}")

    # 2. Execution Metrics Strip
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Validation", validation_status.replace("_", " ").title())
    m2.metric("DB Time", f"{db_ms:.1f} ms")
    m3.metric("Total Time", f"{total_ms:.0f} ms")
    m4.metric("Self-Corrections", f"{retries}")
    m5.metric("Rows Returned", f"{row_count}" + (" (cap)" if truncated else ""))

    if truncated:
        st.warning(
            "Query results were capped at the 500-row safety limit (`MAX_RESULT_ROWS=500`). "
            "Aggregate or filter your question if you need a full summary."
        )

    # 3. Chart + Data Table (always display underlying result table when columns exist)
    if columns:
        df = pd.DataFrame(rows, columns=columns)
        if not df.empty:
            render_visualization(df, result.get("chart_config"), key_prefix=key_prefix)

        table_col, dl_col = st.columns([4, 1])
        with table_col:
            st.subheader("Query Result Table")
        with dl_col:
            csv_bytes = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download CSV",
                data=csv_bytes,
                file_name=f"query_result_{result.get('request_id', 'export')[:8]}.csv",
                mime="text/csv",
                key=f"{key_prefix}_csv_download",
                width="stretch",
            )

        st.dataframe(df, width="stretch", hide_index=True)

    # 4. Expandable Generated SQL
    if generated_sql:
        with st.expander("View Generated PostgreSQL Query", expanded=(status != "success")):
            st.code(generated_sql, language="sql")
