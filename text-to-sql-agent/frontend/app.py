"""Streamlit BI Frontend Entrypoint – Text-to-SQL Data Analyst Agent (v1.0)."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

FRONTEND_DIR = Path(__file__).resolve().parent
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))

from api_client import BackendClientError, fetch_examples, fetch_health, run_query
from components.results import inject_custom_css, render_query_result


def _init_session_state() -> None:
    st.session_state.setdefault("active_result", None)
    st.session_state.setdefault("query_history", [])
    st.session_state.setdefault("question_input", "")
    st.session_state.setdefault("examples_cache", None)


def _execute_and_store(question: str) -> None:
    cleaned = (question or "").strip()
    if not cleaned:
        st.warning("Please enter an analytical question before clicking Analyze.")
        return

    with st.status("Analyzing question and querying PostgreSQL...", expanded=True) as status_box:
        st.write("Sending request to FastAPI + LangGraph agent...")
        try:
            result = run_query(cleaned)
        except BackendClientError as exc:
            status_box.update(label="Backend communication error", state="error")
            st.error(str(exc))
            return

        if result.get("status") == "success":
            status_box.update(label="Analysis complete", state="complete")
        elif result.get("status") == "clarification":
            status_box.update(label="Clarification requested", state="complete")
        else:
            status_box.update(label="Request completed with issues", state="error")

    st.session_state["active_result"] = result
    st.session_state["query_history"].insert(
        0,
        {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "result": result,
        },
    )


def _render_sidebar_status() -> None:
    with st.sidebar:
        st.markdown("### System Status")
        health = fetch_health()
        if health.get("status") == "ok":
            st.success(f"API & DB Online (`{health.get('database_role')}`)")
        else:
            st.error(health.get("message") or "Backend or DB degraded")

        if not health.get("gemini_configured"):
            st.warning("Gemini API key not configured in `.env`.")

        st.markdown("---")
        st.caption("Currency: **INR (₹)** · Schema: **`analytics`**")
        st.caption("Synthetic demonstration dataset (500 customers, 100 products, 2,000 orders, 5,000 items).")


def render_ai_analyst_page() -> None:
    inject_custom_css()
    _init_session_state()

    st.markdown('<span class="bi-badge">Read-Only PostgreSQL · LangGraph · SQLGlot</span>', unsafe_allow_html=True)
    st.title("Text-to-SQL Data Analyst Agent")
    st.caption(
        "Ask plain-English business questions about e-commerce sales, customers, and products. "
        "Queries are validated via SQLGlot and executed safely against PostgreSQL."
    )

    if st.session_state["examples_cache"] is None:
        st.session_state["examples_cache"] = fetch_examples()
    examples = st.session_state["examples_cache"]

    pending_q = st.session_state.pop("pending_example_question", None)
    if pending_q:
        st.session_state["question_input"] = pending_q

    with st.form("analyst_query_form", clear_on_submit=False):
        q_col, btn_col = st.columns([5, 1])
        with q_col:
            question_text = st.text_input(
                "Ask a business question",
                key="question_input",
                placeholder="e.g., Which five products generated the highest revenue?",
                label_visibility="collapsed",
            )
        with btn_col:
            submitted = st.form_submit_button("Analyze", type="primary", width="stretch")

    st.markdown("**Example Questions**")
    cols = st.columns(4)
    for idx, ex in enumerate(examples[:8]):
        with cols[idx % 4]:
            if st.button(ex["question"], key=f"ex_btn_{idx}", width="stretch"):
                st.session_state["pending_example_question"] = ex["question"]
                st.rerun()

    if pending_q:
        _execute_and_store(pending_q)
    elif submitted:
        _execute_and_store(question_text)

    active = st.session_state.get("active_result")
    if active:
        st.markdown("---")
        render_query_result(active, key_prefix=f"active_{active.get('request_id', '0')}")


def main() -> None:
    st.set_page_config(
        page_title="Text-to-SQL Data Analyst Agent",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_session_state()
    _render_sidebar_status()

    pages = st.navigation(
        [
            st.Page(render_ai_analyst_page, title="AI Data Analyst", icon="📊", default=True),
            st.Page("pages/database_explorer.py", title="Database Explorer", icon="🗄️"),
            st.Page("pages/query_history.py", title="Query History", icon="🕘"),
        ]
    )
    pages.run()


if __name__ == "__main__":
    main()
