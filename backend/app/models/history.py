import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class HistoryItemSummary(BaseModel):
    """Summarized historical record for paginated history listings."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="History record identifier")
    query_text: str = Field(..., description="Original query snippet")
    dialect: str = Field(..., description="Query SQL dialect")
    status: str = Field(..., description="Optimization status")
    issues_count: int = Field(default=0, description="Count of detected issues")
    optimizations_count: int = Field(default=0, description="Count of applied rewrites")
    index_recs_count: int = Field(default=0, description="Count of index recommendations")
    confidence: Optional[str] = Field(default=None, description="Optimization confidence")
    created_at: datetime.datetime = Field(..., description="Creation timestamp")


class HistoryDetailResponse(BaseModel):
    """Full detail of a saved historical optimization run."""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="History record identifier")
    query_text: str = Field(..., description="Original query")
    dialect: str = Field(..., description="SQL dialect")
    schema_text: Optional[str] = Field(default=None, description="Provided schema DDL")
    optimized_text: Optional[str] = Field(default=None, description="Optimized SQL string")
    status: str = Field(..., description="Optimization status")
    analysis: Optional[Dict[str, Any]] = Field(default=None, description="Static analysis data")
    optimizations: List[Dict[str, Any]] = Field(default_factory=list, description="Applied rewrites")
    index_recommendations: List[Dict[str, Any]] = Field(default_factory=list, description="Index recommendations")
    plan_analysis: Optional[Dict[str, Any]] = Field(default=None, description="Plan analysis findings")
    ai_explanation: Optional[str] = Field(default=None, description="AI reasoning text")
    confidence: Optional[str] = Field(default=None, description="Confidence level")
    created_at: datetime.datetime = Field(..., description="Creation timestamp")


class HistoryListResponse(BaseModel):
    """Paginated list of query history records."""

    items: List[HistoryItemSummary] = Field(default_factory=list, description="History items for current page")
    total: int = Field(..., description="Total count of historical records matching filter")
    page: int = Field(default=1, description="Current page number")
    limit: int = Field(default=20, description="Page item limit")
    total_pages: int = Field(default=1, description="Total available pages")
