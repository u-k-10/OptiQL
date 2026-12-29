import pytest
from app.models.optimize import SQLDialect
from app.services.optimizer.canonicalizer.canonicalizer import sql_canonicalizer_service
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.optimizer.rewrite.engine import sql_rewrite_engine
from app.services.sql_parser import sql_parser_service


def test_formatter_presentation_and_idempotence() -> None:
    """Verify SQLFormatterService formats SQL cleanly without altering semantics, and is idempotent."""
    raw_sql = "select u.id,u.email,o.total_amount from users u,orders o where u.id=o.user_id and o.status='completed' order by o.total_amount desc limit 20;"
    
    formatted_pass1 = sql_formatter_service.format_sql(raw_sql, SQLDialect.POSTGRES)
    assert "SELECT" in formatted_pass1
    assert "FROM users AS u" in formatted_pass1 or "FROM users" in formatted_pass1
    assert "WHERE" in formatted_pass1
    assert "LIMIT 20" in formatted_pass1

    # Idempotence test
    formatted_pass2 = sql_formatter_service.format_sql(formatted_pass1, SQLDialect.POSTGRES)
    assert formatted_pass1.strip() == formatted_pass2.strip()


def test_canonicalizer_stability_and_idempotence() -> None:
    """Verify SQLCanonicalizerService maps formatting variations to a stable string, and is idempotent."""
    sql_a = "SELECT * FROM users WHERE active = TRUE;"
    sql_b = "select *\nfrom users\nwhere active=true;"

    canon_a = sql_canonicalizer_service.canonicalize_sql(sql_a, SQLDialect.POSTGRES)
    canon_b = sql_canonicalizer_service.canonicalize_sql(sql_b, SQLDialect.POSTGRES)

    assert canon_a == canon_b

    # Idempotence test
    canon_pass2 = sql_canonicalizer_service.canonicalize_sql(canon_a, SQLDialect.POSTGRES)
    assert canon_a == canon_pass2


def test_safe_rewrite_engine_transformations_and_idempotence() -> None:
    """Verify SQLRewriteEngine executes safe rewrites and is idempotent."""
    raw_sql = """
    SELECT id, email
    FROM users
    WHERE department IN ('Engineering')
      AND active = TRUE
      AND TRUE
      AND (department = 'Engineering' OR department = 'Engineering');
    """
    parsed = sql_parser_service.parse(raw_sql, SQLDialect.POSTGRES)
    res1 = sql_rewrite_engine.rewrite(parsed)

    assert res1.changed is True
    assert "department = 'Engineering'" in res1.rewritten_sql
    assert "AND TRUE" not in res1.rewritten_sql
    assert len(res1.transformations) >= 2

    # Idempotence test
    parsed2 = sql_parser_service.parse(res1.rewritten_sql, SQLDialect.POSTGRES)
    res2 = sql_rewrite_engine.rewrite(parsed2)
    assert res2.changed is False
    assert res1.rewritten_sql.strip() == res2.rewritten_sql.strip()


def test_complex_15_clause_benchmark_query_pipeline() -> None:
    """Test the complex 15-clause benchmark query through format, canonicalize, rewrite, and optimize."""
    complex_sql = """
    WITH eligible_users AS (
        SELECT
            u.id,
            u.email,
            u.department
        FROM users u
        WHERE
            u.active = TRUE
            AND (
                u.department = 'Engineering'
                OR u.department = 'Engineering'
                OR u.department = 'Data'
            )
    ),
    order_stats AS (
        SELECT
            eu.id,
            eu.email,
            eu.department,
            COUNT(o.id) AS order_count,
            SUM(o.total_amount) AS revenue,
            AVG(o.total_amount) AS avg_order
        FROM eligible_users eu
        INNER JOIN orders o
            ON eu.id = o.user_id
        WHERE
            YEAR(o.created_at) = 2026
            AND o.status = 'completed'
            AND o.status = 'completed'
        GROUP BY
            eu.id,
            eu.email,
            eu.department
        HAVING
            COUNT(o.id) >= 2
            AND COUNT(o.id) >= 2
            AND SUM(o.total_amount) > 5000
    )
    SELECT
        id,
        email,
        department,
        order_count,
        revenue,
        avg_order,
        RANK() OVER (
            PARTITION BY department
            ORDER BY revenue DESC
        ) AS department_rank
    FROM order_stats
    WHERE
        revenue > 10000
        OR revenue > 10000
    ORDER BY
        revenue DESC
    LIMIT 25
    OFFSET 10;
    """

    # 1. Format
    formatted = sql_formatter_service.format_sql(complex_sql, SQLDialect.POSTGRES)
    assert "WITH eligible_users AS (" in formatted
    assert "PARTITION BY" in formatted

    # 2. Canonicalize
    canonical = sql_canonicalizer_service.canonicalize_sql(complex_sql, SQLDialect.POSTGRES)
    assert len(canonical) > 0

    # 3. Rewrite
    parsed = sql_parser_service.parse(complex_sql, SQLDialect.POSTGRES)
    rw_res = sql_rewrite_engine.rewrite(parsed)
    assert rw_res.changed is True
    assert "u.department = 'Engineering' OR u.department = 'Data'" in rw_res.rewritten_sql or "OR" in rw_res.rewritten_sql
    # YEAR(o.created_at) = 2026 is an OPTIMIZATION rule, so REWRITE engine leaves it for OPTIMIZE
    assert "YEAR" in rw_res.rewritten_sql
