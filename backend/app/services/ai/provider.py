import json
from typing import Any, Dict, List, Optional
import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.models.optimize import (
    AIOptimizationChange,
    AIOptimizationContext,
    AIOptimizationResult,
)
from app.services.ai.base import BaseAIOptimizer

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are an expert database query optimization assistant.
Your task is to analyze SQL queries and propose safe, high-performance rewrites and explanations based strictly on the provided SQL, AST structure, detected issues, and schema metadata.

Strict Requirements:
1. Preserve exact query semantics and result sets.
2. Do NOT invent tables, columns, or indexes that are not present in the provided context or schema.
3. Strictly respect the requested SQL dialect (e.g. PostgreSQL).
4. Do NOT fabricate benchmark numbers, percentage speedups, or execution times.
5. Provide honest, cautious explanations using words like 'may', 'can', 'potentially', and 'consider'.
6. If no safe rewrite is justified, leave optimized_query as null and explain why.
7. Return strictly valid JSON conforming to the response format:
{
  "optimized_query": "string or null",
  "explanation": "string explaining reasoning and tradeoffs",
  "changes": [
    {
      "type": "QUERY_REWRITE",
      "description": "brief summary",
      "reason": "rationale"
    }
  ],
  "additional_recommendations": [],
  "warnings": [],
  "confidence": "high|medium|low"
}
"""


class GeminiAIOptimizer(BaseAIOptimizer):
    """Google Gemini AI optimization provider."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        self.api_key = api_key or settings.AI_API_KEY
        self.model = model or settings.AI_MODEL
        self.timeout_seconds = timeout_seconds or settings.AI_TIMEOUT_SECONDS

    async def optimize(self, context: AIOptimizationContext) -> AIOptimizationResult:
        """Execute async Gemini API call with structured context."""
        if not self.api_key:
            logger.info("AI optimization skipped: no AI_API_KEY configured.")
            return AIOptimizationResult(
                optimized_query=None,
                explanation="AI optimization is disabled or no API key is configured.",
                warnings=["AI optimization skipped: missing API key."],
                confidence=None,
            )

        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"

        user_content = json.dumps(context.model_dump(), indent=2)

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": f"{SYSTEM_PROMPT}\n\nQuery Context:\n{user_content}"}
                    ],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
            },
        }

        # The API key is transmitted via the x-goog-api-key header (supported,
        # secure mechanism) rather than a query parameter, so it cannot leak
        # into proxy logs, access logs, or error reports. It is never logged.
        headers = {"x-goog-api-key": self.api_key}

        try:
            logger.info(
                "Calling Gemini AI optimizer | model=%s | timeout=%.1fs",
                self.model,
                self.timeout_seconds,
            )
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(endpoint, json=payload, headers=headers)

            if response.status_code != 200:
                logger.warning(
                    "Gemini API returned non-200 status | status_code=%d",
                    response.status_code,
                )
                return AIOptimizationResult(
                    optimized_query=None,
                    explanation=None,
                    warnings=[f"AI service returned HTTP {response.status_code}."],
                    confidence=None,
                )

            data = response.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return AIOptimizationResult(
                    optimized_query=None,
                    explanation="AI returned no candidates.",
                    warnings=["No AI candidate generated."],
                )

            part_text = (
                candidates[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "{}")
            )
            parsed_json = json.loads(part_text)

            changes = [
                AIOptimizationChange(**c) for c in parsed_json.get("changes", [])
            ]

            return AIOptimizationResult(
                optimized_query=parsed_json.get("optimized_query"),
                explanation=parsed_json.get("explanation"),
                changes=changes,
                additional_recommendations=parsed_json.get(
                    "additional_recommendations", []
                ),
                warnings=parsed_json.get("warnings", []),
                confidence=parsed_json.get("confidence", "medium"),
            )

        except httpx.TimeoutException:
            logger.warning("AI optimization timed out after %.1fs.", self.timeout_seconds)
            return AIOptimizationResult(
                optimized_query=None,
                explanation=None,
                warnings=["AI optimization timed out; continuing with deterministic results."],
                confidence=None,
            )
        except Exception as exc:
            logger.warning("AI optimization encountered error: %s", exc)
            return AIOptimizationResult(
                optimized_query=None,
                explanation=None,
                warnings=["AI optimization unavailable."],
                confidence=None,
            )


class MockAIOptimizer(BaseAIOptimizer):
    """Configurable mock AI provider for offline deterministic testing."""

    def __init__(
        self,
        mock_result: Optional[AIOptimizationResult] = None,
        simulate_timeout: bool = False,
        simulate_error: bool = False,
    ) -> None:
        self.mock_result = mock_result
        self.simulate_timeout = simulate_timeout
        self.simulate_error = simulate_error

    async def optimize(self, context: AIOptimizationContext) -> AIOptimizationResult:
        """Return canned mock result or simulated failure."""
        if self.simulate_timeout:
            return AIOptimizationResult(
                optimized_query=None,
                explanation=None,
                warnings=["AI optimization timed out; continuing with deterministic results."],
                confidence=None,
            )

        if self.simulate_error:
            return AIOptimizationResult(
                optimized_query=None,
                explanation=None,
                warnings=["AI service error."],
                confidence=None,
            )

        if self.mock_result:
            return self.mock_result

        # Default smart mock: provides explanatory reasoning
        return AIOptimizationResult(
            optimized_query=None,
            explanation=(
                "AI analysis confirmed deterministic optimizations. "
                "No additional speculative SQL rewrites were necessary."
            ),
            changes=[],
            additional_recommendations=[],
            warnings=[],
            confidence="high",
        )


def get_ai_optimizer(provider_name: Optional[str] = None) -> BaseAIOptimizer:
    """Factory function resolving configured AI provider instance."""
    name = (provider_name or settings.AI_PROVIDER).lower()

    if name == "mock":
        return MockAIOptimizer()
    elif name == "gemini":
        return GeminiAIOptimizer()
    else:
        logger.warning("Unrecognized AI provider '%s', defaulting to Gemini.", name)
        return GeminiAIOptimizer()


# Global default optimizer instance
ai_optimizer_service = get_ai_optimizer()
