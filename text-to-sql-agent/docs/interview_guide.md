# Technical Interview Guide – Text-to-SQL Data Analyst Agent

This guide explains every architectural decision, safety mechanism, and design pattern in simple, interview-ready terms.

---

### 1. What does Text-to-SQL mean?
Text-to-SQL translates a plain-English analytical question (like *"Which five products generated the highest revenue?"*) into an executable SQL query for a relational database, runs it safely, and returns verified numbers, tables, and charts.

### 2. Why was PostgreSQL selected?
PostgreSQL is an open-source, enterprise-grade relational database with:
- Exact fixed-precision `NUMERIC(12,2)` arithmetic for money (INR) without floating-point rounding errors.
- Rich analytical SQL (`DATE_TRUNC`, `EXTRACT`, CTEs, window functions like `RANK() OVER (...)`).
- Fine-grained role security (`NOINHERIT`, schema-level permissions, `default_transaction_read_only`, and server-enforced `statement_timeout`).

### 3. How does schema-aware prompting work?
Before calling Gemini, `backend/schema_loader.py` queries PostgreSQL `information_schema` for **only** the four approved `analytics` tables (`customers`, `products`, `orders`, `order_items`), along with primary keys, foreign keys, categorical domain values, and business metric rules from `database/business_metrics.json`. That compact text is injected into the prompt so Gemini generates accurate table/column names and JOINs without guessing. The schema metadata is cached in memory and can be manually refreshed (`GET /api/schema?refresh=true`).

### 4. Why is LangGraph used instead of plain function calls?
Text-to-SQL is not a straight line—it requires **stateful branching and cyclic retries**. LangGraph's `StateGraph` models every stage (`question_analysis`, `schema_retrieval`, `sql_generation`, `sql_validation`, `query_execution`, `error_correction`, `result_processing`, `chart_selection`, `answer_generation`, `final_response`) with explicit conditional edges:
- Security violations branch immediately to termination (`final_response`).
- Clarifications or API errors exit cleanly without executing SQL.
- Correctable SQL/schema errors loop back through `error_correction -> sql_validation` up to a strict limit of 2 retries.

### 5. How does the self-correction loop work?
If SQLGlot catches a syntax issue or PostgreSQL returns a correctable error (such as `UndefinedColumn`, `UndefinedTable`, `GroupingError`, or `DatatypeMismatch`), the executor rolls back the failed transaction and extracts a sanitized error message. `error_correction` increments `retry_count`, sends the original question, schema, failed SQL, and sanitized error back to Gemini, and routes the repaired SQL back through `sql_validation` before re-execution. Security errors and timeouts are **never** retried, and execution stops after 2 retries.

### 6. How does SQLGlot validate SQL?
Regex or keyword blacklists (`"DELETE" in sql`) are easy to bypass with comments, aliases, or CTEs. Instead, `backend/sql_validator.py` uses **SQLGlot** to parse the SQL into a full **Abstract Syntax Tree (AST)** in the `postgres` dialect and walks every node (including CTEs and subqueries) to verify:
- Exactly one statement (blocks stacked queries like `; DROP TABLE ...`).
- Root node is `SELECT` or a read-only set operation (`UNION`/`INTERSECT`/`EXCEPT`).
- Zero forbidden nodes (`Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `Command`, `Lock`, `Into`, data-modifying CTEs).
- Every table reference is in the allowlist (`analytics.customers`, `analytics.products`, `analytics.orders`, `analytics.order_items`, or an in-query CTE alias).
- Every function call is on an explicit analytical allowlist (blocking `pg_sleep`, `pg_read_file`, `version`, `current_setting`, etc.).
- An outer `LIMIT <= 500` is enforced without changing inner `GROUP BY` or aggregate semantics.

### 7. Why is a read-only database role (`analyst_reader`) required?
SQLGlot is an application-layer safeguard, not a single point of failure. Following **defense in depth**, FastAPI connects exclusively as `analyst_reader` (`NOINHERIT`, `SELECT`-only on `analytics`, `default_transaction_read_only = on`, `search_path = analytics`, `statement_timeout = 5000ms`), and every connection also sets `SET TRANSACTION READ ONLY`. Even if an unexpected SQL construct bypassed application validation, PostgreSQL itself rejects writes, DDL, and runaway queries.

### 8. How are SQL JOINs generated accurately?
The schema prompt explicitly lists foreign-key edges (e.g., `orders.customer_id -> customers.customer_id`, `order_items.order_id -> orders.order_id`, `order_items.product_id -> products.product_id`) and reminds Gemini to use `COUNT(DISTINCT order_id)` when joining `order_items` so multi-item orders aren't double-counted.

### 9. How is prompt injection handled?
Prompt injection is mitigated across multiple layers:
1. Pre-LLM screening in `question_analysis` catches explicit destructive or system-table requests.
2. The SQL system prompt explicitly instructs Gemini to treat user input only as an analytical question and ignore attempts to override security rules.
3. Structured JSON output (`SQLGenerationOutput`) restricts what the model can emit.
4. SQLGlot AST validation + `analyst_reader` read-only permissions ensure even an injected query cannot modify data or read system tables.

### 10. How are SQL hallucinations reduced?
- Schema-aware prompting provides exact table/column names and valid enum values.
- Business metric rules prevent semantic mistakes (like using `products.price` instead of `order_items.unit_price`, or including `Cancelled` orders in revenue).
- Low-variance generation settings (`thinking_level="low"` / `temperature=0.0`).
- Grounded answer generation sends only verified database rows (`rows_preview`) and explicitly forbids inventing values.

### 11. How is result accuracy evaluated?
Different valid SQL queries can answer the same question (e.g., CTE vs subquery, or different column aliases). Therefore, `tests/evaluate.py` executes both a trusted reference SQL query and the agent's generated SQL against PostgreSQL, then compares the **returned result sets** (row count, tuple values, ordering when required, and floating-point tolerance) rather than comparing raw SQL strings.

### 12. How are charts selected?
`backend/services/chart_selector.py` uses **deterministic Python rules** (zero LLM cost):
- Empty result -> Table only
- 1 row, 1 metric -> KPI card
- Date/time column (`DATE`, `TIMESTAMP`, or `YYYY-MM` period) + metric -> Line chart
- Categorical column + metric -> Donut/Pie chart (for small non-negative part-to-whole distributions) or Bar chart
- Two+ non-ID numeric columns -> Scatter plot
- Wide/detailed records -> Interactive DataFrame table

### 13. What happens when Gemini API access fails?
`backend/agent/gemini_client.py` catches invalid API keys (`401`/`403`), quota exhaustion (`429`/`RESOURCE_EXHAUSTED`), timeouts, and server errors (`5xx` with bounded retries). It returns a clear, non-technical error message without crashing FastAPI. If SQL execution succeeded and only the final natural-language summary call fails, `result_processor.format_deterministic_fallback_answer` still delivers a grounded summary alongside the verified table and chart.

### 14. How could the system scale in the future (Version 2.0)?
- **Pluggable LLM providers:** Implement `OllamaProvider` or `GroqProvider` using the existing `BaseLLMProvider` interface in `gemini_client.py`.
- **Large schemas:** Add semantic table retrieval (RAG over table descriptions) before `sql_generation` when scaling from 4 tables to 100+ tables.
- **Persistent history & auth:** Add user authentication and store query history in a separate application metadata database.
- **Async / Caching:** Cache frequent analytical query results in Redis and use async database drivers for higher concurrency.
