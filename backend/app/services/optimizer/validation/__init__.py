from app.services.optimizer.validation.semantic import (
    SemanticValidationReport,
    SemanticValidator,
    semantic_validator,
)
from app.services.optimizer.validation.structural import (
    StructuralValidator,
    structural_validator,
)

# NOTE: Execution-based equivalence lives in the single canonical implementation
# `app/services/semantic_evaluator.py` (SemanticExecutionEvaluator). It is used
# as an OPTIONAL additional runtime sanity check for AI-suggested candidates and
# by the test suite. There is deliberately no duplicate evaluator here.

__all__ = [
    "StructuralValidator",
    "structural_validator",
    "SemanticValidator",
    "semantic_validator",
    "SemanticValidationReport",
]
