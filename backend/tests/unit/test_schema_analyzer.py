from app.models.optimize import SQLDialect
from app.services.schema_analyzer import schema_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_parse_ddl_tables_and_columns() -> None:
    """Test extracting tables, columns, data types, and primary keys from DDL."""
    ddl = """
    CREATE TABLE users (
        id SERIAL PRIMARY KEY,
        email VARCHAR(255) NOT NULL,
        created_at TIMESTAMP
    );
    """
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    assert "users" in schema.tables
    user_tbl = schema.tables["users"]
    assert "id" in user_tbl.columns
    assert "email" in user_tbl.columns
    assert "created_at" in user_tbl.columns
    assert user_tbl.columns["email"].nullable is False
    assert user_tbl.primary_key == ["id"]


def test_parse_ddl_foreign_keys_and_indexes() -> None:
    """Test extracting foreign key relations and index definitions from DDL."""
    ddl = """
    CREATE TABLE users (
        id INT PRIMARY KEY,
        email VARCHAR(255)
    );

    CREATE TABLE orders (
        id INT PRIMARY KEY,
        user_id INT REFERENCES users(id),
        total_amount NUMERIC
    );

    CREATE INDEX idx_orders_user ON orders(user_id);
    """
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    assert "orders" in schema.tables
    order_tbl = schema.tables["orders"]
    assert len(order_tbl.foreign_keys) >= 1
    assert order_tbl.foreign_keys[0].target_table == "users"
    assert len(order_tbl.indexes) >= 1
    assert order_tbl.indexes[0].columns == ["user_id"]


def test_validate_query_against_schema_valid() -> None:
    """Test that valid query produces no schema warnings."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT id, email FROM users WHERE id = 1;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    warnings = schema_analyzer_service.validate_query_against_schema(parsed.ast, schema)

    assert len(warnings) == 0


def test_validate_query_against_schema_unknown_table() -> None:
    """Test that query referencing table not in schema produces a warning."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT * FROM orders;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    warnings = schema_analyzer_service.validate_query_against_schema(parsed.ast, schema)

    assert len(warnings) == 1
    assert "orders" in warnings[0]


def test_validate_query_against_schema_unknown_column() -> None:
    """Test that query referencing column not in table produces a warning."""
    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    sql = "SELECT u.id, u.nonexistent_col FROM users u;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    warnings = schema_analyzer_service.validate_query_against_schema(parsed.ast, schema)

    assert len(warnings) == 1
    assert "nonexistent_col" in warnings[0]
