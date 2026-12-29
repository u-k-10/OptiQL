from typing import Any, Dict, List, Optional, Set, Union

from app.core.logging import get_logger
from app.models.plan import (
    PlanAnalysisRequest,
    PlanAnalysisResponse,
    PlanBottleneck,
    PlanNode,
)
from app.services.execution_plan_parser import execution_plan_parser

logger = get_logger(__name__)


class ExecutionPlanAnalyzerService:
    """Diagnostic analysis engine for database execution plans."""

    def analyze(self, request: PlanAnalysisRequest) -> PlanAnalysisResponse:
        """Analyze raw plan payload and identify performance bottlenecks and optimization paths."""
        root_node, planning_time, execution_time, node_count = execution_plan_parser.parse(
            request.plan
        )

        bottlenecks: List[PlanBottleneck] = []
        recommendations: Set[str] = set()

        total_cost = root_node.total_cost

        # Traverse plan tree to detect bottlenecks
        def inspect_node(node: PlanNode) -> None:
            # 1. Sequential Scan on non-trivial table
            if "Seq Scan" in node.node_type:
                rel = node.relation_name or "target table"
                if node.plan_rows > 1000 or node.total_cost > 100:
                    bottlenecks.append(
                        PlanBottleneck(
                            severity="HIGH",
                            node_type=node.node_type,
                            relation=rel,
                            description=(
                                f"Sequential scan on relation '{rel}' reading an estimated {node.plan_rows:,} rows "
                                f"(cost: {node.total_cost:.1f})."
                            ),
                            recommendation=f"Consider creating a supporting B-Tree index on filtered columns for table '{rel}'.",
                            metric=f"Rows: {node.plan_rows}, Cost: {node.total_cost:.1f}",
                        )
                    )
                    recommendations.add(f"Create index on '{rel}' to eliminate sequential table scan.")
                else:
                    bottlenecks.append(
                        PlanBottleneck(
                            severity="INFO",
                            node_type=node.node_type,
                            relation=rel,
                            description=f"Sequential scan on small relation '{rel}' (cost: {node.total_cost:.1f}).",
                            recommendation="Sequential scan on small table is typically optimal for the planner.",
                        )
                    )

            # 2. Estimation Errors (Actual vs Estimated Rows Multiplier)
            if node.actual_rows is not None and node.plan_rows > 0:
                ratio = node.actual_rows / max(1, node.plan_rows)
                if ratio > 5.0 or ratio < 0.2:
                    rel = node.relation_name or node.node_type
                    severity = "CRITICAL" if ratio > 50.0 else "MEDIUM"
                    bottlenecks.append(
                        PlanBottleneck(
                            severity=severity,
                            node_type=node.node_type,
                            relation=node.relation_name,
                            description=(
                                f"High row estimation discrepancy at node '{node.node_type}': planner estimated "
                                f"{node.plan_rows:,} rows but actual execution produced {node.actual_rows:,} rows "
                                f"({ratio:.1f}x multiplier)."
                            ),
                            recommendation=f"Run 'ANALYZE {node.relation_name or ''};' to refresh stale table statistics.",
                            metric=f"Estimated: {node.plan_rows}, Actual: {node.actual_rows} ({ratio:.1f}x)",
                        )
                    )
                    if node.relation_name:
                        recommendations.add(f"Run 'ANALYZE {node.relation_name};' to update table statistics.")

            # 3. Disk Spills (External Merge Sort / Hash Space)
            if node.sort_space_type and "Disk" in node.sort_space_type:
                kb_used = node.sort_space_used_kb or 0
                bottlenecks.append(
                    PlanBottleneck(
                        severity="HIGH",
                        node_type=node.node_type,
                        relation=node.relation_name,
                        description=(
                            f"Sort operation exceeded allocated work_mem and spilled {kb_used} KB to disk "
                            f"(Method: {node.sort_method or 'external merge'})."
                        ),
                        recommendation="Increase 'work_mem' for this session or add an index matching the ORDER BY clause.",
                        metric=f"Disk Spill: {kb_used} KB",
                    )
                )
                recommendations.add("Increase work_mem or index sort columns to prevent disk spills.")

            # 4. Buffer Cache Misses
            if (
                node.shared_read_blocks is not None
                and node.shared_hit_blocks is not None
                and node.shared_read_blocks > 50
                and node.shared_read_blocks > node.shared_hit_blocks
            ):
                bottlenecks.append(
                    PlanBottleneck(
                        severity="MEDIUM",
                        node_type=node.node_type,
                        relation=node.relation_name,
                        description=(
                            f"High disk buffer reads at node '{node.node_type}': read {node.shared_read_blocks} blocks from disk "
                            f"vs {node.shared_hit_blocks} cached buffer hits."
                        ),
                        recommendation="Evaluate shared_buffers configuration or investigate cold cache access patterns.",
                        metric=f"Reads: {node.shared_read_blocks}, Hits: {node.shared_hit_blocks}",
                    )
                )

            # 5. High-Cost Bottleneck relative to total cost
            if node_count > 1 and total_cost > 0 and (node.total_cost / total_cost) > 0.4 and len(node.children) == 0:
                bottlenecks.append(
                    PlanBottleneck(
                        severity="MEDIUM",
                        node_type=node.node_type,
                        relation=node.relation_name,
                        description=(
                            f"Node '{node.node_type}' represents {(node.total_cost/total_cost)*100:.1f}% "
                            f"of total query cost ({node.total_cost:.1f} of {total_cost:.1f})."
                        ),
                        recommendation="Focus optimization efforts on this primary bottleneck node.",
                        metric=f"Cost Share: {(node.total_cost/total_cost)*100:.1f}%",
                    )
                )

            for child in node.children:
                inspect_node(child)

        inspect_node(root_node)

        # Build executive summary
        high_critical_count = sum(1 for b in bottlenecks if b.severity in ("HIGH", "CRITICAL"))
        if high_critical_count > 0:
            summary = f"Plan analysis identified {high_critical_count} major performance bottlenecks requiring attention."
        elif bottlenecks:
            summary = f"Plan analysis identified {len(bottlenecks)} minor considerations; plan appears reasonably structured."
        else:
            summary = "Execution plan is well-optimized with efficient index seeks and minimal scan overhead."

        return PlanAnalysisResponse(
            status="analyzed",
            total_cost=total_cost,
            planning_time_ms=planning_time,
            execution_time_ms=execution_time,
            node_count=node_count,
            root_node=root_node,
            bottlenecks=bottlenecks,
            recommendations=list(recommendations),
            summary=summary,
        )


# Global service instance
execution_plan_analyzer_service = ExecutionPlanAnalyzerService()
