import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.optimize import SQLDialect

logger = get_logger(__name__)


@dataclass
class PlanBottleneck:
    severity: str
    node_type: str
    relation: Optional[str]
    description: str
    recommendation: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "node_type": self.node_type,
            "relation": self.relation,
            "description": self.description,
            "recommendation": self.recommendation,
        }


@dataclass
class PlanSummary:
    total_cost: float
    startup_cost: float
    plan_rows: int
    plan_width: int = 0
    node_count: int = 0
    seq_scan_count: int = 0
    index_scan_count: int = 0
    bitmap_scan_count: int = 0
    sort_count: int = 0
    join_count: int = 0
    aggregate_count: int = 0
    bottlenecks: List[PlanBottleneck] = field(default_factory=list)
    raw_plan: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_cost": self.total_cost,
            "startup_cost": self.startup_cost,
            "plan_rows": self.plan_rows,
            "plan_width": self.plan_width,
            "node_count": self.node_count,
            "seq_scan_count": self.seq_scan_count,
            "index_scan_count": self.index_scan_count,
            "bitmap_scan_count": self.bitmap_scan_count,
            "sort_count": self.sort_count,
            "join_count": self.join_count,
            "aggregate_count": self.aggregate_count,
            "bottlenecks": [b.to_dict() for b in self.bottlenecks],
        }


class ExplainService:
    """Parses and normalizes PostgreSQL machine-readable JSON EXPLAIN output into a PlanSummary."""

    def parse_postgres_json(self, plan_json: Any) -> PlanSummary:
        """Parse PostgreSQL JSON execution plan into a normalized PlanSummary."""
        if isinstance(plan_json, str):
            try:
                plan_json = json.loads(plan_json)
            except Exception:
                return PlanSummary(
                    total_cost=0.0,
                    startup_cost=0.0,
                    plan_rows=0,
                    node_count=0,
                )

        if isinstance(plan_json, list) and plan_json:
            plan_root = plan_json[0].get("Plan", {})
        elif isinstance(plan_json, dict):
            plan_root = plan_json.get("Plan", plan_json)
        else:
            plan_root = {}

        total_cost = float(plan_root.get("Total Cost", 0.0))
        startup_cost = float(plan_root.get("Startup Cost", 0.0))
        plan_rows = int(plan_root.get("Plan Rows", 0))
        plan_width = int(plan_root.get("Plan Width", 0))

        node_count = 0
        seq_scan_count = 0
        index_scan_count = 0
        bitmap_scan_count = 0
        sort_count = 0
        join_count = 0
        aggregate_count = 0
        bottlenecks: List[PlanBottleneck] = []

        def traverse(node: Dict[str, Any]) -> None:
            nonlocal node_count, seq_scan_count, index_scan_count, bitmap_scan_count, sort_count, join_count, aggregate_count
            node_count += 1
            node_type = str(node.get("Node Type", "")).strip()
            relation = node.get("Relation Name")

            if "Seq Scan" in node_type:
                seq_scan_count += 1
                if float(node.get("Total Cost", 0)) > 100.0:
                    bottlenecks.append(
                        PlanBottleneck(
                            severity="high",
                            node_type=node_type,
                            relation=relation,
                            description=f"Sequential scan on table '{relation}' with cost {node.get('Total Cost')}.",
                            recommendation="Consider adding a B-Tree index on filter and join columns.",
                        )
                    )
            elif "Bitmap Index Scan" in node_type or "Bitmap Heap Scan" in node_type:
                bitmap_scan_count += 1
            elif "Index Scan" in node_type or "Index Only Scan" in node_type:
                index_scan_count += 1
            elif "Sort" in node_type:
                sort_count += 1
            elif "Join" in node_type or "Nested Loop" in node_type:
                join_count += 1
            elif "Aggregate" in node_type or "Group" in node_type:
                aggregate_count += 1

            for child in node.get("Plans", []):
                traverse(child)

        if plan_root:
            traverse(plan_root)

        return PlanSummary(
            total_cost=total_cost,
            startup_cost=startup_cost,
            plan_rows=plan_rows,
            plan_width=plan_width,
            node_count=max(1, node_count),
            seq_scan_count=seq_scan_count,
            index_scan_count=index_scan_count,
            bitmap_scan_count=bitmap_scan_count,
            sort_count=sort_count,
            join_count=join_count,
            aggregate_count=aggregate_count,
            bottlenecks=bottlenecks,
            raw_plan=plan_root,
        )

    def compare_summaries(
        self, baseline: PlanSummary, candidate: PlanSummary
    ) -> Dict[str, Any]:
        """Compare two PlanSummary instances and produce node_differences and scan_differences dictionaries."""
        seq_diff = candidate.seq_scan_count - baseline.seq_scan_count
        idx_diff = candidate.index_scan_count - baseline.index_scan_count
        sort_diff = candidate.sort_count - baseline.sort_count
        join_diff = candidate.join_count - baseline.join_count

        cost_reduction_pct = 0.0
        if baseline.total_cost > 0:
            cost_reduction_pct = round(
                ((baseline.total_cost - candidate.total_cost) / baseline.total_cost) * 100.0, 2
            )

        return {
            "cost_difference": round(baseline.total_cost - candidate.total_cost, 2),
            "cost_reduction_percent": cost_reduction_pct,
            "node_differences": {
                "seq_scans": {"baseline": baseline.seq_scan_count, "candidate": candidate.seq_scan_count, "diff": seq_diff},
                "index_scans": {"baseline": baseline.index_scan_count, "candidate": candidate.index_scan_count, "diff": idx_diff},
                "sorts": {"baseline": baseline.sort_count, "candidate": candidate.sort_count, "diff": sort_diff},
                "joins": {"baseline": baseline.join_count, "candidate": candidate.join_count, "diff": join_diff},
            },
            "scan_differences": {
                "seq_scans": f"{baseline.seq_scan_count} → {candidate.seq_scan_count}",
                "index_scans": f"{baseline.index_scan_count} → {candidate.index_scan_count}",
                "sorts": f"{baseline.sort_count} → {candidate.sort_count}",
            },
            "bottlenecks": [b.to_dict() for b in candidate.bottlenecks],
        }

    async def explain_query(
        self, db: Optional[AsyncSession], sql: str, dialect: SQLDialect
    ) -> Optional[PlanSummary]:
        """
        Execute EXPLAIN (FORMAT JSON) against the configured PostgreSQL workload
        database, if a workload session is provided.

        Returns None when:
        - no workload session is configured (explicit heuristic fallback), or
        - the dialect is not PostgreSQL, or
        - the EXPLAIN statement fails (logged, never silently swallowed).

        Planner costs returned here are PostgreSQL planner *estimates* and are
        never execution times.
        """
        if not db or dialect != SQLDialect.POSTGRES:
            return None

        try:
            explain_stmt = text(f"EXPLAIN (FORMAT JSON) {sql}")
            res = (await db.execute(explain_stmt)).scalar()
            if res:
                return self.parse_postgres_json(res)
            logger.warning(
                "Planner evidence unavailable: workload EXPLAIN returned no output "
                "(dialect=%s). Falling back to heuristic evaluation.",
                dialect.value,
            )
        except Exception as exc:
            # Structured failure logging. Never log the SQL text, the connection
            # URL, or any credential material — only the failure class.
            logger.warning(
                "Planner evidence unavailable: workload EXPLAIN failed "
                "(dialect=%s, error_class=%s). Falling back to heuristic evaluation.",
                dialect.value,
                type(exc).__name__,
            )

        return None


explain_service = ExplainService()
