# Text-to-SQL Data Analyst Agent (Version 1.0)

An AI-powered Business Intelligence (BI) application that converts plain-English business questions into safe, validated PostgreSQL analytical queries, executes them against a read-only database role, and returns grounded natural-language insights, interactive data tables, and automatically selected Plotly visualizations.

> **Dataset Notice:** All database records in this repository's demonstration dataset are **100% synthetic** E-commerce Sales Analytics data priced in **Indian Rupees (INR, ₹)**.

---

## Problem Statement & Proposed Solution

Non-technical stakeholders often need answers from relational databases without writing SQL, while giving an LLM unrestricted database access introduces SQL injection, destructive writes, schema hallucinations, and semantically wrong KPIs.

**Proposed Solution:** A defense-in-depth **LangGraph + Gemini + SQLGlot + PostgreSQL** pipeline:
1. Retrieves only approved `analytics` schema metadata and explicit business metric rules (`database/business_metrics.json`).
2. Uses Google Gemini structured outputs (`google-genai` SDK) to generate PostgreSQL-compatible SQL or ask clarifying questions.
3. Parses the entire SQL Abstract Syntax Tree (AST) with **SQLGlot** to reject unsafe operations, unauthorized tables/functions, and enforce a 500-row limit.
4. Executes queries inside explicit `READ ONLY` transactions using a restricted `analyst_reader` PostgreSQL role with a 5-second `statement_timeout`.
5. Automatically self-corrects retryable SQL/schema errors (up to 2 retries) and deterministically renders Plotly charts and grounded summaries in a **Streamlit** dashboard.

---

## Core Features

- **Natural-language to SQL** with schema-aware prompting and multi-table `JOIN` / CTE / window-function support
- **AST-based SQL security validation** via SQLGlot (`postgres` dialect)
- **Independent PostgreSQL read-only role** (`analyst_reader`) with read-only transactions, `5s` query timeout, and `500`-row cap
- **LangGraph self-correction loop** (max 2 retries for syntax/column/table errors; zero retries for security violations)
- **Deterministic Plotly chart selection** (`bar`, `line`, `pie` donut, `scatter`, `kpi`, `table`) with chart-type switching
- **Grounded analytical answers** generated strictly from verified query results
- **3-page Streamlit BI Dashboard**: AI Data Analyst, Database Explorer (with ER diagram), and Session Query History
- **Execution observability**: validation status, SQL generation & DB execution timings, correction count, row count, and CSV download

---

## Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.11 |
| Backend API | FastAPI + Uvicorn + Pydantic v2 |
| Agent Orchestration | LangGraph (`StateGraph` + conditional edges) |
| LLM Provider | Google Gemini API (`google-genai` SDK, modular `BaseLLMProvider`) |
| SQL Validation | SQLGlot (AST allowlist validation) |
| Database & Driver | PostgreSQL + Psycopg 3 + `psycopg_pool` |
| Frontend & Charts | Streamlit + Plotly + Pandas |
| Testing & Config | Pytest + `python-dotenv` + `pydantic-settings` |

---

## System Architecture

```mermaid
flowchart LR
    U[User Browser] --> ST[Streamlit BI Frontend :8501]
    ST -->|HTTP JSON| FA[FastAPI Backend :8000]
    FA --> LG[LangGraph StateGraph Agent]
    LG -->|Metadata & Rules| SL[Schema Loader + Cache]
    SL -->|Approved Schema Only| PG[(PostgreSQL :5432\nanalytics schema)]
    LG -->|Structured SQL / Answer| GM[Google Gemini API]
    LG -->|AST Validation + LIMIT 500| SG[SQLGlot Validator]
    LG -->|READ ONLY Tx + 5s Timeout| SE[SQL Executor\nanalyst_reader]
    SE -->|Verified Rows| PG
    LG -->|Deterministic Rules| CS[Chart Selector + Result Processor]
    CS --> FA
    FA --> ST
```

---

## LangGraph Workflow

```mermaid
flowchart TD
    START((Start)) --> N1[1. Question Analysis]
    N1 -->|Unsafe / Destructive| N10[10. Final Response]
    N1 -->|Valid Question| N2[2. Schema Retrieval]
    N2 --> N3[3. SQL Generation]
    N3 -->|Clarification / Unsupported / API Error| N10
    N3 -->|SQL| N4[4. SQLGlot Validation]
    N4 -->|Security Violation| N10
    N4 -->|Syntax Error & Retries < 2| N6[6. Error Correction]
    N4 -->|Valid| N5[5. Read-Only Query Execution]
    N5 -->|Security / Timeout / Max Retries| N10
    N5 -->|Retryable Error & Retries < 2| N6
    N6 -->|Corrected SQL| N4
    N5 -->|Success| N7[7. Result Processing]
    N7 --> N8[8. Chart Selection]
    N8 --> N9[9. Answer Generation]
    N9 --> N10
    N10 --> END((End))
```

---

