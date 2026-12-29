from typing import Any, Dict, List, Optional, Tuple, Union
import sqlglot
from sqlglot import exp

from app.core.logging import get_logger
from app.models.benchmark import (
    BenchmarkRequest,
    BenchmarkResponse,
    ImprovementMetrics,
    PlanMetrics,
)
from app.models.plan import PlanNode
from app.services.execution_plan_parser import execution_plan_parser
from app.services.optimization_engine import optimization_engine
from app.services.sql_parser import sql_parser_service

logger = get_logger(__name__)


class BenchmarkService:
    """Service for comparing execution plan metrics between original and optimized SQL queries."""

    def compare_plans(self, request: BenchmarkRequest) -> BenchmarkResponse:
        """
        Compare original and optimized execution plans or derive structural estimates.
        """
        # Always validate single-statement SQL syntax for original query
        orig_parsed = sql_parser_service.parse(request.original_query, request.dialect)

        # If optimized query is not provided, run deterministic optimization engine
        opt_sql = request.optimized_query
        if not opt_sql:
            opt_result = optimization_engine.optimize(orig_parsed)
            opt_sql = opt_result.optimized_sql or request.original_query
        else:
            # Validate candidate query syntax
            sql_parser_service.parse(opt_sql, request.dialect)

        # 1. Parse Original Plan (or fallback to structural estimate)
        if request.original_plan:
            orig_metrics = self._extract_plan_metrics(request.original_plan)
        else:
            orig_metrics = self._estimate_metrics_from_sql(request.original_query)

        # 2. Parse Optimized Plan (or fallback to structural estimate)
        if request.optimized_plan:
            opt_metrics = self._extract_plan_metrics(request.optimized_plan)
        else:
            opt_metrics = self._estimate_metrics_from_sql(opt_sql)

        # 3. Calculate Improvements
        cost_diff = orig_metrics.total_cost - opt_metrics.total_cost
        if orig_metrics.total_cost > 0:
            reduction_pct = round((cost_diff / orig_metrics.total_cost) * 100.0, 1)
        else:
            reduction_pct = 0.0

        seq_reduction = max(0, orig_metrics.seq_scans - opt_metrics.seq_scans)
        idx_gain = max(0, opt_metrics.index_scans - orig_metrics.index_scans)

        is_estimated = (request.mode == "estimated" or orig_metrics.actual_rows is None)

        if reduction_pct > 0:
            summary = (
                f"Optimized query reduces estimated execution cost by {reduction_pct:.1f}% "
                f"({orig_metrics.total_cost:.1f} → {opt_metrics.total_cost:.1f})."
            )
        elif reduction_pct == 0:
            summary = "Query execution cost is equivalent between original and candidate."
        else:
            summary = f"Estimated cost increased by {abs(reduction_pct):.1f}%; original query structure is preferred."

        improvement = ImprovementMetrics(
            cost_reduction_percent=reduction_pct,
            seq_scan_reduction=seq_reduction,
            index_scan_gain=idx_gain,
            estimated=is_estimated,
            summary=summary,
        )

        return BenchmarkResponse(
            status="compared",
            original_metrics=orig_metrics,
            optimized_metrics=opt_metrics,
            improvement=improvement,
        )

    def _extract_plan_metrics(
        self, raw_plan: Union[str, List[Dict[str, Any]], Dict[str, Any]]
    ) -> PlanMetrics:
        """Extract quantitative metrics from a parsed PostgreSQL EXPLAIN payload."""
        root_node, planning_time, exec_time, _ = execution_plan_parser.parse(raw_plan)

        seq_scans = 0
        idx_scans = 0
        bitmap_scans = 0
        joins = 0
        sorts = 0

        def traverse(node: PlanNode) -> None:
            nonlocal seq_scans, idx_scans, bitmap_scans, joins, sorts
            n_type = (node.node_type or "").lower()

            if "seq scan" in n_type:
                seq_scans += 1
            elif "index scan" in n_type or "index only scan" in n_type:
                idx_scans += 1
            elif "bitmap" in n_type:
                bitmap_scans += 1
            elif "join" in n_type or "loop" in n_type:
                joins += 1
            elif "sort" in n_type or "materialize" in n_type:
                sorts += 1

            for child in node.children:
                traverse(child)

        traverse(root_node)

        return PlanMetrics(
            total_cost=root_node.total_cost,
            startup_cost=root_node.startup_cost,
            plan_rows=root_node.plan_rows,
            actual_rows=root_node.actual_rows,
            planning_time_ms=planning_time,
            execution_time_ms=exec_time,
            seq_scans=seq_scans,
            index_scans=idx_scans,
            bitmap_scans=bitmap_scans,
            join_nodes=joins,
            sort_nodes=sorts,
        )

    def _estimate_metrics_from_sql(self, sql_text: str) -> PlanMetrics:
        """Derive base structural metrics when raw execution plans are not attached."""
        parsed = sqlglot.parse_one(sql_text)
        from sqlglot import exp

        tables_count = len(list(parsed.find_all(exp.Table)))
        joins_count = len(list(parsed.find_all(exp.Join)))
        sorts_count = len(list(parsed.find_all(exp.Order)))

        # Baseline heuristic estimate: 100 cost per unindexed table scan
        base_cost = max(10.0, float(tables_count * 100.0 + joins_count * 50.0 + sorts_count * 25.0))

        return PlanMetrics(
            total_cost=base_cost,
            startup_cost=0.0,
            plan_rows=1000 * max(1, tables_count),
            actual_rows=None,
            planning_time_ms=None,
            execution_time_ms=None,
            seq_scans=tables_count,
            index_scans=0,
            bitmap_scans=0,
            join_nodes=joins_count,
            sort_nodes=sorts_count,
        )


    async def execute_live_benchmark_async(
        self, db: Any, sql: str, dialect_str: str = "postgres"
    ) -> Optional[PlanMetrics]:
        """
        Safely execute EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) inside a read-only transaction.
        STRICT SAFETY ENFORCED:
        - SELECT statement only
        - Single statement only
        - Statement timeout 5000ms
        - Transaction ROLLBACK
        """
        if dialect_str.lower() != "postgres" or not db:
            return None

        # Safety Check 1: Must be a single SELECT statement
        try:
            ast = sqlglot.parse_one(sql)
            if not isinstance(ast, exp.Select):
                logger.warning("Refusing to benchmark non-SELECT statement safely.")
                return None
        except Exception:
            return None

        try:
            from sqlalchemy import text

            # Set read-only session & timeout
            await db.execute(text("SET TRANSACTION READ ONLY"))
            await db.execute(text("SET statement_timeout = 5000"))

            explain_stmt = text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
            res = (await db.execute(explain_stmt)).scalar()

            # Rollback to remain strictly read-only
            await db.rollback()

            if res:
                return self._extract_plan_metrics(res)
        except Exception as exc:
            logger.warning("Live EXPLAIN ANALYZE benchmark failed/aborted safely: %s", exc)
            try:
                await db.rollback()
            except Exception:
                pass

        return None


# Global service instance
benchmark_service = BenchmarkService()
