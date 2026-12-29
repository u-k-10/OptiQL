from typing import Dict, List, Optional, Set
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.core.logging import get_logger
from app.models.optimize import (
    ColumnSchema,
    ForeignKeySchema,
    IndexSchema,
    SchemaMetadata,
    SQLDialect,
    TableSchema,
)
from app.services.sql_parser import sql_parser_service

logger = get_logger(__name__)


class SchemaAnalyzerService:
    """Service for parsing DDL statements, managing schema metadata, and validating queries."""

    def parse_ddl(
        self, ddl: str, dialect: SQLDialect = SQLDialect.POSTGRES
    ) -> SchemaMetadata:
        """
        Parse multi-statement DDL into structured SchemaMetadata.

        Extracts tables, columns, primary keys, foreign keys, and indexes.
        """
        glot_dialect = sql_parser_service.get_sqlglot_dialect(dialect)
        tables: Dict[str, TableSchema] = {}

        try:
            statements = sqlglot.parse(ddl.strip(), read=glot_dialect)
        except (SqlglotError, Exception) as exc:
            logger.warning("Failed to parse schema DDL: %s", exc)
            return SchemaMetadata(tables={})

        for stmt in statements:
            if not stmt:
                continue

            if isinstance(stmt, exp.Create):
                if stmt.kind == "TABLE":
                    self._process_create_table(stmt, glot_dialect, tables)
                elif stmt.kind == "INDEX" or isinstance(stmt.this, exp.Index):
                    self._process_create_index(stmt, tables)
            elif isinstance(stmt, exp.Alter):
                self._process_alter_table(stmt, tables)

        logger.info(
            "Schema DDL parsed successfully | tables_count=%d | indexes_count=%d",
            len(tables),
            sum(len(t.indexes) for t in tables.values()),
        )
        return SchemaMetadata(tables=tables)

    def _process_create_table(
        self, stmt: exp.Create, glot_dialect: str, tables: Dict[str, TableSchema]
    ) -> None:
        """Extract table name, columns, and constraints from CREATE TABLE statement."""
        # Find table name
        schema_node = stmt.this
        table_name = None
        if isinstance(schema_node, exp.Schema) and schema_node.this:
            table_name = schema_node.this.name.lower()
        elif hasattr(schema_node, "name") and schema_node.name:
            table_name = schema_node.name.lower()

        if not table_name:
            return

        cols: Dict[str, ColumnSchema] = {}
        primary_keys: List[str] = []
        foreign_keys: List[ForeignKeySchema] = []

        # 1. Process Column Definitions
        for col_def in stmt.find_all(exp.ColumnDef):
            c_name = col_def.name.lower()
            c_type = col_def.kind.sql(dialect=glot_dialect) if col_def.kind else "UNKNOWN"
            is_nullable = True

            for constraint in col_def.find_all(exp.ColumnConstraint):
                c_kind = constraint.kind
                if isinstance(c_kind, exp.NotNullColumnConstraint):
                    is_nullable = False
                elif isinstance(c_kind, exp.PrimaryKeyColumnConstraint):
                    is_nullable = False
                    if c_name not in primary_keys:
                        primary_keys.append(c_name)
                elif isinstance(c_kind, exp.Reference):
                    if isinstance(c_kind.this, exp.Schema) and hasattr(c_kind.this.this, "name"):
                        target_tbl = c_kind.this.this.name.lower()
                        target_cols = [e.name.lower() for e in c_kind.this.expressions]
                    elif hasattr(c_kind.this, "name") and c_kind.this.name:
                        target_tbl = c_kind.this.name.lower()
                        target_cols = [c.name.lower() for c in c_kind.find_all(exp.Column)]
                    else:
                        target_tbl = str(c_kind.this).lower()
                        target_cols = []
                    foreign_keys.append(
                        ForeignKeySchema(
                            source_table=table_name,
                            source_columns=[c_name],
                            target_table=target_tbl,
                            target_columns=target_cols or ["id"],
                        )
                    )

            cols[c_name] = ColumnSchema(
                name=c_name,
                data_type=c_type,
                nullable=is_nullable,
            )

        # 2. Process Table Constraints (e.g. PRIMARY KEY (col1, col2), FOREIGN KEY ...)
        for pk_constraint in stmt.find_all(exp.PrimaryKey):
            for col in pk_constraint.find_all(exp.Column):
                c_name = col.name.lower()
                if c_name not in primary_keys:
                    primary_keys.append(c_name)
                if c_name in cols:
                    cols[c_name].nullable = False

        for fk_constraint in stmt.find_all(exp.ForeignKey):
            source_cols = [c.name.lower() for c in fk_constraint.find_all(exp.Column)]
            ref_node = fk_constraint.find(exp.Reference)
            if ref_node:
                if isinstance(ref_node.this, exp.Schema) and hasattr(ref_node.this.this, "name"):
                    target_tbl = ref_node.this.this.name.lower()
                    target_cols = [e.name.lower() for e in ref_node.this.expressions]
                elif hasattr(ref_node.this, "name") and ref_node.this.name:
                    target_tbl = ref_node.this.name.lower()
                    target_cols = [c.name.lower() for c in ref_node.find_all(exp.Column)]
                else:
                    target_tbl = str(ref_node.this).lower()
                    target_cols = []
                foreign_keys.append(
                    ForeignKeySchema(
                        source_table=table_name,
                        source_columns=source_cols,
                        target_table=target_tbl,
                        target_columns=target_cols or ["id"],
                    )
                )

        if table_name in tables:
            tables[table_name].columns.update(cols)
            tables[table_name].primary_key.extend([k for k in primary_keys if k not in tables[table_name].primary_key])
            tables[table_name].foreign_keys.extend(foreign_keys)
        else:
            tables[table_name] = TableSchema(
                name=table_name,
                columns=cols,
                primary_key=primary_keys,
                foreign_keys=foreign_keys,
                indexes=[],
            )

    def _process_create_index(
        self, stmt: exp.Create, tables: Dict[str, TableSchema]
    ) -> None:
        """Extract index name, table, and indexed columns from CREATE INDEX statement."""
        # Find index name
        idx_name = ""
        if isinstance(stmt.this, exp.Index) and stmt.this.this:
            idx_name = stmt.this.this.name.lower()
        elif hasattr(stmt.this, "name") and stmt.this.name:
            idx_name = stmt.this.name.lower()

        # Find target table
        target_table_node = stmt.find(exp.Table)
        if not target_table_node:
            return
        table_name = target_table_node.name.lower()

        # Extract indexed columns
        indexed_cols: List[str] = []
        for col in stmt.find_all(exp.Column):
            # Avoid picking up table name as column
            if col.name.lower() != table_name and col.name.lower() not in indexed_cols:
                indexed_cols.append(col.name.lower())

        if not indexed_cols:
            return

        is_unique = (
            bool(stmt.args.get("unique"))
            or (hasattr(stmt.this, "unique") and stmt.this.unique)
        )

        index_item = IndexSchema(
            name=idx_name or f"idx_{table_name}_{'_'.join(indexed_cols)}",
            table=table_name,
            columns=indexed_cols,
            unique=is_unique,
        )

        if table_name in tables:
            tables[table_name].indexes.append(index_item)
        else:
            tables[table_name] = TableSchema(
                name=table_name,
                columns={},
                primary_key=[],
                foreign_keys=[],
                indexes=[index_item],
            )

    def _process_alter_table(
        self, stmt: exp.Alter, tables: Dict[str, TableSchema]
    ) -> None:
        """Process ALTER TABLE statements adding constraints or foreign keys."""
        target_table = stmt.this.name.lower() if hasattr(stmt.this, "name") else ""
        if not target_table or target_table not in tables:
            return

        for fk in stmt.find_all(exp.ForeignKey):
            source_cols = [c.name.lower() for c in fk.find_all(exp.Column)]
            ref_node = fk.find(exp.Reference)
            if ref_node and hasattr(ref_node.this, "name"):
                target_tbl = ref_node.this.name.lower()
                target_cols = [c.name.lower() for c in ref_node.find_all(exp.Column)]
                tables[target_table].foreign_keys.append(
                    ForeignKeySchema(
                        source_table=target_table,
                        source_columns=source_cols,
                        target_table=target_tbl,
                        target_columns=target_cols or ["id"],
                    )
                )

    def validate_query_against_schema(
        self, ast: exp.Expression, schema: SchemaMetadata
    ) -> List[str]:
        """
        Compare query AST against schema metadata.

        Returns a list of mismatch warnings (e.g. unknown tables or unknown columns).
        """
        warnings: List[str] = []
        if not schema.tables:
            return warnings

        # Build alias map: {alias_or_name: physical_table_name}
        alias_map: Dict[str, str] = {}
        for t in ast.find_all(exp.Table):
            t_name = t.name.lower()
            alias = (t.alias or t.name).lower()
            alias_map[alias] = t_name

            # Check if physical table exists in schema
            if t_name not in schema.tables:
                warnings.append(
                    f"Referenced table '{t_name}' is not defined in the provided database schema."
                )

        # Check column references
        for col in ast.find_all(exp.Column):
            c_name = col.name.lower()
            if c_name == "*":
                continue

            if col.table:
                # Qualified column: e.g. u.email
                tbl_alias = col.table.lower()
                physical_tbl = alias_map.get(tbl_alias, tbl_alias)
                if physical_tbl in schema.tables:
                    tbl_schema = schema.tables[physical_tbl]
                    if tbl_schema.columns and c_name not in tbl_schema.columns:
                        warnings.append(
                            f"Column '{c_name}' not found on table '{physical_tbl}' in provided schema."
                        )
            else:
                # Unqualified column: if query has exactly 1 table in schema, check it
                if len(alias_map) == 1:
                    physical_tbl = next(iter(alias_map.values()))
                    if physical_tbl in schema.tables:
                        tbl_schema = schema.tables[physical_tbl]
                        if tbl_schema.columns and c_name not in tbl_schema.columns:
                            warnings.append(
                                f"Column '{c_name}' not found on table '{physical_tbl}' in provided schema."
                            )

        return list(dict.fromkeys(warnings))  # Deduplicate while preserving order


# Global service instance
schema_analyzer_service = SchemaAnalyzerService()
