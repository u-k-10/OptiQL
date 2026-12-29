from dataclasses import dataclass, field
from typing import List, Optional, Set
from sqlglot import exp

from app.models.optimize import SchemaMetadata
from app.services.ai.semantic_validator import semantic_ai_validator
from app.services.sql_parser import ParsedSQL


@dataclass
class SemanticValidationReport:
    """Detailed results of semantic invariant verification."""

    accepted: bool
    risk_level: str  # low, medium, high, critical
    reason: Optional[str] = None
    checks_passed: List[str] = field(default_factory=list)
    checks_failed: List[str] = field(default_factory=list)


class SemanticValidator:
    """
    Enforces strict mathematical semantic invariants on candidate SQL ASTs.
    Fails closed on any potential semantic widening, projection loss, join weakening, or pagination mutation.
    """

    def validate(
        self,
        original_parsed: ParsedSQL,
        candidate_parsed: ParsedSQL,
        schema: Optional[SchemaMetadata] = None,
    ) -> SemanticValidationReport:
        """Run all semantic invariant checks against candidate AST."""
        # Use our hardened mathematical validator
        res = semantic_ai_validator.validate(
            original_parsed=original_parsed,
            candidate_parsed=candidate_parsed,
            schema=schema,
        )

        return SemanticValidationReport(
            accepted=res.accepted,
            risk_level=res.risk_level,
            reason=res.rejection_reason,
            checks_passed=res.checks,
            checks_failed=[] if res.accepted else ["semantic_invariant_failure"],
        )


semantic_validator = SemanticValidator()
