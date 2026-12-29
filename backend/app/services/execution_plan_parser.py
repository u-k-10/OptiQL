import json
from typing import Any, Dict, List, Optional, Tuple, Union

from app.core.exceptions import BadRequestError
from app.core.logging import get_logger
from app.models.plan import PlanNode

logger = get_logger(__name__)


class ExecutionPlanParser:
    """Parses PostgreSQL EXPLAIN and EXPLAIN ANALYZE JSON/text structures into normalized PlanNode trees."""

    def parse(
        self, raw_plan: Union[str, Dict[str, Any], List[Dict[str, Any]]]
    ) -> Tuple[PlanNode, Optional[float], Optional[float], int]:
        """
        Parse raw plan input into (root_node, planning_time_ms, execution_time_ms, total_nodes).
        """
        data: Any = raw_plan
        if isinstance(raw_plan, str):
            clean_str = raw_plan.strip()
            if clean_str.startswith("{") or clean_str.startswith("["):
                try:
                    data = json.loads(clean_str)
                except json.JSONDecodeError as exc:
                    raise BadRequestError(f"Invalid JSON execution plan format: {exc}")
            else:
                # Text format plan fallback
                return self._parse_text_plan(clean_str)

        planning_time: Optional[float] = None
        execution_time: Optional[float] = None

        plan_dict: Optional[Dict[str, Any]] = None
        if isinstance(data, list) and len(data) > 0:
            top_level = data[0]
            plan_dict = top_level.get("Plan")
            planning_time = top_level.get("Planning Time")
            execution_time = top_level.get("Execution Time")
        elif isinstance(data, dict):
            if "Plan" in data:
                plan_dict = data.get("Plan")
                planning_time = data.get("Planning Time")
                execution_time = data.get("Execution Time")
            else:
                plan_dict = data

        if not plan_dict or not isinstance(plan_dict, dict):
            raise BadRequestError("Could not identify root 'Plan' node in execution plan.")

        total_nodes = 0

        def build_node(d: Dict[str, Any]) -> PlanNode:
            nonlocal total_nodes
            total_nodes += 1

            children = [build_node(c) for c in d.get("Plans", [])]

            return PlanNode(
                node_type=d.get("Node Type", "Unknown Node"),
                relation_name=d.get("Relation Name"),
                alias=d.get("Alias"),
                startup_cost=float(d.get("Startup Cost", 0.0)),
                total_cost=float(d.get("Total Cost", 0.0)),
                plan_rows=int(d.get("Plan Rows", 0)),
                actual_rows=int(d["Actual Rows"]) if "Actual Rows" in d else None,
                actual_time_ms=float(d["Actual Total Time"]) if "Actual Total Time" in d else None,
                actual_loops=int(d["Actual Loops"]) if "Actual Loops" in d else None,
                shared_hit_blocks=int(d["Shared Hit Blocks"]) if "Shared Hit Blocks" in d else None,
                shared_read_blocks=int(d["Shared Read Blocks"]) if "Shared Read Blocks" in d else None,
                sort_method=d.get("Sort Method"),
                sort_space_type=d.get("Sort Space Type"),
                sort_space_used_kb=int(d["Sort Space Used"]) if "Sort Space Used" in d else None,
                children=children,
            )

        root = build_node(plan_dict)
        return root, planning_time, execution_time, total_nodes

    def _parse_text_plan(
        self, text: str
    ) -> Tuple[PlanNode, Optional[float], Optional[float], int]:
        """Simple text EXPLAIN parser fallback."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            raise BadRequestError("Empty execution plan text.")

        first_line = lines[0]
        # Basic node extraction: e.g. "Seq Scan on users  (cost=0.00..35.50 rows=2550 width=8)"
        node_type = "Seq Scan" if "Seq Scan" in first_line else ("Index Scan" if "Index Scan" in first_line else "Query Plan")
        relation = None
        if " on " in first_line:
            parts = first_line.split(" on ")[1].split(" ")
            relation = parts[0]

        root = PlanNode(
            node_type=node_type,
            relation_name=relation,
            total_cost=100.0,
            plan_rows=1000,
            children=[],
        )
        return root, None, None, 1


# Global parser instance
execution_plan_parser = ExecutionPlanParser()
