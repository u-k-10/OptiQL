from app.models.optimize import SQLDialect
from app.services.optimization_engine import optimization_engine
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_implicit_join_to_explicit_join_simple() -> None:
    """Test converting comma join with equality predicate to explicit INNER JOIN."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "INNER JOIN orders" in result.optimized_sql
    assert "ON u.id = o.user_id" in result.optimized_sql
    assert len(result.optimizations) == 1
    assert result.optimizations[0].rule_id == "IMPLICIT_JOIN_TO_EXPLICIT_JOIN"


def test_implicit_join_with_extra_where_filter() -> None:
    """Test that non-join filter predicates remain intact in WHERE clause after rewrite."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id AND u.active = true;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert "INNER JOIN orders" in result.optimized_sql
    assert "ON u.id = o.user_id" in result.optimized_sql
    assert "WHERE" in result.optimized_sql
    assert "u.active = TRUE" in result.optimized_sql


def test_date_sargability_rewrite_year_function() -> None:
    """Test rewriting YEAR(created_at) = 2026 into bounded range scan."""
    sql = "SELECT id FROM orders WHERE YEAR(created_at) = 2026;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "created_at >= '2026-01-01 00:00:00'" in result.optimized_sql
    assert "created_at < '2027-01-01 00:00:00'" in result.optimized_sql
    assert any(o.rule_id == "DATE_FUNCTION_TO_RANGE" for o in result.optimizations)


def test_date_sargability_rewrite_extract_year() -> None:
    """Test rewriting EXTRACT(year FROM created_at) = 2025 into bounded range scan."""
    sql = "SELECT id FROM orders WHERE EXTRACT(year FROM created_at) = 2025;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "created_at >= '2025-01-01 00:00:00'" in result.optimized_sql
    assert "created_at < '2026-01-01 00:00:00'" in result.optimized_sql


def test_having_pushdown_to_where() -> None:
    """Test pushing down non-aggregate HAVING predicates to WHERE."""
    sql = "SELECT status, COUNT(*) FROM orders GROUP BY status HAVING status = 'completed' AND COUNT(*) > 5;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "WHERE" in result.optimized_sql
    assert "status = 'completed'" in result.optimized_sql
    assert "HAVING" in result.optimized_sql
    assert "COUNT(*) > 5" in result.optimized_sql
    assert any(o.rule_id == "HAVING_TO_WHERE_PUSHDOWN" for o in result.optimizations)


def test_single_item_in_simplification() -> None:
    """Test simplifying IN ('val') to = 'val'."""
    sql = "SELECT id FROM users WHERE status IN ('active');"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "status = 'active'" in result.optimized_sql
    assert any(o.rule_id == "SINGLE_ITEM_IN_SIMPLIFICATION" for o in result.optimizations)


def test_complex_multi_rule_optimization() -> None:
    """Test the full suite of rules on the classic user test query."""
    sql = """
    SELECT *
    FROM users u, orders o
    WHERE u.id = o.user_id
      AND LOWER(u.email) = 'alex@example.com'
      AND YEAR(o.created_at) = 2026
    ORDER BY o.created_at DESC;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "INNER JOIN orders" in result.optimized_sql
    assert "ON u.id = o.user_id" in result.optimized_sql
    assert "LOWER(u.email) = 'alex@example.com'" in result.optimized_sql
    assert "o.created_at >= '2026-01-01 00:00:00'" in result.optimized_sql
    assert "o.created_at < '2027-01-01 00:00:00'" in result.optimized_sql
    assert len(result.optimizations) == 2
    rule_ids = {o.rule_id for o in result.optimizations}
    assert "IMPLICIT_JOIN_TO_EXPLICIT_JOIN" in rule_ids
    assert "DATE_FUNCTION_TO_RANGE" in rule_ids


def test_multi_dialect_support() -> None:
    """Test parsing and optimizing across MySQL, SQLite, and Snowflake dialects."""
    dialects = [SQLDialect.POSTGRES, SQLDialect.MYSQL, SQLDialect.SQLITE, SQLDialect.SNOWFLAKE, SQLDialect.BIGQUERY]
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"

    for d in dialects:
        parsed = sql_parser_service.parse(sql, d)
        result = optimization_engine.optimize(parsed)
        assert result.changed is True
        assert "JOIN" in result.optimized_sql


def test_redundant_boolean_simplification() -> None:
    """Test that redundant boolean literals (e.g. AND TRUE) are simplified."""
    sql = "SELECT id FROM users WHERE active = true AND TRUE;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "AND TRUE" not in result.optimized_sql
    assert len(result.optimizations) == 1
    assert result.optimizations[0].rule_id == "REDUNDANT_BOOLEAN_SIMPLIFICATION"


def test_select_star_is_not_guessed_or_rewritten() -> None:
    """Test that SELECT * is NOT deterministically rewritten or guessed into arbitrary columns."""
    sql = "SELECT * FROM users;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is False
    assert result.optimized_sql is None


def test_cartesian_join_without_predicates_not_rewritten() -> None:
    """Test that unsafe Cartesian joins (no join predicates) are NOT converted."""
    sql = "SELECT * FROM users, orders;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    result = optimization_engine.optimize(parsed, analysis)

    assert result.changed is False
    assert result.optimized_sql is None


def test_idempotence_of_optimization_engine() -> None:
    """Test that optimizing an already optimized query produces no further changes."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed1 = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis1 = sql_analyzer_service.analyze(parsed1)
    result1 = optimization_engine.optimize(parsed1, analysis1)

    assert result1.changed is True
    assert result1.optimized_sql is not None

    # Second pass
    parsed2 = sql_parser_service.parse(result1.optimized_sql, SQLDialect.POSTGRES)
    analysis2 = sql_analyzer_service.analyze(parsed2)
    result2 = optimization_engine.optimize(parsed2, analysis2)

    assert result2.changed is False
    assert result2.optimized_sql is None


def test_predicate_deduplication() -> None:
    """Test removing duplicate filter conditions in compound WHERE clause."""
    sql = "SELECT id FROM users WHERE active = true AND status = 'verified' AND active = true;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert any(o.rule_id == "PREDICATE_DEDUPLICATION" for o in result.optimizations)


def test_date_scalar_function_to_range() -> None:
    """Test rewriting DATE(created_at) = '2026-03-15' into single-day bounded range scan."""
    sql = "SELECT id FROM orders WHERE DATE(created_at) = '2026-03-15';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = optimization_engine.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert "created_at >= '2026-03-15 00:00:00'" in result.optimized_sql
    assert "created_at < '2026-03-16 00:00:00'" in result.optimized_sql

