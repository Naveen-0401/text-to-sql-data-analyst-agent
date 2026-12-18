"""Database security, schema loader, and read-only execution tests."""

import pytest

from backend.database import check_database_health, get_readonly_connection
from backend.schema_loader import clear_schema_cache, format_schema_for_llm, get_schema, refresh_schema
from backend.sql_executor import execute_validated_sql
from backend.sql_validator import validate_sql


def _db_available() -> bool:
    health = check_database_health()
    return bool(health.get("connected") and health.get("schema_ready"))


pytestmark = pytest.mark.skipif(
    not _db_available(),
    reason="PostgreSQL analytics database is not available.",
)


def test_readonly_account_executes_approved_select():
    val = validate_sql(
        "SELECT COUNT(*) AS customer_count FROM analytics.customers"
    )
    assert val.is_valid is True
    res = execute_validated_sql(val.validated_sql, limit_applied_by_validator=val.limit_applied)
    assert res.success is True
    assert res.row_count == 1
    assert res.rows[0]["customer_count"] == 500


def test_readonly_account_cannot_modify_data():
    # Bypassing SQLGlot intentionally to verify PostgreSQL role defense in depth
    res = execute_validated_sql("DELETE FROM analytics.customers WHERE customer_id = 1")
    assert res.success is False
    assert res.security_violation is True
    assert res.retryable is False


def test_readonly_account_cannot_create_table():
    res = execute_validated_sql("CREATE TABLE analytics.hack_test (id INT)")
    assert res.success is False
    assert res.security_violation is True


def test_unauthorized_schema_access_blocked():
    # Attempting direct access to pg_authid (superuser-only catalog) via analyst_reader
    res = execute_validated_sql("SELECT rolname FROM pg_authid LIMIT 1")
    assert res.success is False
    assert res.security_violation is True


def test_query_timeout_enforced():
    # pg_sleep(6) exceeds the 5s statement_timeout (bypassing SQLGlot to test PostgreSQL timeout)
    res = execute_validated_sql("SELECT pg_sleep(6)")
    assert res.success is False
    assert res.error_code == "QueryCanceled"
    assert res.retryable is False


def test_failed_transaction_is_rolled_back_and_pool_recovers():
    # Trigger a SQL error, then confirm subsequent query on pooled connection succeeds cleanly
    bad_res = execute_validated_sql("SELECT nonexistent_col FROM analytics.customers LIMIT 1")
    assert bad_res.success is False
    assert bad_res.retryable is True
    assert bad_res.error_code == "UndefinedColumn"

    good_res = execute_validated_sql("SELECT COUNT(*) AS cnt FROM analytics.orders LIMIT 1")
    assert good_res.success is True
    assert good_res.rows[0]["cnt"] == 2000


def test_row_limit_truncation_status():
    val = validate_sql("SELECT order_id FROM analytics.orders ORDER BY order_id")
    assert val.is_valid is True
    assert val.limit_applied is True
    res = execute_validated_sql(val.validated_sql, limit_applied_by_validator=val.limit_applied)
    assert res.success is True
    assert res.row_count == 500
    assert res.truncated is True


def test_schema_loader_caching_and_manual_refresh():
    clear_schema_cache()
    first = get_schema()
    assert first.cached is False
    assert len(first.tables) == 4
    assert {t.table_name for t in first.tables} == {
        "customers",
        "products",
        "orders",
        "order_items",
    }

    second = get_schema()
    assert second.cached is True

    refreshed = refresh_schema()
    assert refreshed.cached is False

    llm_text = format_schema_for_llm(refreshed)
    assert "analytics.orders" in llm_text
    assert "analytics.order_items" in llm_text
    assert "password" not in llm_text.lower()
