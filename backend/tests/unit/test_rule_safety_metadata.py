"""P1 regression tests: rule safety metadata must be truthful."""
from app.models.optimize import SQLDialect
from app.services.optimizer.rule_registry import rule_registry


def test_date_function_to_range_is_conditional() -> None:
    rule = rule_registry.get_rule("DATE_FUNCTION_TO_RANGE")
    assert rule is not None
    assert rule.safety_level == "CONDITIONAL"
    assert rule.category == "OPTIMIZATION"


def test_having_to_where_pushdown_is_conditional() -> None:
    rule = rule_registry.get_rule("HAVING_TO_WHERE_PUSHDOWN")
    assert rule is not None
    assert rule.safety_level == "CONDITIONAL"
    assert rule.category == "OPTIMIZATION"


def test_conditional_rules_remain_registered_for_default_pipeline() -> None:
    """Default pipeline runs SAFE + CONDITIONAL rules — metadata correction
    must not accidentally disable the rules."""
    dialect_rules = rule_registry.get_rules_for_dialect(SQLDialect.POSTGRES)
    ids = {r.rule_id for r in dialect_rules}
    assert {"DATE_FUNCTION_TO_RANGE", "HAVING_TO_WHERE_PUSHDOWN"}.issubset(ids)


def test_all_rule_safety_levels_are_from_allowed_vocabulary() -> None:
    for rule in rule_registry.all_rules():
        assert rule.safety_level in {"SAFE", "CONDITIONAL", "EXPERIMENTAL"}
        assert rule.category in {"FORMAT", "REWRITE", "OPTIMIZATION"}


def test_rewrite_engine_allow_list_only_contains_safe_rules() -> None:
    from app.services.optimizer.rewrite.engine import sql_rewrite_engine

    for rule_id in sql_rewrite_engine.SAFE_REWRITE_RULE_IDS:
        rule = rule_registry.get_rule(rule_id)
        assert rule is not None
        assert rule.safety_level == "SAFE"
