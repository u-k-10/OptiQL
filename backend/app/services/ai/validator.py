from typing import Optional, Tuple
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.core.exceptions import SQLParseError
from app.core.logging import get_logger
from app.models.optimize import SchemaMetadata, SQLDialect
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.sql_parser import ParsedSQL, sql_parser_service

logger = get_logger(__name__)


class AIOptimizationValidator:
    """Validates AI-generated candidate SQL against parser, AST, and schema rules."""

    def validate(
        self,
        candidate_sql: str,
        original_parsed: ParsedSQL,
        schema: Optional[SchemaMetadata] = None,
    ) -> Tuple[bool, Optional[str], Optional[ParsedSQL]]:
        """
        Validate an AI-suggested candidate SQL query.

        Returns (is_valid, rejection_reason, reparsed_sql).
        """
        if not candidate_sql or not candidate_sql.strip():
            return False, "AI returned an empty SQL string.", None

        cleaned_candidate = candidate_sql.strip()

        # 1. Parse candidate with SQLParserService
        try:
            candidate_parsed = sql_parser_service.parse(
                cleaned_candidate, original_parsed.dialect
            )
        except (SQLParseError, SqlglotError, Exception) as exc:
            logger.warning("AI-generated SQL failed parser validation: %s", exc)
            return False, f"AI-generated SQL has syntax errors: {exc}", None

        # 2. Verify basic statement type integrity
        if candidate_parsed.structure.query_type != original_parsed.structure.query_type:
            logger.warning(
                "AI candidate changed statement type from %s to %s. Rejected.",
                original_parsed.structure.query_type,
                candidate_parsed.structure.query_type,
            )
            return (
                False,
                f"AI-generated SQL changed statement type from {original_parsed.structure.query_type} to {candidate_parsed.structure.query_type}.",
                None,
            )

        # 3. Schema validation if schema is present
        if schema and schema.tables:
            for tbl in candidate_parsed.structure.tables:
                if tbl.lower() not in schema.tables:
                    logger.warning("AI candidate referenced unknown table '%s'. Rejected.", tbl)
                    return (
                        False,
                        f"AI-generated SQL references table '{tbl}' which is not in the database schema.",
                        None,
                    )

            alias_map = {}
            for t in candidate_parsed.ast.find_all(exp.Table):
                alias_map[(t.alias or t.name).lower()] = t.name.lower()

            for col in candidate_parsed.ast.find_all(exp.Column):
                c_name = col.name.lower()
                if c_name == "*":
                    continue

                if col.table:
                    tbl_name = alias_map.get(col.table.lower())
                    if tbl_name and tbl_name in schema.tables:
                        tbl_schema = schema.tables[tbl_name]
                        if tbl_schema.columns and c_name not in tbl_schema.columns:
                            logger.warning(
                                "AI candidate referenced unknown column '%s.%s'. Rejected.",
                                tbl_name,
                                c_name,
                            )
                            return (
                                False,
                                f"AI-generated SQL references column '{c_name}' not found on table '{tbl_name}'.",
                                None,
                            )
                elif len(alias_map) == 1:
                    tbl_name = next(iter(alias_map.values()))
                    if tbl_name in schema.tables:
                        tbl_schema = schema.tables[tbl_name]
                        if tbl_schema.columns and c_name not in tbl_schema.columns:
                            logger.warning(
                                "AI candidate referenced unknown column '%s.%s'. Rejected.",
                                tbl_name,
                                c_name,
                            )
                            return (
                                False,
                                f"AI-generated SQL references column '{c_name}' not found on table '{tbl_name}'.",
                                None,
                            )

        # 4. Deep semantic and structural invariant verification
        semantic_res = semantic_ai_validator.validate(
            original_parsed=original_parsed,
            candidate_parsed=candidate_parsed,
            schema=schema,
        )

        if not semantic_res.accepted:
            logger.warning(
                "AI candidate failed semantic validation: %s (risk_level=%s)",
                semantic_res.rejection_reason,
                semantic_res.risk_level,
            )
            return False, semantic_res.rejection_reason, None

        logger.info("AI candidate SQL passed all structural and semantic validations.")
        return True, None, candidate_parsed


# Global validator instance
ai_optimization_validator = AIOptimizationValidator()
