import sqlite3
import pytest
import sqlglot
from sqlglot import exp

from app.models.optimize import SQLDialect
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.optimization_engine import optimization_engine
from app.services.sql_parser import sql_parser_service

# 1. Complex Query with exact LIMIT 50 OFFSET 20
ORIGINAL_QUERY = """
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
  HAVING COUNT(order_id) > 2
     AND COUNT(order_id) > 2
     AND SUM(total_amount) > 5000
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
  HAVING SUM(revenue) > 20000
     AND COUNT(month) >= 3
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
OFFSET 20;
"""

SCHEMA_DDL = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    department TEXT NOT NULL,
    active INTEGER NOT NULL,
    created_at TEXT DEFAULT '2026-01-01 00:00:00'
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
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


def test_blackbox_complex_customer_activity_pipeline_with_offset_20() -> None:
    """Deterministic black-box execution equivalence with exact LIMIT 50 OFFSET 20."""
    conn = sqlite3.connect(":memory:")
    conn.create_function("YEAR", 1, lambda v: int(str(v)[:4]) if v and str(v)[:4].isdigit() else None)
    conn.create_function("DATE", 1, lambda v: str(v)[:10] if v else None)
    conn.create_function("DATE_TRUNC", 2, lambda unit, v: f"{str(v)[:7]}-01 00:00:00" if v and str(unit).lower() in ("month", "'month'") else (str(v)[:10] if v else None))
    cursor = conn.cursor()

    for stmt in SCHEMA_DDL.strip().split(";"):
        if stmt.strip():
            cursor.execute(stmt)

    # 25 qualifying users
    users_seed = ",\n".join(
        f"({i}, 'User {i:02d}', 'user{i:02d}@example.com', 'Engineering', 1, '2025-01-01 00:00:00')"
        for i in range(1, 26)
    )

    orders_seed_list = []
    order_id = 1000
    for u_id in range(1, 26):
        for m in ["01", "02", "03"]:
            for d in ["10", "15", "20"]:
                order_id += 1
                amt = 3000.0 + u_id * 100.0
                orders_seed_list.append(f"({order_id}, {u_id}, 101, {amt}, 'completed', '2026-{m}-{d} 10:00:00')")

    orders_seed = ",\n".join(orders_seed_list)

    cursor.execute("INSERT INTO products (id, category, price) VALUES (101, 'electronics', 2500.0);")
    cursor.execute(f"INSERT INTO users (id, name, email, department, active, created_at) VALUES {users_seed};")
    cursor.execute(f"INSERT INTO orders (id, user_id, product_id, total_amount, status, created_at) VALUES {orders_seed};")
    conn.commit()

    # 1. Optimize query
    parsed_orig = sql_parser_service.parse(ORIGINAL_QUERY, SQLDialect.POSTGRES)
    opt_result = optimization_engine.optimize(parsed_orig)
    assert opt_result.changed is True
    assert opt_result.optimized_sql is not None

    # Verify LIMIT 50 OFFSET 20 is strictly preserved in SQL
    assert "LIMIT 50" in opt_result.optimized_sql
    assert "OFFSET 20" in opt_result.optimized_sql

    # 2. Execute Original Query
    cursor.execute(ORIGINAL_QUERY)
    orig_cols = [desc[0] for desc in cursor.description]
    orig_rows = cursor.fetchall()

    # 3. Execute Optimized Query
    cursor.execute(opt_result.optimized_sql)
    opt_cols = [desc[0] for desc in cursor.description]
    opt_rows = cursor.fetchall()

    # 4. Explain Plan check
    cursor.execute(f"EXPLAIN QUERY PLAN {ORIGINAL_QUERY}")
    orig_explain = cursor.fetchall()
    cursor.execute(f"EXPLAIN QUERY PLAN {opt_result.optimized_sql}")
    opt_explain = cursor.fetchall()

    # 5. Idempotence
    parsed_opt = sql_parser_service.parse(opt_result.optimized_sql, SQLDialect.POSTGRES)
    second_pass = optimization_engine.optimize(parsed_opt)

    # 6. Semantic Validation
    val_res = semantic_ai_validator.validate(parsed_orig, parsed_opt)

    # Assertions
    assert orig_cols == opt_cols
    assert len(orig_rows) == len(opt_rows) == 5
    assert orig_rows == opt_rows
    assert sorted([list(r) for r in orig_rows]) == sorted([list(r) for r in opt_rows])
    assert second_pass.changed is False
    assert val_res.accepted is True
    assert len(orig_explain) > 0
    assert len(opt_explain) > 0
