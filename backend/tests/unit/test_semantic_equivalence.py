import pytest
from app.models.optimize import SQLDialect
from app.services.optimization_engine import optimization_engine
from app.services.semantic_evaluator import semantic_evaluator
from app.services.sql_parser import sql_parser_service

# Standard Test Fixture Schema & Seed Data
SCHEMA_DDL = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    department TEXT NOT NULL,
    active INTEGER NOT NULL,
    created_at TEXT DEFAULT '2026-01-01 00:00:00'
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    product_id INTEGER,
    total_amount REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    price REAL NOT NULL
);

CREATE TABLE items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER,
    item_name TEXT NOT NULL,
    price REAL NOT NULL
);
"""

SEED_DATA_SQL = """
INSERT INTO users (id, name, email, department, active) VALUES
(1, 'Alice Smith', 'alice@example.com', 'Engineering', 1),
(2, 'Bob Jones', 'bob@example.com', 'Engineering', 1),
(3, 'Charlie Brown', 'charlie@example.com', 'Sales', 0),
(4, 'Dana White', 'dana@example.com', 'Marketing', 1),
(5, 'Evan Wright', 'evan@example.com', 'Sales', 1);

INSERT INTO products (id, category, price) VALUES
(501, 'electronics', 1500.0),
(502, 'software', 500.0),
(503, 'electronics', 2200.0),
(504, 'furniture', 800.0);

INSERT INTO orders (id, user_id, product_id, total_amount, status, created_at) VALUES
(101, 1, 501, 1500.0, 'completed', '2026-02-15 10:30:00'),
(102, 1, 503, 2200.0, 'completed', '2026-05-20 14:15:00'),
(103, 1, 504, 800.0, 'completed', '2026-09-10 11:00:00'),
(104, 2, 501, 3100.0, 'completed', '2026-03-12 09:45:00'),
(105, 2, 502, 950.0, 'pending', '2026-07-04 16:20:00'),
(106, 3, 501, 400.0, 'cancelled', '2025-11-25 13:00:00'),
(107, 4, 501, 1200.0, 'completed', '2026-01-18 15:30:00'),
(108, NULL, 502, 500.0, 'completed', '2026-04-10 12:00:00');

INSERT INTO items (id, order_id, item_name, price) VALUES
(1001, 101, 'Laptop', 1500.0),
(1002, 102, 'Monitor', 700.0),
(1003, 102, 'Standing Desk', 1500.0),
(1004, 104, 'Server Unit', 3100.0);
"""


def test_equiv_implicit_join_to_explicit_inner_join() -> None:
    """Verify that implicit comma join rewrite produces 100% equivalent execution results."""
    sql = """
    SELECT u.name, o.total_amount
    FROM users u, orders o
    WHERE u.id = o.user_id AND u.active = 1;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count > 0
    assert len(eval_res.mismatches) == 0


def test_equiv_date_function_to_sargable_range() -> None:
    """Verify that rewriting YEAR(created_at) = 2026 to date range produces identical rows."""
    sql = """
    SELECT id, total_amount, status
    FROM orders
    WHERE YEAR(created_at) = 2026;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 7
    assert len(eval_res.mismatches) == 0


def test_equiv_having_to_where_pushdown() -> None:
    """Verify that pushing non-aggregate filter from HAVING to WHERE produces exact output."""
    sql = """
    SELECT user_id, SUM(total_amount) AS total_spend
    FROM orders
    WHERE user_id IS NOT NULL
    GROUP BY user_id
    HAVING user_id = 1 AND SUM(total_amount) > 1000;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 1
    assert len(eval_res.mismatches) == 0


def test_equiv_single_item_in_simplification() -> None:
    """Verify single-element IN simplification preserves exact query semantics."""
    sql = """
    SELECT id, email FROM users WHERE department IN ('Engineering');
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 2
    assert len(eval_res.mismatches) == 0


def test_equiv_redundant_boolean_simplification() -> None:
    """Verify redundant boolean constant removal produces identical results."""
    sql = """
    SELECT id, name FROM users WHERE active = 1 AND TRUE;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 4
    assert len(eval_res.mismatches) == 0


