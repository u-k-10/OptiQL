from typing import Optional
import sqlglot
from sqlglot import exp

from app.core.exceptions import SQLParseError
from app.models.optimize import SQLDialect
from app.services.sql_parser import DIALECT_MAPPING


class SQLCanonicalizerService:
    """
    SQL Canonicalization Layer.
    Converts semantically equivalent formatting variations into a stable,
    normalized AST string representation.
    Idempotent: canonicalize(canonicalize(sql)) == canonicalize(sql).
    """

    def canonicalize_ast(
        self, ast: exp.Expression, dialect: SQLDialect = SQLDialect.POSTGRES
    ) -> str:
        """Generate a stable, canonical AST string representation."""
        glot_dialect = DIALECT_MAPPING.get(dialect, "postgres")
        # Generate unformatted, normalized AST string
        return ast.sql(dialect=glot_dialect, pretty=False, normalize=True)

    def canonicalize_sql(
        self, sql: str, dialect: SQLDialect = SQLDialect.POSTGRES
    ) -> str:
        """Parse and canonicalize raw SQL string into a stable representation."""
        glot_dialect = DIALECT_MAPPING.get(dialect, "postgres")
        cleaned = sql.strip()
        if not cleaned:
            return ""

        try:
            ast = sqlglot.parse_one(cleaned, read=glot_dialect)
            return self.canonicalize_ast(ast, dialect)
        except Exception as exc:
            raise SQLParseError(f"Failed to canonicalize SQL: {str(exc)}") from exc


sql_canonicalizer_service = SQLCanonicalizerService()
