from app.models.optimize import SQLDialect
from app.services.ai.validator import ai_optimization_validator
from app.services.schema_analyzer import schema_analyzer_service
from app.services.sql_parser import sql_parser_service


def test_validate_valid_candidate_sql() -> None:
    """Test that a syntactically and semantically valid candidate SQL is accepted."""
    orig_sql = "SELECT * FROM users WHERE id = 10;"
    candidate_sql = "SELECT id, email FROM users WHERE id = 10;"
    orig_parsed = sql_parser_service.parse(orig_sql, SQLDialect.POSTGRES)

    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    is_valid, reject_reason, reparsed = ai_optimization_validator.validate(
        candidate_sql, orig_parsed, schema
    )

    assert is_valid is True
    assert reject_reason is None
    assert reparsed is not None


def test_validate_malformed_syntax_candidate_rejected() -> None:
    """Test that malformed syntax from AI is rejected."""
    orig_sql = "SELECT id FROM users;"
    candidate_sql = "SELECT FROM WHERE;"
    orig_parsed = sql_parser_service.parse(orig_sql, SQLDialect.POSTGRES)

    is_valid, reject_reason, _ = ai_optimization_validator.validate(
        candidate_sql, orig_parsed, None
    )

    assert is_valid is False
    assert "syntax errors" in (reject_reason or "")


def test_validate_statement_type_mismatch_rejected() -> None:
    """Test that candidate changing statement type (e.g. SELECT to DELETE) is rejected."""
    orig_sql = "SELECT id FROM users WHERE active = false;"
    candidate_sql = "DELETE FROM users WHERE active = false;"
    orig_parsed = sql_parser_service.parse(orig_sql, SQLDialect.POSTGRES)

    is_valid, reject_reason, _ = ai_optimization_validator.validate(
        candidate_sql, orig_parsed, None
    )

    assert is_valid is False
    assert "changed statement type" in (reject_reason or "")


def test_validate_unknown_table_rejected_with_schema() -> None:
    """Test that candidate referencing non-existent table is rejected when schema is provided."""
    orig_sql = "SELECT id FROM users;"
    candidate_sql = "SELECT id FROM nonexistent_table;"
    orig_parsed = sql_parser_service.parse(orig_sql, SQLDialect.POSTGRES)

    ddl = "CREATE TABLE users (id INT PRIMARY KEY);"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    is_valid, reject_reason, _ = ai_optimization_validator.validate(
        candidate_sql, orig_parsed, schema
    )

    assert is_valid is False
    assert "nonexistent_table" in (reject_reason or "")


def test_validate_unknown_column_rejected_with_schema() -> None:
    """Test that candidate referencing non-existent column is rejected when schema is provided."""
    orig_sql = "SELECT * FROM users;"
    candidate_sql = "SELECT id, hallucinated_col FROM users;"
    orig_parsed = sql_parser_service.parse(orig_sql, SQLDialect.POSTGRES)

    ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
    schema = schema_analyzer_service.parse_ddl(ddl, SQLDialect.POSTGRES)

    is_valid, reject_reason, _ = ai_optimization_validator.validate(
        candidate_sql, orig_parsed, schema
    )

    assert is_valid is False
    assert "hallucinated_col" in (reject_reason or "")
