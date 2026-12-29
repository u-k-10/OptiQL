from datetime import datetime, timedelta
from typing import Optional, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem
from app.services.optimizer.rules.base import BaseRule


class DateFunctionToRangeRule(BaseRule):
    """Rewrites non-sargable scalar date extraction functions (YEAR, DATE) into bounded timestamp range scans."""

    @property
    def rule_id(self) -> str:
        return "DATE_FUNCTION_TO_RANGE"

    @property
    def name(self) -> str:
        return "Date Function Sargability Rewrite"

    @property
    def description(self) -> str:
        return "Transforms non-sargable scalar date functions in WHERE predicates into index-friendly range scans."

    @property
    def safety_level(self) -> str:
        # CONDITIONAL: equivalence assumes the target column has temporal
        # (DATE/TIMESTAMP) semantics. On non-temporal columns the rewritten
        # string-literal bounds may rely on implicit casts whose behavior is
        # dialect- and type-dependent. Every candidate is still re-validated
        # by the semantic validator before selection.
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
        where_clause = select_node.args.get("where")
        if not where_clause or not where_clause.this:
            return None, False

        modified = False
        orig_fragment = None
        opt_fragment = None

        for comp in where_clause.find_all(exp.EQ):
            if not self.is_direct_child(comp, select_node):
                continue

            for op, val_op in [(comp.this, comp.expression), (comp.expression, comp.this)]:
                # 1. YEAR(col) = YYYY rewrite
                is_year_func = False
                target_col = None

                if isinstance(op, exp.Year):
                    is_year_func = True
                    target_col = op.find(exp.Column)
                elif isinstance(op, exp.Extract):
                    extract_field = str(op.name).lower() if hasattr(op, "name") else ""
                    if not extract_field and op.this:
                        extract_field = str(op.this).lower().strip("'\"")
                    if extract_field == "year":
                        is_year_func = True
                        target_col = (
                            op.expression.find(exp.Column)
                            if op.expression
                            else op.find(exp.Column)
                        )
                elif isinstance(op, (exp.Anonymous, exp.Func)) and op.name.upper() == "YEAR":
                    is_year_func = True
                    target_col = op.find(exp.Column)

                if (
                    is_year_func
                    and target_col
                    and isinstance(val_op, exp.Literal)
                    and val_op.is_number
                ):
                    try:
                        year = int(val_op.this)
                        if 1900 <= year <= 2100:
                            orig_fragment = comp.sql(dialect=dialect_str)
                            gte = exp.GTE(
                                this=target_col.copy(),
                                expression=exp.Literal.string(f"{year}-01-01 00:00:00"),
                            )
                            lt = exp.LT(
                                this=target_col.copy(),
                                expression=exp.Literal.string(f"{year + 1}-01-01 00:00:00"),
                            )
                            replacement = exp.And(this=gte, expression=lt)
                            comp.replace(replacement)
                            opt_fragment = replacement.sql(dialect=dialect_str)
                            modified = True
                            break
                    except (ValueError, TypeError):
                        pass

                # 2. DATE(col) = 'YYYY-MM-DD' rewrite
                is_date_func = isinstance(op, exp.Date) or (
                    isinstance(op, (exp.Anonymous, exp.Func))
                    and getattr(op, "name", "").upper() == "DATE"
                )
                if is_date_func and isinstance(val_op, exp.Literal) and val_op.is_string:
                    date_str = str(val_op.this).strip("'\"")
                    try:
                        dt = datetime.strptime(date_str, "%Y-%m-%d")
                        next_dt = dt + timedelta(days=1)
                        target_col = op.find(exp.Column)
                        if target_col:
                            orig_fragment = comp.sql(dialect=dialect_str)
                            gte = exp.GTE(
                                this=target_col.copy(),
                                expression=exp.Literal.string(
                                    f"{dt.strftime('%Y-%m-%d')} 00:00:00"
                                ),
                            )
                            lt = exp.LT(
                                this=target_col.copy(),
                                expression=exp.Literal.string(
                                    f"{next_dt.strftime('%Y-%m-%d')} 00:00:00"
                                ),
                            )
                            replacement = exp.And(this=gte, expression=lt)
                            comp.replace(replacement)
                            opt_fragment = replacement.sql(dialect=dialect_str)
                            modified = True
                            break
                    except ValueError:
                        pass

            if modified:
                break

        if modified:
            item = OptimizationItem(
                rule_id=self.rule_id,
                type="QUERY_REWRITE",
                description=f"[{scope_name}] Rewrote non-sargable date extraction function into a sargable timestamp range scan.",
                reason=(
                    f"Applying scalar date extraction functions directly on a column in {scope_name} prevents standard B-Tree index scans, forcing a full table scan. "
                    "Rewriting to a bounded range scan allows the database optimizer to perform an index range scan."
                ),
                original_fragment=orig_fragment,
                optimized_fragment=opt_fragment,
                safety=self.safety_level,
                confidence="high",
                applied=True,
            )
            return item, True

        return None, False
