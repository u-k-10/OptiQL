from abc import ABC, abstractmethod
from typing import Optional

from app.models.optimize import AIOptimizationContext, AIOptimizationResult


class BaseAIOptimizer(ABC):
    """Abstract interface for AI optimization providers."""

    @abstractmethod
    async def optimize(self, context: AIOptimizationContext) -> AIOptimizationResult:
        """
        Analyze query context and generate AI-assisted optimization suggestions and rewrites.

        Must adhere to structured output schema, timeout constraints, and non-hallucination rules.
        """
        raise NotImplementedError("AI optimizer providers must implement optimize()")
