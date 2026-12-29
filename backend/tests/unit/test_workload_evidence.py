"""Regression tests for the P0 workload-database evidence architecture.

Proves that:
- the application DB session is never passed to the optimizer evidence path,
- missing/unavailable workload DB -> explicit HEURISTIC_FALLBACK,
- EXPLAIN failures never crash and never silently produce evidence,
- a successful explicit PostgreSQL workload connection -> DATABASE_EVIDENCE,
- planner cost is never labeled as execution time,
- heuristic mode never selects cosmetic zero-improvement rewrites.
"""
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.db.session import workload_engine, workload_session_scope
from app.models.optimize import SQLDialect
from app.services.optimizer.cost_model import CostEstimate
from app.services.optimizer.database.explain import PlanSummary, explain_service
from app.services.optimizer.optimizer import evidence_based_optimizer
from app.services.sql_parser import sql_parser_service


class _FakeResult:
    def __init__(self, payload):
        self._payload = payload

    def scalar(self):
        return self._payload


class FakeWorkloadSession:
    """Stand-in for an AsyncSession bound to a real PostgreSQL workload DB."""

    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.executed = []

    async def execute(self, stmt):
        self.executed.append(str(stmt))
        if self.error is not None:
            raise self.error
        return _FakeResult(self.payload)


def _pg_plan_payload(total_cost: float, rows: int = 5000) -> str:
    """Realistic EXPLAIN (FORMAT JSON) output shape from PostgreSQL."""
    return json.dumps(
        [
            {
                "Plan": {
                    "Node Type": "Nested Loop",
                    "Total Cost": total_cost,
                    "Startup Cost": 0.0,
                    "Plan Rows": rows,
                    "Plan Width": 64,
                }
            }
        ]
    )


def _parse_comma_join():
    sql = "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;"
    return sql_parser_service.parse(sql, SQLDialect.POSTGRES)



# ---------------------------------------------------------------------------
# 1. Application DB is not passed as workload DB
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_workload_db_configured_yields_none_session() -> None:
    """When WORKLOAD_DATABASE_URL is absent, the scope yields None, no engine.

    This test mocks the workload engine to None so it passes regardless of
    whether a real workload DB is configured in the environment.
    """
    # Patch the workload_engine in the session module AND in this test's
    # namespace (since it was imported at module load time)
    with patch("app.db.session.workload_engine", None):
        # Re-read the patched value
        from app.db import session as db_mod
        assert db_mod.workload_engine is None
        async with workload_session_scope() as session:
            assert session is None


@pytest.mark.asyncio
async def test_optimizer_never_executes_explain_without_workload_session() -> None:
    """The evidence path must not touch any database unless an explicit
    workload session is provided (application DB excluded by design)."""
    parsed = _parse_comma_join()

    with patch(
        "app.services.optimizer.optimizer.explain_service.explain_query",
        new_callable=AsyncMock,
    ) as spy:
        result = await evidence_based_optimizer.optimize_async(parsed)

    spy.assert_not_called()
    assert result.evaluation_mode == "HEURISTIC_FALLBACK"


def test_optimize_endpoint_passes_no_application_session(client) -> None:
    """End-to-end proof: the API layer hands the optimizer a workload session
    derived from WORKLOAD_DATABASE_URL (None in tests), never the application
    AsyncSession dependency.

    This test mocks workload_session_scope to yield None so the assertion is
    deterministic regardless of whether a real workload DB is configured.
    """
    import asyncio
    from app.services.optimizer.optimizer import EvidenceBasedOptimizer

    parsed = sql_parser_service.parse(
        "SELECT id FROM users WHERE id = 1;", SQLDialect.POSTGRES
    )
    canned = asyncio.run(evidence_based_optimizer.optimize_async(parsed))
    captured = {}

    def spy(*args, **kwargs):
        captured["workload_session"] = kwargs.get("workload_session")
        return canned

    # Mock the workload_session_scope so the API gets None (simulating no
    # workload DB) regardless of environment configuration. This proves the
    # API passes a workload session (or None), never the application DB session.
    class _NoneWorkloadScope:
        def __call__(self):
            from unittest.mock import AsyncMock
            cm = AsyncMock()
            cm.__aenter__ = AsyncMock(return_value=None)
            cm.__aexit__ = AsyncMock(return_value=None)
            return cm

    with patch(
        "app.api.v1.endpoints.optimize.workload_session_scope",
        _NoneWorkloadScope(),
    ):
        with patch.object(EvidenceBasedOptimizer, "optimize_async", side_effect=spy):
            res = client.post(
                "/api/v1/optimize",
                json={"query": "SELECT id FROM users WHERE id = 1;", "dialect": "postgres"},
            )

    assert res.status_code == 200
    # The workload session was mocked to None -> proves the API passes workload
    # session (not application DB session) to the optimizer.
    assert captured["workload_session"] is None



# ---------------------------------------------------------------------------
# 2. Missing workload DB -> heuristic mode + explicit API warning
# ---------------------------------------------------------------------------


