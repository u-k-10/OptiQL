from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from sqlglot import exp

from app.models.optimize import OptimizationItem, SQLDialect
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.optimizer.rule_registry import rule_registry
from app.services.optimizer.validation.semantic import semantic_validator
from app.services.sql_parser import ParsedSQL, sql_parser_service


@dataclass
class RewriteResult:
    """Result of safe structural SQL rewrite execution."""

    changed: bool
    original_sql: str
    rewritten_sql: str
    transformations: List[OptimizationItem] = field(default_factory=list)
    validation_accepted: bool = True
    validation_reason: Optional[str] = None


class SQLRewriteEngine:
    """
    Safe Structural SQL Rewrite Engine.
    Executes safe structural transformations (Category: REWRITE, Safety: SAFE, Effect: NEUTRAL).
    Applies rules (Single IN, Boolean simplification, Predicate deduplication, Comma Joins).
    Enforces AST semantic invariant validation via SemanticValidator.
    Idempotent: rewrite(rewrite(sql)) == rewrite(sql).
    """

    SAFE_REWRITE_RULE_IDS = {
        "SINGLE_ITEM_IN_SIMPLIFICATION",
        "REDUNDANT_BOOLEAN_SIMPLIFICATION",
        "PREDICATE_DEDUPLICATION",
        "IMPLICIT_JOIN_TO_EXPLICIT_JOIN",
    }

    def rewrite(self, parsed: ParsedSQL) -> RewriteResult:
        """Apply safe structural rewrites to parsed SQL AST."""
        original_sql = parsed.formatted_sql
        dialect_str = parsed.dialect.value
        all_rules = rule_registry.get_rules_for_dialect(parsed.dialect)

        # Filter to safe structural rewrite rules ONLY
        rewrite_rules = [r for r in all_rules if r.rule_id in self.SAFE_REWRITE_RULE_IDS]

        rewrite_ast = parsed.ast.copy()
        transformations: List[OptimizationItem] = []

        # Recursively apply rewrite rules to fixed point
        max_iterations = 4
        modified = False

        for _ in range(max_iterations):
            pass_changed = False
            for rule in rewrite_rules:
                item, changed = rule.apply(rewrite_ast, dialect_str, "Main Query")
                if changed and item:
                    # Tag metadata
                    item.category = "REWRITE"
                    item.safety = "SAFE"
                    item.expected_performance_effect = "NEUTRAL"
                    transformations.append(item)
                    pass_changed = True
                    modified = True

            if not pass_changed:
                break

        if not modified:
            return RewriteResult(
                changed=False,
                original_sql=original_sql,
                rewritten_sql=original_sql,
                transformations=[],
                validation_accepted=True,
            )

        # Generate formatted rewritten SQL string
        rewritten_sql = sql_formatter_service.format_ast(rewrite_ast, parsed.dialect)

        # Validate with SemanticValidator
        cand_parsed = sql_parser_service.parse(rewritten_sql, parsed.dialect)
        sem_report = semantic_validator.validate(parsed, cand_parsed)

        if not sem_report.accepted:
            return RewriteResult(
                changed=False,
                original_sql=original_sql,
                rewritten_sql=original_sql,
                transformations=[],
                validation_accepted=False,
                validation_reason=sem_report.reason,
            )

        # Deduplicate transformation items
        unique_items: List[OptimizationItem] = []
        seen = set()
        for t in transformations:
            key = f"{t.rule_id}:{t.original_fragment}"
            if key not in seen:
                seen.add(key)
                unique_items.append(t)

        return RewriteResult(
            changed=True,
            original_sql=original_sql,
            rewritten_sql=rewritten_sql,
            transformations=unique_items,
            validation_accepted=True,
        )


sql_rewrite_engine = SQLRewriteEngine()
