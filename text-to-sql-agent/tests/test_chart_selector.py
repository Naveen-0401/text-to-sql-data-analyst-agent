"""Unit tests for deterministic Plotly chart selection."""

from backend.schemas import ExecutionResult
from backend.services.chart_selector import select_chart


def test_selects_bar_chart_for_categorical_data():
    res = ExecutionResult(
        success=True,
        columns=["category", "total_revenue"],
        column_types={"category": "string", "total_revenue": "number"},
        rows=[
            {"category": "Electronics", "total_revenue": 1200000.0},
            {"category": "Clothing", "total_revenue": 450000.0},
            {"category": "Books", "total_revenue": 150000.0},
        ],
        row_count=3,
    )
    chart = select_chart(res, question="Show revenue by category")
    assert chart.chart_type == "bar"
    assert chart.x_column == "category"
    assert chart.y_column == "total_revenue"
    assert "table" in chart.available_types


def test_selects_pie_chart_for_part_to_whole_distribution():
    res = ExecutionResult(
        success=True,
        columns=["payment_method", "order_count"],
        column_types={"payment_method": "string", "order_count": "number"},
        rows=[
            {"payment_method": "UPI", "order_count": 900},
            {"payment_method": "Credit Card", "order_count": 480},
            {"payment_method": "Debit Card", "order_count": 360},
            {"payment_method": "Cash on Delivery", "order_count": 260},
        ],
        row_count=4,
    )
    chart = select_chart(res, question="Show payment method distribution")
    assert chart.chart_type == "pie"
    assert "bar" in chart.available_types


def test_selects_line_chart_for_time_series_data():
    res = ExecutionResult(
        success=True,
        columns=["order_month", "monthly_revenue"],
        column_types={"order_month": "date", "monthly_revenue": "number"},
        rows=[
            {"order_month": "2026-01-01", "monthly_revenue": 500000.0},
            {"order_month": "2026-02-01", "monthly_revenue": 620000.0},
            {"order_month": "2026-03-01", "monthly_revenue": 580000.0},
        ],
        row_count=3,
    )
    chart = select_chart(res, question="Show monthly revenue trends")
    assert chart.chart_type == "line"
    assert chart.x_column == "order_month"
    assert chart.y_column == "monthly_revenue"


def test_selects_line_chart_for_formatted_month_strings():
    res = ExecutionResult(
        success=True,
        columns=["month", "revenue"],
        column_types={"month": "string", "revenue": "number"},
        rows=[
            {"month": "2026-01", "revenue": 410000.0},
            {"month": "2026-02", "revenue": 495000.0},
        ],
        row_count=2,
    )
    chart = select_chart(res, question="Monthly sales trends")
    assert chart.chart_type == "line"


def test_selects_kpi_for_single_value():
    res = ExecutionResult(
        success=True,
        columns=["total_revenue"],
        column_types={"total_revenue": "number"},
        rows=[{"total_revenue": 88868894.61}],
        row_count=1,
    )
    chart = select_chart(res, question="What is the total revenue?")
    assert chart.chart_type == "kpi"
    assert chart.value_column == "total_revenue"


def test_selects_scatter_for_two_numeric_metrics():
    res = ExecutionResult(
        success=True,
        columns=["price", "stock_quantity"],
        column_types={"price": "number", "stock_quantity": "number"},
        rows=[
            {"price": 1500.0, "stock_quantity": 40},
            {"price": 4500.0, "stock_quantity": 25},
            {"price": 12000.0, "stock_quantity": 10},
        ],
        row_count=3,
    )
    chart = select_chart(res, question="Compare price and stock quantity")
    assert chart.chart_type == "scatter"


def test_selects_table_for_detailed_records_and_empty_results():
    detailed = ExecutionResult(
        success=True,
        columns=["customer_id", "customer_name", "city", "state", "registration_date", "status", "extra"],
        column_types={
            "customer_id": "number",
            "customer_name": "string",
            "city": "string",
            "state": "string",
            "registration_date": "date",
            "status": "string",
            "extra": "string",
        },
        rows=[
            {
                "customer_id": 1,
                "customer_name": "Aarav Sharma",
                "city": "Chennai",
                "state": "Tamil Nadu",
                "registration_date": "2025-05-01",
                "status": "Active",
                "extra": "x",
            },
            {
                "customer_id": 2,
                "customer_name": "Priya Nair",
                "city": "Kochi",
                "state": "Kerala",
                "registration_date": "2025-06-01",
                "status": "Active",
                "extra": "y",
            },
        ],
        row_count=2,
    )
    assert select_chart(detailed).chart_type == "table"

    empty = ExecutionResult(
        success=True,
        columns=["product_name", "revenue"],
        column_types={"product_name": "string", "revenue": "number"},
        rows=[],
        row_count=0,
    )
    empty_chart = select_chart(empty)
    assert empty_chart.chart_type == "table"
    assert empty_chart.available_types == ["table"]
