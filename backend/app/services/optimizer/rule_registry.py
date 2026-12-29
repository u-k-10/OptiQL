from typing import Dict, List, Optional, Set
from app.models.optimize import SQLDialect
from app.services.optimizer.rules.aggregation import HavingToWherePushdownRule
from app.services.optimizer.rules.base import BaseRule
from app.services.optimizer.rules.join import ImplicitJoinToExplicitJoinRule
from app.services.optimizer.rules.predicate import (
    PredicateDeduplicationRule,
    RedundantBooleanSimplificationRule,
    SingleItemInSimplificationRule,
)
from app.services.optimizer.rules.sargability import DateFunctionToRangeRule


class RuleRegistry:
    """Central registry of all AST optimization rules with dialect matching and safety filtering."""

    def __init__(self) -> None:
        self._rules: Dict[str, BaseRule] = {}
        self._register_default_rules()

    def _register_default_rules(self) -> None:
        """Register the built-in deterministic optimization rules in canonical order."""
        defaults: List[BaseRule] = [
            ImplicitJoinToExplicitJoinRule(),
            DateFunctionToRangeRule(),
            HavingToWherePushdownRule(),
            SingleItemInSimplificationRule(),
            RedundantBooleanSimplificationRule(),
            PredicateDeduplicationRule(),
        ]
        for rule in defaults:
            self.register_rule(rule)

    def register_rule(self, rule: BaseRule) -> None:
        """Register a new or custom optimization rule."""
        self._rules[rule.rule_id] = rule

    def get_rule(self, rule_id: str) -> Optional[BaseRule]:
        """Retrieve a rule by its unique identifier."""
        return self._rules.get(rule_id)

    def get_rules_for_dialect(
        self, dialect: SQLDialect, safety_levels: Optional[Set[str]] = None
    ) -> List[BaseRule]:
        """Return all applicable rules for a given dialect and allowed safety levels."""
        allowed_safety = safety_levels or {"SAFE", "CONDITIONAL"}
        return [
            rule
            for rule in self._rules.values()
            if dialect in rule.applicable_dialects and rule.safety_level in allowed_safety
        ]

    def all_rules(self) -> List[BaseRule]:
        """Return all registered rules."""
        return list(self._rules.values())


rule_registry = RuleRegistry()
