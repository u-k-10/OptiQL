from typing import Optional, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem
from app.services.optimizer.rules.base import BaseRule


class PredicateDeduplicationRule(BaseRule):
    """Recursively deduplicates identical branches in AND and OR boolean expression trees in WHERE and HAVING."""

    @property
    def rule_id(self) -> str:
        return "PREDICATE_DEDUPLICATION"

    @property
    def name(self) -> str:
        return "Boolean Predicate Deduplication"

    @property
    def description(self) -> str:
        return "Removes duplicate filter conditions in AND and OR boolean expression trees without altering query logic."

    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        modified = False
        orig_where_frag = ""
        orig_having_frag = ""

        def deduplicate_node(expr: exp.Expression) -> exp.Expression:
            nonlocal modified
            if not self.is_direct_child(expr, select_node):
                return expr

            if isinstance(expr, exp.Paren):
                inner = deduplicate_node(expr.this)
                if isinstance(inner, exp.Paren):
                    modified = True
                    return inner
                return exp.Paren(this=inner)

            elif isinstance(expr, exp.And):
                conjuncts = list(expr.flatten())
                transformed_conjuncts = [deduplicate_node(c) for c in conjuncts]
                seen_sqls = set()
                unique_conjuncts = []
                for c in transformed_conjuncts:
                    c_sql = c.sql(dialect=dialect_str).strip()
                    if c_sql in seen_sqls:
                        modified = True
                        continue
                    seen_sqls.add(c_sql)
                    if isinstance(c, exp.Or):
                        unique_conjuncts.append(exp.Paren(this=c))
                    else:
                        unique_conjuncts.append(c)

                if len(unique_conjuncts) == 1:
                    return unique_conjuncts[0]
                elif len(unique_conjuncts) > 1:
                    res = unique_conjuncts[0]
                    for u in unique_conjuncts[1:]:
                        res = exp.And(this=res, expression=u)
                    return res

            elif isinstance(expr, exp.Or):
                disjuncts = list(expr.flatten())
                transformed_disjuncts = [deduplicate_node(d) for d in disjuncts]
                seen_sqls = set()
                unique_disjuncts = []
                for d in transformed_disjuncts:
                    d_sql = d.sql(dialect=dialect_str).strip()
                    if d_sql in seen_sqls:
                        modified = True
                        continue
                    seen_sqls.add(d_sql)
                    unique_disjuncts.append(d)

                if len(unique_disjuncts) == 1:
                    if isinstance(unique_disjuncts[0], exp.Paren) and not isinstance(
                        unique_disjuncts[0].this, (exp.And, exp.Or)
                    ):
                        return unique_disjuncts[0].this
                    return unique_disjuncts[0]
                elif len(unique_disjuncts) > 1:
                    res = unique_disjuncts[0]
                    for u in unique_disjuncts[1:]:
                        res = exp.Or(this=res, expression=u)
                    return res

            return expr

        # 1. Deduplicate WHERE clause
        where_clause = select_node.args.get("where")
        if where_clause and where_clause.this:
            orig_where_frag = where_clause.sql(dialect=dialect_str)
            new_where_expr = deduplicate_node(where_clause.this)
            select_node.set("where", exp.Where(this=new_where_expr))

        # 2. Deduplicate HAVING clause
        having_clause = select_node.args.get("having")
        if having_clause and having_clause.this:
            orig_having_frag = having_clause.sql(dialect=dialect_str)
            new_having_expr = deduplicate_node(having_clause.this)
            select_node.set("having", exp.Having(this=new_having_expr))

        if modified:
            opt_frag = (
                select_node.args.get("where").sql(dialect=dialect_str)
                if select_node.args.get("where")
                else (
                    select_node.args.get("having").sql(dialect=dialect_str)
                    if select_node.args.get("having")
                    else ""
                )
            )

            item = OptimizationItem(
                rule_id=self.rule_id,
                type="SIMPLIFICATION",
                description=f"[{scope_name}] Removed duplicate filter conditions in boolean expressions.",
                reason=f"Duplicate filter conditions in {scope_name} add redundant evaluation overhead without changing query semantics.",
                original_fragment=orig_where_frag or orig_having_frag,
                optimized_fragment=opt_frag,
                safety=self.safety_level,
                confidence="high",
                applied=True,
            )
            return item, True

        return None, False


