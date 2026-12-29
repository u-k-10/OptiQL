"""P1 regression tests: the OPTIMIZE API accepts read-only SELECT/UNION
statements only, while FORMAT/CANONICALIZE remain dialect-broad."""
import pytest

from app.models.optimize import SQLDialect
from app.services.optimizer.canonicalizer.canonicalizer import (
    sql_canonicalizer_service,
)
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.sql_parser import sql_parser_service


REJECTED_STATEMENTS = [
    "INSERT INTO users (id, name) VALUES (1, 'x');",
    "UPDATE users SET name = 'x' WHERE id = 1;",
    "DELETE FROM users WHERE id = 1;",
    "CREATE TABLE evil (id INT);",
    "DROP TABLE users;",
    "ALTER TABLE users ADD COLUMN bad INT;",
    "TRUNCATE TABLE users;",
]

ACCEPTED_STATEMENTS = [
    "SELECT id FROM users WHERE id = 1;",
    "SELECT id FROM users WHERE id = 1 UNION SELECT id FROM users WHERE id = 2;",
    "SELECT id FROM users WHERE id = 1 UNION ALL SELECT id FROM users WHERE id = 2;",
]


@pytest.mark.parametrize(
    "sql,expected_status",
    [
        ("INSERT INTO users (id, name) VALUES (1, 'x');", 400),
        ("UPDATE users SET name = 'x' WHERE id = 1;", 400),
        ("DELETE FROM users WHERE id = 1;", 400),
        ("CREATE TABLE evil (id INT);", 400),
        ("DROP TABLE users;", 400),
        ("ALTER TABLE users ADD COLUMN bad INT;", 400),
        # TRUNCATE is rejected even earlier: the parser refuses it (422).
        ("TRUNCATE TABLE users;", 422),
    ],
)
def test_optimize_rejects_dml_and_ddl(client, sql, expected_status) -> None:
    res = client.post("/api/v1/optimize", json={"query": sql, "dialect": "postgres"})
    assert res.status_code == expected_status
    if expected_status == 400:
        assert "read-only" in res.json()["error"]["message"]


@pytest.mark.parametrize("sql", ACCEPTED_STATEMENTS)
def test_optimize_accepts_read_only_statements(client, sql) -> None:
    res = client.post("/api/v1/optimize", json={"query": sql, "dialect": "postgres"})
    assert res.status_code == 200


def test_format_still_supports_broader_sql(client) -> None:
    """FORMAT is presentation-only and intentionally supports DDL — the
    read-only restriction applies to OPTIMIZE only."""
    res = client.post(
        "/api/v1/format",
        json={"query": "CREATE TABLE t (id INT);", "dialect": "postgres"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "formatted"


def test_canonicalize_still_supports_broader_sql() -> None:
    canon = sql_canonicalizer_service.canonicalize_sql(
        "CREATE TABLE t (id INT);", SQLDialect.POSTGRES
    )
    assert canon


def test_parse_layer_itself_is_not_weakened() -> None:
    """The parser still classifies DML/DDL — the guard lives at the optimize
    boundary, not inside the shared parser."""
    parsed = sql_parser_service.parse(
        "UPDATE users SET name = 'x' WHERE id = 1;", SQLDialect.POSTGRES
    )
    assert parsed.structure.query_type == "UPDATE"
