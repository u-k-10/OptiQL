from app.models.optimize import SQLDialect
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.sql_parser import sql_parser_service


def test_semantic_validator_projection_loss_rejected() -> None:
    """Verify that dropping an explicitly requested column from SELECT is rejected."""
    orig = sql_parser_service.parse("SELECT id, email, created_at FROM users WHERE id = 1;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT id, email FROM users WHERE id = 1;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "dropped required output columns" in res.rejection_reason


def test_semantic_validator_predicate_removal_rejected() -> None:
    """Verify that stripping the WHERE clause is rejected."""
    orig = sql_parser_service.parse("SELECT * FROM users WHERE active = true;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT * FROM users;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "stripped the WHERE clause" in res.rejection_reason


def test_semantic_validator_conjunction_predicate_drop_rejected() -> None:
    """Verify that dropping one predicate from a compound AND WHERE clause is rejected."""
    orig = sql_parser_service.parse(
        "SELECT id FROM users WHERE active = true AND status = 'verified' AND department = 'eng';",
        SQLDialect.POSTGRES,
    )
    cand = sql_parser_service.parse(
        "SELECT id FROM users WHERE active = true AND status = 'verified';",
        SQLDialect.POSTGRES,
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "removed filter condition" in res.rejection_reason


def test_semantic_validator_tautological_widening_rejected() -> None:
    """Verify that adding 'OR TRUE' or 'OR 1=1' is rejected as unsafe filter widening."""
    orig = sql_parser_service.parse("SELECT id FROM users WHERE id = 5;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT id FROM users WHERE id = 5 OR TRUE;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "tautological 'OR TRUE'" in res.rejection_reason


def test_semantic_validator_left_to_inner_join_rejected() -> None:
    """Verify that mutating a LEFT JOIN to an INNER JOIN is rejected due to outer row loss risk."""
    orig = sql_parser_service.parse(
        "SELECT u.id, o.id FROM users u LEFT JOIN orders o ON u.id = o.user_id;",
        SQLDialect.POSTGRES,
    )
    cand = sql_parser_service.parse(
        "SELECT u.id, o.id FROM users u INNER JOIN orders o ON u.id = o.user_id;",
        SQLDialect.POSTGRES,
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "unsafely converted LEFT JOIN" in res.rejection_reason


def test_semantic_validator_join_on_removal_rejected() -> None:
    """Verify that removing an ON condition from a join is rejected."""
    orig = sql_parser_service.parse(
        "SELECT u.id, o.id FROM users u JOIN orders o ON u.id = o.user_id;",
        SQLDialect.POSTGRES,
    )
    cand = sql_parser_service.parse(
        "SELECT u.id, o.id FROM users u CROSS JOIN orders o;",
        SQLDialect.POSTGRES,
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False


def test_semantic_validator_window_partition_removal_rejected() -> None:
    """Verify that altering or dropping PARTITION BY from a window function is rejected."""
    orig = sql_parser_service.parse(
        "SELECT id, department, RANK() OVER (PARTITION BY department ORDER BY salary DESC) FROM employees;",
        SQLDialect.POSTGRES,
    )
    cand = sql_parser_service.parse(
        "SELECT id, department, RANK() OVER (ORDER BY salary DESC) FROM employees;",
        SQLDialect.POSTGRES,
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "PARTITION BY" in res.rejection_reason


def test_semantic_validator_group_by_removal_rejected() -> None:
    """Verify that removing GROUP BY is rejected."""
    orig = sql_parser_service.parse("SELECT department, COUNT(*) FROM employees GROUP BY department;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT department, COUNT(*) FROM employees;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "removed GROUP BY" in res.rejection_reason


def test_semantic_validator_having_removal_rejected() -> None:
    """Verify that removing an aggregate HAVING condition is rejected."""
    orig = sql_parser_service.parse("SELECT department, COUNT(*) FROM employees GROUP BY department HAVING COUNT(*) > 5;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT department, COUNT(*) FROM employees GROUP BY department;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "removed aggregate HAVING" in res.rejection_reason


def test_semantic_validator_limit_removal_rejected() -> None:
    """Verify that removing LIMIT clause is rejected."""
    orig = sql_parser_service.parse("SELECT id FROM users LIMIT 10;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("SELECT id FROM users;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "removed LIMIT" in res.rejection_reason


def test_semantic_validator_offset_change_rejected() -> None:
    """Verify that changing OFFSET value is rejected (pagination correctness)."""
    orig = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 10 OFFSET 20;", SQLDialect.POSTGRES
    )
    cand = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 10 OFFSET 5;", SQLDialect.POSTGRES
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "OFFSET" in res.rejection_reason


def test_semantic_validator_offset_removal_rejected() -> None:
    """Verify that removing OFFSET clause is rejected."""
    orig = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 10 OFFSET 20;", SQLDialect.POSTGRES
    )
    cand = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 10;", SQLDialect.POSTGRES
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "OFFSET" in res.rejection_reason


def test_semantic_validator_limit_change_rejected() -> None:
    """Verify that changing LIMIT value is rejected."""
    orig = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 10 OFFSET 20;", SQLDialect.POSTGRES
    )
    cand = sql_parser_service.parse(
        "SELECT id FROM users LIMIT 50 OFFSET 20;", SQLDialect.POSTGRES
    )

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "LIMIT" in res.rejection_reason


def test_semantic_validator_cte_removal_rejected() -> None:
    """Verify that dropping a CTE definition is rejected."""
    orig = sql_parser_service.parse(
        "WITH cte1 AS (SELECT id FROM users WHERE active = true) SELECT * FROM cte1;",
        SQLDialect.POSTGRES,
    )
    cand = sql_parser_service.parse("SELECT * FROM users WHERE active = true;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "CTE" in res.rejection_reason


def test_semantic_validator_statement_type_change_rejected() -> None:
    """Verify that mutating SELECT into UPDATE or DELETE is rejected."""
    orig = sql_parser_service.parse("SELECT * FROM users WHERE active = false;", SQLDialect.POSTGRES)
    cand = sql_parser_service.parse("DELETE FROM users WHERE active = false;", SQLDialect.POSTGRES)

    res = semantic_ai_validator.validate(orig, cand)
    assert res.accepted is False
    assert "Statement type changed" in res.rejection_reason
