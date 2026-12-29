from typing import List, Optional, Set, Tuple
from sqlglot import exp

from app.core.logging import get_logger
from app.models.optimize import AnalysisResult, DetectedIssue, IssueSeverity
from app.services.sql_parser import ParsedSQL, sql_parser_service

logger = get_logger(__name__)


class SQLAnalyzerService:
    """Deterministic static SQL analyzer operating on parsed ASTs."""

    def analyze(self, parsed_sql: ParsedSQL) -> AnalysisResult:
        """
        Analyze a parsed SQL AST and return identified issues and structural metadata.

        Does not perform query execution, AI calls, or database connection queries.
        """
        ast = parsed_sql.ast
        glot_dialect = sql_parser_service.get_sqlglot_dialect(parsed_sql.dialect)

        issues: List[DetectedIssue] = []

        # Run modular analysis rules
        issues.extend(self._check_select_star(ast, glot_dialect))
        issues.extend(self._check_leading_wildcard_like(ast, glot_dialect))
        issues.extend(self._check_function_on_filter_column(ast, glot_dialect))
        issues.extend(self._check_cartesian_product(ast, glot_dialect))
        issues.extend(self._check_correlated_subquery(ast, glot_dialect))
        issues.extend(self._check_unfiltered_dml(ast, glot_dialect))
        issues.extend(self._check_deep_nesting(ast, glot_dialect))

        # Deduplicate issues based on (type, location)
        unique_issues: List[DetectedIssue] = []
        seen: Set[Tuple[str, Optional[str]]] = set()

        for issue in issues:
            key = (issue.type, issue.location)
            if key not in seen:
                seen.add(key)
                unique_issues.append(issue)

        logger.info(
            "SQL analysis completed | dialect=%s | issues_found=%d",
            parsed_sql.dialect.value,
            len(unique_issues),
        )

        return AnalysisResult(
            score=None,  # Scoring calibration deferred to later phases
            issues=unique_issues,
            structure=parsed_sql.structure,
            formatted_query=parsed_sql.formatted_sql,
        )

    def _check_select_star(self, ast: exp.Expression, glot_dialect: str) -> List[DetectedIssue]:
        """Detect SELECT * or table.* wildcard projections."""
        issues: List[DetectedIssue] = []

        for select_node in ast.find_all(exp.Select):
            for expr in select_node.expressions:
                if isinstance(expr, exp.Star) or expr.find(exp.Star) is not None:
                    location_snippet = expr.sql(dialect=glot_dialect)
                    issues.append(
                        DetectedIssue(
                            type="SELECT_STAR",
                            severity=IssueSeverity.MEDIUM,
                            message="Query selects all columns using a wildcard (*).",
                            explanation=(
                                "Selecting all columns ('*') may increase I/O bandwidth and network payload size "
                                "by retrieving columns unnecessary for the application, and can prevent index-only scans."
                            ),
                            location=location_snippet,
                            recommendation="Explicitly specify only the required column names in the SELECT clause.",
                        )
                    )
        return issues

    def _check_leading_wildcard_like(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect leading wildcard patterns in LIKE / ILIKE predicates."""
        issues: List[DetectedIssue] = []

        for like_node in ast.find_all((exp.Like, exp.ILike)):
            pattern_expr = like_node.expression
            if isinstance(pattern_expr, exp.Literal) and pattern_expr.is_string:
                pattern_val = str(pattern_expr.this)
                if pattern_val.startswith("%") or pattern_val.startswith("_"):
                    location_snippet = like_node.sql(dialect=glot_dialect)
                    issues.append(
                        DetectedIssue(
                            type="LEADING_WILDCARD_LIKE",
                            severity=IssueSeverity.MEDIUM,
                            message="Filter predicate contains a leading wildcard in LIKE/ILIKE pattern.",
                            explanation=(
                                "Patterns starting with wildcards ('%' or '_') cannot utilize standard B-Tree index "
                                "lookups and typically require a full table scan to evaluate every row."
                            ),
                            location=location_snippet,
                            recommendation=(
                                "Use exact prefix matching (e.g. 'prefix%') if possible, or consider "
                                "full-text search / trigram indexing for arbitrary substring matching."
                            ),
                        )
                    )
        return issues

    def _check_function_on_filter_column(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect non-sargable scalar transformations on filtered columns."""
        issues: List[DetectedIssue] = []

        # Inspect WHERE, HAVING, and JOIN ON predicates
        comparison_types = (
            exp.EQ,
            exp.NEQ,
            exp.GT,
            exp.GTE,
            exp.LT,
            exp.LTE,
            exp.Like,
            exp.ILike,
            exp.In,
        )

        for container in ast.find_all((exp.Where, exp.Join)):
            for comp in container.find_all(comparison_types):
                # Inspect operands of the comparison
                operands = [comp.this]
                if hasattr(comp, "expression") and comp.expression is not None:
                    operands.append(comp.expression)

                for operand in operands:
                    if (
                        isinstance(operand, (exp.Func, exp.Cast, exp.Anonymous))
                        and not isinstance(operand, exp.AggFunc)
                    ):
                        # Ensure the function contains at least one physical column
                        if operand.find(exp.Column) is not None:
                            location_snippet = comp.sql(dialect=glot_dialect)
                            issues.append(
                                DetectedIssue(
                                    type="FUNCTION_ON_FILTER_COLUMN",
                                    severity=IssueSeverity.MEDIUM,
                                    message="Function or transformation applied to column in filter predicate.",
                                    explanation=(
                                        "Applying functions (e.g. LOWER(col), DATE(col)) directly to a column in a WHERE or JOIN "
                                        "condition prevents the database optimizer from using standard B-Tree indexes on that column."
                                    ),
                                    location=location_snippet,
                                    recommendation=(
                                        "Rewrite the predicate to compare raw column values (e.g. transforming the constant instead), "
                                        "or consider using functional / expression indexes."
                                    ),
                                )
                            )
        return issues

    def _check_cartesian_product(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect unconstrained Cartesian joins or comma joins without join predicates."""
        issues: List[DetectedIssue] = []

        for select_node in ast.find_all(exp.Select):
            joins = select_node.args.get("joins") or []

            for join_node in joins:
                is_explicit_cross = (
                    join_node.kind == "CROSS" or join_node.side == "CROSS"
                )
                has_on = join_node.args.get("on") is not None
                has_using = join_node.args.get("using") is not None

                if is_explicit_cross:
                    location_snippet = join_node.sql(dialect=glot_dialect)
                    issues.append(
                        DetectedIssue(
                            type="CARTESIAN_PRODUCT",
                            severity=IssueSeverity.LOW,
                            message="Query uses an explicit CROSS JOIN.",
                            explanation=(
                                "CROSS JOIN produces a Cartesian product (M x N rows). "
                                "Verify that generating all row combinations is intentional."
                            ),
                            location=location_snippet,
                            recommendation="Ensure a Cartesian product is intended; otherwise, specify join criteria using ON.",
                        )
                    )
                elif not has_on and not has_using:
                    # Comma join or implicit join without ON/USING
                    where_node = select_node.find(exp.Where)
                    # Check if WHERE has equality conditions
                    has_where_join = False
                    if where_node:
                        for eq in where_node.find_all(exp.EQ):
                            left_col = eq.this.find(exp.Column)
                            right_col = eq.expression.find(exp.Column)
                            if left_col is not None and right_col is not None:
                                has_where_join = True
                                break

                    if not has_where_join:
                        location_snippet = join_node.sql(dialect=glot_dialect)
                        issues.append(
                            DetectedIssue(
                                type="CARTESIAN_PRODUCT",
                                severity=IssueSeverity.HIGH,
                                message="Query joins multiple tables without join conditions (Cartesian product).",
                                explanation=(
                                    "Joining tables without matching key predicates produces a Cartesian product (M x N rows), "
                                    "which can cause massive memory consumption and performance degradation."
                                ),
                                location=location_snippet,
                                recommendation="Specify explicit JOIN conditions using ON or WHERE clauses to constrain result rows.",
                            )
                        )
        return issues

    def _check_correlated_subquery(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect correlated subqueries that reference outer table aliases."""
        issues: List[DetectedIssue] = []

        if not isinstance(ast, exp.Select):
            return issues

        # Collect outer query table identifiers and aliases
        outer_tables: Set[str] = set()
        from_clause = ast.args.get("from")
        if from_clause:
            for t in from_clause.find_all(exp.Table):
                outer_tables.add(t.alias or t.name)

        for j in ast.args.get("joins") or []:
            for t in j.find_all(exp.Table):
                outer_tables.add(t.alias or t.name)

        for subquery in ast.find_all(exp.Select):
            if subquery is not ast:
                # Subquery's local tables
                sub_tables: Set[str] = set()
                sub_from = subquery.args.get("from")
                if sub_from:
                    for t in sub_from.find_all(exp.Table):
                        sub_tables.add(t.alias or t.name)
                for j in subquery.args.get("joins") or []:
                    for t in j.find_all(exp.Table):
                        sub_tables.add(t.alias or t.name)

                # Check if subquery columns reference outer tables
                correlated = False
                for col in subquery.find_all(exp.Column):
                    if col.table and col.table in outer_tables and col.table not in sub_tables:
                        correlated = True
                        break

                if correlated:
                    location_snippet = subquery.sql(dialect=glot_dialect)
                    issues.append(
                        DetectedIssue(
                            type="CORRELATED_SUBQUERY",
                            severity=IssueSeverity.MEDIUM,
                            message="Query contains a correlated subquery referencing outer table columns.",
                            explanation=(
                                "A correlated subquery references columns from the outer query and may be evaluated once for each "
                                "candidate outer row, potentially causing high CPU usage depending on the execution plan."
                            ),
                            location=location_snippet,
                            recommendation="Consider rewriting the correlated subquery into an explicit JOIN or a Common Table Expression (CTE).",
                        )
                    )
        return issues

    def _check_unfiltered_dml(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect UPDATE or DELETE statements lacking a WHERE filter."""
        issues: List[DetectedIssue] = []

        if isinstance(ast, (exp.Update, exp.Delete)):
            where_node = ast.find(exp.Where)
            if where_node is None:
                statement_type = "UPDATE" if isinstance(ast, exp.Update) else "DELETE"
                location_snippet = ast.sql(dialect=glot_dialect)
                issues.append(
                    DetectedIssue(
                        type="UNFILTERED_DML",
                        severity=IssueSeverity.HIGH,
                        message=f"{statement_type} statement lacks a WHERE clause.",
                        explanation=(
                            f"Executing an {statement_type} statement without a WHERE clause modifies or deletes all rows "
                            "in the target table."
                        ),
                        location=location_snippet,
                        recommendation="Add a WHERE clause specifying the target rows to avoid unintended table-wide modifications.",
                    )
                )
        return issues

    def _check_deep_nesting(
        self, ast: exp.Expression, glot_dialect: str
    ) -> List[DetectedIssue]:
        """Detect deeply nested subqueries (depth >= 3)."""
        issues: List[DetectedIssue] = []

        depth = self._calculate_nesting_depth(ast)
        if depth >= 3:
            location_snippet = ast.sql(dialect=glot_dialect)
            issues.append(
                DetectedIssue(
                    type="DEEP_QUERY_NESTING",
                    severity=IssueSeverity.LOW,
                    message=f"Query contains deeply nested subqueries (nesting depth: {depth}).",
                    explanation=(
                        f"Subqueries nested {depth} levels deep can significantly increase query complexity, "
                        "reduce readability, and make optimizer plan selection less predictable."
                    ),
                    location=location_snippet,
                    recommendation="Consider refactoring deeply nested subqueries into Common Table Expressions (WITH clauses) or explicit joins.",
                )
            )
        return issues

    def _calculate_nesting_depth(self, node: exp.Expression, current_depth: int = 0) -> int:
        """Recursively calculate maximum subquery nesting depth."""
        max_d = current_depth
        for child in node.iter_expressions():
            if isinstance(child, exp.Select):
                child_d = self._calculate_nesting_depth(child, current_depth + 1)
                if child_d > max_d:
                    max_d = child_d
            else:
                child_d = self._calculate_nesting_depth(child, current_depth)
                if child_d > max_d:
                    max_d = child_d
        return max_d


# Global service instance
sql_analyzer_service = SQLAnalyzerService()