def test_equiv_nested_cte_with_joins_and_dates() -> None:
    """Verify scoped optimization of CTE queries produces exact results."""
    sql = """
    WITH user_orders AS (
        SELECT u.id AS user_id, u.name, o.total_amount
        FROM users u, orders o
        WHERE u.id = o.user_id AND YEAR(o.created_at) = 2026
    )
    SELECT user_id, name, SUM(total_amount) AS spend
    FROM user_orders
    GROUP BY user_id, name
    ORDER BY spend DESC;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count > 0
    assert len(eval_res.mismatches) == 0


def test_equiv_subquery_in_where_clause() -> None:
    """Verify subqueries in WHERE clause execute with identical output after optimization."""
    sql = """
    SELECT u.id, u.name
    FROM users u
    WHERE u.id IN (
        SELECT o.user_id
        FROM orders o, items i
        WHERE o.id = i.order_id AND YEAR(o.created_at) = 2026
    );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count > 0
    assert len(eval_res.mismatches) == 0


def test_equiv_derived_table_in_from() -> None:
    """Verify derived tables inside FROM clause produce exact output after optimization."""
    sql = """
    SELECT dt.user_id, dt.order_count
    FROM (
        SELECT u.id AS user_id, COUNT(o.id) AS order_count
        FROM users u, orders o
        WHERE u.id = o.user_id
        GROUP BY u.id
        HAVING u.id = 1
    ) dt;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 1
    assert len(eval_res.mismatches) == 0


def test_equiv_null_handling_in_joins_and_filters() -> None:
    """Verify NULL foreign key values are preserved and not erroneously matched."""
    sql = """
    SELECT u.name, o.id AS order_id
    FROM users u
    LEFT JOIN orders o ON u.id = o.user_id
    WHERE o.user_id IS NULL OR o.total_amount > 1000;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql or sql
    )

    assert eval_res.is_equivalent is True
    assert len(eval_res.mismatches) == 0


