from typing import List, Optional
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_optional_current_user
from app.core.exceptions import BadRequestError
from app.core.logging import get_logger
from app.db.models import User
from app.db.session import workload_session_scope
from app.models.optimize import (
    AIOptimizationContext,
    IndexRecommendation,
    OptimizationItem,
    OptimizeRequest,
    OptimizeResponse,
    SchemaMetadata,
    SQLDialect,
)
from app.services.ai import ai_optimization_validator, ai_optimizer_service
from app.services.history_service import history_service
from app.services.index_analyzer import index_analyzer_service
from app.services.optimization_engine import optimization_engine
from app.services.optimizer import evidence_based_optimizer
from app.services.optimizer.canonicalizer.canonicalizer import sql_canonicalizer_service
from app.services.optimizer.formatter.formatter import sql_formatter_service
from app.services.optimizer.rewrite.engine import sql_rewrite_engine
from app.services.schema_analyzer import schema_analyzer_service
from app.services.sql_analyzer import sql_analyzer_service
from app.services.sql_parser import sql_parser_service

logger = get_logger(__name__)

router = APIRouter()


@router.post(
    "/optimize",
    response_model=OptimizeResponse,
    status_code=status.HTTP_200_OK,
    summary="Optimize SQL Query",
    description=(
        "Receives, validates, and processes a SQL query along with optional dialect and "
        "schema definitions through static analysis, deterministic optimization, "
        "schema-aware index analysis, and AI-assisted reasoning."
    ),
    response_description="Structured optimization response with analysis, rewrites, and index recommendations.",
)
async def optimize_query(
    request: OptimizeRequest,
    req: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> OptimizeResponse:
    """Execute complete SQL analysis and optimization intelligence pipeline."""
    client_host = req.client.host if req.client else "unknown"

    logger.info(
        "Received SQL optimization request | client=%s | dialect=%s | query_len=%d | has_schema=%s | analyze_indexes=%s | use_ai=%s",
        client_host,
        request.dialect.value,
        len(request.query),
        bool(request.schema_info),
        request.options.analyze_indexes,
        request.options.use_ai,
    )

    warnings: List[str] = []

    # 1. Parse SQL query via SQLParserService (encapsulating sqlglot)
    parsed = sql_parser_service.parse(request.query, request.dialect)

    # 1b. Optimize pipeline contract: read-only statements ONLY.
    # The optimizer is a read-only analysis tool. DML/DDL statements are
    # rejected explicitly at the API boundary instead of relying on the
    # rule engine silently becoming a no-op.
    supported_types = {"SELECT", "UNION"}
    if parsed.structure.query_type not in supported_types:
        raise BadRequestError(
            "The optimize pipeline supports read-only queries only (SELECT, "
            f"UNION / UNION ALL). Received statement type: {parsed.structure.query_type}.",
            details={
                "query_type": parsed.structure.query_type,
                "supported_statement_types": sorted(supported_types),
            },
        )

    # 2. Run deterministic static AST analysis rules
    analysis_result = sql_analyzer_service.analyze(parsed)

    # 3. Phase 5: Schema parsing and query validation
    schema_metadata: Optional[SchemaMetadata] = None
    if request.schema_info:
        schema_metadata = schema_analyzer_service.parse_ddl(
            request.schema_info, request.dialect
        )
        schema_warnings = schema_analyzer_service.validate_query_against_schema(
            parsed.ast, schema_metadata
        )
        warnings.extend(schema_warnings)

    # 4. Optional AI Optimization Suggestion
    ai_explanation: Optional[str] = None
    confidence: Optional[str] = None
    ai_candidate_sql: Optional[str] = None

    if request.options.use_ai:
        ai_context = AIOptimizationContext(
            original_query=request.query,
            dialect=request.dialect.value,
            formatted_query=parsed.formatted_sql,
            structure=parsed.structure.model_dump(),
            detected_issues=[i.model_dump() for i in analysis_result.issues],
            deterministic_optimizations=[],
            schema_metadata=schema_metadata.model_dump() if schema_metadata else None,
            index_recommendations=[],
        )

        ai_result = await ai_optimizer_service.optimize(ai_context)
        ai_explanation = ai_result.explanation
        warnings.extend(ai_result.warnings)
        if ai_result.optimized_query:
            # Pre-validate the AI candidate at the API boundary (parse, statement
            # type, schema column references, semantic invariants). The optimizer
            # re-validates it again downstream — defense in depth.
            ai_valid, ai_err, _ = ai_optimization_validator.validate(
                ai_result.optimized_query, parsed, schema_metadata
            )
            if ai_valid:
                ai_candidate_sql = ai_result.optimized_query
            else:
                warnings.append(f"AI suggested rewrite was rejected: {ai_err}")
        confidence = ai_result.confidence or "medium"

    # 5. Apply Evidence-Based Optimization Pipeline
    # ARCHITECTURAL INVARIANT: the APPLICATION database session (`db`, used for
    # auth/history below) is NEVER passed to the optimizer. Planner evidence is
    # obtained exclusively through the dedicated WORKLOAD database session
    # (configured via WORKLOAD_DATABASE_URL). When no workload database is
    # configured, `workload_session_scope()` yields None and evaluation runs in
    # explicit HEURISTIC_FALLBACK mode.
    async with workload_session_scope() as workload_session:
        opt_result = await evidence_based_optimizer.optimize_async(
            parsed=parsed,
            analysis_result=analysis_result,
            schema_metadata=schema_metadata,
            ai_candidate_sql=ai_candidate_sql,
            workload_session=workload_session,
            schema_ddl=request.schema_info,
        )
    optimized_query: Optional[str] = opt_result.optimized_sql
    optimizations: List[OptimizationItem] = list(opt_result.optimizations)
    warnings.extend(opt_result.warnings)

    # Explicitly communicate when planner evidence was unavailable so heuristic
    # numbers can never be mistaken for real PostgreSQL planner output.
    if (
        opt_result.evaluation_mode == "HEURISTIC_FALLBACK"
        and request.dialect == SQLDialect.POSTGRES
    ):
        warnings.append(
            "Planner evidence unavailable: no PostgreSQL workload database is "
            "configured (WORKLOAD_DATABASE_URL). Cost comparisons use clearly-labeled "
            "heuristic estimates, not real planner output or execution times."
        )

    # 6. Index recommendations
    index_recommendations: List[IndexRecommendation] = []
    if request.options.analyze_indexes:
        if schema_metadata and schema_metadata.tables:
            index_recommendations = index_analyzer_service.analyze(
                parsed, analysis_result, schema_metadata
            )
        else:
            warnings.append("Index analysis requires schema information.")

    if not confidence:
        confidence = "high" if optimizations or index_recommendations else "medium"

    # Build Plan Comparison
    eval_mode = opt_result.evaluation_mode
    method_name = "POSTGRES_EXPLAIN_PLANNER" if eval_mode == "DATABASE_EVIDENCE" else "HEURISTIC_ESTIMATE"
    winner_cand = opt_result.selected_candidate
    selection_reason = winner_cand.selection_reason if winner_cand else None

    plan_comparison = {
        "baseline_cost": (
            opt_result.baseline_cost.total_cost if opt_result.baseline_cost else None
        ),
        "optimized_cost": (
            opt_result.winner_cost.total_cost if opt_result.winner_cost else None
        ),
        "cost_reduction_percent": (
            winner_cand.cost_reduction_percent if winner_cand else 0.0
        ),
        "evaluation_mode": eval_mode,
        "method": method_name,
        "selection_reason": selection_reason,
    }

    # Deduplicate warnings
    unique_warnings = list(dict.fromkeys(warnings))

    # Formulate final status and message
    if optimized_query and optimized_query.strip() != request.query.strip():
        resp_status = "optimized"
        resp_message = "SQL query analyzed and optimized."
    else:
        resp_status = "analyzed"
        resp_message = "SQL query successfully analyzed."

    # Automatically persist optimization history for authenticated users or if db available
    if current_user and db:
        try:
            await history_service.save_history(
                db=db,
                user_id=current_user.id,
                query_text=request.query,
                dialect=request.dialect.value,
                schema_text=request.schema_info,
                optimized_text=optimized_query,
                status=resp_status,
                issues_count=len(analysis_result.issues),
                optimizations_count=len(optimizations),
                index_recs_count=len(index_recommendations),
                analysis_data=analysis_result.model_dump(),
                optimizations_data=[o.model_dump() for o in optimizations],
                index_recs_data=[idx.model_dump() for idx in index_recommendations],
                plan_analysis_data=None,
                ai_explanation=ai_explanation,
                confidence=confidence,
            )
        except Exception as exc:
            logger.warning("Failed to auto-save query history: %s", exc)

    formatted_sql = sql_formatter_service.format_ast(parsed.ast, request.dialect)
    canonical_sql = sql_canonicalizer_service.canonicalize_ast(parsed.ast, request.dialect)
    rewrite_res = sql_rewrite_engine.rewrite(parsed)
    rewritten_sql = rewrite_res.rewritten_sql

    return OptimizeResponse(
        status=resp_status,
        message=resp_message,
        original_query=request.query,
        dialect=request.dialect,
        mode=request.mode,
        formatted_sql=formatted_sql,
        canonical_sql=canonical_sql,
        rewritten_sql=rewritten_sql,
        optimized_query=optimized_query,
        analysis=analysis_result,
        optimizations=optimizations,
        index_recommendations=index_recommendations,
        execution_plan=None,
        performance=None,
        ai_explanation=ai_explanation,
        warnings=unique_warnings,
        confidence=confidence,
        candidates=[c.to_dict() for c in opt_result.candidates],
        selected_candidate_id=(
            opt_result.selected_candidate.candidate_id
            if opt_result.selected_candidate
            else None
        ),
        plan_comparison=plan_comparison,
        query_analysis=(
            opt_result.query_context.to_dict() if opt_result.query_context else None
        ),
    )
