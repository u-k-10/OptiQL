"""Regression tests for P1 AI safety: AI candidates can never bypass
deterministic validation, and AI failure never breaks deterministic results."""
import pytest

from app.models.optimize import SQLDialect
from app.services.optimizer import evidence_based_optimizer
from app.services.sql_parser import sql_parser_service

COMMA_JOIN = "SELECT u.id, o.total_amount FROM users u, orders o WHERE u.id = o.user_id;"


def _run(ai_candidate_sql, sql=COMMA_JOIN, schema_ddl=None):
    import asyncio

    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    return asyncio.run(
        evidence_based_optimizer.optimize_async(
            parsed,
            ai_candidate_sql=ai_candidate_sql,
            schema_ddl=schema_ddl,
        )
    )


def _rejected_reasons(result):
    return {
        c.candidate_id: (c.validation_status, c.validation_reason or "")
        for c in result.candidates
        if c.candidate_type == "AI_SUGGESTED"
    }


def test_ai_candidate_dropping_predicate_is_rejected() -> None:
    """AI must not be able to strip the join predicate (even on SELECT *)."""
    sql = "SELECT * FROM users u, orders o WHERE u.id = o.user_id;"
    res = _run("SELECT * FROM users u, orders o;", sql=sql)
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert reason
    # The winner is a validated non-AI candidate (deterministic pipeline or
    # baseline) — never the rejected AI rewrite.
    assert res.selected_candidate.candidate_type != "AI_SUGGESTED"


def test_select_star_does_not_bypass_validation() -> None:
    """The removed carve-out must stay removed: SELECT * gets no AI exemption."""
    sql = "SELECT * FROM users u, orders o WHERE u.id = o.user_id AND o.total_amount > 5;"
    res = _run("SELECT * FROM users u, orders o WHERE u.id = o.user_id;", sql=sql)
    status, _ = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert res.selected_candidate.candidate_type != "AI_SUGGESTED"


def test_ai_candidate_changing_limit_is_rejected() -> None:
    sql = "SELECT id FROM users WHERE active = 1 LIMIT 10;"
    res = _run("SELECT id FROM users WHERE active = 1 LIMIT 5;", sql=sql)
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert "LIMIT" in reason


def test_ai_candidate_removing_offset_is_rejected() -> None:
    sql = "SELECT id FROM users WHERE active = 1 LIMIT 10 OFFSET 5;"
    res = _run("SELECT id FROM users WHERE active = 1 LIMIT 10;", sql=sql)
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert "OFFSET" in reason


def test_ai_candidate_changing_statement_type_is_rejected() -> None:
    """A type-changing AI candidate is rejected at the entry gate: it must
    never enter the validated candidate pool."""
    res = _run("DELETE FROM users WHERE id = 1;")
    assert "cand_ai_suggested" not in {c.candidate_id for c in res.candidates}
    assert any("rejected" in w.lower() for w in res.warnings)
    assert res.selected_candidate.candidate_type != "AI_SUGGESTED"


def test_ai_candidate_weakening_join_is_rejected() -> None:
    sql = (
        "SELECT u.id FROM users u LEFT JOIN orders o ON u.id = o.user_id "
        "WHERE o.total_amount > 5;"
    )
    # INNER JOIN would drop unmatched LEFT JOIN rows -> must be rejected.
    res = _run(
        "SELECT u.id FROM users u INNER JOIN orders o ON u.id = o.user_id "
        "WHERE o.total_amount > 5;",
        sql=sql,
    )
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert reason
    assert res.selected_candidate.candidate_type == "BASELINE"


def test_unparseable_ai_candidate_does_not_break_deterministic_optimization() -> None:
    parsed = sql_parser_service.parse(COMMA_JOIN, SQLDialect.POSTGRES)
    res = evidence_based_optimizer.optimize(
        parsed, ai_candidate_sql="THIS IS NOT SQL AT ALL {{{"
    )
    # Deterministic pipeline still applied.
    assert res.changed is True
    assert res.optimized_sql is not None
    assert "INNER JOIN" in res.optimized_sql
    assert any("rejected" in w.lower() for w in res.warnings)


def test_baseline_remains_available_after_ai_rejection() -> None:
    res = _run("SELECT * FROM users u, orders o;")
    baseline = next(c for c in res.candidates if c.candidate_type == "BASELINE")
    assert baseline.validation_status == "VALIDATED"
    assert res.optimized_sql is None or "INNER JOIN" in (res.optimized_sql or "")
    # The rejected AI rewrite is never the selected candidate.
    assert res.selected_candidate.candidate_type != "AI_SUGGESTED"


def test_execution_equivalence_layer_rejects_broken_ai_candidate() -> None:
    """The optional runtime execution-equivalence check (isolated SQLite
    sandbox built from user DDL) rejects AI SQL that passes static checks but
    fails execution — here an undefined function."""
    ddl = (
        "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
        "CREATE TABLE orders (id INT PRIMARY KEY, user_id INT, total_amount NUMERIC(10,2));"
    )
    # pg_sleep does not exist in the SQLite sandbox; static invariants still
    # hold (same tables, same predicates, superset projection), so only the
    # execution layer can catch this.
    res = _run(
        "SELECT u.id, o.total_amount, pg_sleep(0) FROM users u, orders o "
        "WHERE u.id = o.user_id;",
        schema_ddl=ddl,
    )
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "REJECTED"
    assert "execution-equivalence" in reason


def test_execution_equivalence_layer_passes_valid_ai_candidate() -> None:
    ddl = (
        "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));"
        "CREATE TABLE orders (id INT PRIMARY KEY, user_id INT, total_amount NUMERIC(10,2));"
    )
    res = _run(
        "SELECT u.id, o.total_amount FROM users u INNER JOIN orders o "
        "ON u.id = o.user_id;",
        schema_ddl=ddl,
    )
    status, reason = _rejected_reasons(res)["cand_ai_suggested"]
    assert status == "VALIDATED"
    assert reason == ""
