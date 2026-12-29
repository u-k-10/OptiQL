import pytest
from app.core.exceptions import BadRequestError
from app.models.optimize import SQLDialect
from app.models.plan import PlanAnalysisRequest
from app.services.execution_plan_analyzer import execution_plan_analyzer_service


def test_plan_analysis_seq_scan_detection() -> None:
    """Test detecting large sequential table scan bottleneck."""
    plan_json = [
        {
            "Plan": {
                "Node Type": "Seq Scan",
                "Relation Name": "large_orders",
                "Startup Cost": 0.0,
                "Total Cost": 25000.0,
                "Plan Rows": 500000,
                "Plan Width": 32,
            }
        }
    ]

    req = PlanAnalysisRequest(plan=plan_json, dialect=SQLDialect.POSTGRES)
    res = execution_plan_analyzer_service.analyze(req)

    assert res.total_cost == 25000.0
    assert len(res.bottlenecks) >= 1
    seq_b = [b for b in res.bottlenecks if "Seq Scan" in b.node_type]
    assert len(seq_b) == 1
    assert seq_b[0].severity == "HIGH"
    assert "large_orders" in (seq_b[0].relation or "")


def test_plan_analysis_estimation_error_detection() -> None:
    """Test detecting high estimation error multiplier (stale table statistics)."""
    plan_json = [
        {
            "Plan": {
                "Node Type": "Index Scan",
                "Relation Name": "users",
                "Startup Cost": 0.42,
                "Total Cost": 8.44,
                "Plan Rows": 10,
                "Actual Rows": 5000,
                "Actual Total Time": 12.5,
                "Actual Loops": 1,
            },
            "Planning Time": 0.2,
            "Execution Time": 12.8,
        }
    ]

    req = PlanAnalysisRequest(plan=plan_json, dialect=SQLDialect.POSTGRES)
    res = execution_plan_analyzer_service.analyze(req)

    est_b = [b for b in res.bottlenecks if "estimation discrepancy" in b.description]
    assert len(est_b) == 1
    assert est_b[0].severity in ("CRITICAL", "HIGH", "MEDIUM")
    assert "ANALYZE" in est_b[0].recommendation


def test_plan_analysis_disk_spill_detection() -> None:
    """Test detecting sort operation spilling to disk."""
    plan_json = [
        {
            "Plan": {
                "Node Type": "Sort",
                "Startup Cost": 1500.0,
                "Total Cost": 1700.0,
                "Plan Rows": 50000,
                "Sort Method": "external merge",
                "Sort Space Type": "Disk",
                "Sort Space Used": 16384,
                "Plans": [
                    {
                        "Node Type": "Seq Scan",
                        "Relation Name": "events",
                        "Total Cost": 1000.0,
                        "Plan Rows": 50000,
                    }
                ],
            }
        }
    ]

    req = PlanAnalysisRequest(plan=plan_json, dialect=SQLDialect.POSTGRES)
    res = execution_plan_analyzer_service.analyze(req)

    spill_b = [b for b in res.bottlenecks if "spilled" in b.description]
    assert len(spill_b) == 1
    assert "work_mem" in spill_b[0].recommendation


def test_plan_analysis_clean_index_scan() -> None:
    """Test clean index seek produces zero high severity bottlenecks."""
    plan_json = [
        {
            "Plan": {
                "Node Type": "Index Scan",
                "Relation Name": "users",
                "Index Name": "idx_users_id",
                "Startup Cost": 0.42,
                "Total Cost": 8.44,
                "Plan Rows": 1,
                "Actual Rows": 1,
            }
        }
    ]

    req = PlanAnalysisRequest(plan=plan_json, dialect=SQLDialect.POSTGRES)
    res = execution_plan_analyzer_service.analyze(req)

    high_bottlenecks = [b for b in res.bottlenecks if b.severity in ("HIGH", "CRITICAL")]
    assert len(high_bottlenecks) == 0


def test_plan_analysis_invalid_json_rejected() -> None:
    """Test that malformed JSON plan raises BadRequestError."""
    req = PlanAnalysisRequest(plan="{not a valid json:", dialect=SQLDialect.POSTGRES)
    with pytest.raises(BadRequestError):
        execution_plan_analyzer_service.analyze(req)
