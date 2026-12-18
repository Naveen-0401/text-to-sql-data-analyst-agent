"""Page 3: Query History – Session-scoped query log with revisit and clear actions."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

FRONTEND_DIR = Path(__file__).resolve().parent.parent
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))

from components.results import inject_custom_css, render_query_result


def render_query_history_page() -> None:
    inject_custom_css()

    h_col, clear_col = st.columns([4, 1])
    with h_col:
        st.title("Session Query History")
        st.caption(
            "Review analytical questions, generated SQL, execution durations, and revisit past results from this session."
        )
    with clear_col:
        if st.button("Clear History", width="stretch"):
            st.session_state["query_history"] = []
            st.session_state.pop("history_selected_idx", None)
            st.rerun()

    history = st.session_state.get("query_history", [])
    if not history:
        st.info("No queries have been executed in this session yet. Ask a question on the AI Data Analyst page.")
        return

    summary_rows = []
    for idx, entry in enumerate(history):
        res = entry["result"]
        summary_rows.append(
            {
                "#": len(history) - idx,
                "Timestamp": entry["timestamp"],
                "Question": res.get("question", ""),
                "Status": res.get("status", "unknown"),
                "Rows": res.get("row_count", 0),
                "Duration (ms)": round(float(res.get("total_response_time_ms", 0.0)), 1),
                "Corrections": int(res.get("correction_attempts", 0)),
            }
        )

    st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)

    st.subheader("Inspect Previous Result")
    options = [
        f"[{entry['timestamp']}] {entry['result'].get('question', '')[:85]}"
        for entry in history
    ]
    selected_idx = st.selectbox(
        "Select a query from this session to view full SQL, chart, and data",
        options=list(range(len(history))),
        format_func=lambda i: options[i],
        key="history_selected_idx",
    )

    selected_entry = history[selected_idx]
    selected_res = selected_entry["result"]
    st.markdown(f"**Question:** {selected_res.get('question')}")
    render_query_result(selected_res, key_prefix=f"hist_{selected_idx}")


if __name__ == "__main__":
    render_query_history_page()
