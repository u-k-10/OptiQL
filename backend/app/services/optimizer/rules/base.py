from abc import ABC, abstractmethod
from typing import List, Optional, Set, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem, SQLDialect


class BaseRule(ABC):
    """Abstract base class for all deterministic and heuristic AST optimization rules."""

    @property
    @abstractmethod
    def rule_id(self) -> str:
        """Unique stable identifier for this rule."""
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name of the optimization rule."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Summary explanation of what the rule optimizes."""
        pass

    @property
    def safety_level(self) -> str:
        """Safety rating: SAFE, CONDITIONAL, or EXPERIMENTAL."""
        return "SAFE"

    @property
    def category(self) -> str:
        """Transformation category: FORMAT, REWRITE, or OPTIMIZATION."""
        return "REWRITE"

    @property
    def expected_performance_effect(self) -> str:
        """Performance expectation: NEUTRAL or POTENTIAL_IMPROVEMENT."""
        return "NEUTRAL"

    @property
    def applicable_dialects(self) -> Set[SQLDialect]:
        """Set of dialects supported by this rule (default: all dialects)."""
        return {
            SQLDialect.POSTGRES,
            SQLDialect.MYSQL,
            SQLDialect.SQLITE,
            SQLDialect.SNOWFLAKE,
            SQLDialect.BIGQUERY,
        }

    def is_direct_child(self, node: exp.Expression, target_select: exp.Select) -> bool:
        """Check if an expression directly belongs to target_select without intervening subquery Selects."""
        curr = node.parent
        while curr is not None and curr is not target_select:
            if isinstance(curr, exp.Select):
                return False
            curr = curr.parent
        return True

    @abstractmethod
    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        """
        Evaluate and transform a single AST Select node.

        Returns (OptimizationItem, True) if modified, or (None, False) if unchanged.
        """
        pass
