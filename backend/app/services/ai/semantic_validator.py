from dataclasses import dataclass, field
from typing import List, Optional, Set
import sqlglot
from sqlglot import exp

from app.core.logging import get_logger
from app.models.optimize import SchemaMetadata
from app.services.sql_parser import ParsedSQL

logger = get_logger(__name__)


@dataclass
class SemanticValidationResult:
    """Detailed structural and semantic validation result comparing original and candidate SQL."""

    accepted: bool
    risk_level: str  # "low", "medium", "high", "critical"
    checks: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rejection_reason: Optional[str] = None


class SemanticAIValidator:
    """Deep structural and semantic invariant validator for AI-suggested SQL rewrites."""

    def validate(
        self,
        original_parsed: ParsedSQL,
        candidate_parsed: ParsedSQL,
        schema: Optional[SchemaMetadata] = None,
    ) -> SemanticValidationResult:
        """
        Perform rigorous invariant checks between original and candidate ASTs.

        Ensures projection integrity, predicate preservation, grouping preservation,
        join safety, window function integrity, and pagination consistency.
        """
        checks: List[str] = []
        warnings: List[str] = []

        orig_ast = original_parsed.ast
        cand_ast = candidate_parsed.ast

        # 1. Statement Type Invariant
        checks.append("statement_type_check")
        if original_parsed.structure.query_type != candidate_parsed.structure.query_type:
            return SemanticValidationResult(
                accepted=False,
                risk_level="critical",
                checks=checks,
                rejection_reason=(
                    f"Statement type changed from '{original_parsed.structure.query_type}' "
                    f"to '{candidate_parsed.structure.query_type}'."
                ),
            )

        # 2. Projection Invariant (for SELECT queries)
        if isinstance(orig_ast, exp.Select) and isinstance(cand_ast, exp.Select):
            checks.append("projection_invariants")
            orig_has_star = original_parsed.structure.has_distinct is False and any(
                isinstance(e, exp.Star) or e.find(exp.Star) is not None
                for e in orig_ast.expressions
            )
            orig_explicit_cols = {
                c.name.lower()
                for c in orig_ast.find_all(exp.Column)
                if c.name != "*" and c in orig_ast.expressions
            }
            cand_cols = {
                c.name.lower()
                for c in cand_ast.find_all(exp.Column)
                if c.name != "*"
            }

            if not orig_has_star and orig_explicit_cols:
                # If original explicitly selected columns, candidate must not drop them
                missing_cols = orig_explicit_cols - cand_cols
                if missing_cols:
                    return SemanticValidationResult(
                        accepted=False,
                        risk_level="high",
                        checks=checks,
                        rejection_reason=f"Candidate query dropped required output columns: {', '.join(sorted(missing_cols))}.",
                    )

        # 3. Predicate & Filter Preservation Invariants
        checks.append("predicate_invariants")
        orig_where = orig_ast.find(exp.Where)
        cand_where = cand_ast.find(exp.Where)

        cand_has_join_on = any(
            j.args.get("on") is not None for j in cand_ast.find_all(exp.Join)
        )
        if orig_where and not cand_where and not cand_has_join_on:
            return SemanticValidationResult(
                accepted=False,
                risk_level="critical",
                checks=checks,
                rejection_reason="Candidate query stripped the WHERE clause without migrating predicates to JOIN ON, risking unbounded table scan.",
            )

        if cand_where:
            # Check for tautological widening (e.g. OR TRUE, OR 1=1)
            for or_node in cand_where.find_all(exp.Or):
                for side in (or_node.this, or_node.expression):
                    if isinstance(side, exp.Boolean) and side.this is True:
                        return SemanticValidationResult(
                            accepted=False,
                            risk_level="critical",
                            checks=checks,
                            rejection_reason="Candidate query added a tautological 'OR TRUE' predicate, corrupting filter logic.",
                        )
                    if isinstance(side, exp.EQ) and str(side.this) == str(side.expression):
                        return SemanticValidationResult(
                            accepted=False,
                            risk_level="critical",
                            checks=checks,
                            rejection_reason="Candidate query added a tautological equality predicate (e.g. '1=1') inside OR condition.",
                        )

            # Check for individual conjunction predicate drops in WHERE
            if orig_where and orig_where.this:
                orig_preds = (
                    list(orig_where.this.flatten())
                    if isinstance(orig_where.this, exp.And)
                    else [orig_where.this]
                )
                cand_preds = (
                    list(cand_where.this.flatten())
                    if cand_where and cand_where.this and isinstance(cand_where.this, exp.And)
                    else ([cand_where.this] if cand_where and cand_where.this else [])
                )
                cand_pred_sqls = {p.sql().strip().lower() for p in cand_preds}
                cand_where_full_sql = cand_where.sql().strip().lower() if cand_where else ""

                # Collect candidate JOIN ON expressions and columns
                cand_join_on_sqls = {
                    j.args.get("on").sql().strip().lower()
                    for j in cand_ast.find_all(exp.Join)
                    if j.args.get("on")
                }
                cand_join_cols = {
                    c.name.lower()
                    for j in cand_ast.find_all(exp.Join)
                    if j.args.get("on")
                    for c in j.args.get("on").find_all(exp.Column)
                }

                # Check if each non-tautological original predicate is preserved
                for orig_p in orig_preds:
                    # Ignore redundant boolean true constants in check
                    if isinstance(orig_p, exp.Boolean) and orig_p.this is True:
                        continue
                    p_sql = orig_p.sql().strip().lower()
                    # Check if predicate or its root column comparison exists in candidate WHERE or JOIN ON
                    if (
                        p_sql not in cand_pred_sqls
                        and p_sql not in cand_where_full_sql
                        and p_sql not in cand_join_on_sqls
                    ):
                        # Check column presence in candidate WHERE or candidate JOIN ON
                        orig_cols = {c.name.lower() for c in orig_p.find_all(exp.Column)}
                        cand_where_cols = {c.name.lower() for c in cand_where.find_all(exp.Column)} if cand_where else set()
                        cand_filter_cols = cand_where_cols | cand_join_cols
                        if orig_cols and not orig_cols.issubset(cand_filter_cols):
                            return SemanticValidationResult(
                                accepted=False,
                                risk_level="critical",
                                checks=checks,
                                rejection_reason=f"Candidate query removed filter condition: '{orig_p.sql()}'.",
                            )

        # 4. Grouping & Aggregation Invariants
        checks.append("aggregation_invariants")
        if original_parsed.structure.has_group_by and not candidate_parsed.structure.has_group_by:
            return SemanticValidationResult(
                accepted=False,
                risk_level="critical",
                checks=checks,
                rejection_reason="Candidate query removed GROUP BY clause, altering aggregation semantics.",
            )

        # Check GROUP BY expressions
        orig_group = orig_ast.find(exp.Group)
        cand_group = cand_ast.find(exp.Group)
        if orig_group and cand_group:
            orig_group_cols = {c.name.lower() for c in orig_group.find_all(exp.Column)}
            cand_group_cols = {c.name.lower() for c in cand_group.find_all(exp.Column)}
            if not orig_group_cols.issubset(cand_group_cols):
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="critical",
                    checks=checks,
                    rejection_reason="Candidate query removed columns from GROUP BY grouping key.",
                )

        if original_parsed.structure.has_having and not candidate_parsed.structure.has_having:
            # Dropping HAVING is only valid if non-aggregate filters were pushed to WHERE
            orig_having = orig_ast.find(exp.Having)
            if orig_having and orig_having.find(exp.AggFunc) is not None:
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="high",
                    checks=checks,
                    rejection_reason="Candidate query removed aggregate HAVING clause filter.",
                )

        if original_parsed.structure.has_distinct and not candidate_parsed.structure.has_distinct:
            # Dropping DISTINCT is only safe if GROUP BY exists on the same expressions
            if not candidate_parsed.structure.has_group_by:
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="high",
                    checks=checks,
                    rejection_reason="Candidate query removed DISTINCT without equivalent grouping.",
                )

        # 5. Join Safety & Join Type Invariants
        checks.append("join_safety_invariants")
        orig_joins = list(orig_ast.find_all(exp.Join))
        cand_joins = list(cand_ast.find_all(exp.Join))

        for o_join in orig_joins:
            o_kind = (o_join.kind or "").upper()
            o_side = (o_join.side or "").upper()
            o_table = o_join.this.alias_or_name if hasattr(o_join.this, "alias_or_name") else ""

            # Check if outer join was unsafely converted to INNER
            if o_side in ("LEFT", "RIGHT", "FULL") or o_kind in ("LEFT", "RIGHT", "FULL"):
                matching_c_join = next(
                    (
                        c
                        for c in cand_joins
                        if (c.this.alias_or_name if hasattr(c.this, "alias_or_name") else "") == o_table
                    ),
                    None,
                )
                if matching_c_join:
                    c_kind = (matching_c_join.kind or "").upper()
                    c_side = (matching_c_join.side or "").upper()
                    if c_side not in ("LEFT", "RIGHT", "FULL") and c_kind not in ("LEFT", "RIGHT", "FULL"):
                        return SemanticValidationResult(
                            accepted=False,
                            risk_level="critical",
                            checks=checks,
                            rejection_reason=f"Candidate query unsafely converted {o_side or o_kind} JOIN on table '{o_table}' to INNER JOIN.",
                        )

            # Check that JOIN ON conditions were not dropped
            if o_join.args.get("on") and not o_join.kind == "CROSS":
                matching_c_join = next(
                    (
                        c
                        for c in cand_joins
                        if (c.this.alias_or_name if hasattr(c.this, "alias_or_name") else "") == o_table
                    ),
                    None,
                )
                if matching_c_join and not matching_c_join.args.get("on") and not matching_c_join.args.get("using"):
                    return SemanticValidationResult(
                        accepted=False,
                        risk_level="critical",
                        checks=checks,
                        rejection_reason=f"Candidate query removed ON condition from JOIN on table '{o_table}'.",
                    )

        for c_join in cand_joins:
            c_kind = (c_join.kind or "").upper()
            if c_kind == "CROSS" and not any((o.kind or "").upper() == "CROSS" for o in orig_joins):
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="high",
                    checks=checks,
                    rejection_reason="Candidate query converted a constrained join into an unconstrained CROSS JOIN.",
                )

        # Check for invalid forward table references in JOIN ON clauses
        for select in cand_ast.find_all(exp.Select):
            from_clause = select.args.get("from")
            if not from_clause or not from_clause.this:
                continue
            from_alias = (from_clause.this.alias or from_clause.this.name).lower()
            avail_tables = {from_alias}
            for j in select.args.get("joins") or []:
                j_alias = (j.this.alias or j.this.name).lower()
                on_clause = j.args.get("on")
                if on_clause:
                    for col in on_clause.find_all(exp.Column):
                        if col.table:
                            tbl = col.table.lower()
                            if tbl not in avail_tables and tbl != j_alias:
                                return SemanticValidationResult(
                                    accepted=False,
                                    risk_level="critical",
                                    checks=checks,
                                    rejection_reason=f"Candidate query has invalid JOIN ON reference to unintroduced table '{tbl}'.",
                                )
                avail_tables.add(j_alias)

        # 6. Window Function Invariants
        checks.append("window_function_invariants")
        orig_windows = list(orig_ast.find_all(exp.Window))
        cand_windows = list(cand_ast.find_all(exp.Window))

        if len(orig_windows) > len(cand_windows):
            return SemanticValidationResult(
                accepted=False,
                risk_level="critical",
                checks=checks,
                rejection_reason="Candidate query removed one or more window function definitions.",
            )

        for o_win in orig_windows:
            o_spec = o_win.args.get("spec")
            o_partition = o_win.args.get("partition_by") or (o_spec.args.get("partition_by") if o_spec else None)

            if o_partition:
                if isinstance(o_partition, list):
                    o_part_cols = {c.name.lower() for item in o_partition for c in item.find_all(exp.Column)}
                else:
                    o_part_cols = {c.name.lower() for c in o_partition.find_all(exp.Column)}

                if o_part_cols:
                    has_matching_part = any(
                        o_part_cols.issubset({c.name.lower() for c in c_win.find_all(exp.Column)})
                        for c_win in cand_windows
                    )
                    if not has_matching_part:
                        return SemanticValidationResult(
                            accepted=False,
                            risk_level="critical",
                            checks=checks,
                            rejection_reason="Candidate query altered or removed PARTITION BY from window function.",
                        )

        # 7. Pagination Invariants (LIMIT / OFFSET)
        checks.append("pagination_invariants")
        if original_parsed.structure.has_limit and not candidate_parsed.structure.has_limit:
            return SemanticValidationResult(
                accepted=False,
                risk_level="high",
                checks=checks,
                rejection_reason="Candidate query removed LIMIT clause, risking unbounded result set size.",
            )

        orig_limit = orig_ast.find(exp.Limit)
        cand_limit = cand_ast.find(exp.Limit)
        if orig_limit and cand_limit:
            if orig_limit.expression and cand_limit.expression:
                if str(orig_limit.expression) != str(cand_limit.expression):
                    return SemanticValidationResult(
                        accepted=False,
                        risk_level="high",
                        checks=checks,
                        rejection_reason="Candidate query modified LIMIT row count.",
                    )

        orig_offset = orig_ast.find(exp.Offset)
        cand_offset = cand_ast.find(exp.Offset)
        if orig_offset and not cand_offset:
            return SemanticValidationResult(
                accepted=False,
                risk_level="high",
                checks=checks,
                rejection_reason="Candidate query removed OFFSET clause.",
            )

        # Reject OFFSET value changes (same rationale as LIMIT changes — pagination correctness)
        if orig_offset and cand_offset:
            if orig_offset.expression and cand_offset.expression:
                if str(orig_offset.expression) != str(cand_offset.expression):
                    return SemanticValidationResult(
                        accepted=False,
                        risk_level="high",
                        checks=checks,
                        rejection_reason="Candidate query modified OFFSET value.",
                    )

        # 8. Order By Invariants
        checks.append("order_by_invariants")
        if original_parsed.structure.has_order_by and not candidate_parsed.structure.has_order_by:
            # If query has LIMIT, ORDER BY is critical for deterministic pagination
            if original_parsed.structure.has_limit:
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="high",
                    checks=checks,
                    rejection_reason="Candidate query removed ORDER BY from a paginated (LIMIT) query.",
                )

        # 9. CTE & Subquery Integrity
        checks.append("cte_integrity")
        orig_with = orig_ast.args.get("with")
        cand_with = cand_ast.args.get("with")
        if orig_with and not cand_with:
            return SemanticValidationResult(
                accepted=False,
                risk_level="critical",
                checks=checks,
                rejection_reason="Candidate query stripped CTE (WITH clause) definitions.",
            )
        if orig_with and cand_with:
            orig_cte_names = {cte.alias_or_name.lower() for cte in orig_with.expressions}
            cand_cte_names = {cte.alias_or_name.lower() for cte in cand_with.expressions}
            if not orig_cte_names.issubset(cand_cte_names):
                missing_ctes = orig_cte_names - cand_cte_names
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="critical",
                    checks=checks,
                    rejection_reason=f"Candidate query dropped CTE definitions: {', '.join(sorted(missing_ctes))}.",
                )

        # 10. Table Coverage Invariants
        checks.append("table_coverage_invariants")
        orig_tables = set(original_parsed.structure.tables)
        cand_tables = set(candidate_parsed.structure.tables)

        if schema and schema.tables:
            unknown_tables = cand_tables - set(schema.tables.keys())
            if unknown_tables:
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="critical",
                    checks=checks,
                    rejection_reason=f"Candidate query references tables not found in schema: {', '.join(sorted(unknown_tables))}.",
                )
        else:
            # Without schema, candidate must not invent new unreferenced tables
            invented_tables = cand_tables - orig_tables
            if invented_tables:
                return SemanticValidationResult(
                    accepted=False,
                    risk_level="high",
                    checks=checks,
                    rejection_reason=f"Candidate query introduced unreferenced tables: {', '.join(sorted(invented_tables))}.",
                )

        return SemanticValidationResult(
            accepted=True,
            risk_level="low",
            checks=checks,
            warnings=warnings,
            rejection_reason=None,
        )


# Global instance
semantic_ai_validator = SemanticAIValidator()
