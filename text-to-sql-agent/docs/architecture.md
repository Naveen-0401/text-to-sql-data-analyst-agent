# System Architecture – Text-to-SQL Data Analyst Agent (v1.0)

## High-Level Architecture

The application separates presentation (Streamlit), API & orchestration (FastAPI + LangGraph), LLM reasoning (Google Gemini), AST validation (SQLGlot), and data storage (PostgreSQL with a restricted read-only role).

```mermaid
flowchart LR
    U[User Browser] --> ST[Streamlit BI Frontend :8501]
    ST -->|HTTP JSON| FA[FastAPI Backend :8000]
    FA --> LG[LangGraph StateGraph Agent]
    LG -->|Schema & Rules| SL[Schema Loader + Cache]
    SL -->|Metadata Only| PG[(PostgreSQL :5432\nanalytics schema)]
    LG -->|Structured SQL / Answer| GM[Google Gemini API]
    LG -->|AST Security & Limit Check| SG[SQLGlot PostgreSQL Parser]
    LG -->|Read-Only Tx + 5s Timeout| SE[SQL Executor\nanalyst_reader role]
    SE -->|Verified Rows| PG
    LG -->|Deterministic Rules| CS[Chart Selector + Result Processor]
    CS --> FA
    FA --> ST
```

## LangGraph Agent Workflow

```mermaid
flowchart TD
    START((Start)) --> N1[1. Question Analysis]
    N1 -->|Unsafe / Destructive| N10[10. Final Response]
    N1 -->|Too Short / Empty| N10
    N1 -->|Valid Request| N2[2. Schema Retrieval]
    N2 --> N3[3. SQL Generation via Gemini]
    N3 -->|Clarification / Unsupported / API Error| N10
    N3 -->|Generated SQL| N4[4. SQLGlot AST Validation]
    N4 -->|Security Violation| N10
    N4 -->|Syntax Error & Retries < 2| N6[6. Error Correction via Gemini]
    N4 -->|Valid SQL + LIMIT <= 500| N5[5. Read-Only Query Execution]
    N5 -->|Security / Timeout / Retries Exhausted| N10
    N5 -->|Retryable DB Error & Retries < 2| N6
    N6 -->|Corrected SQL| N4
    N6 -->|LLM Failure / Clarification| N10
    N5 -->|Success| N7[7. Result Processing]
    N7 --> N8[8. Deterministic Chart Selection]
    N8 --> N9[9. Grounded Answer Generation]
    N9 --> N10
    N10 --> END((End))
```

## Defense-in-Depth Security Layers

1. **Pre-LLM Screening (`question_analysis`)**: Blocks obvious destructive requests (`DROP`, `DELETE`, `UPDATE prices`), system catalog probes, and prompt-injection patterns before spending API quota.
2. **Schema Scoping (`schema_loader`)**: Sends only approved `analytics` tables, columns, keys, and business metric rules to Gemini—never database passwords or unrelated system schemas.
3. **AST Allowlist Validation (`sql_validator`)**: Parses generated SQL with SQLGlot (`postgres` dialect), rejects multi-statement payloads, DML/DDL, data-modifying CTEs, `SELECT INTO`, `FOR UPDATE`, unapproved schemas/tables, and unapproved functions (e.g., `pg_sleep`, `pg_read_file`), and enforces `LIMIT <= 500`.
4. **PostgreSQL Role Isolation (`analyst_reader`)**: Runs all AI-generated queries in explicit `READ ONLY` transactions under a `NOINHERIT`, `SELECT`-only role with `search_path = analytics`, `statement_timeout = 5000ms`, and `lock_timeout = 2000ms`.
