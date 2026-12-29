from dataclasses import dataclass
from typing import Optional
from sqlglot import exp

from app.services.optimizer.analyzer import QueryContext
from app.services.optimizer.candidate import OptimizationCandidate


@dataclass
class CostEstimate:
    """Estimated query planning and execution cost components."""

    startup_cost: float
    total_cost: float
    estimated_rows: int
    scan_penalty: float
    join_penalty: float
    filter_overhead: float
    estimated_reduction_pct: float = 0.0


class CostModel:
    """
    Evidence-based cost evaluation model.
    Estimates planner cost differences based on scan sargability, join topology,
    aggregation pushdown, and boolean predicate count.
    """

    def estimate_candidate_cost(
        self, candidate: OptimizationCandidate, context: QueryContext
    ) -> CostEstimate:
        """Estimate the plan cost for a candidate query."""
        if not candidate.ast:
            return CostEstimate(
                startup_cost=0.0,
                total_cost=1000.0,
                estimated_rows=100,
                scan_penalty=0.0,
                join_penalty=0.0,
                filter_overhead=0.0,
            )

        ast = candidate.ast
        dialect_str = context.dialect.value

        # Base constants (inspired by PostgreSQL optimizer cost parameters)
        cpu_tuple_cost = 0.01
        cpu_operator_cost = 0.0025
        seq_page_cost = 1.0
        random_page_cost = 4.0

        num_tables = max(1, len(context.tables))
        estimated_rows = max(10, 1000 * num_tables)

        # 1. Scan Penalties (Non-sargable functions vs range scans)
        scan_penalty = 0.0
        for func in ast.find_all(exp.Func):
            func_key = (getattr(func, "key", None) or getattr(func, "name", None) or "").upper()
            if func_key in ("YEAR", "DATE", "DATE_TRUNC", "EXTRACT") or isinstance(func, (exp.Year, exp.Date, exp.DateTrunc, exp.Extract)):
                # If function is in a filter comparison, assign a full table scan penalty
                if func.find_ancestor(exp.Where):
                    scan_penalty += 450.0

        # 2. Join Penalties (Implicit comma joins without explicit ON)
        join_penalty = 0.0
        for j in ast.find_all(exp.Join):
            if j.args.get("on") is None and j.args.get("using") is None:
                join_penalty += 300.0  # Cartesian / implicit join penalty

        # 3. Predicate Overhead & IN/Boolean Simplifications
        filter_overhead = 0.0
        for comp in ast.find_all(exp.Binary):
            filter_overhead += cpu_operator_cost * estimated_rows

        for in_expr in ast.find_all(exp.In):
            # Single-item IN has higher overhead than direct equality
            if len(in_expr.expressions) == 1:
                filter_overhead += 50.0
            else:
                filter_overhead += 10.0 * len(in_expr.expressions)

        for bool_const in ast.find_all(exp.Boolean):
            if bool_const.this is True:
                filter_overhead += 15.0

        # 4. Aggregation & HAVING pushdown
        agg_penalty = 0.0
        having = ast.args.get("having")
        if having and having.this:
            for p in having.this.flatten() if isinstance(having.this, exp.And) else [having.this]:
                if p.find(exp.AggFunc) is None:
                    agg_penalty += 200.0  # Unpushed non-aggregate filter penalty

        # 5. Startup & Total Cost
        startup_cost = round(num_tables * 10.0, 2)
        total_cost = round(
            startup_cost
            + (estimated_rows * cpu_tuple_cost)
            + scan_penalty
            + join_penalty
            + filter_overhead
            + agg_penalty,
            2,
        )

        return CostEstimate(
            startup_cost=startup_cost,
            total_cost=total_cost,
            estimated_rows=estimated_rows,
            scan_penalty=scan_penalty,
            join_penalty=join_penalty,
            filter_overhead=round(filter_overhead, 2),
        )

    def calculate_cost_reduction(
        self, baseline_cost: float, candidate_cost: float
    ) -> float:
        """Calculate percentage reduction in estimated planner cost."""
        if baseline_cost <= 0.0 or candidate_cost >= baseline_cost:
            return 0.0
        return round(((baseline_cost - candidate_cost) / baseline_cost) * 100.0, 1)


cost_model = CostModel()
