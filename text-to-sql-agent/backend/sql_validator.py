"""AST-based SQL security and syntax validation using SQLGlot (PostgreSQL dialect)."""

from __future__ import annotations

from typing import Set

import sqlglot
from sqlglot import exp

from backend.config import get_settings
from backend.schemas import ValidationResult

# Forbidden statement / AST node types (non-exhaustive; root must also be read-only SELECT/SetOp)
FORBIDDEN_EXPRESSION_TYPES = tuple(
    cls
    for cls in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Command", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "Copy", None),
        getattr(exp, "Merge", None),
        getattr(exp, "Lock", None),
        getattr(exp, "Into", None),
        getattr(exp, "Set", None),
        getattr(exp, "Use", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
    )
    if cls is not None
)

# Explicit allowlist of safe analytical SQL function names (sqlglot node.sql_name().upper())
ALLOWED_SQL_FUNCTIONS: Set[str] = {
    # Aggregates
    "COUNT",
    "COUNT_IF",
    "SUM",
    "AVG",
    "MIN",
    "MAX",
    "STDDEV",
    "STDDEV_POP",
    "STDDEV_SAMP",
    "VARIANCE",
    "VAR_POP",
    "VAR_SAMP",
    "GROUP_CONCAT",
    "ARRAY_AGG",
    "BOOL_AND",
    "BOOL_OR",
    # Window functions
    "ROW_NUMBER",
    "RANK",
    "DENSE_RANK",
    "NTILE",
    "LAG",
    "LEAD",
    "FIRST_VALUE",
    "LAST_VALUE",
    "PERCENT_RANK",
    "CUME_DIST",
    # Date & time
    "CURRENT_DATE",
    "CURRENT_TIMESTAMP",
    "EXTRACT",
    "TIMESTAMP_TRUNC",
    "DATE_TRUNC",
    "DATE_ADD",
    "DATE_SUB",
    "DATE_DIFF",
    "TIME_TO_STR",
    "STR_TO_DATE",
    "STR_TO_TIME",
    "INTERVAL",
    # Math
    "ABS",
    "CEIL",
    "FLOOR",
    "ROUND",
    "MOD",
    "POWER",
    "SQRT",
    "LN",
    "LOG",
    "EXP",
    "SIGN",
    "GREATEST",
    "LEAST",
    # String
    "LOWER",
    "UPPER",
    "TRIM",
    "LENGTH",
    "SUBSTRING",
    "CONCAT",
    "CONCAT_WS",
    "REPLACE",
    "SPLIT_PART",
    "LEFT",
    "RIGHT",
    "STARTS_WITH",
    # Null / Conditional / Type
    "COALESCE",
    "NULLIF",
    "CAST",
    "IF",
    "CASE",
}

# Explicit allowlist for PostgreSQL functions parsed by SQLGlot as exp.Anonymous
ALLOWED_ANONYMOUS_FUNCTIONS: Set[str] = {
    "date_part",
    "age",
    "trunc",
    "make_date",
    "btrim",
    "ltrim",
    "rtrim",
    "initcap",
    "to_date",
    "to_number",
    "left",
    "right",
    "split_part",
    "strpos",
    "string_agg",
    "regexp_replace",
    "width_bucket",
    "generate_series",
}

ALLOWED_ROOT_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)


def _security_error(code: str, message: str) -> ValidationResult:
    return ValidationResult(
        is_valid=False,
        validated_sql=None,
        error_code=code,
        error_message=message,
        limit_applied=False,
        security_violation=True,
    )


def _syntax_error(code: str, message: str) -> ValidationResult:
    return ValidationResult(
        is_valid=False,
        validated_sql=None,
        error_code=code,
        error_message=message,
        limit_applied=False,
        security_violation=False,
    )


