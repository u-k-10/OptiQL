from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.core.config import settings


class SQLDialect(str, Enum):
    """Supported SQL Dialects."""

    POSTGRES = "postgres"
    MYSQL = "mysql"
    SQLITE = "sqlite"
    SNOWFLAKE = "snowflake"
    BIGQUERY = "bigquery"


class IssueSeverity(str, Enum):
    """Severity levels for detected SQL issues."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class OptimizationOptions(BaseModel):
    """Options to configure the SQL optimization pipeline."""

    model_config = ConfigDict(extra="forbid", strict=True)

    analyze_indexes: bool = Field(
        default=True,
        description="Whether to analyze queries for missing or redundant index recommendations.",
    )
    use_ai: bool = Field(
        default=True,
        description="Whether to include AI-assisted reasoning in the optimization analysis.",
    )


class OptimizeRequest(BaseModel):
    """Request payload for SQL query optimization."""

    model_config = ConfigDict(
        populate_by_name=True,
        extra="forbid",
        json_schema_extra={
            "example": {
                "query": "SELECT * FROM users WHERE id = 1",
                "dialect": "postgres",
                "schema": "CREATE TABLE users (id SERIAL PRIMARY KEY, name VARCHAR(255));",
                "options": {
                    "analyze_indexes": True,
                    "use_ai": True,
                },
            }
        },
    )

    query: str = Field(
        ...,
        description="SQL query string to analyze and optimize.",
    )
    dialect: SQLDialect = Field(
        default=SQLDialect.POSTGRES,
        description="Target SQL dialect for parsing and optimization rules.",
    )
    schema_info: Optional[str] = Field(
        default=None,
        alias="schema",
        description="Optional DDL schema definitions (e.g. CREATE TABLE statements) for schema-aware analysis.",
    )
    options: OptimizationOptions = Field(
        default_factory=OptimizationOptions,
        description="Configuration flags for the optimization pipeline.",
    )
    mode: str = Field(
        default="optimize",
        description="Execution mode: format, rewrite, or optimize.",
    )

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        """Validate query is non-empty, non-whitespace, and within size constraints."""
        if not isinstance(value, str):
            raise ValueError("SQL query must be a string")
        stripped = value.strip()
        if not stripped:
            raise ValueError("SQL query cannot be empty or contain only whitespace")
        if len(value) > settings.MAX_QUERY_LENGTH:
            raise ValueError(
                f"SQL query exceeds maximum allowed limit of {settings.MAX_QUERY_LENGTH} characters"
            )
        return stripped

    @field_validator("schema_info")
    @classmethod
    def validate_schema_info(cls, value: Optional[str]) -> Optional[str]:
        """Validate schema information if provided."""
        if value is not None:
            if not isinstance(value, str):
                raise ValueError("Schema must be a string")
            stripped = value.strip()
            if not stripped:
                return None
            if len(value) > settings.MAX_SCHEMA_LENGTH:
                raise ValueError(
                    f"Schema exceeds maximum allowed limit of {settings.MAX_SCHEMA_LENGTH} characters"
                )
            return stripped
        return value


class DetectedIssue(BaseModel):
    """Structured representation of a detected query anti-pattern or inefficiency."""

    type: str = Field(..., description="Machine-readable issue category identifier (e.g. SELECT_STAR)")
    severity: IssueSeverity = Field(..., description="Severity level of the issue")
    message: str = Field(..., description="Brief summary of the detected issue")
    explanation: str = Field(..., description="In-depth explanation of why this is problematic")
    location: Optional[str] = Field(default=None, description="AST location or line snippet if applicable")
    recommendation: str = Field(..., description="Actionable recommendation to resolve the issue")


class JoinInfo(BaseModel):
    """Information regarding a single SQL table join."""

    type: str = Field(..., description="Join type (e.g. INNER, LEFT, RIGHT, FULL, CROSS)")
    table: str = Field(..., description="Target joined table name or alias")
    on_clause: Optional[str] = Field(default=None, description="Join predicate condition if present")


class SQLStructure(BaseModel):
    """Extracted structural metadata from SQL AST."""

    query_type: str = Field(..., description="SQL statement type (e.g. SELECT, INSERT, UPDATE, DELETE)")
    tables: List[str] = Field(default_factory=list, description="List of unique referenced table names")
    columns: List[str] = Field(default_factory=list, description="List of unique referenced column names")
    joins: List[JoinInfo] = Field(default_factory=list, description="List of table join operations")
    has_where: bool = Field(default=False, description="Whether the query contains a WHERE clause")
    has_group_by: bool = Field(default=False, description="Whether the query contains a GROUP BY clause")
    has_order_by: bool = Field(default=False, description="Whether the query contains an ORDER BY clause")
    has_having: bool = Field(default=False, description="Whether the query contains a HAVING clause")
    has_limit: bool = Field(default=False, description="Whether the query contains a LIMIT/FETCH clause")
    has_distinct: bool = Field(default=False, description="Whether the query contains a DISTINCT clause")
    subquery_count: int = Field(default=0, description="Number of nested subqueries identified")


class AnalysisResult(BaseModel):
    """Deterministic static analysis result."""

    score: Optional[int] = Field(default=None, description="Interpretable query quality score (0-100)")
    issues: List[DetectedIssue] = Field(default_factory=list, description="List of detected static issues")
    structure: Optional[SQLStructure] = Field(default=None, description="Structural metadata extracted from SQL AST")
    formatted_query: Optional[str] = Field(default=None, description="Consistently formatted SQL query string")


class IndexRecommendation(BaseModel):
    """Recommended database index based on query predicates and schema analysis."""

    table: str = Field(..., description="Target table name")
    columns: List[str] = Field(..., description="Columns to include in the recommended index")
    reason: str = Field(..., description="Justification for the index recommendation")
    type: str = Field(default="BTREE", description="Recommended index type (e.g. BTREE, EXPRESSION, GIN)")
    suggested_index: str = Field(..., description="SQL DDL command to create the recommended index")
    existing_index: bool = Field(default=False, description="Whether a matching index already exists")
    confidence: str = Field(default="high", description="Confidence level (high, medium, low)")
    caveats: List[str] = Field(default_factory=list, description="Caveats and write-overhead considerations")


class OptimizationItem(BaseModel):
    """Structured record of a single deterministic or AI-assisted query optimization."""

    rule_id: str = Field(..., description="Unique stable identifier for the optimization rule")
    type: str = Field(default="QUERY_REWRITE", description="Type of optimization (QUERY_REWRITE, SIMPLIFICATION, INDEX_SUGGESTION)")
    description: str = Field(..., description="Summary description of the optimization applied")
    reason: str = Field(..., description="Detailed rationale explaining why this optimization is beneficial")
    original_fragment: Optional[str] = Field(default=None, description="Original SQL code fragment prior to optimization")
    optimized_fragment: Optional[str] = Field(default=None, description="Rewritten SQL code fragment after optimization")
    safety: str = Field(default="SAFE", description="Safety category (SAFE, CONDITIONAL)")
    confidence: str = Field(default="high", description="Confidence calibration (high, medium, low)")
    applied: bool = Field(default=True, description="Whether the transformation was applied to the optimized query")
    category: str = Field(default="REWRITE", description="Transformation category (FORMAT, REWRITE, OPTIMIZATION)")
    expected_performance_effect: str = Field(default="NEUTRAL", description="Performance expectation (NEUTRAL, POTENTIAL_IMPROVEMENT)")


class ColumnSchema(BaseModel):
    """Schema definition for a database column."""

    name: str = Field(..., description="Column name")
    data_type: str = Field(..., description="Column data type (e.g. INTEGER, VARCHAR, TIMESTAMP)")
    nullable: bool = Field(default=True, description="Whether the column accepts NULL values")


class IndexSchema(BaseModel):
    """Schema definition for a database index."""

    name: str = Field(..., description="Index name")
    table: str = Field(..., description="Indexed table name")
    columns: List[str] = Field(..., description="List of column names included in the index")
    unique: bool = Field(default=False, description="Whether the index enforces uniqueness")


class ForeignKeySchema(BaseModel):
    """Schema definition for a foreign key relationship."""

    source_table: str = Field(..., description="Child table name containing the foreign key")
    source_columns: List[str] = Field(..., description="Foreign key column names")
    target_table: str = Field(..., description="Parent table name referenced")
    target_columns: List[str] = Field(..., description="Primary/unique key column names in parent table")


class TableSchema(BaseModel):
    """Schema definition for a database table."""

    name: str = Field(..., description="Table name")
    columns: Dict[str, ColumnSchema] = Field(default_factory=dict, description="Columns indexed by lowercase name")
    primary_key: List[str] = Field(default_factory=list, description="Primary key column names")
    foreign_keys: List[ForeignKeySchema] = Field(default_factory=list, description="Foreign key constraints")
    indexes: List[IndexSchema] = Field(default_factory=list, description="Indexes defined on this table")


class SchemaMetadata(BaseModel):
    """Aggregated database schema metadata extracted from DDL."""

    tables: Dict[str, TableSchema] = Field(default_factory=dict, description="Tables indexed by lowercase name")


class AIOptimizationChange(BaseModel):
    """Individual change proposed by AI reasoning layer."""

    type: str = Field(default="QUERY_REWRITE", description="Change category")
    description: str = Field(..., description="Summary of the change")
    reason: str = Field(..., description="Why this transformation was chosen")


class AIOptimizationContext(BaseModel):
    """Structured context payload provided to AI models."""

    original_query: str
    dialect: str
    formatted_query: str
    structure: Dict[str, Any]
    detected_issues: List[Dict[str, Any]]
    deterministic_optimizations: List[Dict[str, Any]]
    schema_metadata: Optional[Dict[str, Any]] = None
    index_recommendations: List[Dict[str, Any]] = Field(default_factory=list)


class AIOptimizationResult(BaseModel):
    """Structured response from AI optimization layer."""

    optimized_query: Optional[str] = None
    explanation: Optional[str] = None
    changes: List[AIOptimizationChange] = Field(default_factory=list)
    additional_recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    confidence: Optional[str] = None


class PerformanceComparison(BaseModel):
    """Estimated or benchmarked performance comparison."""

    before: Optional[Dict[str, Any]] = Field(default=None, description="Baseline performance metrics")
    after: Optional[Dict[str, Any]] = Field(default=None, description="Optimized performance metrics")


class PlanCostComparison(BaseModel):
    """Plan cost reduction comparison between baseline and winning candidate."""

    baseline_cost: Optional[float] = Field(default=None, description="Baseline query estimated or actual planner total cost")
    optimized_cost: Optional[float] = Field(default=None, description="Optimized query estimated or actual planner total cost")
    cost_reduction_percent: Optional[float] = Field(default=None, description="Relative cost reduction percentage")
    evaluation_mode: str = Field(default="HEURISTIC_FALLBACK", description="Evaluation mode (DATABASE_EVIDENCE or HEURISTIC_FALLBACK)")
    method: str = Field(default="HEURISTIC_ESTIMATE", description="Evaluation method (POSTGRES_EXPLAIN_PLANNER or HEURISTIC_ESTIMATE)")
    selection_reason: Optional[str] = Field(default=None, description="Human-readable justification explaining why the candidate was selected")
    node_differences: Optional[Dict[str, Any]] = Field(default=None, description="Detailed node type count changes between baseline and candidate")
    scan_differences: Optional[Dict[str, Any]] = Field(default=None, description="Summary of sequential vs index scan changes")
    bottlenecks: List[Dict[str, Any]] = Field(default_factory=list, description="Plan bottlenecks identified in execution plan")


class OptimizeResponse(BaseModel):
    """Response payload for SQL query optimization requests."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "optimized",
                "message": "SQL query analyzed and optimized.",
                "original_query": "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id",
                "dialect": "postgres",
                "optimized_query": "SELECT u.id, o.id FROM users AS u INNER JOIN orders AS o ON u.id = o.user_id",
                "analysis": None,
                "optimizations": [],
                "index_recommendations": [],
                "execution_plan": None,
                "performance": None,
                "ai_explanation": None,
                "warnings": [],
                "confidence": "high",
            }
        }
    )

    status: str = Field(
        default="analyzed",
        description="Status of the optimization request (e.g. parsed, analyzed, optimized, failed)",
    )
    message: str = Field(
        default="SQL query successfully analyzed.",
        description="Human-readable informational status message",
    )
    original_query: str = Field(..., description="Original validated SQL query")
    dialect: SQLDialect = Field(..., description="SQL dialect used for validation and analysis")
    mode: str = Field(default="optimize", description="Execution mode: format, rewrite, or optimize")
    formatted_sql: Optional[str] = Field(default=None, description="Presentation-formatted SQL query string")
    canonical_sql: Optional[str] = Field(default=None, description="Canonical normalized SQL representation")
    rewritten_sql: Optional[str] = Field(default=None, description="Safe structural rewritten SQL query string")
    optimized_query: Optional[str] = Field(
        default=None,
        description="Optimized SQL query string if rewriting was applied",
    )
    analysis: Optional[AnalysisResult] = Field(
        default=None,
        description="Deterministic static analysis findings and quality score",
    )
    optimizations: List[OptimizationItem] = Field(
        default_factory=list,
        description="List of optimization transformations evaluated or applied",
    )
    index_recommendations: List[IndexRecommendation] = Field(
        default_factory=list,
        description="Recommended indexes based on query predicates and schema",
    )
    execution_plan: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Execution plan analysis if available",
    )
    performance: Optional[PerformanceComparison] = Field(
        default=None,
        description="Before and after performance benchmark comparisons",
    )
    ai_explanation: Optional[str] = Field(
        default=None,
        description="AI-generated reasoning and explanation of suggested optimizations",
    )
    warnings: List[str] = Field(
        default_factory=list,
        description="Warnings or notices generated during validation/analysis",
    )
    confidence: Optional[str] = Field(
        default=None,
        description="Calibrated confidence level (high, medium, low)",
    )
    candidates: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of optimization candidates generated and evaluated during optimization",
    )
    selected_candidate_id: Optional[str] = Field(
        default=None,
        description="Candidate ID of the selected winning query",
    )
    plan_comparison: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Estimated or measured plan cost reduction comparison",
    )
    query_analysis: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Detailed structural and semantic query feature map",
    )
