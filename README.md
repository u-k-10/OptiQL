# AI SQL Optimizer / OptiQL Studio 

A production-hardened SQL analysis, deterministic AST optimization, schema intelligence, and execution plan benchmarking platform.

```
                         SQL Query
                            │
                            ▼
                    Request Validation
                            │
                            ▼
                       SQL Parser
                        (sqlglot)
                            │
                            ▼
                           AST
                            │
                 ┌──────────┴──────────┐
                 ▼                     ▼
          SQL Analyzer             Structure
                 │
                 ▼
          Detected Issues
                 │
                 ▼
     Scoped Deterministic Optimizer
   (Root, CTEs, Subqueries, Unions)
                 │
                 ▼
       Safe Query Rewrites
                 │
                 ▼
          Schema Analyzer
                 │
                 ▼
        Index Analyzer (V2)
   (Composite, Covering, Functional)
                 │
                 ▼
             AI Layer (Gemini)
                 │
                 ▼
        Candidate Optimization
                 │
                 ▼
     Hardened Semantic Validator
                 │
                 ▼
    Execution Equivalence Evaluator
   (Optional: AI candidates + user DDL only)
                 │
                 ▼
    Execution Plan Benchmarking
   (Workload EXPLAIN / HEURISTIC_FALLBACK)
                 │
                 ▼
          Final SQL Result
```

---

## Key Capabilities

1. **Recursive / Scoped AST Optimizer:** Independently processes and optimizes every query scope (root SELECT, CTE definitions in `WITH`, nested subqueries in `WHERE`/`HAVING`, and derived tables) without cross-scope predicate contamination.
2. **Execution-Based Semantic Equivalence (optional runtime layer):** When the user supplies schema DDL and an AI candidate is proposed, both the original and candidate queries are executed inside an isolated, in-memory SQLite sandbox (read-only by construction) to prove row-by-row, column-by-column, and NULL-handling equivalence. AI candidates failing this check are **fail-closed rejected**. The same evaluator backs the semantic-equivalence test suite; it is never run against any real application or workload database.
3. **Deterministic Query Rewrites:** Implicit comma joins $\to$ explicit `INNER JOIN ... ON ...`, `YEAR()`/`DATE()` $\to$ timestamp range scans, `HAVING` $\to$ `WHERE` pushdown, single-item `IN` $\to$ equality, boolean simplification, and predicate deduplication.
4. **Index Analyzer V2:** Schema-aware recommendation of composite B-Tree indexes `(equality_col, range_col)`, functional expression indexes (`LOWER()`, `UPPER()`, `COALESCE()`), and GIN trigram indexes with redundant index suppression.
5. **Execution Plan Diagnostics & Benchmarking:** Ingests PostgreSQL `EXPLAIN (FORMAT JSON)` plans supplied by the caller (`POST /api/v1/plan/analyze`, `POST /api/v1/benchmark`) for side-by-side cost/scan comparisons. When no real plans are supplied, comparisons fall back to **clearly-labeled structural estimates** — never fabricated planner numbers.
6. **Production Migrations & Persistence:** Async SQLAlchemy database persistence supporting SQLite (local dev) and PostgreSQL (production) with real Alembic DDL migrations and user-isolated query history.
7. **Authentication & User Isolation:** Secure JWT bearer token authentication with bcrypt password hashing and user-isolated query history.
8. **Modern React Frontend:** Developer-focused dark UI with side-by-side SQL diffing, interactive issue badges, 1-click index DDL copy, execution plan tree explorer, live plan benchmarking card, history drawer, and keyboard shortcuts.
9. **Production Hardened:** Request ID tracing (`X-Request-ID`), sliding window rate limiting with stale IP eviction, structured audit logging, security headers, and readiness health probes.

---

## Truthful Dialect Matrix

| Dialect | AST Parsing | Scoped Rewrites | Schema / Index Engine | Plan Diagnostics | Estimated Benchmarking |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **PostgreSQL** | **Full** | **Full** | **Full (B-Tree, GIN, Functional)** | **Full (JSON & Text EXPLAIN)** | **Full** |
| **MySQL** | **Full** | **Full** | **Full (B-Tree)** | N/A (Postgres plans only) | Structural Heuristic |
| **SQLite** | **Full** | **Full** | **Full (B-Tree)** | N/A | Structural Heuristic |
| **Snowflake** | **Full** | **Full** | **Full (B-Tree)** | N/A | Structural Heuristic |
| **BigQuery** | **Full** | **Full** | **Full (B-Tree)** | N/A | Structural Heuristic |

