from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set
from sqlglot import exp

from app.models.optimize import SQLDialect
from app.services.sql_parser import ParsedSQL


@dataclass
class QueryTable:
    name: str
    alias: Optional[str] = None
    is_cte: bool = False
    is_subquery: bool = False


@dataclass
class QueryJoin:
    join_type: str
    target_table: str
    on_clause: Optional[str] = None
    referenced_tables: List[str] = field(default_factory=list)


@dataclass
class QueryPredicate:
    column_name: Optional[str]
    table_name: Optional[str]
    operator: str
    expression_sql: str
    is_sargable: bool
    is_in_where: bool = True


@dataclass
class QueryContext:
    """Comprehensive, read-only structural feature map extracted from a SQL AST."""

    dialect: SQLDialect
    raw_sql: str
    formatted_sql: str
    statement_type: str
    tables: List[QueryTable] = field(default_factory=list)
    columns_projected: List[str] = field(default_factory=list)
    joins: List[QueryJoin] = field(default_factory=list)
    where_predicates: List[QueryPredicate] = field(default_factory=list)
    having_predicates: List[QueryPredicate] = field(default_factory=list)
    group_by_columns: List[str] = field(default_factory=list)
    order_by_columns: List[str] = field(default_factory=list)
    limit: Optional[int] = None
    offset: Optional[int] = None
    has_distinct: bool = False
    aggregates: List[str] = field(default_factory=list)
    window_functions: List[str] = field(default_factory=list)
    ctes: List[str] = field(default_factory=list)
    subquery_count: int = 0
    correlated_subquery_count: int = 0
    functions_on_filter_columns: List[str] = field(default_factory=list)
    candidate_index_columns: List[Dict[str, Any]] = field(default_factory=list)
    estimated_complexity: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert QueryContext to JSON-serializable dictionary."""
        return {
            "dialect": self.dialect.value,
            "statement_type": self.statement_type,
            "tables": [t.__dict__ for t in self.tables],
            "columns_projected": self.columns_projected,
            "joins": [j.__dict__ for j in self.joins],
            "where_predicates": [p.__dict__ for p in self.where_predicates],
            "having_predicates": [p.__dict__ for p in self.having_predicates],
            "group_by_columns": self.group_by_columns,
            "order_by_columns": self.order_by_columns,
            "limit": self.limit,
            "offset": self.offset,
            "has_distinct": self.has_distinct,
            "aggregates": self.aggregates,
            "window_functions": self.window_functions,
            "ctes": self.ctes,
            "subquery_count": self.subquery_count,
            "correlated_subquery_count": self.correlated_subquery_count,
            "functions_on_filter_columns": self.functions_on_filter_columns,
            "candidate_index_columns": self.candidate_index_columns,
            "estimated_complexity": self.estimated_complexity,
        }


class QueryAnalyzer:
    """Read-only static analyzer extracting rich semantic and structural metadata from SQL AST."""

    def analyze(self, parsed: ParsedSQL) -> QueryContext:
        """Perform full query understanding and feature extraction without mutating the AST."""
        ast = parsed.ast
        dialect_str = parsed.dialect.value

        # 1. Statement Type
        stmt_type = "SELECT"
        if isinstance(ast, exp.Insert):
            stmt_type = "INSERT"
        elif isinstance(ast, exp.Update):
            stmt_type = "UPDATE"
        elif isinstance(ast, exp.Delete):
            stmt_type = "DELETE"
        elif isinstance(ast, (exp.Create, exp.Drop, exp.Alter)):
            stmt_type = "DDL"

        # 2. CTEs
        ctes: List[str] = []
        with_clause = ast.args.get("with")
        if with_clause:
            for cte in with_clause.expressions:
                ctes.append(cte.alias_or_name.lower())

        # 3. Tables & Aliases
        tables: List[QueryTable] = []
        seen_tables = set()
        for t in ast.find_all(exp.Table):
            t_name = t.name.lower() if t.name else ""
            t_alias = t.alias.lower() if t.alias else None
            key = f"{t_name}:{t_alias}"
            if t_name and key not in seen_tables:
                seen_tables.add(key)
                tables.append(
                    QueryTable(
                        name=t_name,
                        alias=t_alias,
                        is_cte=t_name in ctes,
                        is_subquery=False,
                    )
                )

        # 4. Projections
        columns_projected: List[str] = []
        if isinstance(ast, exp.Select):
            for select_expr in ast.expressions:
                columns_projected.append(select_expr.sql(dialect=dialect_str))

        # 5. Joins
        joins: List[QueryJoin] = []
        for j in ast.find_all(exp.Join):
            j_type = (j.kind or "INNER").upper()
            if j.side:
                j_type = f"{j.side.upper()} {j_type}"
            j_target = j.this.alias_or_name if j.this else "unknown"
            on_clause_sql = j.args.get("on").sql(dialect=dialect_str) if j.args.get("on") else None

            ref_tables = []
            if j.args.get("on"):
                for col in j.args.get("on").find_all(exp.Column):
                    if col.table:
                        ref_tables.append(col.table.lower())

            joins.append(
                QueryJoin(
                    join_type=j_type,
                    target_table=j_target,
                    on_clause=on_clause_sql,
                    referenced_tables=list(dict.fromkeys(ref_tables)),
                )
            )

        # 6. WHERE and HAVING Predicates
        where_predicates: List[QueryPredicate] = []
        having_predicates: List[QueryPredicate] = []
        funcs_on_filters: List[str] = []

        def inspect_predicates(clause_node: Optional[exp.Expression], is_where: bool) -> None:
            if not clause_node:
                return
            for comp in clause_node.find_all(exp.Binary):
                op_sym = comp.key
                col = comp.find(exp.Column)
                func = comp.find(exp.Func)
                is_sargable = True

                if func and col and func != col:
                    funcs_on_filters.append(func.sql(dialect=dialect_str))
                    is_sargable = False

                pred = QueryPredicate(
                    column_name=col.name if col else None,
                    table_name=col.table if col else None,
                    operator=op_sym,
                    expression_sql=comp.sql(dialect=dialect_str),
                    is_sargable=is_sargable,
                    is_in_where=is_where,
                )
                if is_where:
                    where_predicates.append(pred)
                else:
                    having_predicates.append(pred)

        where_clause = ast.args.get("where")
        if where_clause:
            inspect_predicates(where_clause.this, is_where=True)

        having_clause = ast.args.get("having")
        if having_clause:
            inspect_predicates(having_clause.this, is_where=False)

        # 7. GROUP BY & ORDER BY
        group_by_cols: List[str] = []
        group_clause = ast.args.get("group")
        if group_clause:
            for g in group_clause.expressions:
                group_by_cols.append(g.sql(dialect=dialect_str))

        order_by_cols: List[str] = []
        order_clause = ast.args.get("order")
        if order_clause:
            for o in order_clause.expressions:
                order_by_cols.append(o.sql(dialect=dialect_str))

        # 8. LIMIT / OFFSET / DISTINCT
        limit_val: Optional[int] = None
        limit_node = ast.find(exp.Limit)
        if limit_node and limit_node.expression:
            try:
                limit_val = int(limit_node.expression.this)
            except (ValueError, TypeError):
                pass

        offset_val: Optional[int] = None
        offset_node = ast.find(exp.Offset)
        if offset_node and offset_node.expression:
            try:
                offset_val = int(offset_node.expression.this)
            except (ValueError, TypeError):
                pass

        has_distinct = isinstance(ast, exp.Select) and bool(ast.args.get("distinct"))

        # 9. Aggregates & Window Functions
        aggregates: List[str] = []
        for agg in ast.find_all(exp.AggFunc):
            aggregates.append(agg.sql(dialect=dialect_str))

        window_funcs: List[str] = []
        for win in ast.find_all(exp.Window):
            window_funcs.append(win.sql(dialect=dialect_str))

        # 10. Subqueries (Total & Correlated)
        subquery_count = 0
        correlated_count = 0
        outer_tables = {t.name for t in tables} | {t.alias for t in tables if t.alias}

        for sub in ast.find_all(exp.Select):
            if sub != ast:
                subquery_count += 1
                # Check for correlated references
                for col in sub.find_all(exp.Column):
                    if col.table and col.table.lower() in outer_tables:
                        correlated_count += 1
                        break

        # 11. Candidate Index Columns
        candidate_idx_cols: List[Dict[str, Any]] = []
        for wp in where_predicates:
            if wp.column_name and wp.table_name:
                candidate_idx_cols.append(
                    {
                        "table": wp.table_name,
                        "column": wp.column_name,
                        "operator": wp.operator,
                        "is_equality": wp.operator == "eq",
                    }
                )

        # 12. Estimated Complexity (Heuristic Score 0-100)
        complexity = (
            len(tables) * 5
            + len(joins) * 10
            + len(where_predicates) * 3
            + len(ctes) * 12
            + subquery_count * 15
            + correlated_count * 20
            + len(window_funcs) * 10
            + len(aggregates) * 5
        )
        complexity = min(100, max(5, complexity))

        return QueryContext(
            dialect=parsed.dialect,
            raw_sql=parsed.formatted_sql,
            formatted_sql=parsed.formatted_sql,
            statement_type=stmt_type,
            tables=tables,
            columns_projected=columns_projected,
            joins=joins,
            where_predicates=where_predicates,
            having_predicates=having_predicates,
            group_by_columns=group_by_cols,
            order_by_columns=order_by_cols,
            limit=limit_val,
            offset=offset_val,
            has_distinct=has_distinct,
            aggregates=aggregates,
            window_functions=window_funcs,
            ctes=ctes,
            subquery_count=subquery_count,
            correlated_subquery_count=correlated_count,
            functions_on_filter_columns=list(dict.fromkeys(funcs_on_filters)),
            candidate_index_columns=candidate_idx_cols,
            estimated_complexity=complexity,
        )


query_analyzer = QueryAnalyzer()