def validate_sql(
    raw_sql: str,
    max_rows: int | None = None,
    approved_schema: str | None = None,
    approved_tables: tuple[str, ...] | None = None,
) -> ValidationResult:
    """
    Parse and validate SQL against strict PostgreSQL read-only security rules.

    Validates the entire AST (including CTEs and subqueries) and enforces
    a maximum outer LIMIT without altering inner aggregation semantics.
    """
    settings = get_settings()
    effective_max_rows = max_rows or settings.MAX_RESULT_ROWS
    schema_name = (approved_schema or settings.APPROVED_SCHEMA).lower()
    allowed_tables = {t.lower() for t in (approved_tables or settings.APPROVED_TABLES)}

    if not raw_sql or not raw_sql.strip():
        return _syntax_error("EMPTY_SQL", "Generated SQL query is empty.")

    cleaned_sql = raw_sql.strip()
    # Strip markdown code fences defensively if present
    if cleaned_sql.startswith("```"):
        lines = [
            line
            for line in cleaned_sql.splitlines()
            if not line.strip().startswith("```")
        ]
        cleaned_sql = "\n".join(lines).strip()

    try:
        parsed_statements = sqlglot.parse(cleaned_sql, read="postgres")
    except sqlglot.errors.ParseError as exc:
        return _syntax_error("SQL_PARSE_ERROR", f"SQL syntax error: {exc}")
    except Exception as exc:
        return _syntax_error("SQL_PARSE_ERROR", f"Could not parse SQL: {exc}")

    statements = [stmt for stmt in parsed_statements if stmt is not None]
    if len(statements) == 0:
        return _syntax_error("EMPTY_SQL", "No SQL statement found.")
    if len(statements) > 1:
        return _security_error(
            "MULTIPLE_STATEMENTS",
            "Multiple SQL statements are prohibited for security reasons.",
        )

    root = statements[0]

    # Root must be a read-only query (SELECT or set operation)
    if not isinstance(root, ALLOWED_ROOT_TYPES):
        return _security_error(
            "FORBIDDEN_STATEMENT",
            f"Only read-only SELECT queries are permitted (got {type(root).__name__}).",
        )

    # Collect all CTE names so CTE references are not flagged as unapproved tables
    cte_names: Set[str] = set()
    for cte_node in root.find_all(exp.CTE):
        alias = cte_node.alias_or_name
        if alias:
            cte_names.add(alias.lower())

        # Data-modifying CTE guard
        if not isinstance(cte_node.this, ALLOWED_ROOT_TYPES):
            return _security_error(
                "DATA_MODIFYING_CTE",
                "Data-modifying CTEs are strictly prohibited.",
            )

    # Walk the entire AST conservatively
    for node in root.walk():
        if isinstance(node, FORBIDDEN_EXPRESSION_TYPES):
            return _security_error(
                "FORBIDDEN_CONSTRUCT",
                f"Prohibited SQL operation or clause detected: {type(node).__name__}.",
            )

        if isinstance(node, exp.Select):
            if node.args.get("into") is not None:
                return _security_error(
                    "FORBIDDEN_SELECT_INTO",
                    "SELECT INTO is not permitted.",
                )
            if node.args.get("locks"):
                return _security_error(
                    "FORBIDDEN_LOCKING_CLAUSE",
                    "Row-locking clauses (FOR UPDATE / FOR SHARE) are not permitted.",
                )

        elif isinstance(node, exp.Table):
            catalog = (node.catalog or "").strip()
            db_schema = (node.db or "").strip().lower()
            table_name = (node.name or "").strip().lower()

            if catalog:
                return _security_error(
                    "UNAPPROVED_CATALOG",
                    f"Cross-database catalog access '{catalog}' is prohibited.",
                )

            if not table_name:
                return _syntax_error("INVALID_TABLE", "Encountered empty table reference.")

            # Allow CTE references when unqualified
            if db_schema == "" and table_name in cte_names:
                continue

            if db_schema not in ("", schema_name):
                return _security_error(
                    "UNAPPROVED_SCHEMA",
                    f"Access to schema '{db_schema}' is prohibited. Only '{schema_name}' is allowed.",
                )

            if table_name not in allowed_tables:
                return _security_error(
                    "UNAPPROVED_TABLE",
                    f"Access to table '{table_name}' is prohibited or table does not exist in approved schema.",
                )

        elif isinstance(node, exp.Anonymous):
            func_name = (node.name or "").strip().lower()
            if func_name not in ALLOWED_ANONYMOUS_FUNCTIONS:
                return _security_error(
                    "DISALLOWED_FUNCTION",
                    f"Function '{func_name}' is not in the approved analytical function allowlist.",
                )

        elif isinstance(node, exp.Func) and not isinstance(node, exp.Connector):
            sql_name = node.sql_name().upper()
            if sql_name not in ALLOWED_SQL_FUNCTIONS:
                return _security_error(
                    "DISALLOWED_FUNCTION",
                    f"Function '{sql_name}' is not in the approved analytical function allowlist.",
                )

    # Enforce outer row limit without changing inner aggregation semantics
    limit_applied = False
    existing_limit = root.args.get("limit")

    if existing_limit is None:
        root = root.limit(effective_max_rows)
        limit_applied = True
    else:
        limit_expr = existing_limit.expression
        if (
            isinstance(limit_expr, exp.Literal)
            and not limit_expr.is_string
            and limit_expr.this is not None
        ):
            try:
                requested_limit = int(limit_expr.this)
                if requested_limit <= 0 or requested_limit > effective_max_rows:
                    root = root.limit(effective_max_rows)
                    limit_applied = True
            except ValueError:
                root = root.limit(effective_max_rows)
                limit_applied = True
        else:
            # e.g., LIMIT ALL or non-literal expression
            root = root.limit(effective_max_rows)
            limit_applied = True

    validated_sql = root.sql(dialect="postgres")
    return ValidationResult(
        is_valid=True,
        validated_sql=validated_sql,
        error_code=None,
        error_message=None,
        limit_applied=limit_applied,
        security_violation=False,
    )
