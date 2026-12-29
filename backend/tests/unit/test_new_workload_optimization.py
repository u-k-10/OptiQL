import sqlite3
import pytest
import sqlglot
from sqlglot import exp

from app.models.optimize import SQLDialect
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.optimization_engine import optimization_engine
from app.services.sql_parser import sql_parser_service

WORKLOAD_SCHEMA = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    active INTEGER NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    product_id INTEGER,
    total_amount REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

WORKLOAD_SEED = """
INSERT INTO users (id, name, email, active) VALUES
(1, 'User One', 'one@example.com', 1),
(2, 'User Two', 'two@example.com', 1),
(3, 'User Three', 'three@example.com', 0), -- Inactive
(4, 'User Four', 'four@example.com', 1);

INSERT INTO products (id, name, category, price) VALUES
(10, 'Smartphone', 'electronics', 800.0),
(20, 'Laptop', 'electronics', 1500.0),
(30, 'IDE Pro', 'software', 400.0),
(40, 'Database Tool', 'software', 600.0),
(50, 'Desk Chair', 'furniture', 250.0); -- Filtered category

INSERT INTO orders (id, user_id, product_id, total_amount, status, created_at) VALUES
-- Electronics (6 qualifying orders, total = 9600)
(101, 1, 10, 800.0, 'completed', '2026-01-10 10:00:00'),
(102, 1, 20, 1500.0, 'completed', '2026-02-12 11:00:00'),
(103, 2, 10, 800.0, 'completed', '2026-03-14 12:00:00'),
(104, 2, 20, 1500.0, 'completed', '2026-04-16 13:00:00'),
(105, 4, 10, 800.0, 'completed', '2026-05-18 14:00:00'),
(106, 4, 20, 4200.0, 'completed', '2026-06-20 15:00:00'),

-- Software (6 qualifying orders, total = 7400)
(107, 1, 30, 400.0, 'completed', '2026-01-15 10:00:00'),
(108, 1, 40, 600.0, 'completed', '2026-02-18 11:00:00'),
(109, 2, 30, 400.0, 'completed', '2026-03-20 12:00:00'),
(110, 2, 40, 600.0, 'completed', '2026-04-22 13:00:00'),
(111, 4, 30, 400.0, 'completed', '2026-05-25 14:00:00'),
(112, 4, 40, 5000.0, 'completed', '2026-06-28 15:00:00'),

-- Filtered edge cases
(113, 3, 10, 800.0, 'completed', '2026-01-10 10:00:00'), -- Inactive user 3
(114, 1, 10, 800.0, 'pending', '2026-01-10 10:00:00'),   -- Pending status
(115, 1, 50, 250.0, 'completed', '2026-01-10 10:00:00'), -- Furniture
(116, 1, 10, 800.0, 'completed', '2025-12-15 10:00:00'); -- Year 2025
"""


def test_new_workload_optimization_pipeline() -> None:
    """Verify that the new workload query is genuinely optimized with expected AST rewrites and 100% equivalence."""
    new_query = """
    WITH active_orders AS (
        SELECT
            o.id,
            o.user_id,
            o.product_id,
            o.total_amount,
            o.status,
            o.created_at
        FROM orders o
        WHERE
            YEAR(o.created_at) = 2026
            AND o.status = 'completed'
            AND o.status = 'completed'
            AND o.user_id IN (
                SELECT u.id
                FROM users u
                WHERE
                    u.active = 1
                    AND u.active = 1
            )
    ),
    product_sales AS (
        SELECT
            p.category,
            COUNT(*) AS order_count,
            SUM(ao.total_amount) AS revenue,
            AVG(ao.total_amount) AS avg_order
        FROM products p, active_orders ao
        WHERE
            p.id = ao.product_id
            AND (
                p.category = 'electronics'
                OR p.category = 'electronics'
                OR p.category = 'software'
            )
        GROUP BY p.category
        HAVING
            COUNT(*) >= 2
            AND COUNT(*) >= 2
            AND SUM(ao.total_amount) > 1000
    )
    SELECT
        ps.category,
        ps.order_count,
        ps.revenue,
        ps.avg_order
    FROM product_sales ps
    WHERE
        ps.revenue > 2000
        OR ps.revenue > 2000
    ORDER BY
        ps.revenue DESC
    LIMIT 10
    OFFSET 0;
    """

    conn = sqlite3.connect(":memory:")
    conn.create_function("YEAR", 1, lambda v: int(str(v)[:4]) if v and str(v)[:4].isdigit() else None)
    cursor = conn.cursor()

    for stmt in WORKLOAD_SCHEMA.strip().split(";"):
        if stmt.strip():
            cursor.execute(stmt)
    for stmt in WORKLOAD_SEED.strip().split(";"):
        if stmt.strip():
            cursor.execute(stmt)
    conn.commit()

    # 1. Parse and optimize
    parsed_orig = sql_parser_service.parse(new_query, SQLDialect.POSTGRES)
    res = optimization_engine.optimize(parsed_orig)

    assert res.changed is True
    assert res.optimized_sql is not None

    # Verify specific optimization rules were applied
    rule_ids = {opt.rule_id for opt in res.optimizations}
    assert "PREDICATE_DEDUPLICATION" in rule_ids
    assert "DATE_FUNCTION_TO_RANGE" in rule_ids
    assert "IMPLICIT_JOIN_TO_EXPLICIT_JOIN" in rule_ids

    # 2. Verify AST structures in optimized SQL
    opt_sql = res.optimized_sql
    assert "o.created_at >= '2026-01-01 00:00:00'" in opt_sql
    assert "o.created_at < '2027-01-01 00:00:00'" in opt_sql
    assert "p.category = 'electronics' OR p.category = 'software'" in opt_sql

    # 3. Execute original query
    cursor.execute(new_query)
    orig_cols = [desc[0] for desc in cursor.description]
    orig_rows = cursor.fetchall()

    # 4. Execute optimized query
    cursor.execute(opt_sql)
    opt_cols = [desc[0] for desc in cursor.description]
    opt_rows = cursor.fetchall()

    # 5. Semantic equivalence checks
    assert orig_cols == opt_cols == ['category', 'order_count', 'revenue', 'avg_order']
    assert len(orig_rows) == len(opt_rows) == 2
    assert orig_rows == opt_rows
    assert orig_rows[0][0] == 'electronics' and orig_rows[0][2] == 9600.0
    assert orig_rows[1][0] == 'software' and orig_rows[1][2] == 7400.0

    # 6. Idempotence Check
    parsed_opt = sql_parser_service.parse(opt_sql, SQLDialect.POSTGRES)
    res2 = optimization_engine.optimize(parsed_opt)
    assert res2.changed is False


def test_negative_control_already_clean_query() -> None:
    """Verify that an already clean/optimized query produces changed == False."""
    clean_sql = """
    SELECT
        id,
        name
    FROM users
    WHERE active = 1
      AND created_at >= '2026-01-01'
      AND created_at < '2027-01-01'
    ORDER BY id
    LIMIT 10
    OFFSET 5;
    """
    parsed = sql_parser_service.parse(clean_sql, SQLDialect.POSTGRES)
    res = optimization_engine.optimize(parsed)
    assert res.changed is False
    assert res.optimized_sql is None
