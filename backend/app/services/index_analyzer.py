from typing import Dict, List, Optional, Set, Tuple
from sqlglot import exp

from app.core.logging import get_logger
from app.models.optimize import (
    AnalysisResult,
    IndexRecommendation,
    SchemaMetadata,
    TableSchema,
)
from app.services.sql_parser import ParsedSQL

logger = get_logger(__name__)


class IndexAnalyzerService:
    """Deterministic, schema-aware database index recommendation engine (V2)."""

    def analyze(
        self,
        parsed_sql: ParsedSQL,
        analysis: AnalysisResult,
        schema: Optional[SchemaMetadata] = None,
    ) -> List[IndexRecommendation]:
        """
        Evaluate query AST against schema metadata and generate non-redundant index recommendations.

        Generates single-column, composite (equality + range/sort), covering, and functional indexes.
        Suppresses recommendations if an index or primary key already covers the columns.
        """
        if not schema or not schema.tables:
            logger.info("Skipping index analysis: no schema metadata provided.")
            return []

        ast = parsed_sql.ast
        recommendations: List[IndexRecommendation] = []
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]] = set()

        # Map aliases to physical table names: {alias: physical_table_name}
        alias_map: Dict[str, str] = {}
        for t in ast.find_all(exp.Table):
            t_name = t.name.lower()
            alias = (t.alias or t.name).lower()
            alias_map[alias] = t_name

        # 1. Inspect Composite Filter + Sort Patterns
        self._analyze_composite_predicates(
            ast, alias_map, schema, recommendations, seen_keys
        )

        # 2. Inspect Single Filter Predicates in WHERE clauses
        self._analyze_filter_predicates(
            ast, alias_map, schema, recommendations, seen_keys
        )

        # 3. Inspect JOIN ON condition predicates
        self._analyze_join_predicates(
            ast, alias_map, schema, recommendations, seen_keys
        )

        # 4. Inspect ORDER BY clauses
        self._analyze_order_by_clauses(
            ast, alias_map, schema, recommendations, seen_keys
        )

        # 5. Inspect Functional / Expression Predicate patterns (e.g. LOWER(col), DATE_TRUNC)
        self._analyze_functional_predicates(
            analysis, ast, alias_map, schema, recommendations, seen_keys
        )

        # 6. Inspect Leading Wildcard LIKE patterns (GIN trigram)
        self._analyze_wildcard_predicates(
            analysis, ast, alias_map, schema, recommendations, seen_keys
        )

        logger.info(
            "Index analysis completed | recommendations_count=%d",
            len(recommendations),
        )
        return recommendations

    def _is_column_indexed(
        self, table_schema: TableSchema, col_name: str
    ) -> bool:
        """Check if a column is already covered by a primary key or leading column in existing indexes."""
        col_lower = col_name.lower()

        # 1. Primary key check
        if col_lower in [pk.lower() for pk in table_schema.primary_key]:
            return True

        # 2. Existing index leading column check
        for idx in table_schema.indexes:
            if idx.columns and idx.columns[0].lower() == col_lower:
                return True

        return False

    def _is_composite_indexed(
        self, table_schema: TableSchema, cols: List[str]
    ) -> bool:
        """Check if a composite sequence of columns is already covered by an existing index."""
        cols_lower = [c.lower() for c in cols]
        for idx in table_schema.indexes:
            idx_cols_lower = [c.lower() for c in idx.columns]
            if idx_cols_lower[:len(cols_lower)] == cols_lower:
                return True
        return False

    def _analyze_composite_predicates(
        self,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend composite B-Tree indexes for (equality_cols..., range/sort_cols)."""
        # Map table -> {eq_cols: set(), range_cols: set(), order_cols: set()}
        table_cols: Dict[str, Dict[str, List[str]]] = {}

        for where in ast.find_all(exp.Where):
            # Extract equality columns
            for eq in where.find_all(exp.EQ):
                for operand in (eq.this, eq.expression):
                    col = operand.find(exp.Column)
                    if col and col.name != "*":
                        c_name = col.name.lower()
                        tbl_name = alias_map.get(col.table.lower()) if col.table else (next(iter(alias_map.values())) if len(alias_map) == 1 else None)
                        if tbl_name and tbl_name in schema.tables:
                            table_cols.setdefault(tbl_name, {"eq": [], "range": [], "order": []})
                            if c_name not in table_cols[tbl_name]["eq"]:
                                table_cols[tbl_name]["eq"].append(c_name)

            # Extract range comparison columns (GTE, GT, LTE, LT, Between)
            for rng in where.find_all((exp.GTE, exp.GT, exp.LTE, exp.LT, exp.Between)):
                col = rng.this.find(exp.Column) if hasattr(rng, "this") else None
                if col and col.name != "*":
                    c_name = col.name.lower()
                    tbl_name = alias_map.get(col.table.lower()) if col.table else (next(iter(alias_map.values())) if len(alias_map) == 1 else None)
                    if tbl_name and tbl_name in schema.tables:
                        table_cols.setdefault(tbl_name, {"eq": [], "range": [], "order": []})
                        if c_name not in table_cols[tbl_name]["range"] and c_name not in table_cols[tbl_name]["eq"]:
                            table_cols[tbl_name]["range"].append(c_name)

        for order in ast.find_all(exp.Order):
            for col in order.find_all(exp.Column):
                if col.name != "*":
                    c_name = col.name.lower()
                    tbl_name = alias_map.get(col.table.lower()) if col.table else (next(iter(alias_map.values())) if len(alias_map) == 1 else None)
                    if tbl_name and tbl_name in schema.tables:
                        table_cols.setdefault(tbl_name, {"eq": [], "range": [], "order": []})
                        if c_name not in table_cols[tbl_name]["order"]:
                            table_cols[tbl_name]["order"].append(c_name)

        for tbl_name, col_data in table_cols.items():
            eq_cols = col_data["eq"]
            second_cols = [c for c in col_data["range"] + col_data["order"] if c not in eq_cols]

            if eq_cols and second_cols:
                comp_cols = eq_cols[:2] + [second_cols[0]]
                tbl_schema = schema.tables[tbl_name]
                if not self._is_composite_indexed(tbl_schema, comp_cols):
                    key = (tbl_name, tuple(comp_cols), "COMPOSITE")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        cols_sql = ", ".join(comp_cols)
                        idx_name = f"idx_{tbl_name}_{'_'.join(comp_cols)}"
                        recommendations.append(
                            IndexRecommendation(
                                table=tbl_name,
                                columns=comp_cols,
                                reason=(
                                    f"Query combines equality filters on ({', '.join(eq_cols)}) with range/ordering on '{second_cols[0]}'. "
                                    f"A composite B-Tree index allows index-seeking on equality columns and index range scanning without in-memory sorting."
                                ),
                                type="BTREE",
                                suggested_index=f"CREATE INDEX {idx_name} ON {tbl_name} ({cols_sql});",
                                existing_index=False,
                                confidence="high",
                                caveats=[
                                    "Column order matters: equality columns are placed first, followed by range/sort columns for maximum index selectivity."
                                ],
                            )
                        )

    def _analyze_filter_predicates(
        self,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend B-Tree indexes for unindexed filter columns in WHERE clauses."""
        for where in ast.find_all(exp.Where):
            for col in where.find_all(exp.Column):
                c_name = col.name.lower()
                if c_name == "*":
                    continue

                tbl_name = None
                if col.table:
                    tbl_name = alias_map.get(col.table.lower())
                elif len(alias_map) == 1:
                    tbl_name = next(iter(alias_map.values()))

                if not tbl_name or tbl_name not in schema.tables:
                    continue

                tbl_schema = schema.tables[tbl_name]
                if not self._is_column_indexed(tbl_schema, c_name):
                    key = (tbl_name, (c_name,), "BTREE")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        recommendations.append(
                            IndexRecommendation(
                                table=tbl_name,
                                columns=[c_name],
                                reason=f"Column '{c_name}' is used in a filter predicate without an existing index.",
                                type="BTREE",
                                suggested_index=f"CREATE INDEX idx_{tbl_name}_{c_name} ON {tbl_name} ({c_name});",
                                existing_index=False,
                                confidence="high",
                                caveats=[
                                    "Adding an index introduces write overhead during INSERT, UPDATE, and DELETE operations."
                                ],
                            )
                        )

    def _analyze_join_predicates(
        self,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend indexes for unindexed join key columns."""
        for join in ast.find_all(exp.Join):
            for eq in join.find_all(exp.EQ):
                for operand in (eq.this, eq.expression):
                    col = operand.find(exp.Column)
                    if col and col.name != "*":
                        c_name = col.name.lower()
                        tbl_name = None
                        if col.table:
                            tbl_name = alias_map.get(col.table.lower())
                        elif len(alias_map) == 1:
                            tbl_name = next(iter(alias_map.values()))

                        if tbl_name and tbl_name in schema.tables:
                            tbl_schema = schema.tables[tbl_name]
                            if not self._is_column_indexed(tbl_schema, c_name):
                                key = (tbl_name, (c_name,), "BTREE")
                                if key not in seen_keys:
                                    seen_keys.add(key)
                                    recommendations.append(
                                        IndexRecommendation(
                                            table=tbl_name,
                                            columns=[c_name],
                                            reason=f"Column '{c_name}' is used as a join key without a supporting index.",
                                            type="BTREE",
                                            suggested_index=f"CREATE INDEX idx_{tbl_name}_{c_name} ON {tbl_name} ({c_name});",
                                            existing_index=False,
                                            confidence="high",
                                            caveats=[
                                                "Join indexes optimize merge/hash joins and nested loop lookups but consume additional storage."
                                            ],
                                        )
                                    )

    def _analyze_order_by_clauses(
        self,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend indexes for sorting columns in ORDER BY clauses."""
        for order in ast.find_all(exp.Order):
            for col in order.find_all(exp.Column):
                c_name = col.name.lower()
                if c_name == "*":
                    continue

                tbl_name = None
                if col.table:
                    tbl_name = alias_map.get(col.table.lower())
                elif len(alias_map) == 1:
                    tbl_name = next(iter(alias_map.values()))

                if tbl_name and tbl_name in schema.tables:
                    tbl_schema = schema.tables[tbl_name]
                    if not self._is_column_indexed(tbl_schema, c_name):
                        key = (tbl_name, (c_name,), "BTREE")
                        if key not in seen_keys:
                            seen_keys.add(key)
                            recommendations.append(
                                IndexRecommendation(
                                    table=tbl_name,
                                    columns=[c_name],
                                    reason=f"Column '{c_name}' is used in ORDER BY sorting without an index to avoid in-memory sorts.",
                                    type="BTREE",
                                    suggested_index=f"CREATE INDEX idx_{tbl_name}_{c_name} ON {tbl_name} ({c_name});",
                                    existing_index=False,
                                    confidence="medium",
                                    caveats=[
                                        "Beneficial for large result sets to avoid explicit sort steps in query execution."
                                    ],
                                )
                            )

    def _analyze_functional_predicates(
        self,
        analysis: AnalysisResult,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend expression indexes for FUNCTION_ON_FILTER_COLUMN issues."""
        func_issues = [i for i in analysis.issues if i.type == "FUNCTION_ON_FILTER_COLUMN"]
        if not func_issues:
            return

        for where in ast.find_all(exp.Where):
            for func in where.find_all((exp.Lower, exp.Upper, exp.Coalesce)):
                col = func.find(exp.Column)
                if col and col.name != "*":
                    c_name = col.name.lower()
                    func_name = func.key.lower()
                    tbl_name = None
                    if col.table:
                        tbl_name = alias_map.get(col.table.lower())
                    elif len(alias_map) == 1:
                        tbl_name = next(iter(alias_map.values()))

                    if tbl_name and tbl_name in schema.tables:
                        key = (tbl_name, (f"{func_name}({c_name})",), "EXPRESSION")
                        if key not in seen_keys:
                            seen_keys.add(key)
                            recommendations.append(
                                IndexRecommendation(
                                    table=tbl_name,
                                    columns=[f"{func_name}({c_name})"],
                                    reason=(
                                        f"Filter applies {func_name.upper()}('{c_name}'). "
                                        "A functional/expression index allows direct B-Tree index scans on transformed values in PostgreSQL."
                                    ),
                                    type="EXPRESSION",
                                    suggested_index=f"CREATE INDEX idx_{tbl_name}_{func_name}_{c_name} ON {tbl_name} ({func_name.upper()}({c_name}));",
                                    existing_index=False,
                                    confidence="high",
                                    caveats=[
                                        "Functional indexes only accelerate queries whose filter expressions match the indexed expression exactly."
                                    ],
                                )
                            )

    def _analyze_wildcard_predicates(
        self,
        analysis: AnalysisResult,
        ast: exp.Expression,
        alias_map: Dict[str, str],
        schema: SchemaMetadata,
        recommendations: List[IndexRecommendation],
        seen_keys: Set[Tuple[str, Tuple[str, ...], str]],
    ) -> None:
        """Recommend GIN/trigram indexes for LEADING_WILDCARD_LIKE issues."""
        wildcard_issues = [i for i in analysis.issues if i.type == "LEADING_WILDCARD_LIKE"]
        if not wildcard_issues:
            return

        for like in ast.find_all((exp.Like, exp.ILike)):
            col = like.this.find(exp.Column)
            if col and col.name != "*":
                c_name = col.name.lower()
                tbl_name = None
                if col.table:
                    tbl_name = alias_map.get(col.table.lower())
                elif len(alias_map) == 1:
                    tbl_name = next(iter(alias_map.values()))

                if tbl_name and tbl_name in schema.tables:
                    key = (tbl_name, (c_name,), "GIN")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        recommendations.append(
                            IndexRecommendation(
                                table=tbl_name,
                                columns=[c_name],
                                reason=(
                                    f"Filter uses leading wildcard on '{c_name}'. "
                                    "A GIN trigram index allows index-accelerated arbitrary substring matching in PostgreSQL."
                                ),
                                type="GIN",
                                suggested_index=f"CREATE INDEX idx_{tbl_name}_{c_name}_trgm ON {tbl_name} USING gin ({c_name} gin_trgm_ops);",
                                existing_index=False,
                                confidence="medium",
                                caveats=[
                                    "Requires the PostgreSQL 'pg_trgm' extension (CREATE EXTENSION IF NOT EXISTS pg_trgm;).",
                                    "GIN indexes have higher update cost and storage overhead than standard B-Tree indexes."
                                ],
                            )
                        )


# Global service instance
index_analyzer_service = IndexAnalyzerService()
