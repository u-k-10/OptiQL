from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from sqlglot import exp

from app.core.logging import get_logger
from app.models.optimize import (
    AnalysisResult,
    OptimizationItem,
    SchemaMetadata,
    SQLDialect,
)
from app.services.optimizer.optimizer import (
    EvidenceBasedOptimizer,
    OptimizerResult,
    evidence_based_optimizer,
)
from app.services.sql_parser import ParsedSQL

logger = get_logger(__name__)


@dataclass
class DeterministicOptimizationResult:
    """Result of deterministic rule-based query optimization (backward-compatible dataclass)."""

    optimized_sql: Optional[str]
    optimizations: List[OptimizationItem]
    changed: bool
    new_ast: Optional[exp.Expression] = None
    candidates: List[Any] = field(default_factory=list)
    selected_candidate: Optional[Any] = None
    query_context: Optional[Any] = None


class SQLOptimizationEngine:
    """
    Backward-compatible facade for the Evidence-Based SQL Optimization Platform.
    Delegates all candidate generation, analysis, validation, and cost-based selection
    to the modular evidence_based_optimizer.
    """

    def __init__(self, optimizer: Optional[EvidenceBasedOptimizer] = None) -> None:
        self._optimizer = optimizer or evidence_based_optimizer

    def optimize(
        self,
        parsed_sql: ParsedSQL,
        analysis: Optional[AnalysisResult] = None,
        schema: Optional[SchemaMetadata] = None,
        ai_candidate_sql: Optional[str] = None,
    ) -> DeterministicOptimizationResult:
        """Apply evidence-based optimization pipeline to query AST."""
        result: OptimizerResult = self._optimizer.optimize(
            parsed=parsed_sql,
            analysis_result=analysis,
            schema_metadata=schema,
            ai_candidate_sql=ai_candidate_sql,
        )

        return DeterministicOptimizationResult(
            optimized_sql=result.optimized_sql,
            optimizations=result.optimizations,
            changed=result.changed,
            new_ast=result.new_ast,
            candidates=result.candidates,
            selected_candidate=result.selected_candidate,
            query_context=result.query_context,
        )


optimization_engine = SQLOptimizationEngine()
