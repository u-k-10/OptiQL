from app.services.optimizer.database.explain import (
    ExplainService,
    PlanBottleneck,
    PlanSummary,
    explain_service,
)

# NOTE: The live EXPLAIN ANALYZE benchmark harness and schema/statistics
# inspectors were removed as dead code — they were never imported by the
# runtime pipeline. Planner evidence flows exclusively through
# `explain_service.explain_query` using the dedicated WORKLOAD database session.

__all__ = [
    "ExplainService",
    "explain_service",
    "PlanSummary",
    "PlanBottleneck",
]