def test_missing_workload_db_heuristic_mode_with_explicit_warning(client) -> None:
    """When no workload DB is available (mocked to None), the API must report
    HEURISTIC_FALLBACK with an explicit warning.

    This test mocks workload_session_scope to yield None so the result is
    deterministic regardless of environment configuration.
    """
    class _NoneWorkloadScope:
        def __call__(self):
            from unittest.mock import AsyncMock
            cm = AsyncMock()
            cm.__aenter__ = AsyncMock(return_value=None)
            cm.__aexit__ = AsyncMock(return_value=None)
            return cm

    with patch(
        "app.api.v1.endpoints.optimize.workload_session_scope",
        _NoneWorkloadScope(),
    ):
        res = client.post(
            "/api/v1/optimize",
            json={
                "query": "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;",
                "dialect": "postgres",
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["plan_comparison"]["evaluation_mode"] == "HEURISTIC_FALLBACK"
    assert any(
        "Planner evidence unavailable" in w and "WORKLOAD_DATABASE_URL" in w
        for w in data["warnings"]
    )


@pytest.mark.asyncio
async def test_non_postgres_dialect_never_produces_database_evidence() -> None:
    parsed = sql_parser_service.parse(
        "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;",
        SQLDialect.MYSQL,
    )
    session = FakeWorkloadSession(payload=_pg_plan_payload(100.0))
    result = await evidence_based_optimizer.optimize_async(
        parsed, workload_session=session
    )
    # Even with a live session, only PostgreSQL dialects may use EXPLAIN.
    assert result.evaluation_mode == "HEURISTIC_FALLBACK"
    assert session.executed == []


# ---------------------------------------------------------------------------
# 3. EXPLAIN failure -> heuristic mode (no crash, no silent evidence)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_explain_execution_error_returns_none() -> None:
    session = FakeWorkloadSession(error=RuntimeError("connection refused"))
    summary = await explain_service.explain_query(
        session, "SELECT 1", SQLDialect.POSTGRES
    )
    assert summary is None


@pytest.mark.asyncio
async def test_explain_failure_falls_back_to_heuristic() -> None:
    parsed = _parse_comma_join()
    session = FakeWorkloadSession(error=RuntimeError("connection refused"))
    result = await evidence_based_optimizer.optimize_async(
        parsed, workload_session=session
    )
    assert result.evaluation_mode == "HEURISTIC_FALLBACK"
    assert result.selected_candidate is not None


@pytest.mark.asyncio
async def test_explain_empty_output_falls_back_to_heuristic() -> None:
    parsed = _parse_comma_join()
    session = FakeWorkloadSession(payload=None)
    result = await evidence_based_optimizer.optimize_async(
        parsed, workload_session=session
    )
    assert result.evaluation_mode == "HEURISTIC_FALLBACK"


# ---------------------------------------------------------------------------
# 4. Successful explicit workload connection -> DATABASE_EVIDENCE
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_successful_workload_explain_yields_database_evidence() -> None:
    parsed = _parse_comma_join()
    session = FakeWorkloadSession(payload=_pg_plan_payload(18420.11))

    result = await evidence_based_optimizer.optimize_async(
        parsed, workload_session=session
    )

    assert result.evaluation_mode == "DATABASE_EVIDENCE"
    assert session.executed, "EXPLAIN statements must have been executed"
    assert all("EXPLAIN (FORMAT JSON)" in s for s in session.executed)
    assert result.baseline_cost is not None
    assert result.baseline_cost.total_cost == 18420.11
    winner = result.selected_candidate
    assert winner is not None
    assert winner.evaluation_mode == "DATABASE_EVIDENCE"
    assert winner.plan_summary is not None
    assert winner.plan_summary["total_cost"] == 18420.11


# ---------------------------------------------------------------------------
# 5. Planner cost is never mislabeled as execution time
# ---------------------------------------------------------------------------


def test_planner_cost_has_no_execution_time_semantics() -> None:
    from app.services.benchmark_service import benchmark_service

    metrics = benchmark_service._extract_plan_metrics(
        json.loads(_pg_plan_payload(999.0))
    )
    # EXPLAIN (no ANALYZE) carries no execution time: it must stay None, never
    # be filled with a planner cost number.
    assert metrics.execution_time_ms is None
    assert metrics.total_cost == 999.0
    assert metrics.actual_rows is None


def test_structural_estimates_are_explicitly_marked_estimated() -> None:
    from app.models.benchmark import BenchmarkRequest
    from app.services.benchmark_service import benchmark_service

    req = BenchmarkRequest(
        original_query="SELECT * FROM users u, orders o WHERE u.id = o.user_id;",
        optimized_query=(
            "SELECT * FROM users u INNER JOIN orders o ON u.id = o.user_id;"
        ),
        dialect=SQLDialect.POSTGRES,
        mode="estimated",
    )
    res = benchmark_service.compare_plans(req)
    assert res.improvement.estimated is True
    assert res.optimized_metrics.execution_time_ms is None


# ---------------------------------------------------------------------------
# 6. Heuristic mode never selects cosmetic zero-improvement rewrites
# ---------------------------------------------------------------------------


class _FlatCostModel:
    """Cost model stub returning identical costs for every candidate."""

    def estimate_candidate_cost(self, candidate, context) -> CostEstimate:
        return CostEstimate(
            startup_cost=10.0,
            total_cost=500.0,
            estimated_rows=100,
            scan_penalty=0.0,
            join_penalty=0.0,
            filter_overhead=0.0,
        )

    def calculate_cost_reduction(self, baseline_cost: float, candidate_cost: float) -> float:
        return 0.0


@pytest.mark.asyncio
async def test_heuristic_mode_keeps_baseline_on_zero_improvement() -> None:
    parsed = _parse_comma_join()
    with patch("app.services.optimizer.optimizer.cost_model", _FlatCostModel()):
        result = await evidence_based_optimizer.optimize_async(parsed)

    assert result.evaluation_mode == "HEURISTIC_FALLBACK"
    assert result.selected_candidate.candidate_type == "BASELINE"
    assert result.changed is False
    # The deterministic pipeline candidate stays in the pool with provenance
    # and an explicit, honest rejection reason.
    pipeline = next(
        c for c in result.candidates if c.candidate_type == "COMBINED_PIPELINE"
    )
    assert pipeline.validation_status == "VALIDATED"
    assert "no meaningful" in (pipeline.selection_reason or "")

