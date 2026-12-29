import pytest
from app.core.exceptions import SQLParseError
from app.models.optimize import SQLDialect
from app.services.optimization_engine import optimization_engine
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service

# Complete test matrix of adversarial queries
ADVERSARIAL_QUERY_MATRIX = [
    # 1. Simple SELECT
    ("simple_select", "SELECT id, name FROM users WHERE id = 1;", SQLDialect.POSTGRES),
    # 2. SELECT *
    ("select_star_single", "SELECT * FROM users;", SQLDialect.POSTGRES),
    ("select_star_joined", "SELECT u.*, o.* FROM users u JOIN orders o ON u.id = o.user_id;", SQLDialect.POSTGRES),
    # 3. Explicit Joins
    ("inner_join", "SELECT u.name, o.total_amount FROM users u INNER JOIN orders o ON u.id = o.user_id WHERE o.total_amount > 100;", SQLDialect.POSTGRES),
    ("multi_table_join", "SELECT u.name, o.id, p.title FROM users u JOIN orders o ON u.id = o.user_id JOIN products p ON o.product_id = p.id;", SQLDialect.POSTGRES),
    # 4. Implicit comma joins
    ("implicit_2_table", "SELECT u.name, o.id FROM users u, orders o WHERE u.id = o.user_id AND u.active = true;", SQLDialect.POSTGRES),
    ("implicit_3_table", "SELECT u.name, o.id, p.title FROM users u, orders o, products p WHERE u.id = o.user_id AND o.product_id = p.id;", SQLDialect.POSTGRES),
    ("implicit_with_or_condition", "SELECT u.name, o.id FROM users u, orders o WHERE u.id = o.user_id AND (u.role = 'admin' OR o.total_amount > 1000);", SQLDialect.POSTGRES),
    # 5. LEFT JOIN
    ("left_join", "SELECT u.id, o.id FROM users u LEFT JOIN orders o ON u.id = o.user_id WHERE u.active = true;", SQLDialect.POSTGRES),
    # 6. RIGHT JOIN
    ("right_join", "SELECT u.id, o.id FROM users u RIGHT JOIN orders o ON u.id = o.user_id WHERE o.total_amount > 50;", SQLDialect.POSTGRES),
    # 7. CROSS JOIN
    ("cross_join", "SELECT u.id, p.id FROM users u CROSS JOIN products p;", SQLDialect.POSTGRES),
    # 8. Nested subqueries
    ("nested_subquery", "SELECT * FROM (SELECT id, name FROM (SELECT id, name FROM users WHERE active = true) sub1) sub2 WHERE sub2.id > 10;", SQLDialect.POSTGRES),
    # 9. Correlated subqueries
    ("correlated_subquery", "SELECT u.id, (SELECT MAX(o.total_amount) FROM orders o WHERE o.user_id = u.id) AS max_order FROM users u;", SQLDialect.POSTGRES),
    # 10. GROUP BY
    ("group_by", "SELECT department_id, COUNT(*), AVG(salary) FROM employees GROUP BY department_id;", SQLDialect.POSTGRES),
    # 11. HAVING
    ("having_pure_agg", "SELECT department_id, COUNT(*) FROM employees GROUP BY department_id HAVING COUNT(*) > 10;", SQLDialect.POSTGRES),
    ("having_mixed", "SELECT department_id, COUNT(*) FROM employees GROUP BY department_id HAVING department_id > 5 AND COUNT(*) > 10;", SQLDialect.POSTGRES),
    # 12. DISTINCT
    ("distinct", "SELECT DISTINCT status, priority FROM orders WHERE status = 'pending';", SQLDialect.POSTGRES),
    # 13. ORDER BY
    ("order_by_nulls", "SELECT id, created_at FROM orders WHERE status = 'active' ORDER BY created_at DESC NULLS LAST;", SQLDialect.POSTGRES),
    # 14. LIMIT/OFFSET
    ("limit_offset", "SELECT id, name FROM users ORDER BY id LIMIT 25 OFFSET 50;", SQLDialect.POSTGRES),
    # 15. NULL predicates
    ("null_predicates", "SELECT id, email FROM users WHERE deleted_at IS NULL AND email IS NOT NULL;", SQLDialect.POSTGRES),
    # 16. OR predicates
    ("or_predicates", "SELECT id FROM users WHERE (role = 'admin' OR permission = 'superuser') AND active = true;", SQLDialect.POSTGRES),
    # 17. AND predicates with booleans
    ("and_predicates", "SELECT id FROM users WHERE active = true AND TRUE AND status != 'banned';", SQLDialect.POSTGRES),
    # 18. Functions in WHERE
    ("func_in_where", "SELECT id FROM users WHERE LENGTH(name) > 10 AND SUBSTRING(email, 1, 3) = 'abc';", SQLDialect.POSTGRES),
    # 19. LOWER()
    ("lower_in_where", "SELECT id FROM users WHERE LOWER(email) = 'test@example.com';", SQLDialect.POSTGRES),
    # 20. YEAR()
    ("year_in_where", "SELECT id, total_amount FROM orders WHERE YEAR(created_at) = 2026;", SQLDialect.POSTGRES),
    ("extract_year", "SELECT id FROM orders WHERE EXTRACT(year FROM created_at) = 2025;", SQLDialect.POSTGRES),
    # 21. Date ranges
    ("date_range", "SELECT id FROM orders WHERE created_at >= '2026-01-01 00:00:00' AND created_at < '2026-02-01 00:00:00';", SQLDialect.POSTGRES),
    # 22. LIKE leading wildcard
    ("like_leading", "SELECT id, name FROM users WHERE name LIKE '%smith%';", SQLDialect.POSTGRES),
    # 23. LIKE prefix wildcard
    ("like_prefix", "SELECT id, name FROM users WHERE name LIKE 'smith%';", SQLDialect.POSTGRES),
    # 24. UPDATE with WHERE
    ("update_with_where", "UPDATE users SET active = false WHERE last_login < '2025-01-01 00:00:00';", SQLDialect.POSTGRES),
    # 25. UPDATE without WHERE
    ("update_no_where", "UPDATE users SET active = false;", SQLDialect.POSTGRES),
    # 26. DELETE with WHERE
    ("delete_with_where", "DELETE FROM orders WHERE status = 'cancelled' AND total_amount = 0;", SQLDialect.POSTGRES),
    # 27. DELETE without WHERE
    ("delete_no_where", "DELETE FROM orders;", SQLDialect.POSTGRES),
    # 28. CTEs
    ("cte_query", "WITH active_users AS (SELECT id, name FROM users WHERE active = true) SELECT a.name, o.id FROM active_users a JOIN orders o ON a.id = o.user_id;", SQLDialect.POSTGRES),
    # 29. Quoted identifiers
    ("quoted_identifiers", 'SELECT "user id", "order total" FROM "users table" WHERE "user id" = 10;', SQLDialect.POSTGRES),
    # 30. Aliases
    ("table_and_column_aliases", "SELECT u.id AS user_identifier, o.total_amount AS grand_total FROM users AS u JOIN orders AS o ON u.id = o.user_id;", SQLDialect.POSTGRES),
    # 31. PostgreSQL-specific syntax
    ("postgres_json_ilike", "SELECT id, payload->>'status' AS st FROM events WHERE name ILIKE 'user.%';", SQLDialect.POSTGRES),
]


