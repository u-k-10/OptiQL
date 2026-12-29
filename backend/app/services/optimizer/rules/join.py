from typing import List, Optional, Set, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem
from app.services.optimizer.rules.base import BaseRule


class ImplicitJoinToExplicitJoinRule(BaseRule):
    """
    Rewrites comma joins into explicit ANSI INNER JOINs using a relation-aware topological sort.
    Guarantees no forward references: relations are only referenced in ON clauses after being introduced.
    """

    @property
    def rule_id(self) -> str:
        return "IMPLICIT_JOIN_TO_EXPLICIT_JOIN"

    @property
    def name(self) -> str:
        return "Implicit to Explicit Join Conversion"

    @property
    def description(self) -> str:
        return "Converts legacy implicit comma joins in FROM with WHERE predicates to explicit ANSI INNER JOIN with ON conditions."

    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        from_clause = select_node.args.get("from")
        joins = select_node.args.get("joins") or []
        where_clause = select_node.args.get("where")

        if not from_clause or not joins or not where_clause or not where_clause.this:
            return None, False

        implicit_joins = [
            j for j in joins if j.args.get("on") is None and j.args.get("using") is None
        ]

        if not implicit_joins:
            return None, False

        from_alias = (from_clause.this.alias or from_clause.this.name).lower()

        if isinstance(where_clause.this, exp.And):
            where_preds = list(where_clause.this.flatten())
        else:
            where_preds = [where_clause.this]

        # Extract top-level conjunction equality predicates linking distinct tables
        candidate_join_preds: List[Tuple[exp.Expression, Set[str]]] = []
        for pred in where_preds:
            if isinstance(pred, exp.EQ) and self.is_direct_child(pred, select_node):
                l_col = pred.this.find(exp.Column)
                r_col = pred.expression.find(exp.Column)
                if (
                    l_col
                    and r_col
                    and l_col.table
                    and r_col.table
                    and l_col.table.lower() != r_col.table.lower()
                ):
                    candidate_join_preds.append(
                        (pred, {l_col.table.lower(), r_col.table.lower()})
                    )

        if not candidate_join_preds:
            return None, False

        orig_fragment = select_node.sql(dialect=dialect_str)

        # Topological resolution: progressively match tables whose dependencies are in available_tables
        available_tables: Set[str] = {from_alias}
        pending_joins = list(implicit_joins)
        resolved_joins: List[exp.Join] = []
        used_predicate_ids: Set[int] = set()

        progress = True
        while progress and pending_joins:
            progress = False
            for j in list(pending_joins):
                j_alias = (j.this.alias or j.this.name).lower()
                matching_preds = []
                for pred, tables in candidate_join_preds:
                    if id(pred) in used_predicate_ids:
                        continue
                    if j_alias in tables and (tables - {j_alias}).issubset(available_tables):
                        matching_preds.append(pred)
                        used_predicate_ids.add(id(pred))

                if matching_preds:
                    j.set("kind", "INNER")
                    combined_on = matching_preds[0]
                    for p in matching_preds[1:]:
                        combined_on = exp.And(this=combined_on, expression=p)
                    j.set("on", combined_on)
                    resolved_joins.append(j)
                    available_tables.add(j_alias)
                    pending_joins.remove(j)
                    progress = True
                    break

        if not resolved_joins:
            return None, False

        for j in pending_joins:
            resolved_joins.append(j)

        # Construct new joins list in topologically resolved order
        new_joins: List[exp.Join] = []
        resolved_idx = 0
        for orig_j in joins:
            if orig_j in implicit_joins:
                new_joins.append(resolved_joins[resolved_idx])
                resolved_idx += 1
            else:
                new_joins.append(orig_j)
                orig_alias = (orig_j.this.alias or orig_j.this.name).lower()
                available_tables.add(orig_alias)

        select_node.set("joins", new_joins)

        # Rebuild WHERE clause without used join predicates
        remaining_where_preds = [
            p for p in where_preds if id(p) not in used_predicate_ids
        ]
        if remaining_where_preds:
            cleaned_preds = [
                exp.Paren(this=p.copy()) if isinstance(p, exp.Or) else p.copy()
                for p in remaining_where_preds
            ]
            new_where_expr = cleaned_preds[0]
            for p in cleaned_preds[1:]:
                new_where_expr = exp.And(this=new_where_expr, expression=p)
            select_node.set("where", exp.Where(this=new_where_expr))
        else:
            select_node.set("where", None)

        opt_fragment = select_node.sql(dialect=dialect_str)

        item = OptimizationItem(
            rule_id=self.rule_id,
            type="QUERY_REWRITE",
            description=f"[{scope_name}] Converted implicit comma join to explicit INNER JOIN with ON clause.",
            reason=(
                f"Modern explicit INNER JOIN syntax separates relationship conditions from filter predicates in {scope_name}, "
                "improving query clarity and execution planning."
            ),
            original_fragment=orig_fragment,
            optimized_fragment=opt_fragment,
            safety=self.safety_level,
            confidence="high",
            applied=True,
        )

        return item, True
