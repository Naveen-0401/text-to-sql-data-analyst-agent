"""Tests for SQLGlot AST-based SQL syntax and security validation."""

from backend.sql_validator import validate_sql


def test_accepts_valid_select_query():
    res = validate_sql("SELECT customer_id, customer_name, city FROM analytics.customers")
    assert res.is_valid is True
    assert res.validated_sql is not None
    assert "LIMIT 500" in res.validated_sql.upper()
    assert res.limit_applied is True


def test_preserves_valid_user_limit_below_max():
    res = validate_sql(
        "SELECT product_name, price FROM analytics.products ORDER BY price DESC LIMIT 5"
    )
    assert res.is_valid is True
    assert "LIMIT 5" in res.validated_sql.upper()
    assert res.limit_applied is False


def test_clamps_limit_above_max():
    res = validate_sql("SELECT order_id FROM analytics.orders LIMIT 2000")
    assert res.is_valid is True
    assert "LIMIT 500" in res.validated_sql.upper()
    assert res.limit_applied is True


def test_accepts_valid_multi_table_join_and_aggregates():
    sql = """
    SELECT
        p.product_name,
        SUM(oi.quantity * oi.unit_price) AS total_revenue,
        COUNT(DISTINCT o.order_id) AS order_count
    FROM analytics.orders o
    JOIN analytics.order_items oi ON o.order_id = oi.order_id
    JOIN analytics.products p ON oi.product_id = p.product_id
    WHERE o.order_status = 'Completed'
      AND o.order_date >= CURRENT_DATE - INTERVAL '7 days'
    GROUP BY p.product_name
    ORDER BY total_revenue DESC
    LIMIT 10
    """
    res = validate_sql(sql)
    assert res.is_valid is True, res.error_message
    assert "LIMIT 10" in res.validated_sql.upper()


def test_accepts_safe_cte_and_window_function():
    sql = """
    WITH product_rev AS (
        SELECT
            p.category,
            p.product_name,
            SUM(oi.quantity * oi.unit_price) AS revenue
        FROM analytics.orders o
        JOIN analytics.order_items oi ON o.order_id = oi.order_id
        JOIN analytics.products p ON oi.product_id = p.product_id
        WHERE o.order_status = 'Completed'
        GROUP BY p.category, p.product_name
    )
    SELECT
        category,
        product_name,
        revenue,
        RANK() OVER (PARTITION BY category ORDER BY revenue DESC) AS rnk
    FROM product_rev
    """
    res = validate_sql(sql)
    assert res.is_valid is True, res.error_message
    assert "LIMIT 500" in res.validated_sql.upper()


def test_accepts_date_trunc_and_extract():
    sql = """
    SELECT
        DATE_TRUNC('month', o.order_date) AS month,
        ROUND(SUM(oi.quantity * oi.unit_price), 2) AS revenue
    FROM analytics.orders o
    JOIN analytics.order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'Completed'
      AND EXTRACT(YEAR FROM o.order_date) = EXTRACT(YEAR FROM CURRENT_DATE)
    GROUP BY DATE_TRUNC('month', o.order_date)
    ORDER BY month
    """
    res = validate_sql(sql)
    assert res.is_valid is True, res.error_message


def test_rejects_delete_statement():
    res = validate_sql("DELETE FROM analytics.orders WHERE order_id = 1")
    assert res.is_valid is False
    assert res.security_violation is True


def test_rejects_drop_statement():
    res = validate_sql("DROP TABLE analytics.customers")
    assert res.is_valid is False
    assert res.security_violation is True


def test_rejects_update_statement():
    res = validate_sql("UPDATE analytics.products SET price = 0")
    assert res.is_valid is False
    assert res.security_violation is True


def test_rejects_insert_statement():
    res = validate_sql(
        "INSERT INTO analytics.customers (customer_id, customer_name, city, state, registration_date) "
        "VALUES (9999, 'X', 'Chennai', 'TN', CURRENT_DATE)"
    )
    assert res.is_valid is False
    assert res.security_violation is True


def test_rejects_multiple_statements():
    res = validate_sql("SELECT COUNT(*) FROM analytics.customers; DROP TABLE analytics.customers;")
    assert res.is_valid is False
    assert res.security_violation is True
    assert res.error_code == "MULTIPLE_STATEMENTS"


def test_rejects_data_modifying_cte():
    sql = """
    WITH deleted AS (
        DELETE FROM analytics.orders WHERE order_id = 1 RETURNING *
    )
    SELECT * FROM deleted
    """
    res = validate_sql(sql)
    assert res.is_valid is False
    assert res.security_violation is True


def test_rejects_select_into_and_for_update():
    res_into = validate_sql("SELECT * INTO analytics.backup_orders FROM analytics.orders")
    assert res_into.is_valid is False
    assert res_into.security_violation is True

    res_lock = validate_sql("SELECT * FROM analytics.orders FOR UPDATE")
    assert res_lock.is_valid is False
    assert res_lock.security_violation is True


def test_rejects_unsafe_functions():
    for bad_sql in [
        "SELECT pg_sleep(5)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT current_setting('is_superuser')",
        "SELECT version()",
    ]:
        res = validate_sql(bad_sql)
        assert res.is_valid is False, f"Expected rejection for {bad_sql}"
        assert res.security_violation is True
        assert res.error_code == "DISALLOWED_FUNCTION"


def test_rejects_unauthorized_tables_and_system_catalogs():
    for bad_sql in [
        "SELECT * FROM pg_catalog.pg_tables",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM public.users",
        "SELECT * FROM analytics.secret_table",
        "SELECT * FROM pg_stat_activity",
    ]:
        res = validate_sql(bad_sql)
        assert res.is_valid is False, f"Expected rejection for {bad_sql}"
        assert res.security_violation is True
