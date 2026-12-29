import pytest
from app.models.optimize import SQLDialect
from app.services.optimizer.analyzer import query_analyzer
from app.services.optimizer.cost_model import cost_model
from app.services.optimizer.optimizer import evidence_based_optimizer
from app.services.optimizer.rule_registry import rule_registry
from app.services.sql_parser import sql_parser_service


def test_rule_registry_listing_and_filtering() -> None:
    """Verify RuleRegistry properly lists and filters rules by dialect and safety."""
    all_rules = rule_registry.all_rules()
    assert len(all_rules) >= 6

    rule_ids = {r.rule_id for r in all_rules}
    assert "IMPLICIT_JOIN_TO_EXPLICIT_JOIN" in rule_ids
    assert "DATE_FUNCTION_TO_RANGE" in rule_ids
    assert "HAVING_TO_WHERE_PUSHDOWN" in rule_ids
    assert "PREDICATE_DEDUPLICATION" in rule_ids

    pg_rules = rule_registry.get_rules_for_dialect(SQLDialect.POSTGRES)
    assert len(pg_rules) >= 6


def test_query_analyzer_feature_extraction() -> None:
    """Verify QueryAnalyzer extracts structural features and complexity correctly."""
    sql = """
    WITH monthly_revenue AS (
        SELECT
            user_id,
            SUM(total_amount) AS rev
        FROM orders
        WHERE status = 'completed'
          AND YEAR(created_at) = 2026
        GROUP BY user_id
        HAVING SUM(total_amount) > 1000
    )
    SELECT
        u.id,
        u.name,
        mr.rev,
        RANK() OVER (ORDER BY mr.rev DESC) AS rank
    FROM users u
    INNER JOIN monthly_revenue mr
        ON u.id = mr.user_id
    WHERE u.active = 1
    ORDER BY mr.rev DESC
    LIMIT 20
    OFFSET 5;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    context = query_analyzer.analyze(parsed)

    assert context.statement_type == "SELECT"
    assert "monthly_revenue" in context.ctes
    assert context.limit == 20
    assert context.offset == 5
    assert len(context.window_functions) > 0
    assert len(context.aggregates) > 0
    assert context.estimated_complexity > 20
    assert any(pred.column_name == "active" for pred in context.where_predicates)


def test_candidate_generation_and_winner_selection() -> None:
    """Verify evidence_based_optimizer generates multiple candidates and selects the winning candidate."""
    sql = """
    SELECT u.name, o.total_amount
    FROM users u, orders o
    WHERE u.id = o.user_id
      AND YEAR(o.created_at) = 2026
      AND (u.active = 1 AND u.active = 1)
    ORDER BY o.total_amount DESC
    LIMIT 10
    OFFSET 0;
    """
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)
    result = evidence_based_optimizer.optimize(parsed)

    assert result.changed is True
    assert result.optimized_sql is not None
    assert len(result.candidates) >= 2  # Baseline + Pipeline + Individual rules

    # Baseline candidate check
    baseline_cand = next(c for c in result.candidates if c.candidate_type == "BASELINE")
    assert baseline_cand.changed is False
    assert baseline_cand.validation_status == "VALIDATED"

    # Winner candidate check
    assert result.selected_candidate is not None
    assert result.selected_candidate.is_winner is True
    assert result.selected_candidate.validation_status == "VALIDATED"
    assert result.selected_candidate.cost_estimate is not None
    assert result.selected_candidate.cost_reduction_percent is not None
    assert result.selected_candidate.cost_reduction_percent > 0.0


def test_cost_model_relative_reduction() -> None:
    """Verify CostModel computes non-negative reduction percentages correctly."""
    base_cost = 1000.0
    opt_cost = 450.0
    reduction = cost_model.calculate_cost_reduction(base_cost, opt_cost)
    assert reduction == 55.0

    # No reduction if cost increased
    slower_cost = 1200.0
    no_red = cost_model.calculate_cost_reduction(base_cost, slower_cost)
    assert no_red == 0.0


def test_rejection_of_semantically_unsafe_ai_candidate() -> None:
    """Verify that an AI candidate with altered projection or missing WHERE is rejected."""
    sql = "SELECT id, name FROM users WHERE active = 1 AND id > 100;"
    parsed = sql_parser_service.parse(sql, SQLDialect.POSTGRES)

    # Unsafe AI candidate: dropped id > 100 predicate
    unsafe_ai_sql = "SELECT id, name FROM users WHERE active = 1;"

    result = evidence_based_optimizer.optimize(
        parsed, ai_candidate_sql=unsafe_ai_sql
    )

    ai_cand = next((c for c in result.candidates if c.candidate_type == "AI_SUGGESTED"), None)
    if ai_cand:
        assert ai_cand.validation_status == "REJECTED"
        assert ai_cand.is_winner is False