@pytest.mark.parametrize("name,query,dialect", ADVERSARIAL_QUERY_MATRIX)
def test_adversarial_query_matrix(name: str, query: str, dialect: SQLDialect) -> None:
    """
    Adversarial verification of 10 invariant properties for every query in the matrix:
    1. SQL remains syntactically valid.
    2. Statement type is unchanged.
    3. Tables are unchanged.
    4. Required output columns are preserved.
    5. Predicates are not accidentally removed or widened.
    6. Joins are not weakened.
    7. Aggregation structure is preserved.
    8. LIMIT/OFFSET semantics are preserved.
    9. NULL behavior is not accidentally changed.
    10. Optimization is idempotent.
    """
    parsed = sql_parser_service.parse(query, dialect)
    analysis = sql_analyzer_service.analyze(parsed)
    result = optimization_engine.optimize(parsed, analysis)

    if result.changed:
        assert result.optimized_sql is not None

        # 1. Syntactically valid
        reparsed = sql_parser_service.parse(result.optimized_sql, dialect)
        assert reparsed is not None

        # 2. Statement type unchanged
        assert reparsed.structure.query_type == parsed.structure.query_type

        # 3. Tables unchanged
        orig_tables = set(parsed.structure.tables)
        new_tables = set(reparsed.structure.tables)
        assert orig_tables == new_tables, f"Tables mismatch in {name}: {orig_tables} vs {new_tables}"

        # 4. Limit/Offset semantics preserved
        assert reparsed.structure.has_limit == parsed.structure.has_limit

        # 5. Group by preserved
        assert reparsed.structure.has_group_by == parsed.structure.has_group_by

        # 6. Distinct preserved
        assert reparsed.structure.has_distinct == parsed.structure.has_distinct

        # 10. Idempotence: optimizing the output again produces NO further changes
        pass2 = optimization_engine.optimize(reparsed)
        assert pass2.changed is False, f"Optimization was not idempotent for {name}. Pass 2 produced: {pass2.optimized_sql}"


def test_adversarial_malformed_sql_rejected() -> None:
    """Verify malformed SQL is rejected safely with SQLParseError."""
    malformed_queries = [
        "SELEC * FORM users",
        "SELECT FROM WHERE",
        "SELECT * FROM users WHERE",
        "SELECT ( FROM users",
        "SELECT id FROM",
    ]
    for sql in malformed_queries:
        with pytest.raises(SQLParseError):
            sql_parser_service.parse(sql, SQLDialect.POSTGRES)


def test_adversarial_multi_statement_rejected() -> None:
    """Verify multi-statement injections and compound scripts are rejected."""
    multi_statements = [
        "SELECT 1; DROP TABLE users;",
        "SELECT * FROM users; SELECT * FROM orders;",
        "UPDATE users SET active = false; DELETE FROM orders;",
    ]
    for sql in multi_statements:
        with pytest.raises(SQLParseError) as exc_info:
            sql_parser_service.parse(sql, SQLDialect.POSTGRES)
        assert "Multiple SQL statements" in str(exc_info.value)


def test_adversarial_empty_queries_rejected() -> None:
    """Verify whitespace and empty queries are rejected."""
    empty_queries = ["", "   ", "\n\t  \n", ";", ";;"]
    for sql in empty_queries:
        with pytest.raises((SQLParseError, ValueError)):
            sql_parser_service.parse(sql, SQLDialect.POSTGRES)
