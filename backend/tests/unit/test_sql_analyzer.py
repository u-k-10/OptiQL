from app.models.optimize import IssueSeverity, SQLDialect
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_analyzer_select_star() -> None:
    """Test detection of SELECT * and table.* wildcard projections."""
    sql = "SELECT * FROM users;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "SELECT_STAR"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.MEDIUM
    assert "wildcard (*)" in issues[0].message


def test_analyzer_table_wildcard() -> None:
    """Test detection of table-qualified wildcard projection (e.g. users.*)."""
    sql = "SELECT users.* FROM users;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "SELECT_STAR"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.MEDIUM


def test_analyzer_leading_wildcard_like() -> None:
    """Test detection of leading wildcards in LIKE/ILIKE predicates."""
    sql = "SELECT id FROM users WHERE name LIKE '%john%' OR code ILIKE '_admin';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "LEADING_WILDCARD_LIKE"]
    assert len(issues) >= 1
    assert issues[0].severity == IssueSeverity.MEDIUM


def test_analyzer_prefix_like_not_flagged() -> None:
    """Test that standard prefix LIKE (no leading wildcard) is NOT flagged."""
    sql = "SELECT id FROM users WHERE name LIKE 'john%';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "LEADING_WILDCARD_LIKE"]
    assert len(issues) == 0


def test_analyzer_function_on_filter_column() -> None:
    """Test detection of non-sargable functions applied to columns in filter predicates."""
    sql = "SELECT id FROM users WHERE LOWER(email) = 'test@example.com';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "FUNCTION_ON_FILTER_COLUMN"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.MEDIUM
    assert "LOWER(email)" in (issues[0].location or "")


def test_analyzer_raw_column_comparison_not_flagged() -> None:
    """Test that direct column comparisons do not trigger FUNCTION_ON_FILTER_COLUMN."""
    sql = "SELECT id FROM users WHERE email = 'test@example.com' AND age >= 18;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "FUNCTION_ON_FILTER_COLUMN"]
    assert len(issues) == 0


def test_analyzer_cartesian_comma_join() -> None:
    """Test detection of unconstrained comma joins producing a Cartesian product."""
    sql = "SELECT u.id, o.id FROM users u, orders o;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "CARTESIAN_PRODUCT"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.HIGH


def test_analyzer_explicit_cross_join() -> None:
    """Test informational handling of explicit CROSS JOIN."""
    sql = "SELECT u.id, o.id FROM users u CROSS JOIN orders o;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "CARTESIAN_PRODUCT"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.LOW


def test_analyzer_comma_join_with_where_not_cartesian() -> None:
    """Test that comma join with WHERE join condition is not flagged as Cartesian."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "CARTESIAN_PRODUCT"]
    assert len(issues) == 0


def test_analyzer_correlated_subquery() -> None:
    """Test detection of correlated subqueries referencing outer table alias."""
    sql = """
    SELECT u.id, u.name
    FROM users u
    WHERE EXISTS (
        SELECT 1
        FROM orders o
        WHERE o.user_id = u.id AND o.amount > 50
    );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "CORRELATED_SUBQUERY"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.MEDIUM


def test_analyzer_non_correlated_subquery_not_flagged() -> None:
    """Test that independent non-correlated subqueries do not trigger CORRELATED_SUBQUERY."""
    sql = """
    SELECT u.id, u.name
    FROM users u
    WHERE u.id IN (
        SELECT o.user_id
        FROM orders o
        WHERE o.amount > 50
    );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "CORRELATED_SUBQUERY"]
    assert len(issues) == 0


def test_analyzer_unfiltered_update() -> None:
    """Test detection of UPDATE statement without WHERE clause."""
    sql = "UPDATE users SET active = FALSE;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "UNFILTERED_DML"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.HIGH


def test_analyzer_unfiltered_delete() -> None:
    """Test detection of DELETE statement without WHERE clause."""
    sql = "DELETE FROM users;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "UNFILTERED_DML"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.HIGH


def test_analyzer_filtered_update_not_flagged() -> None:
    """Test that UPDATE with a WHERE clause is NOT flagged as UNFILTERED_DML."""
    sql = "UPDATE users SET active = FALSE WHERE id = 100;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "UNFILTERED_DML"]
    assert len(issues) == 0


def test_analyzer_select_1_clean() -> None:
    """Test that SELECT 1 produces zero false positive issues."""
    sql = "SELECT 1;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    assert len(result.issues) == 0


def test_analyzer_clean_query_zero_issues() -> None:
    """Test that a well-formed query produces zero false positive issues."""
    sql = "SELECT id, name FROM users WHERE email = 'alice@example.com' LIMIT 10;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    assert len(result.issues) == 0


def test_analyzer_deep_nesting() -> None:
    """Test detection of deeply nested subqueries (>= 3 levels)."""
    sql = """
    SELECT * FROM t1 WHERE a IN (
        SELECT b FROM t2 WHERE c IN (
            SELECT d FROM t3 WHERE e IN (
                SELECT f FROM t4
            )
        )
    );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = sql_analyzer_service.analyze(parsed)

    issues = [i for i in result.issues if i.type == "DEEP_QUERY_NESTING"]
    assert len(issues) == 1
    assert issues[0].severity == IssueSeverity.LOW
