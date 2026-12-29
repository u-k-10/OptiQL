from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field
from app.models.optimize import SQLDialect


class PlanNode(BaseModel):
    """Normalized representation of a single node within an execution plan tree."""

    node_type: str = Field(..., description="PostgreSQL planner node type (e.g. Seq Scan, Index Scan, Hash Join)")
    relation_name: Optional[str] = Field(default=None, description="Physical table or index relation referenced")
    alias: Optional[str] = Field(default=None, description="Table alias within query")
    startup_cost: float = Field(default=0.0, description="Estimated startup cost before first row returned")
    total_cost: float = Field(default=0.0, description="Estimated total cost to process all rows")
    plan_rows: int = Field(default=0, description="Estimated row count by planner")
    actual_rows: Optional[int] = Field(default=None, description="Actual row count if ANALYZE was executed")
    actual_time_ms: Optional[float] = Field(default=None, description="Actual execution time in milliseconds")
    actual_loops: Optional[int] = Field(default=None, description="Number of execution loops")
    shared_hit_blocks: Optional[int] = Field(default=None, description="Shared buffer cache hits")
    shared_read_blocks: Optional[int] = Field(default=None, description="Shared buffer disk reads")
    sort_method: Optional[str] = Field(default=None, description="Sort algorithm used (e.g. quicksort, external merge)")
    sort_space_type: Optional[str] = Field(default=None, description="Memory vs Disk storage for sort (Memory / Disk)")
    sort_space_used_kb: Optional[int] = Field(default=None, description="Memory or disk space used for sort in KB")
    children: List["PlanNode"] = Field(default_factory=list, description="Child plan nodes")


class PlanBottleneck(BaseModel):
    """Specific diagnostic bottleneck identified in the execution plan."""

    severity: str = Field(..., description="Severity level (CRITICAL, HIGH, MEDIUM, LOW, INFO)")
    node_type: str = Field(..., description="Node where the bottleneck occurs")
    relation: Optional[str] = Field(default=None, description="Target table or index name")
    description: str = Field(..., description="Diagnostic explanation of the performance issue")
    recommendation: str = Field(..., description="Actionable recommendation to alleviate the bottleneck")
    metric: Optional[str] = Field(default=None, description="Supporting numeric plan metric")


class PlanAnalysisRequest(BaseModel):
    """Request payload to analyze database execution plans."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "plan": [
                    {
                        "Plan": {
                            "Node Type": "Seq Scan",
                            "Relation Name": "users",
                            "Startup Cost": 0.0,
                            "Total Cost": 1450.0,
                            "Plan Rows": 100000,
                            "Plan Width": 32,
                        }
                    }
                ],
                "dialect": "postgres",
            }
        },
    )

    plan: Union[str, Dict[str, Any], List[Dict[str, Any]]] = Field(
        ..., description="PostgreSQL EXPLAIN output (JSON structure or text string)"
    )
    dialect: SQLDialect = Field(default=SQLDialect.POSTGRES, description="Target database dialect")


class PlanAnalysisResponse(BaseModel):
    """Structured response from execution plan analysis engine."""

    status: str = Field(default="analyzed", description="Analysis status")
    total_cost: float = Field(default=0.0, description="Cumulative estimated total query cost")
    planning_time_ms: Optional[float] = Field(default=None, description="Planner duration in ms")
    execution_time_ms: Optional[float] = Field(default=None, description="Actual execution time in ms")
    node_count: int = Field(default=0, description="Total number of nodes in execution plan")
    root_node: Optional[PlanNode] = Field(default=None, description="Root node of the execution plan tree")
    bottlenecks: List[PlanBottleneck] = Field(default_factory=list, description="Identified execution plan bottlenecks")
    recommendations: List[str] = Field(default_factory=list, description="Key actionable index or configuration advice")
    summary: str = Field(default="", description="Executive summary of execution plan health")
