"""Interactive Plotly visualization rendering for Streamlit."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import plotly.express as px
import streamlit as st

COLOR_PALETTE = ["#3B82F6", "#14B8A6", "#60A5FA", "#2DD4BF", "#818CF8", "#38BDF8"]

_CURRENCY_HINTS = ("revenue", "price", "sales", "spend", "spending", "amount", "value", "aov")


def _format_kpi_value(col_name: str, value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        lower = col_name.lower()
        is_money = any(h in lower for h in _CURRENCY_HINTS) and "count" not in lower
        if is_money:
            return f"₹{value:,.2f}"
        if isinstance(value, int) or float(value).is_integer():
            return f"{int(value):,}"
        return f"{value:,.2f}"
    return str(value)


def _apply_bi_layout(fig, title: str):
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color="#E2E8F0"), x=0.01),
        paper_bgcolor="#131C2E",
        plot_bgcolor="#131C2E",
        font=dict(color="#CBD5E1", size=12),
        margin=dict(l=24, r=24, t=52, b=36),
        legend=dict(
            bgcolor="rgba(19, 28, 46, 0.8)",
            bordercolor="#1E293B",
            borderwidth=1,
        ),
        xaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
        yaxis=dict(gridcolor="#1E293B", zerolinecolor="#1E293B"),
    )
    return fig


def render_visualization(
    df: pd.DataFrame,
    chart_config: Dict[str, Any] | None,
    key_prefix: str = "main",
) -> None:
    """Render KPI card or interactive Plotly chart with user-selectable chart type switcher."""
    if df.empty or not chart_config:
        return

    recommended_type = chart_config.get("chart_type", "table")
    available_types: List[str] = chart_config.get("available_types") or [recommended_type]
    if "table" not in available_types:
        available_types.append("table")

    title = chart_config.get("title") or "Analytical Visualization"
    x_col = chart_config.get("x_column")
    y_col = chart_config.get("y_column")
    color_col = chart_config.get("color_column")
    value_col = chart_config.get("value_column")
    label_col = chart_config.get("label_column")

    # Let users switch between compatible chart types cleanly
    selected_type = recommended_type
    if len(available_types) > 1:
        labels = {
            "bar": "Bar Chart",
            "line": "Line Chart",
            "pie": "Donut Chart",
            "scatter": "Scatter Plot",
            "kpi": "KPI Card",
            "table": "Table Only",
        }
        col_left, col_right = st.columns([3, 1])
        with col_left:
            st.subheader("Visualization")
        with col_right:
            selected_type = st.selectbox(
                "Chart Type",
                options=available_types,
                index=available_types.index(recommended_type)
                if recommended_type in available_types
                else 0,
                format_func=lambda t: labels.get(t, t.title()),
                key=f"{key_prefix}_chart_type_select",
                label_visibility="collapsed",
            )
    else:
        if recommended_type == "table":
            return
        st.subheader("Visualization")

    if selected_type == "table":
        st.caption("Showing tabular view below.")
        return

    if selected_type == "kpi" and value_col and value_col in df.columns:
        raw_val = df.iloc[0][value_col]
        display_label = (label_col or value_col).replace("_", " ").title()
        formatted = _format_kpi_value(value_col, raw_val)
        st.markdown(
            f"""
            <div class="bi-kpi-card">
                <div class="bi-kpi-label">{display_label}</div>
                <div class="bi-kpi-value">{formatted}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    if not x_col or not y_col or x_col not in df.columns or y_col not in df.columns:
        return

    if selected_type == "bar":
        fig = px.bar(
            df,
            x=x_col,
            y=y_col,
            color=color_col if color_col and color_col in df.columns else None,
            color_discrete_sequence=COLOR_PALETTE,
            text_auto=".2s",
        )
        fig.update_traces(marker_line_width=0)
        st.plotly_chart(_apply_bi_layout(fig, title), width="stretch")

    elif selected_type == "line":
        plot_df = df.sort_values(by=x_col)
        fig = px.line(
            plot_df,
            x=x_col,
            y=y_col,
            color=color_col if color_col and color_col in df.columns else None,
            markers=True,
            color_discrete_sequence=COLOR_PALETTE,
        )
        fig.update_traces(line=dict(width=2.5), marker=dict(size=7))
        st.plotly_chart(_apply_bi_layout(fig, title), width="stretch")

    elif selected_type == "pie":
        fig = px.pie(
            df,
            names=x_col,
            values=y_col,
            hole=0.45,
            color_discrete_sequence=COLOR_PALETTE,
        )
        fig.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(_apply_bi_layout(fig, title), width="stretch")

    elif selected_type == "scatter":
        fig = px.scatter(
            df,
            x=x_col,
            y=y_col,
            color=color_col if color_col and color_col in df.columns else None,
            color_discrete_sequence=COLOR_PALETTE,
        )
        fig.update_traces(marker=dict(size=10, opacity=0.85))
        st.plotly_chart(_apply_bi_layout(fig, title), width="stretch")
