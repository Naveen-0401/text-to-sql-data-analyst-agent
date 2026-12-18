"""Page 2: Database Explorer – Schema, relationships, business rules, and ER diagram."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

FRONTEND_DIR = Path(__file__).resolve().parent.parent
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))

from api_client import BackendClientError, fetch_health, fetch_schema
from components.results import inject_custom_css


def _render_er_diagram_svg() -> str:
    """Clean, dependency-free SVG Entity Relationship Diagram for the analytics schema."""
    return """
    <div style="background:#131C2E;border:1px solid #1E293B;border-radius:10px;padding:16px;overflow-x:auto;">
      <svg viewBox="0 0 920 340" width="100%" height="320" xmlns="http://www.w3.org/2000/svg" style="font-family:Inter,Segoe UI,sans-serif;">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#14B8A6"/>
          </marker>
        </defs>

        <!-- customers -->
        <rect x="20" y="30" width="210" height="175" rx="8" fill="#0B1220" stroke="#3B82F6" stroke-width="1.6"/>
        <rect x="20" y="30" width="210" height="32" rx="8" fill="#1E3A5F"/>
        <text x="34" y="51" fill="#F8FAFC" font-size="13" font-weight="700">analytics.customers</text>
        <text x="34" y="82" fill="#2DD4BF" font-size="12">PK  customer_id (INTEGER)</text>
        <text x="34" y="106" fill="#CBD5E1" font-size="12">    customer_name (VARCHAR)</text>
        <text x="34" y="130" fill="#CBD5E1" font-size="12">    city (VARCHAR)</text>
        <text x="34" y="154" fill="#CBD5E1" font-size="12">    state (VARCHAR)</text>
        <text x="34" y="178" fill="#CBD5E1" font-size="12">    registration_date (DATE)</text>

        <!-- orders -->
        <rect x="335" y="30" width="225" height="175" rx="8" fill="#0B1220" stroke="#3B82F6" stroke-width="1.6"/>
        <rect x="335" y="30" width="225" height="32" rx="8" fill="#1E3A5F"/>
        <text x="349" y="51" fill="#F8FAFC" font-size="13" font-weight="700">analytics.orders</text>
        <text x="349" y="82" fill="#2DD4BF" font-size="12">PK  order_id (INTEGER)</text>
        <text x="349" y="106" fill="#60A5FA" font-size="12">FK  customer_id (INTEGER)</text>
        <text x="349" y="130" fill="#CBD5E1" font-size="12">    order_date (DATE)</text>
        <text x="349" y="154" fill="#CBD5E1" font-size="12">    order_status (VARCHAR)</text>
        <text x="349" y="178" fill="#CBD5E1" font-size="12">    payment_method (VARCHAR)</text>

        <!-- order_items -->
        <rect x="670" y="30" width="230" height="175" rx="8" fill="#0B1220" stroke="#14B8A6" stroke-width="1.6"/>
        <rect x="670" y="30" width="230" height="32" rx="8" fill="#134E4A"/>
        <text x="684" y="51" fill="#F8FAFC" font-size="13" font-weight="700">analytics.order_items</text>
        <text x="684" y="82" fill="#2DD4BF" font-size="12">PK  item_id (INTEGER)</text>
        <text x="684" y="106" fill="#60A5FA" font-size="12">FK  order_id (INTEGER)</text>
        <text x="684" y="130" fill="#60A5FA" font-size="12">FK  product_id (INTEGER)</text>
        <text x="684" y="154" fill="#CBD5E1" font-size="12">    quantity (INTEGER)</text>
        <text x="684" y="178" fill="#CBD5E1" font-size="12">    unit_price (NUMERIC 12,2)</text>

        <!-- products -->
        <rect x="335" y="235" width="225" height="90" rx="8" fill="#0B1220" stroke="#3B82F6" stroke-width="1.6"/>
        <rect x="335" y="235" width="225" height="28" rx="8" fill="#1E3A5F"/>
        <text x="349" y="254" fill="#F8FAFC" font-size="13" font-weight="700">analytics.products</text>
        <text x="349" y="279" fill="#2DD4BF" font-size="12">PK  product_id (INTEGER)</text>
        <text x="349" y="299" fill="#CBD5E1" font-size="11">product_name, category, price, stock_quantity</text>

        <!-- Connectors -->
        <line x1="230" y1="102" x2="333" y2="102" stroke="#14B8A6" stroke-width="2" marker-end="url(#arrow)"/>
        <text x="260" y="94" fill="#94A3B8" font-size="11">1 : N</text>

        <line x1="560" y1="102" x2="668" y2="102" stroke="#14B8A6" stroke-width="2" marker-end="url(#arrow)"/>
        <text x="593" y="94" fill="#94A3B8" font-size="11">1 : N</text>

        <path d="M 560 280 L 620 280 L 620 126 L 668 126" fill="none" stroke="#14B8A6" stroke-width="2" marker-end="url(#arrow)"/>
        <text x="572" y="272" fill="#94A3B8" font-size="11">1 : N</text>
      </svg>
    </div>
    """


def render_database_explorer_page() -> None:
    inject_custom_css()

    header_col, refresh_col = st.columns([4, 1])
    with header_col:
        st.title("Database Explorer")
        st.caption("Inspect approved PostgreSQL analytics tables, relationships, and business metric rules.")
    with refresh_col:
        force_refresh = st.button("Refresh Schema", width="stretch")

    health = fetch_health()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Backend Status", "Online" if health.get("status") == "ok" else "Degraded")
    c2.metric("PostgreSQL", "Connected" if health.get("database_connected") else "Disconnected")
    c3.metric("Active Role", health.get("database_role") or "N/A")
    c4.metric("Schema Ready", "Yes" if health.get("schema_ready") else "No")

    try:
        schema = fetch_schema(refresh=force_refresh)
    except BackendClientError as exc:
        st.error(str(exc))
        return

    st.info(f"**Dataset Notice:** {schema.get('dataset_notice')}")

    st.subheader("Entity Relationship Diagram (`analytics` schema)")
    st.markdown(_render_er_diagram_svg(), unsafe_allow_html=True)

    st.subheader("Approved Tables & Columns")
    tables = schema.get("tables") or []
    for table in tables:
        tname = f"{table['schema_name']}.{table['table_name']}"
        with st.expander(f"Table: {tname} ({len(table['columns'])} columns)", expanded=True):
            col_df = pd.DataFrame(
                [
                    {
                        "Column": col["name"],
                        "Data Type": col["data_type"],
                        "Nullable": "YES" if col["is_nullable"] else "NO",
                        "Key": "PK" if col["is_primary_key"] else ("FK" if col["is_foreign_key"] else ""),
                        "References": col.get("references") or "—",
                    }
                    for col in table["columns"]
                ]
            )
            st.dataframe(col_df, width="stretch", hide_index=True)

    col_rel, col_metrics = st.columns([1, 1.3])
    with col_rel:
        st.subheader("Table Relationships")
        rels = schema.get("relationships") or []
        if rels:
            rel_df = pd.DataFrame(
                [
                    {
                        "From": f"{r['from_table']}.{r['from_column']}",
                        "To": f"{r['to_table']}.{r['to_column']}",
                        "Cardinality": r["relationship_type"],
                    }
                    for r in rels
                ]
            )
            st.dataframe(rel_df, width="stretch", hide_index=True)

    with col_metrics:
        st.subheader("Business Metric Definitions")
        for m in schema.get("business_metrics") or []:
            with st.container(border=True):
                st.markdown(f"**{m['name']}** — {m['definition']}")
                if m.get("sql_rule"):
                    st.code(m["sql_rule"], language="sql")
                if m.get("notes"):
                    st.caption(m["notes"])


if __name__ == "__main__":
    render_database_explorer_page()
