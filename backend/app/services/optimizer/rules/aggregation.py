from typing import List, Optional, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem
from app.services.optimizer.rules.base import BaseRule


class HavingToWherePushdownRule(BaseRule):
    """Pushes down non-aggregate filter predicates from the HAVING clause to the WHERE clause."""

    @property
    def rule_id(self) -> str:
        return "HAVING_TO_WHERE_PUSHDOWN"

    @property
    def name(self) -> str:
        return "HAVING to WHERE Predicate Pushdown"

    @property
    def description(self) -> str:
        return "Moves non-aggregate filter conditions from HAVING to WHERE so rows are filtered before aggregation."

    @property
    def safety_level(self) -> str:
        # CONDITIONAL: correctness depends on aggregation/grouping context.
        # The pushdown is only equivalent when the HAVING predicate references
        # columns that are functionally determined by the GROUP BY output
        # (standard SQL requires this). Dialect-specific relaxations (e.g.
        # MySQL alias references in HAVING) may not be safe to push down.
        return "CONDITIONAL"

    @property
    def category(self) -> str:
        return "OPTIMIZATION"

    @property
    def expected_performance_effect(self) -> str:
        return "POTENTIAL_IMPROVEMENT"

    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        having_node = select_node.args.get("having")
        if not having_node or not having_node.this:
            return None, False

        if isinstance(having_node.this, exp.And):
            preds = list(having_node.this.flatten())
        else:
            preds = [having_node.this]

        non_agg_preds: List[exp.Expression] = []
        agg_preds: List[exp.Expression] = []

        for p in preds:
            if not self.is_direct_child(p, select_node):
                continue
            if p.find(exp.AggFunc) is None:
                non_agg_preds.append(p)
            else:
                agg_preds.append(p)

        if not non_agg_preds:
            return None, False

        orig_fragment = having_node.sql(dialect=dialect_str)

        where_node = select_node.args.get("where")
        if where_node and where_node.this:
            curr_where = where_node.this
            for p in non_agg_preds:
                curr_where = exp.And(this=curr_where, expression=p)
            select_node.set("where", exp.Where(this=curr_where))
        else:
            curr_where = non_agg_preds[0]
            for p in non_agg_preds[1:]:
                curr_where = exp.And(this=curr_where, expression=p)
            select_node.set("where", exp.Where(this=curr_where))

        if agg_preds:
            curr_having = agg_preds[0]
            for p in agg_preds[1:]:
                curr_having = exp.And(this=curr_having, expression=p)
            select_node.set("having", exp.Having(this=curr_having))
        else:
            select_node.set("having", None)

        opt_fragment = select_node.sql(dialect=dialect_str)

        item = OptimizationItem(
            rule_id=self.rule_id,
            type="QUERY_REWRITE",
            description=f"[{scope_name}] Pushed down non-aggregate filter condition from HAVING to WHERE clause.",
            reason=(
                f"Filtering rows in WHERE prior to GROUP BY in {scope_name} eliminates non-matching records before aggregation, "
                "significantly reducing memory allocation, hash table sizing, and CPU sorting overhead."
            ),
            original_fragment=orig_fragment,
            optimized_fragment=opt_fragment,
            safety=self.safety_level,
            confidence="high",
            applied=True,
        )
        return item, True
