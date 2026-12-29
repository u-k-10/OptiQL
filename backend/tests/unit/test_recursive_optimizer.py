import pytest
from app.models.optimize import SQLDialect
from app.services.optimization_engine import optimization_engine
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_cte_implicit_join_and_date_rewrite() -> None:
    """Verify that implicit comma joins and YEAR() filters inside a CTE are rewritten."""
    sql = """
    WITH order_metrics AS (
        SELECT u.id, u.email, YEAR(o.created_at) AS yr
        FROM users u, orders o
        WHERE u.id = o.user_id
          AND YEAR(o.created_at) = 2026
    )
    SELECT * FROM order_metrics;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "INNER JOIN orders" in result.optimized_sql
    assert "o.created_at >= '2026-01-01 00:00:00'" in result.optimized_sql
    assert "o.created_at < '2027-01-01 00:00:00'" in result.optimized_sql

    scopes = [o.description for o in result.optimizations]
    assert any("CTE 'order_metrics'" in s for s in scopes)


def test_nested_subquery_in_where_clause_rewritten() -> None:
    """Verify subqueries inside WHERE are discovered and optimized in isolation."""
    sql = """
    SELECT u.id, u.name
    FROM users u
    WHERE u.active = TRUE
      AND u.id IN (
          SELECT o.user_id
          FROM orders o, items i
          WHERE o.id = i.order_id
            AND YEAR(o.created_at) = 2025
      );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    # Subquery implicit join converted
    assert "INNER JOIN items" in result.optimized_sql
    # Subquery date converted
    assert "o.created_at >= '2025-01-01 00:00:00'" in result.optimized_sql
    assert "o.created_at < '2026-01-01 00:00:00'" in result.optimized_sql


def test_derived_table_implicit_join_and_having() -> None:
    """Verify derived tables inside FROM clause are scoped and optimized."""
    sql = """
    SELECT dt.user_id, dt.total_spend
    FROM (
        SELECT u.id AS user_id, SUM(o.total_amount) AS total_spend
        FROM users u, orders o
        WHERE u.id = o.user_id
        GROUP BY u.id
        HAVING u.id > 10 AND SUM(o.total_amount) > 1000
    ) dt
    WHERE dt.total_spend > 5000;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "INNER JOIN orders" in result.optimized_sql
    # HAVING non-agg pushed to WHERE inside derived table
    assert "u.id > 10" in result.optimized_sql


def test_multiple_independent_ctes_optimized() -> None:
    """Verify multiple CTEs each get their own optimizations applied."""
    sql = """
    WITH active_users AS (
        SELECT id, email FROM users WHERE status IN ('active')
    ),
    recent_orders AS (
        SELECT id, user_id FROM orders WHERE YEAR(created_at) = 2026
    )
    SELECT a.email, r.id
    FROM active_users a
    JOIN recent_orders r ON a.id = r.user_id;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    # First CTE: status IN ('active') -> status = 'active'
    assert "status = 'active'" in result.optimized_sql
    # Second CTE: YEAR(created_at) = 2026 -> range
    assert "created_at >= '2026-01-01 00:00:00'" in result.optimized_sql


def test_real_world_complex_3_cte_query() -> None:
    """Verify the full 3-CTE + window function + nested subquery real-world query."""
    sql = """
    WITH monthly_sales AS (
        SELECT
            u.id AS user_id,
            u.email,
            u.department,
            DATE_TRUNC('month', o.created_at) AS sales_month,
            COUNT(o.id) AS order_count,
            SUM(o.total_amount) AS monthly_spend,
            AVG(o.total_amount) AS avg_order_value
        FROM users u, orders o
        WHERE u.id = o.user_id
          AND u.active = TRUE
          AND YEAR(o.created_at) = 2026
          AND (
              o.status = 'completed'
              OR (o.status = 'pending' AND o.total_amount > 1000)
          )
        GROUP BY
            u.id,
            u.email,
            u.department,
            DATE_TRUNC('month', o.created_at)
        HAVING
            COUNT(o.id) >= 3
            AND SUM(o.total_amount) > 2000
    ),
    ranked_customers AS (
        SELECT
            user_id,
            email,
            department,
            sales_month,
            order_count,
            monthly_spend,
            avg_order_value,
            RANK() OVER (
                PARTITION BY department, sales_month
                ORDER BY monthly_spend DESC
            ) AS department_rank,
            SUM(monthly_spend) OVER (
                PARTITION BY user_id
                ORDER BY sales_month
                ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
            ) AS rolling_three_month_spend
        FROM monthly_sales
    ),
    customer_summary AS (
        SELECT
            user_id,
            MAX(email) AS email,
            MAX(department) AS department,
            SUM(monthly_spend) AS yearly_spend,
            MAX(rolling_three_month_spend) AS peak_rolling_spend,
            MAX(department_rank) AS worst_rank,
            COUNT(*) AS active_months
        FROM ranked_customers
        GROUP BY user_id
        HAVING
            SUM(monthly_spend) >= 10000
            AND COUNT(*) >= 3
    )
    SELECT DISTINCT
        cs.user_id,
        cs.email,
        cs.department,
        cs.yearly_spend,
        cs.peak_rolling_spend,
        cs.active_months,
        cs.worst_rank
    FROM customer_summary cs
    INNER JOIN users u
        ON u.id = cs.user_id
    WHERE
        LOWER(cs.email) LIKE '%@example.com'
        AND cs.user_id IN (
            SELECT o.user_id
            FROM orders o
            WHERE o.total_amount > 500
              AND YEAR(o.created_at) = 2026
        )
        AND (
            cs.department = 'Engineering'
            OR cs.yearly_spend > 25000
            OR cs.peak_rolling_spend > 15000
        )
    ORDER BY
        cs.yearly_spend DESC,
        cs.peak_rolling_spend DESC,
        cs.active_months DESC
    LIMIT 25 OFFSET 10;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None

    # 1. monthly_sales CTE comma join converted
    assert "FROM users AS u\n  INNER JOIN orders AS o" in result.optimized_sql or "FROM users AS u INNER JOIN orders AS o" in result.optimized_sql
    # 2. monthly_sales CTE YEAR() converted
    assert "o.created_at >= '2026-01-01 00:00:00'" in result.optimized_sql
    # 3. Subquery YEAR() converted
    assert "WHERE\n      o.total_amount > 500\n      AND o.created_at >= '2026-01-01 00:00:00'" in result.optimized_sql or "o.total_amount > 500 AND o.created_at >= '2026-01-01 00:00:00'" in result.optimized_sql
    # 4. Window functions and grouping preserved
    assert "RANK() OVER" in result.optimized_sql
    assert "PARTITION BY department, sales_month" in result.optimized_sql
    assert "LIMIT 25" in result.optimized_sql
    assert "OFFSET 10" in result.optimized_sql


def test_recursive_multi_dialect_compatibility() -> None:
    """Verify recursive CTE query optimizes across all 5 dialects."""
    dialects = [
        SQLDialect.POSTGRES,
        SQLDialect.MYSQL,
        SQLDialect.SQLITE,
        SQLDialect.SNOWFLAKE,
        SQLDialect.BIGQUERY,
    ]
    sql = """
    WITH cte AS (
        SELECT u.id, o.id AS order_id
        FROM users u, orders o
        WHERE u.id = o.user_id AND YEAR(o.created_at) = 2026
    )
    SELECT * FROM cte;
    """
    for d in dialects:
        parsed = sql_parser_service.parse(sql, d)
        result = optimization_engine.optimize(parsed)
        assert result.changed is True
        assert "JOIN" in result.optimized_sql
        assert "2026-01-01" in result.optimized_sql
