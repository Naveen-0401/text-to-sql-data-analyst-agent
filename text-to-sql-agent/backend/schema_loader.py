"""Database schema retrieval, caching, and LLM-friendly formatting."""

from __future__ import annotations

import json
import threading
from typing import Dict, List, Optional

from backend.config import BUSINESS_METRICS_PATH, get_settings
from backend.database import get_readonly_connection
from backend.schemas import (
    BusinessMetricRule,
    ColumnMetadata,
    ForeignKeyMetadata,
    RelationshipMetadata,
    SchemaResponse,
    TableMetadata,
)

_cache_lock = threading.Lock()
_schema_cache: Optional[SchemaResponse] = None


def load_business_metrics() -> tuple[List[BusinessMetricRule], str]:
    """Load business metric definitions from database/business_metrics.json."""
    if not BUSINESS_METRICS_PATH.exists():
        return [], "Synthetic E-commerce Sales Analytics demonstration dataset (INR)."

    data = json.loads(BUSINESS_METRICS_PATH.read_text(encoding="utf-8"))
    notice = data.get(
        "dataset_notice",
        "Synthetic E-commerce Sales Analytics demonstration dataset (INR).",
    )
    metrics = [BusinessMetricRule(**m) for m in data.get("metrics", [])]
    return metrics, notice


def _fetch_schema_from_postgres() -> SchemaResponse:
    """Query approved analytics schema metadata from PostgreSQL."""
    settings = get_settings()
    approved_schema = settings.APPROVED_SCHEMA
    approved_tables = list(settings.APPROVED_TABLES)

    columns_query = """
        SELECT
            c.table_name,
            c.column_name,
            c.data_type,
            c.numeric_precision,
            c.numeric_scale,
            c.character_maximum_length,
            c.is_nullable
        FROM information_schema.columns c
        WHERE c.table_schema = %s
          AND c.table_name = ANY(%s)
        ORDER BY c.table_name, c.ordinal_position
    """

    pk_query = """
        SELECT
            tc.table_name,
            kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        WHERE tc.constraint_type = 'PRIMARY KEY'
          AND tc.table_schema = %s
          AND tc.table_name = ANY(%s)
        ORDER BY tc.table_name, kcu.ordinal_position
    """

    fk_query = """
        SELECT
            tc.table_name AS from_table,
            kcu.column_name AS from_column,
            ccu.table_name AS to_table,
            ccu.column_name AS to_column
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
          ON tc.constraint_name = ccu.constraint_name
         AND tc.table_schema = ccu.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = %s
          AND tc.table_name = ANY(%s)
          AND ccu.table_schema = %s
          AND ccu.table_name = ANY(%s)
        ORDER BY tc.table_name, kcu.column_name
    """

    with get_readonly_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(columns_query, (approved_schema, approved_tables))
            col_rows = cur.fetchall()

            cur.execute(pk_query, (approved_schema, approved_tables))
            pk_rows = cur.fetchall()

            cur.execute(
                fk_query,
                (approved_schema, approved_tables, approved_schema, approved_tables),
            )
            fk_rows = cur.fetchall()

    pks_by_table: Dict[str, List[str]] = {t: [] for t in approved_tables}
    for tname, cname in pk_rows:
        pks_by_table.setdefault(tname, []).append(cname)

    fks_by_table: Dict[str, List[ForeignKeyMetadata]] = {t: [] for t in approved_tables}
    fk_lookup: Dict[tuple[str, str], str] = {}
    relationships: List[RelationshipMetadata] = []
    for from_t, from_c, to_t, to_c in fk_rows:
        fks_by_table.setdefault(from_t, []).append(
            ForeignKeyMetadata(
                column_name=from_c,
                referenced_table=to_t,
                referenced_column=to_c,
            )
        )
        fk_lookup[(from_t, from_c)] = f"{approved_schema}.{to_t}.{to_c}"
        relationships.append(
            RelationshipMetadata(
                from_table=from_t,
                from_column=from_c,
                to_table=to_t,
                to_column=to_c,
                relationship_type="many-to-one",
            )
        )

    cols_by_table: Dict[str, List[ColumnMetadata]] = {t: [] for t in approved_tables}
    for tname, cname, dtype, num_prec, num_scale, char_len, is_null in col_rows:
        formatted_type = dtype.upper()
        if dtype == "numeric" and num_prec is not None:
            formatted_type = f"NUMERIC({num_prec},{num_scale or 0})"
        elif dtype == "character varying" and char_len is not None:
            formatted_type = f"VARCHAR({char_len})"

        is_pk = cname in pks_by_table.get(tname, [])
        ref = fk_lookup.get((tname, cname))
        cols_by_table.setdefault(tname, []).append(
            ColumnMetadata(
                name=cname,
                data_type=formatted_type,
                is_nullable=(is_null == "YES"),
                is_primary_key=is_pk,
                is_foreign_key=(ref is not None),
                references=ref,
            )
        )

    tables: List[TableMetadata] = []
    for tname in approved_tables:
        if cols_by_table.get(tname):
            tables.append(
                TableMetadata(
                    schema_name=approved_schema,
                    table_name=tname,
                    columns=cols_by_table[tname],
                    primary_keys=pks_by_table.get(tname, []),
                    foreign_keys=fks_by_table.get(tname, []),
                )
            )

    metrics, notice = load_business_metrics()
    return SchemaResponse(
        schema_name=approved_schema,
        tables=tables,
        relationships=relationships,
        business_metrics=metrics,
        dataset_notice=notice,
        cached=False,
    )