---

## Production Hardening & Limitations

1. **Application DB vs Workload DB (separated):**
   * The application database (`DATABASE_URL`) is used **only** for auth, users, history, and application persistence.
   * Planner evidence (`EXPLAIN (FORMAT JSON)`) is obtained **only** from the optional, explicitly-configured workload database (`WORKLOAD_DATABASE_URL`, PostgreSQL only). It must never point at the application database.
   * When no workload database is configured, optimizer cost evaluation runs in explicit **`HEURISTIC_FALLBACK`** mode. The API returns `evaluation_mode: "HEURISTIC_FALLBACK"` plus a warning; heuristic numbers are estimates, **never** real planner output or execution times.
2. **Estimated Planner Cost vs Actual Execution Time:**
   * Planner cost is a PostgreSQL optimizer **estimate**, not execution time. `EXPLAIN ANALYZE` is not executed by any runtime endpoint.
   * The `/benchmark` endpoint compares caller-supplied `EXPLAIN` plans or structural estimates; results are explicitly marked `estimated` when no real plans are attached.
3. **Optimize pipeline is read-only:** `/api/v1/optimize` accepts `SELECT` / `UNION` / `UNION ALL` statements only. `INSERT`/`UPDATE`/`DELETE`/DDL are rejected with HTTP 400. `FORMAT`/`CANONICALIZE`/`REWRITE` remain intentionally broader.
4. **Rate Limiting Deployment Scope:**
   * The default rate limiter uses an in-memory sliding window with automatic TTL eviction and bounded memory.
   * **Single-instance deployment:** Fully supported out-of-the-box.
   * **Multi-instance / Horizontal autoscaling:** Requires Redis backing for distributed rate tracking.
5. **Fail-Closed Semantic Invariant Policy:**
   * Every non-baseline candidate (including all AI-suggested SQL) must pass structural **and** semantic validation. There is no AI bypass. On failure the candidate is rejected, a warning is surfaced, and the deterministic baseline remains.
   * Production startup **fails fast** if `ENVIRONMENT=production` with a missing/weak `JWT_SECRET_KEY`.

---

## Quick Start (Local Development)

### 1. Backend Setup

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
PYTHONPATH=. alembic -c alembic.ini upgrade head
uvicorn app.main:app --reload --port 8000
```

* API Docs (Swagger UI): `http://localhost:8000/docs`
* Health Check: `http://localhost:8000/api/v1/health`

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

* UI Dashboard: `http://localhost:5173`

---

## Docker Deployment

Run the complete multi-container stack (Backend, Frontend, and PostgreSQL database):

```bash
docker-compose up --build
```

Access the application at `http://localhost:8000`.

---

## Automated Testing

Run the full automated test suite covering all unit tests, semantic equivalence regressions, concurrency, and security protections:

```bash
PYTHONPATH=backend backend/venv/bin/pytest backend/tests/ -v
```

---

## API Endpoints Overview

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/optimize` | Full SQL analysis, scoped rewrite, and index optimization pipeline | Optional (associates history if logged in) |
| `POST` | `/api/v1/benchmark` | Compare execution plan metrics between original and candidate SQL | No |
| `POST` | `/api/v1/plan/analyze` | Diagnoses PostgreSQL EXPLAIN / EXPLAIN ANALYZE plans | No |
| `POST` | `/api/v1/auth/register` | Register new user account | No |
| `POST` | `/api/v1/auth/login` | Authenticate and obtain JWT access token | No |
| `GET` | `/api/v1/auth/me` | Fetch current user profile | Yes (Bearer token) |
| `GET` | `/api/v1/history` | Paginated query optimization history | Yes (Bearer token) |
| `GET` | `/api/v1/history/{id}` | Detailed history record | Yes (Owner only) |
| `DELETE` | `/api/v1/history/{id}` | Delete history record | Yes (Owner only) |
| `GET` | `/api/v1/health` | Service health and DB readiness probe | No |
