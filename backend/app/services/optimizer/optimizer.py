from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from sqlglot import exp
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.optimize import (
    AnalysisResult,
    OptimizationItem,
    SchemaMetadata,
    SQLDialect,
)
from app.services.optimizer.analyzer import QueryContext, query_analyzer
from app.services.optimizer.candidate import CandidatePool, OptimizationCandidate
from app.services.optimizer.cost_model import CostEstimate, cost_model
from app.services.optimizer.database.explain import explain_service
from app.services.optimizer.rule_registry import rule_registry
from app.services.optimizer.validation.semantic import semantic_validator
from app.services.optimizer.validation.structural import structural_validator
from app.services.semantic_evaluator import (
    semantic_evaluator as execution_equivalence_evaluator,
)
from app.services.sql_parser import ParsedSQL, sql_parser_service


@dataclass
class OptimizerResult:
    """Complete result returned by the Evidence-Based SQL Optimizer."""

    changed: bool
    optimized_sql: Optional[str]
    new_ast: Optional[exp.Expression] = None
    optimizations: List[OptimizationItem] = field(default_factory=list)
    candidates: List[OptimizationCandidate] = field(default_factory=list)
    selected_candidate: Optional[OptimizationCandidate] = None
    query_context: Optional[QueryContext] = None
    baseline_cost: Optional[CostEstimate] = None
    winner_cost: Optional[CostEstimate] = None
    evaluation_mode: str = "HEURISTIC_FALLBACK"  # DATABASE_EVIDENCE, HEURISTIC_FALLBACK
    warnings: List[str] = field(default_factory=list)


