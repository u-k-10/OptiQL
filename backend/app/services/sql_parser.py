from dataclasses import dataclass
from typing import Dict, List, Optional
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError, TokenError

from app.core.exceptions import SQLParseError
from app.core.logging import get_logger
from app.models.optimize import JoinInfo, SQLDialect, SQLStructure

logger = get_logger(__name__)

# Mapping from application SQLDialect enum to sqlglot dialect strings
DIALECT_MAPPING: Dict[SQLDialect, str] = {
    SQLDialect.POSTGRES: "postgres",
    SQLDialect.MYSQL: "mysql",
    SQLDialect.SQLITE: "sqlite",
    SQLDialect.SNOWFLAKE: "snowflake",
    SQLDialect.BIGQUERY: "bigquery",
}


@dataclass
class ParsedSQL:
    """Internal container for parsed SQL holding the live AST and extracted metadata."""

    ast: exp.Expression
    dialect: SQLDialect
    formatted_sql: str
    normalized_sql: str
    structure: SQLStructure


class SQLParserService:
    """Service encapsulating SQL parsing, AST inspection, formatting, and structural analysis."""

    def __init__(self, dialect_mapping: Optional[Dict[SQLDialect, str]] = None) -> None:
        self._dialect_mapping = dialect_mapping or DIALECT_MAPPING

    def get_sqlglot_dialect(self, dialect: SQLDialect) -> str:
        """Resolve application dialect to corresponding sqlglot dialect identifier."""
        if dialect not in self._dialect_mapping:
            raise SQLParseError(f"Unsupported SQL dialect: {dialect.value}")
        return self._dialect_mapping[dialect]

    def parse(self, sql: str, dialect: SQLDialect = SQLDialect.POSTGRES) -> ParsedSQL:
        """
        Parse SQL string into an AST, validate syntax, and extract query structure.

        Raises SQLParseError if the query is invalid, contains syntax errors,
        or violates the single-statement policy.
        """
        glot_dialect = self.get_sqlglot_dialect(dialect)
        cleaned_sql = sql.strip()

        try:
            statements = sqlglot.parse(
                cleaned_sql, read=glot_dialect, error_level=sqlglot.ErrorLevel.RAISE
            )
        except ParseError as exc:
            logger.warning("SQL syntax parse error: %s", exc)
            details = None
            if hasattr(exc, "errors") and exc.errors:
                first_err = exc.errors[0]
                details = {
                    "description": first_err.get("description", str(exc)),
                    "line": first_err.get("line"),
                    "col": first_err.get("col"),
                }
            raise SQLParseError("Invalid SQL syntax.", details=details) from exc
        except (TokenError, SqlglotError) as exc:
            logger.warning("SQL tokenization error: %s", exc)
            raise SQLParseError(f"Invalid SQL syntax: {str(exc)}") from exc
        except Exception as exc:
            logger.warning("Unexpected SQL parse exception: %s", exc)
            raise SQLParseError("Failed to parse SQL query.") from exc

        # Validate statement count (enforce single-statement policy)
        if not statements or statements[0] is None:
            raise SQLParseError("No executable SQL statement found in query.")

        if len(statements) > 1:
            raise SQLParseError("Multiple SQL statements detected. Please submit a single SQL query.")

        ast = statements[0]

        # Ensure root AST is a valid top-level SQL statement
        valid_statement_types = (
            exp.Select,
            exp.Insert,
            exp.Update,
            exp.Delete,
            exp.Create,
            exp.Drop,
            exp.Alter,
            exp.Union,
            exp.Command,
            exp.Transaction,
        )
        if not isinstance(ast, valid_statement_types):
            raise SQLParseError("Invalid or incomplete SQL statement.")

        # Extract structural properties
        structure = self._extract_structure(ast, glot_dialect)

        # Generate formatted and normalized SQL
        formatted_sql = self._format_ast(ast, glot_dialect, pretty=True)
        normalized_sql = self._format_ast(ast, glot_dialect, pretty=False)

        return ParsedSQL(
            ast=ast,
            dialect=dialect,
            formatted_sql=formatted_sql,
            normalized_sql=normalized_sql,
            structure=structure,
        )

    def format(
        self,
        sql: str,
        dialect: SQLDialect = SQLDialect.POSTGRES,
        pretty: bool = True,
    ) -> str:
        """Parse and re-format a SQL query string."""
        parsed = self.parse(sql, dialect)
        return parsed.formatted_sql if pretty else parsed.normalized_sql

    def validate_syntax(self, sql: str, dialect: SQLDialect = SQLDialect.POSTGRES) -> bool:
        """Validate if SQL string is syntactically correct without raising exceptions."""
        try:
            self.parse(sql, dialect)
            return True
        except SQLParseError:
            return False

    def _extract_structure(self, ast: exp.Expression, glot_dialect: str) -> SQLStructure:
        """Extract structured query metadata from AST."""
        query_type = self._determine_query_type(ast)
        tables = self._extract_tables(ast)
        columns = self._extract_columns(ast)
        joins = self._extract_joins(ast, glot_dialect)

        has_where = ast.find(exp.Where) is not None
        has_group_by = ast.find(exp.Group) is not None
        has_order_by = ast.find(exp.Order) is not None
        has_having = ast.find(exp.Having) is not None
        has_limit = ast.find((exp.Limit, exp.Fetch)) is not None
        has_distinct = bool(ast.args.get("distinct")) or ast.find(exp.Distinct) is not None

        # Count nested subqueries (nested Select expressions other than the root AST)
        subqueries = [s for s in ast.find_all(exp.Select) if s is not ast]
        subquery_count = len(subqueries)

        return SQLStructure(
            query_type=query_type,
            tables=tables,
            columns=columns,
            joins=joins,
            has_where=has_where,
            has_group_by=has_group_by,
            has_order_by=has_order_by,
            has_having=has_having,
            has_limit=has_limit,
            has_distinct=has_distinct,
            subquery_count=subquery_count,
        )

    def _determine_query_type(self, ast: exp.Expression) -> str:
        """Identify SQL statement classification."""
        if isinstance(ast, exp.Select):
            return "SELECT"
        if isinstance(ast, exp.Insert):
            return "INSERT"
        if isinstance(ast, exp.Update):
            return "UPDATE"
        if isinstance(ast, exp.Delete):
            return "DELETE"
        if isinstance(ast, exp.Create):
            return "CREATE"
        if isinstance(ast, exp.Drop):
            return "DROP"
        if isinstance(ast, exp.Alter):
            return "ALTER"
        if isinstance(ast, exp.Union):
            return "UNION"
        return ast.key.upper() if ast.key else "OTHER"

    def _extract_tables(self, ast: exp.Expression) -> List[str]:
        """Extract unique referenced table names in order of appearance."""
        tables: List[str] = []
        for table_node in ast.find_all(exp.Table):
            if table_node.name and table_node.name not in tables:
                tables.append(table_node.name)
        return tables

    def _extract_columns(self, ast: exp.Expression) -> List[str]:
        """Extract unique referenced physical column names, isolating from aliases."""
        columns: List[str] = []
        for col_node in ast.find_all(exp.Column):
            if col_node.name and col_node.name != "*" and col_node.name not in columns:
                columns.append(col_node.name)
        return columns

    def _extract_joins(self, ast: exp.Expression, glot_dialect: str) -> List[JoinInfo]:
        """Extract join specifications from the query AST."""
        joins: List[JoinInfo] = []
        for join_node in ast.find_all(exp.Join):
            side = join_node.side or ""
            kind = join_node.kind or ""
            j_type = f"{side} {kind}".strip().upper() or "INNER"

            if isinstance(join_node.this, exp.Table):
                target_table = join_node.this.name
            elif hasattr(join_node.this, "alias_or_name") and join_node.this.alias_or_name:
                target_table = join_node.this.alias_or_name
            else:
                target_table = "subquery"

            on_clause = (
                join_node.args.get("on").sql(dialect=glot_dialect)
                if join_node.args.get("on")
                else None
            )

            joins.append(
                JoinInfo(
                    type=j_type,
                    table=target_table,
                    on_clause=on_clause,
                )
            )
        return joins

    def _format_ast(self, ast: exp.Expression, glot_dialect: str, pretty: bool) -> str:
        """Format an AST expression safely with the target dialect."""
        try:
            return ast.sql(dialect=glot_dialect, pretty=pretty)
        except Exception:
            return str(ast)


# Global service instance
sql_parser_service = SQLParserService()