class RedundantBooleanSimplificationRule(BaseRule):
    """Simplifies redundant boolean constants (e.g. AND TRUE) in WHERE clauses."""

    @property
    def rule_id(self) -> str:
        return "REDUNDANT_BOOLEAN_SIMPLIFICATION"

    @property
    def name(self) -> str:
        return "Redundant Boolean Simplification"

    @property
    def description(self) -> str:
        return "Removes tautological TRUE boolean constants from conjunction predicates."

    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        where_clause = select_node.args.get("where")
        if not where_clause or not where_clause.this:
            return None, False

        modified = False

        def transform(node: exp.Expression) -> exp.Expression:
            nonlocal modified
            if not self.is_direct_child(node, select_node):
                return node

            if isinstance(node, exp.And):
                if isinstance(node.expression, exp.Boolean) and node.expression.this is True:
                    modified = True
                    return node.this
                if isinstance(node.this, exp.Boolean) and node.this.this is True:
                    modified = True
                    return node.expression
            return node

        new_where = where_clause.transform(transform)
        if modified:
            orig_fragment = where_clause.sql(dialect=dialect_str)
            select_node.set("where", new_where)
            opt_fragment = new_where.sql(dialect=dialect_str)

            item = OptimizationItem(
                rule_id=self.rule_id,
                type="SIMPLIFICATION",
                description=f"[{scope_name}] Removed redundant boolean constants from WHERE filter.",
                reason=f"Redundant TRUE/FALSE conditions in {scope_name} add unnecessary parsing overhead and noise.",
                original_fragment=orig_fragment,
                optimized_fragment=opt_fragment,
                safety=self.safety_level,
                confidence="high",
                applied=True,
            )
            return item, True

        return None, False


class SingleItemInSimplificationRule(BaseRule):
    """Simplifies single-element IN lists (col IN ('val')) into direct equality (col = 'val')."""

    @property
    def rule_id(self) -> str:
        return "SINGLE_ITEM_IN_SIMPLIFICATION"

    @property
    def name(self) -> str:
        return "Single Item IN Simplification"

    @property
    def description(self) -> str:
        return "Simplifies single-item IN lists into direct equality comparisons."

    def apply(
        self, select_node: exp.Select, dialect_str: str, scope_name: str
    ) -> Tuple[Optional[OptimizationItem], bool]:
        where_clause = select_node.args.get("where")
        if not where_clause or not where_clause.this:
            return None, False

        modified = False
        orig_fragment = None
        opt_fragment = None

        for in_node in where_clause.find_all(exp.In):
            if not self.is_direct_child(in_node, select_node):
                continue

            if (
                len(in_node.expressions) == 1
                and not isinstance(in_node.expressions[0], exp.Select)
                and not in_node.args.get("is_query")
            ):
                orig_fragment = in_node.sql(dialect=dialect_str)
                eq_node = exp.EQ(
                    this=in_node.this.copy(), expression=in_node.expressions[0].copy()
                )
                in_node.replace(eq_node)
                opt_fragment = eq_node.sql(dialect=dialect_str)
                modified = True
                break

        if modified:
            item = OptimizationItem(
                rule_id=self.rule_id,
                type="SIMPLIFICATION",
                description=f"[{scope_name}] Simplified single-element IN predicate into direct equality comparison.",
                reason=f"Direct equality comparisons in {scope_name} simplify AST representation and query optimizer index lookups.",
                original_fragment=orig_fragment,
                optimized_fragment=opt_fragment,
                safety=self.safety_level,
                confidence="high",
                applied=True,
            )
            return item, True

        return None, False
