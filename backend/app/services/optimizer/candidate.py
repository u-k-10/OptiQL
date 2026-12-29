from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from sqlglot import exp

from app.models.optimize import OptimizationItem


@dataclass
class OptimizationCandidate:
    """An explicit optimization candidate with safety metadata, cost estimates, and validation state."""

    candidate_id: str
    rule_id: str
    candidate_type: str  # BASELINE, DETERMINISTIC_REWRITE, COMBINED_PIPELINE, AI_SUGGESTED
    sql: str
    ast: Optional[exp.Expression] = None
    changed: bool = False
    optimizations: List[OptimizationItem] = field(default_factory=list)
    applied_rules: List[str] = field(default_factory=list)
    explanation: str = ""
    risk_level: str = "LOW"  # LOW, MEDIUM, HIGH
    validation_status: str = "PENDING"  # VALIDATED, REJECTED, PENDING
    validation_reason: Optional[str] = None
    evaluation_mode: str = "HEURISTIC_FALLBACK"  # DATABASE_EVIDENCE, HEURISTIC_FALLBACK
    plan_summary: Optional[Dict[str, Any]] = None
    cost_estimate: Optional[float] = None
    cost_reduction_percent: Optional[float] = None
    selection_reason: Optional[str] = None
    is_winner: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """Convert candidate to JSON-serializable dictionary."""
        return {
            "candidate_id": self.candidate_id,
            "rule_id": self.rule_id,
            "candidate_type": self.candidate_type,
            "sql": self.sql,
            "changed": self.changed,
            "optimizations": [o.model_dump() for o in self.optimizations],
            "applied_rules": self.applied_rules or [o.rule_id for o in self.optimizations],
            "explanation": self.explanation,
            "risk_level": self.risk_level,
            "validation_status": self.validation_status,
            "validation_reason": self.validation_reason,
            "evaluation_mode": self.evaluation_mode,
            "plan_summary": self.plan_summary,
            "cost_estimate": self.cost_estimate,
            "cost_reduction_percent": self.cost_reduction_percent,
            "selection_reason": self.selection_reason,
            "is_winner": self.is_winner,
        }


class CandidatePool:
    """Manages a pool of candidate queries generated during the optimization lifecycle."""

    def __init__(self) -> None:
        self.candidates: List[OptimizationCandidate] = []

    def add_candidate(self, candidate: OptimizationCandidate) -> None:
        """Add a candidate to the pool, avoiding exact duplicate SQL strings."""
        if any(c.sql.strip() == candidate.sql.strip() for c in self.candidates):
            return
        self.candidates.append(candidate)

    def get_validated_candidates(self) -> List[OptimizationCandidate]:
        """Return all candidates that passed semantic and structural validation."""
        return [c for c in self.candidates if c.validation_status == "VALIDATED"]

    def get_winner(self) -> Optional[OptimizationCandidate]:
        """Return the selected winning candidate."""
        for c in self.candidates:
            if c.is_winner:
                return c
        return None