class EvidenceBasedOptimizer:
    """
    Evidence-Driven SQL Optimization Engine.
    Coordinates Query Analysis -> Candidate Generation -> Semantic Validation ->
    Cost Evaluation (PostgreSQL EXPLAIN / Heuristic Fallback) -> Cost-First Winner Selection.
    """

    async def optimize_async(
        self,
        parsed: ParsedSQL,
        analysis_result: Optional[AnalysisResult] = None,
        schema_metadata: Optional[SchemaMetadata] = None,
        ai_candidate_sql: Optional[str] = None,
        workload_session: Optional[AsyncSession] = None,
        schema_ddl: Optional[str] = None,
    ) -> OptimizerResult:
        """
        Async implementation of the evidence evaluation pipeline.

        `workload_session` MUST be a session bound to the user's workload
        database (a dedicated PostgreSQL EXPLAIN connection). The application
        database session must NEVER be passed here. When no workload session is
        provided, evaluation runs in explicit HEURISTIC_FALLBACK mode.

        `schema_ddl` (optional raw DDL) enables the optional execution-based
        equivalence sanity check for AI-suggested candidates in an isolated
        in-memory SQLite sandbox. It is never run against any real database.
        """
        warnings: List[str] = []

        # Step 1: Deep Query Understanding
        context = query_analyzer.analyze(parsed)

        # Step 2: Initialize Candidate Pool
        pool = CandidatePool()

        # 2a. Baseline Candidate (Original Query)
        baseline_ast = parsed.ast.copy()
        baseline_cand = OptimizationCandidate(
            candidate_id="cand_baseline",
            rule_id="BASELINE",
            candidate_type="BASELINE",
            sql=parsed.formatted_sql,
            ast=baseline_ast,
            changed=False,
            explanation="Original unoptimized query baseline.",
            risk_level="LOW",
            validation_status="VALIDATED",
        )
        pool.add_candidate(baseline_cand)

        # Step 3: Candidate Generation via Scoped Recursive Optimization
        dialect_str = parsed.dialect.value
        rules = rule_registry.get_rules_for_dialect(parsed.dialect)

        # 3a. Combined Deterministic Pipeline Candidate
        pipeline_ast = parsed.ast.copy()
        applied_items: List[OptimizationItem] = []
        pipeline_changed = self._apply_recursive_optimization(
            pipeline_ast, dialect_str, rules, applied_items
        )

        if pipeline_changed and applied_items:
            pipeline_sql = pipeline_ast.sql(dialect=dialect_str, pretty=True)
            pipeline_cand = OptimizationCandidate(
                candidate_id="cand_deterministic_pipeline",
                rule_id="DETERMINISTIC_PIPELINE",
                candidate_type="COMBINED_PIPELINE",
                sql=pipeline_sql,
                ast=pipeline_ast,
                changed=True,
                optimizations=applied_items,
                applied_rules=[o.rule_id for o in applied_items],
                explanation="Applied combined deterministic AST optimization rules (sargability, joins, pushdowns, deduplication).",
                risk_level="LOW",
            )
            pool.add_candidate(pipeline_cand)

        # 3b. Individual Rule Candidates
        for rule in rules:
            single_ast = parsed.ast.copy()
            single_items: List[OptimizationItem] = []
            single_changed = self._apply_recursive_optimization(
                single_ast, dialect_str, [rule], single_items
            )
            if single_changed and single_items:
                single_sql = single_ast.sql(dialect=dialect_str, pretty=True)
                cand = OptimizationCandidate(
                    candidate_id=f"cand_{rule.rule_id.lower()}",
                    rule_id=rule.rule_id,
                    candidate_type="DETERMINISTIC_REWRITE",
                    sql=single_sql,
                    ast=single_ast,
                    changed=True,
                    optimizations=single_items,
                    applied_rules=[o.rule_id for o in single_items],
                    explanation=f"Isolated application of rule '{rule.name}'.",
                    risk_level=rule.safety_level,
                )
                pool.add_candidate(cand)

        # 3c. Optional AI Candidate Integration
        if ai_candidate_sql and ai_candidate_sql.strip() != parsed.formatted_sql.strip():
            ai_valid, ai_err, ai_parsed = structural_validator.validate(
                ai_candidate_sql, parsed
            )
            if ai_valid and ai_parsed:
                ai_cand = OptimizationCandidate(
                    candidate_id="cand_ai_suggested",
                    rule_id="AI_SUGGESTED_REWRITE",
                    candidate_type="AI_SUGGESTED",
                    sql=ai_candidate_sql,
                    ast=ai_parsed.ast,
                    changed=True,
                    optimizations=[
                        OptimizationItem(
                            rule_id="AI_SUGGESTED_REWRITE",
                            type="QUERY_REWRITE",
                            description="AI-suggested optimization rewrite.",
                            reason="AI LLM reasoning layer proposed structural rewrite.",
                            original_fragment=parsed.formatted_sql,
                            optimized_fragment=ai_candidate_sql,
                            safety="CONDITIONAL",
                            confidence="medium",
                            applied=True,
                        )
                    ],
                    applied_rules=["AI_SUGGESTED_REWRITE"],
                    explanation="AI LLM-suggested query rewrite candidate.",
                    risk_level="MEDIUM",
                )
                pool.add_candidate(ai_cand)
            else:
                warnings.append(f"AI suggested rewrite was rejected: {ai_err}")

        # Step 4: Semantic Validation Phase
        # EXACTLY ONE SAFETY PRINCIPLE: every non-baseline candidate must pass
        # structural + semantic validation. AI candidates receive NO special
        # treatment and NO bypass paths.
        for cand in pool.candidates:
            if cand.candidate_type == "BASELINE":
                cand.validation_status = "VALIDATED"
                continue

            # Check structural integrity
            is_valid, struct_err, cand_parsed = structural_validator.validate(
                cand.sql, parsed
            )
            if not is_valid or not cand_parsed:
                cand.validation_status = "REJECTED"
                cand.validation_reason = struct_err
                if cand.candidate_type == "AI_SUGGESTED":
                    warnings.append(f"AI suggested rewrite was rejected: {struct_err}")
                continue

            # Check mathematical semantic invariants
            sem_report = semantic_validator.validate(
                parsed, cand_parsed, schema_metadata
            )
            if sem_report.accepted:
                # Optional additional layer: execution-based sanity check for
                # AI-suggested candidates only. Runs BOTH queries in an isolated
                # in-memory SQLite sandbox built from user-supplied DDL — never
                # against the application or workload database. Read-only by
                # construction (SELECT-only candidates; sandbox torn down after).
                if (
                    cand.candidate_type == "AI_SUGGESTED"
                    and schema_ddl
                    and schema_ddl.strip()
                ):
                    exec_report = execution_equivalence_evaluator.evaluate_sqlite_equivalence(
                        schema_ddl=schema_ddl,
                        seed_sql="",
                        original_sql=parsed.formatted_sql,
                        optimized_sql=cand.sql,
                    )
                    if not exec_report.is_equivalent:
                        cand.validation_status = "REJECTED"
                        cand.validation_reason = (
                            f"AI suggested rewrite failed execution-equivalence "
                            f"sanity check: {exec_report.mismatches or exec_report.execution_error}"
                        )
                        warnings.append(
                            f"AI suggested rewrite was rejected: {cand.validation_reason}"
                        )
                        continue

                cand.validation_status = "VALIDATED"
                cand.ast = cand_parsed.ast
            else:
                cand.validation_status = "REJECTED"
                cand.validation_reason = sem_report.reason
                if cand.candidate_type == "AI_SUGGESTED":
                    warnings.append(f"AI suggested rewrite was rejected: {sem_report.reason}")

        # Step 5: Cost Evaluation Phase (Real EXPLAIN vs Heuristic Fallback)
        # Planner evidence is ONLY obtained from the explicitly configured
        # workload database session. The application database is NEVER used
        # for EXPLAIN.
        evaluation_mode = "HEURISTIC_FALLBACK"

        # 5a. Try PostgreSQL live EXPLAIN format JSON if a workload session is available
        baseline_plan = None
        if workload_session and parsed.dialect == SQLDialect.POSTGRES:
            baseline_plan = await explain_service.explain_query(
                workload_session, baseline_cand.sql, parsed.dialect
            )

        if baseline_plan:
            evaluation_mode = "DATABASE_EVIDENCE"
            baseline_cost_num = baseline_plan.total_cost
            baseline_cand.cost_estimate = baseline_cost_num
            baseline_cand.evaluation_mode = "DATABASE_EVIDENCE"
            baseline_cand.plan_summary = baseline_plan.to_dict()

            for cand in pool.candidates:
                if cand.candidate_type == "BASELINE":
                    continue
                if cand.validation_status == "VALIDATED":
                    c_plan = await explain_service.explain_query(
                        workload_session, cand.sql, parsed.dialect
                    )
                    if c_plan:
                        cand.cost_estimate = c_plan.total_cost
                        cand.evaluation_mode = "DATABASE_EVIDENCE"
                        cand.plan_summary = c_plan.to_dict()
                        if baseline_cost_num > 0:
                            cand.cost_reduction_percent = round(
                                ((baseline_cost_num - c_plan.total_cost) / baseline_cost_num) * 100.0,
                                2,
                            )
                        else:
                            cand.cost_reduction_percent = 0.0
                    else:
                        # Fallback heuristic for this candidate
                        h_cost = cost_model.estimate_candidate_cost(cand, context)
                        cand.cost_estimate = h_cost.total_cost
                        cand.evaluation_mode = "HEURISTIC_FALLBACK"

            baseline_cost = CostEstimate(
                startup_cost=baseline_plan.startup_cost,
                total_cost=baseline_plan.total_cost,
                estimated_rows=baseline_plan.plan_rows,
                scan_penalty=0.0,
                join_penalty=0.0,
                filter_overhead=0.0,
            )
        else:
            # Fall back to heuristic CostModel
            evaluation_mode = "HEURISTIC_FALLBACK"
            baseline_cost = cost_model.estimate_candidate_cost(baseline_cand, context)
            baseline_cand.cost_estimate = baseline_cost.total_cost
            baseline_cand.cost_reduction_percent = 0.0
            baseline_cand.evaluation_mode = "HEURISTIC_FALLBACK"

            for cand in pool.candidates:
                if cand.validation_status == "VALIDATED":
                    cand.evaluation_mode = "HEURISTIC_FALLBACK"
                    cand_cost = cost_model.estimate_candidate_cost(cand, context)
                    cand.cost_estimate = cand_cost.total_cost
                    cand.cost_reduction_percent = cost_model.calculate_cost_reduction(
                        baseline_cost.total_cost, cand_cost.total_cost
                    )

        # Step 6: Cost-First Winner Selection
        validated_candidates = pool.get_validated_candidates()

        # Cost-first ranking: lowest cost (highest reduction %) wins
        def sort_key(c: OptimizationCandidate) -> Tuple[float, float]:
            # Returns (-reduction_pct, risk_penalty)
            red = c.cost_reduction_percent or 0.0
            # Small tie-breaker for rules if reductions are equal
            rule_bonus = len(c.optimizations) * 0.01
            risk_penalty = 0.0 if c.risk_level == "LOW" else (5.0 if c.risk_level == "MEDIUM" else 20.0)
            return (-(red + rule_bonus), risk_penalty)

        ranked = sorted(validated_candidates, key=sort_key)

        winner: OptimizationCandidate = baseline_cand
        if ranked:
            top_cand = ranked[0]
            if top_cand.changed:
                reduction = top_cand.cost_reduction_percent or 0.0
                # DATABASE_EVIDENCE: real planner costs are authoritative — an
                # equal-cost rewrite may still win (e.g. clearer ANSI joins).
                if evaluation_mode == "DATABASE_EVIDENCE" and reduction >= 0.0:
                    winner = top_cand
                # HEURISTIC_FALLBACK: require STRICTLY POSITIVE estimated
                # improvement. A cosmetic rewrite must never masquerade as a
                # performance optimization purely via transformation-count
                # tie-breakers.
                elif evaluation_mode == "HEURISTIC_FALLBACK" and reduction > 0.0:
                    winner = top_cand

        winner.is_winner = True

        # Generate explicit, human-readable selection_reason for all candidates
        for cand in pool.candidates:
            if cand.candidate_id == winner.candidate_id:
                if cand.candidate_type == "BASELINE":
                    if evaluation_mode == "DATABASE_EVIDENCE":
                        cand.selection_reason = (
                            "Selected baseline query because candidate rewrites did not produce a lower PostgreSQL planner cost."
                        )
                    else:
                        cand.selection_reason = (
                            "Selected baseline query because no AST transformations were required."
                        )
                else:
                    if cand.evaluation_mode == "DATABASE_EVIDENCE":
                        cand.selection_reason = (
                            f"Selected because it passed semantic validation and reduced PostgreSQL estimated total cost "
                            f"from {baseline_cand.cost_estimate:,.1f} to {cand.cost_estimate:,.1f} (-{cand.cost_reduction_percent:.2f}%)."
                        )
                    else:
                        cand.selection_reason = (
                            f"Selected using deterministic heuristic fallback because PostgreSQL planner evaluation was unavailable "
                            f"(-{cand.cost_reduction_percent:.1f}% estimated reduction)."
                        )
            else:
                if cand.validation_status == "REJECTED":
                    cand.selection_reason = f"Rejected due to validation failure: {cand.validation_reason}"
                elif (cand.cost_reduction_percent or 0.0) < 0.0:
                    cand.selection_reason = "Rejected because planner cost was higher than baseline query."
                elif (
                    cand.evaluation_mode == "HEURISTIC_FALLBACK"
                    and (cand.cost_reduction_percent or 0.0) == 0.0
                ):
                    cand.selection_reason = (
                        "Rejected because heuristic evaluation found no meaningful "
                        "estimated improvement over the baseline query."
                    )
                else:
                    cand.selection_reason = "Rejected because another valid candidate achieved a lower planner cost."

        winner_cost = (
            CostEstimate(
                startup_cost=winner.plan_summary.get("startup_cost", 0.0) if winner.plan_summary else 0.0,
                total_cost=winner.cost_estimate or 0.0,
                estimated_rows=winner.plan_summary.get("plan_rows", 100) if winner.plan_summary else 100,
                scan_penalty=0.0,
                join_penalty=0.0,
                filter_overhead=0.0,
            )
            if evaluation_mode == "DATABASE_EVIDENCE"
            else cost_model.estimate_candidate_cost(winner, context)
        )

        # Deduplicate applied optimizations for final report
        unique_optimizations: List[OptimizationItem] = []
        seen_rules = set()
        for opt in winner.optimizations:
            key = f"{opt.rule_id}:{opt.description}:{opt.original_fragment}"
            if key not in seen_rules:
                seen_rules.add(key)
                unique_optimizations.append(opt)

        is_optimized = winner.changed and (winner.sql.strip() != parsed.formatted_sql.strip())
        final_sql = winner.sql if is_optimized else None
        final_ast = winner.ast if is_optimized else None

        return OptimizerResult(
            changed=is_optimized,
            optimized_sql=final_sql,
            new_ast=final_ast,
            optimizations=unique_optimizations,
            candidates=pool.candidates,
            selected_candidate=winner,
            query_context=context,
            baseline_cost=baseline_cost,
            winner_cost=winner_cost,
            evaluation_mode=evaluation_mode,
            warnings=warnings,
        )

    def optimize(
        self,
        parsed: ParsedSQL,
        analysis_result: Optional[AnalysisResult] = None,
        schema_metadata: Optional[SchemaMetadata] = None,
        ai_candidate_sql: Optional[str] = None,
    ) -> OptimizerResult:
        """Synchronous implementation without async loop dependence."""
        import asyncio

        try:
            loop = asyncio.get_running_loop()
            # If inside a running loop, run in executor or thread to prevent blocking
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(
                    asyncio.run,
                    self.optimize_async(
                        parsed=parsed,
                        analysis_result=analysis_result,
                        schema_metadata=schema_metadata,
                        ai_candidate_sql=ai_candidate_sql,
                        workload_session=None,
                    ),
                )
                return future.result()
        except RuntimeError:
            return asyncio.run(
                self.optimize_async(
                    parsed=parsed,
                    analysis_result=analysis_result,
                    schema_metadata=schema_metadata,
                    ai_candidate_sql=ai_candidate_sql,
                    workload_session=None,
                )
            )

    def _apply_recursive_optimization(
        self,
        root_ast: exp.Expression,
        dialect_str: str,
        rules: list,
        applied_items: List[OptimizationItem],
    ) -> bool:
        """Recursively apply rules to CTEs, subqueries, derived tables, and main query in bottom-up order."""
        modified = False

        # 1. Optimize CTEs
        with_clause = root_ast.args.get("with")
        if with_clause:
            for cte in with_clause.expressions:
                cte_select = cte.this
                if isinstance(cte_select, exp.Select):
                    cte_name = cte.alias_or_name
                    if self._apply_rules_to_select(
                        cte_select, dialect_str, rules, applied_items, f"CTE '{cte_name}'"
                    ):
                        modified = True

        # 2. Optimize Subqueries & Derived Tables
        for subquery in root_ast.find_all(exp.Select):
            if subquery is not root_ast:
                sub_parent = subquery.parent
                scope_title = (
                    f"Derived Table '{sub_parent.alias}'"
                    if isinstance(sub_parent, exp.TableAlias) and sub_parent.alias
                    else "Subquery"
                )
                if self._apply_rules_to_select(
                    subquery, dialect_str, rules, applied_items, scope_title
                ):
                    modified = True

        # 3. Optimize Main Query
        if isinstance(root_ast, exp.Select):
            if self._apply_rules_to_select(
                root_ast, dialect_str, rules, applied_items, "Main Query"
            ):
                modified = True

        return modified

    def _apply_rules_to_select(
        self,
        select_node: exp.Select,
        dialect_str: str,
        rules: list,
        applied_items: List[OptimizationItem],
        scope_name: str,
    ) -> bool:
        """Apply rules iteratively to a single Select node until a fixed point is reached."""
        node_modified = False
        max_iterations = 4

        for _ in range(max_iterations):
            pass_changed = False
            for rule in rules:
                item, changed = rule.apply(select_node, dialect_str, scope_name)
                if changed and item:
                    applied_items.append(item)
                    pass_changed = True
                    node_modified = True

            if not pass_changed:
                break

        return node_modified


evidence_based_optimizer = EvidenceBasedOptimizer()
