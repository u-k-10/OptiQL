from app.models.optimize import SQLDialect
from app.services.index_analyzer import index_analyzer_service
from app.services.schema_analyzer import schema_analyzer_service
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_index_recommendation_unindexed_where_column() -> None:
    """Test recommending a B-Tree index for an unindexed filter column."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255), age INT);"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT id, age FROM users WHERE email = 'test@example.com';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    assert len(recommendations) == 1
    assert recommendations[0].table == "users"
    assert recommendations[0].columns == ["email"]
    assert recommendations[0].type == "BTREE"
    assert "idx_users_email" in recommendations[0].suggested_index


def test_index_recommendation_suppressed_if_already_indexed() -> None:
    """Test that no index is recommended if a matching index already exists."""
    ddl = """
    CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));
    CREATE INDEX idx_users_email ON users(email);
    """
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT id FROM users WHERE email = 'test@example.com';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    assert len(recommendations) == 0


def test_index_recommendation_suppressed_for_primary_key() -> None:
    """Test that no redundant index is recommended for primary key columns."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT email FROM users WHERE id = 42;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    assert len(recommendations) == 0


def test_index_recommendation_for_join_key() -> None:
    """Test recommending an index for an unindexed foreign/join key column."""
    ddl = """
    CREATE TABLE users (id INT PRIMARY KEY);
    CREATE TABLE orders (id INT PRIMARY KEY, user_id INT, amount NUMERIC);
    """
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT u.id, o.amount FROM users u JOIN orders o ON u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    order_recs = [r for r in recommendations if r.table == "orders" and "user_id" in r.columns]
    assert len(order_recs) == 1
    assert order_recs[0].type == "BTREE"


def test_index_recommendation_functional_expression_index() -> None:
    """Test recommending a functional/expression index for LOWER(col) filter predicates."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT id FROM users WHERE LOWER(email) = 'test@example.com';"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    expr_recs = [r for r in recommendations if r.type == "EXPRESSION"]
    assert len(expr_recs) == 1
    assert "LOWER(email)" in expr_recs[0].suggested_index


def test_index_recommendation_composite_equality_and_range() -> None:
    """Test recommending a composite index when WHERE combines equality and range filters."""
    ddl = "CREATE TABLE orders (id INT PRIMARY KEY, status VARCHAR(50), created_at TIMESTAMP, amount NUMERIC);"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT id FROM orders WHERE status = 'completed' AND created_at >= '2026-01-01' ORDER BY created_at DESC;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    analysis = sql_analyzer_service.analyze(parsed)

    recommendations = index_analyzer_service.analyze(parsed, analysis, schema)

    comp_recs = [r for r in recommendations if len(r.columns) > 1]
    assert len(comp_recs) >= 1
    assert comp_recs[0].columns == ["status", "created_at"]
    assert "idx_orders_status_created_at" in comp_recs[0].suggested_index

