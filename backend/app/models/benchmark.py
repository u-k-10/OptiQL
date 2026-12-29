from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field

from app.models.optimize import SQLDialect


class BenchmarkRequest(BaseModel):
    """Request payload for comparing original and optimized query execution metrics."""

    original_query: str = Field(
        ...,
        min_length=1,
        max_length=50000,
        description="Original SQL query text.",
    )
    optimized_query: Optional[str] = Field(
        default=None,
        max_length=50000,
        description="Optimized SQL query text (if already generated).",
    )
    dialect: SQLDialect = Field(
        default=SQLDialect.POSTGRES,
        description="Database dialect for execution and plan analysis.",
    )
    schema_text: Optional[str] = Field(
        default=None,
        max_length=100000,
        description="Optional DDL schema definitions for table/index awareness.",
    )
    mode: str = Field(
        default="estimated",
        description="Execution mode: 'estimated' (EXPLAIN FORMAT JSON) or 'actual' (EXPLAIN ANALYZE).",
    )
    original_plan: Optional[Union[str, List[Dict[str, Any]], Dict[str, Any]]] = Field(
        default=None,
        description="Optional pre-generated PostgreSQL EXPLAIN payload for the original query.",
    )
    optimized_plan: Optional[Union[str, List[Dict[str, Any]], Dict[str, Any]]] = Field(
        default=None,
        description="Optional pre-generated PostgreSQL EXPLAIN payload for the optimized query.",
    )


class PlanMetrics(BaseModel):
    """Key execution plan metrics extracted from database optimizer."""

    total_cost: float = Field(..., description="Estimated total query execution cost.")
    startup_cost: float = Field(default=0.0, description="Estimated startup cost before first row.")
    plan_rows: int = Field(default=0, description="Estimated row count returned or scanned.")
    actual_rows: Optional[int] = Field(default=None, description="Actual executed rows when ANALYZE is enabled.")
    planning_time_ms: Optional[float] = Field(default=None, description="Query planning time in milliseconds.")
    execution_time_ms: Optional[float] = Field(default=None, description="Query execution time in milliseconds.")
    seq_scans: int = Field(default=0, description="Count of Sequential Scan nodes.")
    index_scans: int = Field(default=0, description="Count of Index / Index Only Scan nodes.")
    bitmap_scans: int = Field(default=0, description="Count of Bitmap Index / Heap Scan nodes.")
    join_nodes: int = Field(default=0, description="Count of Join nodes (Nested Loop, Hash, Merge).")
    sort_nodes: int = Field(default=0, description="Count of Sort / Materialize nodes.")


class ImprovementMetrics(BaseModel):
    """Calculated comparison metrics between original and optimized plans."""

    cost_reduction_percent: float = Field(..., description="Percentage reduction in total query cost.")
    seq_scan_reduction: int = Field(default=0, description="Number of Sequential Scans eliminated.")
    index_scan_gain: int = Field(default=0, description="Number of Index Scans added.")
    estimated: bool = Field(default=True, description="True if based on planner cost estimates.")
    summary: str = Field(..., description="Human-readable performance comparison summary.")


class BenchmarkResponse(BaseModel):
    """Complete structured benchmark comparison response."""

    status: str = Field(default="compared", description="Comparison execution status.")
    original_metrics: PlanMetrics = Field(..., description="Metrics for original query.")
    optimized_metrics: PlanMetrics = Field(..., description="Metrics for optimized query.")
    improvement: ImprovementMetrics = Field(..., description="Computed efficiency improvement metrics.")