## Database Schema (`analytics` schema)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : appears_in

    CUSTOMERS {
        integer customer_id PK
        varchar customer_name
        varchar city
        varchar state
        date registration_date
    }
    PRODUCTS {
        integer product_id PK
        varchar product_name
        varchar category
        numeric price
        integer stock_quantity
    }
    ORDERS {
        integer order_id PK
        integer customer_id FK
        date order_date
        varchar order_status
        varchar payment_method
    }
    ORDER_ITEMS {
        integer item_id PK
        integer order_id FK
        integer product_id FK
        integer quantity
        numeric unit_price
    }
```

### SQL Security Mechanisms
1. **Question Pre-Screening:** Blocks explicit destructive requests and system-catalog probes before calling Gemini.
2. **SQLGlot AST Validation:** Rejects multiple statements, DML/DDL (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `GRANT`, `REVOKE`, `COPY`, `SET`), data-modifying CTEs, `SELECT INTO`, `FOR UPDATE`, unapproved schemas/tables, and unsafe functions (`pg_sleep`, `pg_read_file`, etc.), while capping results at `500` rows.
3. **PostgreSQL Role Isolation:** FastAPI connects strictly via `analyst_reader` (`NOINHERIT`, `SELECT`-only on `analytics` tables, `default_transaction_read_only = on`, `search_path = analytics`, `statement_timeout = 5000ms`, `lock_timeout = 2000ms`), separate from `SETUP_DATABASE_URL`.

---

## Installation & Setup (Windows 10 / 11 PowerShell)

### Prerequisites
- **Python 3.11**
- **PostgreSQL** (running locally on `127.0.0.1:5432`)
- **Google Gemini API Key** (free tier via Google AI Studio)

### 1. Create Virtual Environment & Install Dependencies
```powershell
cd text-to-sql-agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```
*(Or run `.\scripts\setup.ps1`.)*

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your local values (`.env` is gitignored):
```ini
GEMINI_API_KEY=your_real_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
DATABASE_URL=postgresql://analyst_reader:your_readonly_password@127.0.0.1:5432/ecommerce_analytics
SETUP_DATABASE_URL=postgresql://postgres:your_postgres_password@127.0.0.1:5432/ecommerce_analytics
QUERY_TIMEOUT_SECONDS=5
MAX_RESULT_ROWS=500
MAX_SQL_RETRIES=2
BACKEND_URL=http://127.0.0.1:8000
```

### 3. Initialize & Seed PostgreSQL
```powershell
.\.venv\Scripts\python.exe database\seed_data.py --configure-role
```
- Creates `ecommerce_analytics`, applies `database/schema.sql`, seeds `500` customers, `100` products, `2,000` orders, and `5,000` order items (`RANDOM_SEED = 42`), and configures the read-only `analyst_reader` role.
- Never silently overwrites existing data. For development resets only:
  ```powershell
  .\.venv\Scripts\python.exe database\seed_data.py --reset
  ```

---

## Running the Application

Start the **FastAPI Backend** (Terminal 1):
```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Start the **Streamlit Frontend** (Terminal 2):
```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501
```
*(Or launch both with `.\scripts\run.ps1`.)*

- **Frontend Dashboard:** http://localhost:8501
- **Backend Swagger Docs:** http://localhost:8000/docs

---

## Example Analytical Questions

- *What is the total revenue this month?*
- *Which five products generated the highest revenue?*
- *Show monthly sales trends.*
- *Which city has the highest number of customers?*
- *What is the average order value?*
- *Show revenue by product category.*
- *Which customers have spent the most money?*
- *Identify the best-selling product in each category.*

---

## Testing & Evaluation

### Automated Pytest Suite (Gemini Mocked)
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Opt-In Live Gemini Integration Test
```powershell
$env:RUN_LIVE_GEMINI="1"
.\.venv\Scripts\python.exe -m pytest -m live_gemini -v
```

### Evaluation Runner (20 Analytical + 8 Safety/Ambiguity Cases)
Verify all 20 trusted reference SQL queries offline against PostgreSQL:
```powershell
.\.venv\Scripts\python.exe tests/evaluate.py --verify-reference
```
Run live evaluation against Gemini (consumes free-tier API quota):
```powershell
.\.venv\Scripts\python.exe tests/evaluate.py --live-gemini --output evaluation_results.json
```

---

## Additional Documentation

- [System Architecture](docs/architecture.md)
- [Database Design & Business Metrics](docs/database_design.md)
- [Technical Interview Guide](docs/interview_guide.md)

---

## Known Limitations (Version 1.0)

- Single relational database (`ecommerce_analytics`) and single LLM provider (`GeminiLLMProvider`) in v1.0.
- Query history is session-scoped in Streamlit (no persistent user accounts or database storage).
- Queries returning more than 500 rows are capped at `MAX_RESULT_ROWS=500`.
- On Windows environments with strict Application Control blocking unsigned PyPI `psycopg_binary` `.pyd` wheels, `psycopg` automatically falls back to PostgreSQL's signed `libpq.dll` via `pq_ctypes`.

## Future Enhancements (Version 2.0)

- Local/alternative LLM providers (Ollama, Groq) implementing `BaseLLMProvider`.
- Multi-database connection profiles and semantic table retrieval (RAG) for large enterprise schemas.
- User authentication, role-based access control, and persistent saved dashboards/query history.
