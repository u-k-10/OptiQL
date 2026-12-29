import pytest
from app.models.optimize import (
    AIOptimizationChange,
    AIOptimizationContext,
    AIOptimizationResult,
    SQLDialect,
)
from app.services.ai.provider import MockAIOptimizer
from app.services.sql_parser import sql_parser_service


@pytest.mark.asyncio
async def test_mock_ai_optimizer_default() -> None:
    """Test default smart mock AI optimizer response."""
    sql = "SELECT id, name FROM users WHERE id = 10;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    context = AIOptimizationContext(
        original_query=sql,
        dialect="postgres",
        formatted_query=parsed.formatted_sql,
        structure=parsed.structure.model_dump(),
        detected_issues=[],
        deterministic_optimizations=[],
    )

    optimizer = MockAIOptimizer()
    result = await optimizer.optimize(context)

    assert result.explanation is not None
    assert result.confidence == "high"
    assert len(result.warnings) == 0


@pytest.mark.asyncio
async def test_mock_ai_optimizer_with_candidate_sql() -> None:
    """Test mock AI optimizer returning candidate rewritten SQL."""
    sql = "SELECT * FROM users WHERE active = true;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    context = AIOptimizationContext(
        original_query=sql,
        dialect="postgres",
        formatted_query=parsed.formatted_sql,
        structure=parsed.structure.model_dump(),
        detected_issues=[],
        deterministic_optimizations=[],
    )

    canned_result = AIOptimizationResult(
        optimized_query="SELECT id, email, active FROM users WHERE active = TRUE;",
        explanation="Selected explicit application columns.",
        changes=[
            AIOptimizationChange(
                type="EXPLICIT_PROJECTION",
                description="Replaced wildcard with explicit columns.",
                reason="Reduces payload.",
            )
        ],
        confidence="medium",
    )

    optimizer = MockAIOptimizer(mock_result=canned_result)
    result = await optimizer.optimize(context)

    assert result.optimized_query == "SELECT id, email, active FROM users WHERE active = TRUE;"
    assert len(result.changes) == 1
    assert result.confidence == "medium"


@pytest.mark.asyncio
async def test_mock_ai_optimizer_timeout_fallback() -> None:
    """Test mock AI optimizer handling simulated timeout."""
    sql = "SELECT 1;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    context = AIOptimizationContext(
        original_query=sql,
        dialect="postgres",
        formatted_query=parsed.formatted_sql,
        structure=parsed.structure.model_dump(),
        detected_issues=[],
        deterministic_optimizations=[],
    )

    optimizer = MockAIOptimizer(simulate_timeout=True)
    result = await optimizer.optimize(context)

    assert result.optimized_query is None
    assert any("timed out" in w for w in result.warnings)