def get_schema(force_refresh: bool = False) -> SchemaResponse:
    """Return cached database schema metadata, refreshing if requested."""
    global _schema_cache
    with _cache_lock:
        if _schema_cache is None or force_refresh:
            fresh = _fetch_schema_from_postgres()
            _schema_cache = fresh
            return fresh.model_copy(update={"cached": False})
        return _schema_cache.model_copy(update={"cached": True})


def refresh_schema() -> SchemaResponse:
    """Manually invalidate and reload the cached schema metadata."""
    return get_schema(force_refresh=True)


def clear_schema_cache() -> None:
    """Clear the in-memory schema cache (primarily for tests)."""
    global _schema_cache
    with _cache_lock:
        _schema_cache = None


def format_schema_for_llm(schema: SchemaResponse) -> str:
    """Create a compact, unambiguous schema description for the LLM prompt."""
    lines: List[str] = [
        f"Database Dialect: PostgreSQL (Schema: {schema.schema_name})",
        f"Dataset Note: {schema.dataset_notice}",
        "",
        "Approved Tables & Columns:",
    ]
    for table in schema.tables:
        lines.append(f"- {table.schema_name}.{table.table_name}:")
        for col in table.columns:
            flags = []
            if col.is_primary_key:
                flags.append("PK")
            if col.is_foreign_key and col.references:
                flags.append(f"FK -> {col.references}")
            if not col.is_nullable:
                flags.append("NOT NULL")
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            lines.append(f"    - {col.name}: {col.data_type}{flag_str}")

    if schema.relationships:
        lines.append("")
        lines.append("Table Relationships:")
        for rel in schema.relationships:
            lines.append(
                f"- {schema.schema_name}.{rel.from_table}.{rel.from_column} "
                f"-> {schema.schema_name}.{rel.to_table}.{rel.to_column} ({rel.relationship_type})"
            )

    lines.append("")
    lines.append("Domain Categorical Values:")
    lines.append(
        "- products.category: 'Electronics', 'Clothing', 'Home Appliances', 'Books', 'Sports', 'Accessories'"
    )
    lines.append("- orders.order_status: 'Completed', 'Pending', 'Cancelled'")
    lines.append(
        "- orders.payment_method: 'UPI', 'Credit Card', 'Debit Card', 'Cash on Delivery'"
    )
    return "\n".join(lines)


def format_business_metrics_for_llm(schema: SchemaResponse) -> str:
    """Format business metric rules cleanly for the LLM prompt."""
    lines: List[str] = ["Business Metric Definitions (MUST follow strictly):"]
    for metric in schema.business_metrics:
        lines.append(f"- {metric.name}: {metric.definition}")
        if metric.sql_rule:
            lines.append(f"  SQL Rule: {metric.sql_rule}")
        if metric.notes:
            lines.append(f"  Note: {metric.notes}")
    return "\n".join(lines)
