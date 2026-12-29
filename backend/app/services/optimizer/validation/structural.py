from typing import Optional, Tuple
from sqlglot import exp

from app.models.optimize import SQLDialect
from app.services.sql_parser import ParsedSQL, sql_parser_service


class StructuralValidator:
    """Verifies that candidate SQL is syntactically well-formed and preserves basic statement boundaries."""

    def validate(
        self, candidate_sql: str, original_parsed: ParsedSQL
    ) -> Tuple[bool, Optional[str], Optional[ParsedSQL]]:
        """
        Validate syntax, statement type, and AST integrity.

        Returns (is_valid, rejection_reason, parsed_candidate).
        """
        if not candidate_sql or not candidate_sql.strip():
            return False, "Candidate SQL is empty.", None

        try:
            cand_parsed = sql_parser_service.parse(
                candidate_sql, original_parsed.dialect
            )
        except Exception as e:
            return False, f"Candidate SQL failed syntax parsing: {str(e)}", None

        # Statement type must match exactly
        orig_ast = original_parsed.ast
        cand_ast = cand_parsed.ast

        if type(orig_ast) is not type(cand_ast):
            return (
                False,
                f"Statement type mismatch: original was {orig_ast.key.upper()}, candidate is {cand_ast.key.upper()}",
                cand_parsed,
            )

        return True, None, cand_parsed


structural_validator = StructuralValidator()