def test_equiv_pagination_limit_offset() -> None:
    """Verify LIMIT and OFFSET pagination maintain exact deterministic slice."""
    sql = """
    SELECT id, name FROM users ORDER BY id ASC LIMIT 2 OFFSET 1;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql or sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 2
    assert len(eval_res.mismatches) == 0


def test_equiv_empty_table_behavior() -> None:
    """Verify queries on empty tables return 0 rows for both original and optimized queries."""
    empty_schema = "CREATE TABLE empty_tbl (id INTEGER, val TEXT);"
    sql = "SELECT id, val FROM empty_tbl WHERE id = 10 AND TRUE;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        empty_schema, "", sql, opt_res.optimized_sql or sql
    )

    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count == 0
    assert eval_res.optimized_row_count == 0


def test_equiv_idempotence_guarantee() -> None:
    """Verify that re-optimizing optimized SQL is idempotent and results match 100%."""
    sql = """
    SELECT u.name, o.total_amount
    FROM users u, orders o
    WHERE u.id = o.user_id AND YEAR(o.created_at) = 2026;
    """
    parsed1 = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    res1 = optimization_engine.optimize(parsed1)

    assert res1.changed is True
    parsed2 = sql_parser_service.parse(res1.optimized_sql, SQLDialect.POSTGRES)
    res2 = optimization_engine.optimize(parsed2)

    # Re-running must not modify the query again
    assert res2.changed is False

    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, res1.optimized_sql
    )
    assert eval_res.is_equivalent is True


def test_equiv_complex_customer_activity_pipeline() -> None:
    """Verify that the complex 3-table implicit join + 4-CTE pipeline produces 100% equivalent execution results."""
    sql = """
    WITH customer_activity AS (
      SELECT
        u.id,
        u.email,
        u.department,
        u.created_at,
        o.id AS order_id,
        o.total_amount,
        o.status,
        o.created_at AS order_date,
        p.category,
        p.price
      FROM users u, orders o, products p
      WHERE u.id = o.user_id
        AND o.product_id = p.id
        AND u.active = 1
        AND YEAR(o.created_at) = 2026
        AND DATE(o.created_at) >= '2026-01-01'
        AND (
          o.status = 'completed'
          OR o.status = 'completed'
          OR (o.status = 'pending' AND o.total_amount > 1000)
        )
        AND (
          p.category = 'electronics'
          OR p.category = 'software'
          OR p.category = 'electronics'
        )
    ),
    monthly_stats AS (
      SELECT
        id,
        email,
        department,
        DATE_TRUNC('month', order_date) AS month,
        COUNT(order_id) AS orders,
        SUM(total_amount) AS revenue,
        AVG(total_amount) AS avg_order,
        MAX(total_amount) AS biggest_order
      FROM customer_activity
      GROUP BY id, email, department, DATE_TRUNC('month', order_date)
      HAVING COUNT(order_id) >= 1
         AND COUNT(order_id) >= 1
         AND SUM(total_amount) > 500
    ),
    ranked AS (
      SELECT
        id,
        email,
        department,
        month,
        orders,
        revenue,
        avg_order,
        biggest_order,
        RANK() OVER (
          PARTITION BY department, month
          ORDER BY revenue DESC
        ) AS department_rank,
        SUM(revenue) OVER (
          PARTITION BY id
          ORDER BY month
          ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_revenue
      FROM monthly_stats
    ),
    final_customers AS (
      SELECT
        id,
        MAX(email) AS email,
        MAX(department) AS department,
        SUM(revenue) AS yearly_revenue,
        MAX(rolling_revenue) AS max_rolling_revenue,
        AVG(avg_order) AS average_order_value,
        MAX(biggest_order) AS biggest_order,
        COUNT(month) AS active_months,
        MIN(department_rank) AS best_rank
      FROM ranked
      GROUP BY id
      HAVING SUM(revenue) > 1000
         AND COUNT(month) >= 1
    )
    SELECT DISTINCT
      fc.id,
      fc.email,
      fc.department,
      fc.yearly_revenue,
      fc.max_rolling_revenue,
      fc.average_order_value,
      fc.biggest_order,
      fc.active_months,
      fc.best_rank
    FROM final_customers fc
    INNER JOIN users u
      ON u.id = fc.id
    WHERE LOWER(fc.email) LIKE '%@example.com'
      AND fc.id IN (
        SELECT
          o.user_id
        FROM orders o
        INNER JOIN products p
          ON o.product_id = p.id
        WHERE
          o.created_at >= '2026-01-01 00:00:00'
          AND o.created_at < '2027-01-01 00:00:00'
          AND o.total_amount > 500
          AND (
            p.category = 'electronics'
            OR p.category = 'electronics'
          )
      )
      AND (
        fc.department = 'Engineering'
        OR fc.department = 'Engineering'
        OR fc.yearly_revenue > 50000
        OR fc.max_rolling_revenue > 25000
      )
    ORDER BY
      fc.yearly_revenue DESC,
      fc.max_rolling_revenue DESC,
      fc.biggest_order DESC,
      fc.active_months DESC
    LIMIT 50
    OFFSET 0;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    opt_res = optimization_engine.optimize(parsed)

    assert opt_res.changed is True
    assert "INNER JOIN orders AS o\n    ON u.id = o.user_id\n  INNER JOIN products AS p\n    ON o.product_id = p.id" in opt_res.optimized_sql or "INNER JOIN orders AS o ON u.id = o.user_id INNER JOIN products AS p ON o.product_id = p.id" in opt_res.optimized_sql

    eval_res = semantic_evaluator.evaluate_sqlite_equivalence(
        SCHEMA_DDL, SEED_DATA_SQL, sql, opt_res.optimized_sql
    )
    assert eval_res.is_equivalent is True
    assert eval_res.original_row_count > 0
    assert len(eval_res.mismatches) == 0

