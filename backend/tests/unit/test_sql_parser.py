import pytest
from app.core.exceptions import SQLParseError
from app.models.optimize import SQLDialect
from app.services.sql_parser import SQLParserService, sql_parser_service


def test_basic_select_parsing() -> None:
    """Test basic SELECT statement parses correctly with table and column extraction."""
    sql = "SELECT id, name FROM users;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.query_type == "SELECT"
    assert parsed.structure.tables == ["users"]
    assert "id" in parsed.structure.columns
    assert "name" in parsed.structure.columns
    assert parsed.structure.has_where is False
    assert parsed.structure.has_group_by is False
    assert parsed.structure.has_order_by is False
    assert parsed.structure.has_having is False
    assert parsed.structure.has_limit is False
    assert parsed.structure.has_distinct is False
    assert parsed.structure.subquery_count == 0
    assert "SELECT" in parsed.formatted_sql


def test_where_clause_detection() -> None:
    """Test WHERE predicate presence and column extraction."""
    sql = "SELECT id FROM users WHERE active = TRUE AND age >= 18;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.has_where is True
    assert "id" in parsed.structure.columns
    assert "active" in parsed.structure.columns
    assert "age" in parsed.structure.columns


def test_join_detection_and_table_aliases() -> None:
    """Test JOIN clauses, table aliases isolation, and join types."""
    sql = """
    SELECT u.id, u.username, o.total_amount
    FROM users u
    INNER JOIN orders o ON u.id = o.user_id
    LEFT JOIN addresses a ON u.id = a.user_id;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.tables == ["users", "orders", "addresses"]
    assert "id" in parsed.structure.columns
    assert "username" in parsed.structure.columns
    assert "total_amount" in parsed.structure.columns
    assert "user_id" in parsed.structure.columns
    # Ensure aliases u and o are not in columns
    assert "u.id" not in parsed.structure.columns
    assert "o.total_amount" not in parsed.structure.columns

    assert len(parsed.structure.joins) == 2
    assert parsed.structure.joins[0].type == "INNER"
    assert parsed.structure.joins[0].table == "orders"
    assert parsed.structure.joins[1].type == "LEFT"
    assert parsed.structure.joins[1].table == "addresses"


def test_group_by_having_order_by_limit() -> None:
    """Test aggregation, grouping, filtering, ordering, and pagination clauses."""
    sql = """
    SELECT department, count(*) AS total_emps
    FROM employees
    GROUP BY department
    HAVING count(*) > 5
    ORDER BY total_emps DESC
    LIMIT 10;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.has_group_by is True
    assert parsed.structure.has_having is True
    assert parsed.structure.has_order_by is True
    assert parsed.structure.has_limit is True
    assert "department" in parsed.structure.columns


def test_distinct_clause_detection() -> None:
    """Test DISTINCT modifier detection."""
    sql = "SELECT DISTINCT country, city FROM customers;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.has_distinct is True
    assert "country" in parsed.structure.columns
    assert "city" in parsed.structure.columns


def test_subquery_detection() -> None:
    """Test nested subqueries are counted and child tables extracted."""
    sql = """
    SELECT u.id, u.name
    FROM users u
    WHERE u.id IN (
        SELECT user_id
        FROM orders
        WHERE amount > 500
    );
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    assert parsed.structure.subquery_count == 1
    assert "users" in parsed.structure.tables
    assert "orders" in parsed.structure.tables
    assert "id" in parsed.structure.columns
    assert "user_id" in parsed.structure.columns
    assert "amount" in parsed.structure.columns


def test_dml_and_ddl_statement_types() -> None:
    """Test statement classification for non-SELECT queries."""
    insert_sql = "INSERT INTO users (name, email) VALUES ('Alice', 'alice@example.com');"
    assert sql_parser_service.parse(insert_sql, SQLDialect.POSTGRES).structure.query_type == "INSERT"

    update_sql = "UPDATE users SET active = FALSE WHERE id = 10;"
    assert sql_parser_service.parse(update_sql, SQLDialect.POSTGRES).structure.query_type == "UPDATE"

    delete_sql = "DELETE FROM users WHERE id = 10;"
    assert sql_parser_service.parse(delete_sql, SQLDialect.POSTGRES).structure.query_type == "DELETE"

    create_sql = "CREATE TABLE products (id SERIAL PRIMARY KEY, price NUMERIC);"
    assert sql_parser_service.parse(create_sql, SQLDialect.POSTGRES).structure.query_type == "CREATE"


def test_multi_statement_rejection() -> None:
    """Test that multiple statements in a single query payload are rejected."""
    multi_sql = "SELECT 1; SELECT 2;"
    with pytest.raises(SQLParseError) as exc_info:
        sql_parser_service.parse(multi_sql, SQLDialect.POSTGRES)

    assert "Multiple SQL statements detected" in exc_info.value.message


def test_empty_statement_rejection() -> None:
    """Test that comments-only or empty SQL is rejected."""
    comment_sql = "-- just a comment\n/* block comment */"
    with pytest.raises(SQLParseError) as exc_info:
        sql_parser_service.parse(comment_sql, SQLDialect.POSTGRES)

    assert "No executable SQL statement found" in exc_info.value.message


def test_malformed_syntax_error_details() -> None:
    """Test that malformed SQL triggers SQLParseError with details."""
    bad_sql = "SELECT FROM WHERE;"
    with pytest.raises(SQLParseError) as exc_info:
        sql_parser_service.parse(bad_sql, SQLDialect.POSTGRES)

    assert exc_info.value.code == "INVALID_SQL_SYNTAX"
    assert exc_info.value.details is not None


def test_format_and_validate_syntax_methods() -> None:
    """Test format and validate_syntax utility methods."""
    raw_sql = "select id,name from users where active=true"
    formatted = sql_parser_service.format(raw_sql, SQLDialect.POSTGRES, pretty=True)
    assert "SELECT" in formatted
    assert "FROM" in formatted

    assert sql_parser_service.validate_syntax(raw_sql, SQLDialect.POSTGRES) is True
    assert sql_parser_service.validate_syntax("SELECT FROM WHERE", SQLDialect.POSTGRES) is False
