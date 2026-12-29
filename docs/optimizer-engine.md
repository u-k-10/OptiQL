# SQL Optimization Intelligence Pipeline Architecture

The **AI SQL Optimizer** features a multi-tiered analysis and optimization architecture combining deterministic scoped AST transformations, database schema and index intelligence (V2), execution plan benchmarking, and an AI reasoning layer with execution-based semantic validation.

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

## 1. Core Architectural Principle

> **Deterministic logic first. Schema intelligence second. AI reasoning third. Validation & evidence last.**

1. **Deterministic Logic First:** Provably safe transformations and static code smells are detected directly on the AST without external dependencies.
2. **Recursive / Scoped AST Traversal:** Every `exp.Select` (Root query, CTE definitions in `WITH`, nested subqueries in `WHERE`/`HAVING`, and derived tables) is treated as an isolated optimization scope.
3. **Index Analyzer V2:** Evaluates schema DDL to recommend composite B-Tree indexes (equality columns leading, range/sort columns trailing), covering indexes, and functional expression indexes.
4. **Execution-Based Semantic Equivalence (optional runtime layer):** When schema DDL is supplied, an AI-suggested candidate is additionally executed against an isolated in-memory SQLite sandbox (never any real database) to verify row count, column projections, and NULL handling. Candidates failing this check are fail-closed rejected.
5. **Execution Plan Evidence:** PostgreSQL planner evidence (`EXPLAIN (FORMAT JSON)`) is obtained **only** from the explicitly configured workload database (`WORKLOAD_DATABASE_URL`). Without it, evaluation is plainly marked `HEURISTIC_FALLBACK` and planner numbers are never fabricated.

---

## 2. Scoped Deterministic Optimization Rules

The deterministic rewrite engine (`SQLOptimizationEngine`) independently inspects and transforms every `Select` node in the query tree across multi-pass fixed-point iterations (`MAX_OPTIMIZATION_PASSES = 4`).

| Rule Identifier | Target Anti-Pattern | Safe AST Transformation | Supported Scopes |
| :--- | :--- | :--- | :--- |
| `IMPLICIT_JOIN_TO_EXPLICIT_JOIN` | Comma join syntax `FROM A, B WHERE A.id = B.a_id` | Converts to explicit ANSI `INNER JOIN B ON A.id = B.a_id`, preserving filter predicates. | Root, CTEs, Subqueries, Derived Tables |
| `DATE_FUNCTION_TO_RANGE` | `YEAR(col) = YYYY` or `DATE(col) = 'YYYY-MM-DD'` | Rewrites non-sargable function into bounded timestamp range scan. | Root, CTEs, Subqueries |
| `HAVING_TO_WHERE_PUSHDOWN` | Non-aggregate filter predicates in `HAVING` | Pushes non-aggregate conditions down to `WHERE`, filtering rows before aggregation. | Root, CTEs, Subqueries |
| `SINGLE_ITEM_IN_SIMPLIFICATION` | Single-element IN predicate `col IN ('literal')` | Simplifies to direct equality comparison `col = 'literal'`. | Root, CTEs, Subqueries |
| `REDUNDANT_BOOLEAN_SIMPLIFICATION`| Redundant constants `AND TRUE` / `OR FALSE` | Eliminates redundant boolean nodes from the filter tree. | Root, CTEs, Subqueries |
| `PREDICATE_DEDUPLICATION` | Duplicate filter conditions in compound `AND` | Deduplicates identical filter conditions within the same scope. | Root, CTEs, Subqueries |

---

## 3. Index Analyzer V2 (Composite & Covering Intelligence)

The index recommendation engine (`IndexAnalyzerService`) incorporates schema constraints and query structure:
* **Composite Index Recommendations:** When a query filters by equality on `(col_a)` and range/sort on `(col_b)`, it recommends `CREATE INDEX idx_tbl_a_b ON tbl (col_a, col_b);` with leading equality column order for maximum index selectivity.
* **Redundant Index Suppression:** Suppresses single-column recommendations if already covered as leading columns in existing composite indexes or primary keys.
* **Expression & Functional Indexes:** Recommends expression indexes for `LOWER(col)`, `UPPER(col)`, `COALESCE(col)`, and GIN trigram indexes for leading wildcard patterns.

---

## 4. Execution Equivalence Testing & Benchmarking

### Semantic Equivalence Framework (`SemanticExecutionEvaluator`):
* Populates ephemeral test tables with deterministic fixture data.
* Executes original and candidate queries.
* Verifies row-by-row match, projection sequence, and NULL three-valued logic.
* **Runtime usage:** only as an optional additional fail-closed check for AI-suggested candidates **when user schema DDL is provided**, inside an isolated in-memory SQLite sandbox. Never executed against any real database.

### Benchmark API (`POST /api/v1/benchmark`):
* Compares caller-supplied PostgreSQL EXPLAIN JSON metrics:
  - Total Cost reduction percentage
  - Sequential Scan reduction ($\text{Seq Scan} \to \text{Index Scan}$)
  - Estimated vs Actual Rows
* When no plans are attached, derives **explicitly-marked structural estimates** (`estimated: true`); these are never presented as real planner output.
* No runtime endpoint executes `EXPLAIN ANALYZE`.

### Planner Evidence (workload database):
* `EXPLAIN (FORMAT JSON)` runs only against the dedicated `WORKLOAD_DATABASE_URL` (PostgreSQL) when configured.
* Without it: `evaluation_mode = "HEURISTIC_FALLBACK"` with a clear warning — never fabricated planner values.
