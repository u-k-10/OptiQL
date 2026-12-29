from typing import Optional
import sqlglot
from sqlglot import exp

from app.core.exceptions import SQLParseError
from app.models.optimize import SQLDialect
from app.services.sql_parser import DIALECT_MAPPING


class SQLFormatterService:
    """
    Dedicated SQL Prettifier & Presentation Formatter.
    Adjusts presentation only (keyword casing, indentation, clause alignment).
    Strictly preserves AST semantics; does NOT alter joins, filters, or AST nodes.
    Idempotent: format(format(sql)) == format(sql).
    """

    def format_ast(
        self, ast: exp.Expression, dialect: SQLDialect = SQLDialect.POSTGRES
    ) -> str:
        """Format a live SQLGlot AST into presentation-ready SQL string."""
        glot_dialect = DIALECT_MAPPING.get(dialect, "postgres")
        return ast.sql(
            dialect=glot_dialect,
            pretty=True,
            pad=2,
            leading_comma=False,
            max_text_width=80,
        )

    def format_sql(
        self, sql: str, dialect: SQLDialect = SQLDialect.POSTGRES
    ) -> str:
        """Parse and format raw SQL string into presentation-ready SQL string."""
        glot_dialect = DIALECT_MAPPING.get(dialect, "postgres")
        cleaned = sql.strip()
        if not cleaned:
            return ""

        try:
            ast = sqlglot.parse_one(cleaned, read=glot_dialect)
            return self.format_ast(ast, dialect)
        except Exception as exc:
            raise SQLParseError(f"Failed to format SQL: {str(exc)}") from exc


sql_formatter_service = SQLFormatterService()
