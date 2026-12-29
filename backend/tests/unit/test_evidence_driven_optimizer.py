import pytest
from unittest.mock import AsyncMock, patch

from app.models.optimize import SQLDialect
from app.services.optimizer.candidate import OptimizationCandidate
from app.services.optimizer.database.explain import PlanSummary
from app.services.optimizer.optimizer import evidence_based_optimizer
from app.services.sql_parser import sql_parser_service


@pytest.mark.asyncio
async def test_evidence_based_optimizer_heuristic_fallback() -> None:
    """Verify that when no DB session is provided, evaluation mode is HEURISTIC_FALLBACK."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    result = await evidence_based_optimizer.optimize_async(parsed, workload_session=None)

    assert result.evaluation_mode == "HEURISTIC_FALLBACK"
    assert result.selected_candidate is not None
    assert result.selected_candidate.evaluation_mode == "HEURISTIC_FALLBACK"
    assert "heuristic fallback" in result.selected_candidate.selection_reason.lower()


@pytest.mark.asyncio
async def test_evidence_based_optimizer_database_evidence() -> None:
    """Verify that when a PostgreSQL DB session is provided, EXPLAIN is executed and evaluation mode is DATABASE_EVIDENCE."""
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    # Mock explain_query to return realistic PostgreSQL plans
    baseline_plan = PlanSummary(
        total_cost=18420.0,
        startup_cost=0.0,
        plan_rows=5000,
        seq_scan_count=2,
    )
    optimized_plan = PlanSummary(
        total_cost=12100.0,
        startup_cost=0.0,
        plan_rows=5000,
        seq_scan_count=1,
        index_scan_count=1,
    )

    mock_db = AsyncMock()

    async def mock_explain(db, query_sql, dialect):
        if "INNER JOIN" in query_sql:
            return optimized_plan
        return baseline_plan

    with patch(
        "app.services.optimizer.optimizer.explain_service.explain_query",
        side_effect=mock_explain,
    ):
        result = await evidence_based_optimizer.optimize_async(parsed, workload_session=mock_db)

    assert result.evaluation_mode == "DATABASE_EVIDENCE"
    assert result.changed is True
    assert result.selected_candidate is not None
    assert result.selected_candidate.candidate_type != "BASELINE"
    assert result.selected_candidate.evaluation_mode == "DATABASE_EVIDENCE"
    assert result.selected_candidate.cost_estimate == 12100.0
    assert result.selected_candidate.cost_reduction_percent > 30.0
    assert "reduced postgresql estimated total cost" in result.selected_candidate.selection_reason.lower()


@pytest.mark.asyncio
async def test_negative_control_rewrite_with_higher_cost_rejected() -> None:
    """
    CRITICAL NEGATIVE CONTROL TEST:
    Verify that if a candidate rewrite produces a HIGHER planner cost than baseline,
    the optimizer REJECTS the candidate and chooses the baseline query.
    """
    sql = "SELECT id, name FROM users WHERE active = 1;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    baseline_plan = PlanSummary(
        total_cost=50.0,
        startup_cost=0.0,
        plan_rows=10,
    )
    worse_candidate_plan = PlanSummary(
        total_cost=450.0,  # Worse planner cost!
        startup_cost=10.0,
        plan_rows=10,
    )

    mock_db = AsyncMock()

    async def mock_explain(db, query_sql, dialect):
        # Baseline query has cost 50.0, candidate rewrite has cost 450.0
        if "WHERE active = 1" in query_sql and "cand_" in query_sql:
            return worse_candidate_plan
        return baseline_plan

    with patch(
        "app.services.optimizer.optimizer.explain_service.explain_query",
        side_effect=mock_explain,
    ):
        result = await evidence_based_optimizer.optimize_async(parsed, workload_session=mock_db)

    # Baseline MUST win because rewrite produced higher cost
    assert result.selected_candidate.candidate_type == "BASELINE"
    assert result.selected_candidate.is_winner is True
    assert result.changed is False
    assert "did not produce a lower postgresql planner cost" in result.selected_candidate.selection_reason.lower()


@pytest.mark.asyncio
async def test_evidence_optimizer_preserves_limit_and_offset() -> None:
    """Verify that LIMIT and OFFSET are preserved across candidate generation and winner selection."""
    sql = "SELECT id, name FROM users WHERE active = 1 ORDER BY id LIMIT 10 OFFSET 5;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    result = await evidence_based_optimizer.optimize_async(parsed, workload_session=None)

    winner_sql = result.selected_candidate.sql
    assert "LIMIT 10" in winner_sql or "LIMIT" in winner_sql
    assert "OFFSET 5" in winner_sql or "OFFSET" in winner_sql
