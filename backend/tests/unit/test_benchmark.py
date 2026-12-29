import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_benchmark_endpoint_structural_comparison() -> None:
    """Test comparing execution metrics between original and optimized queries."""
    payload = {
        "original_query": "SELECT * FROM users u, orders o WHERE u.id = o.user_id AND YEAR(o.created_at) = 2026;",
        "dialect": "postgres",
        "mode": "estimated",
    }
    response = client.post("/api/v1/benchmark", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "compared"
    assert "original_metrics" in data
    assert "optimized_metrics" in data
    assert "improvement" in data
    assert "cost_reduction_percent" in data["improvement"]
    assert "summary" in data["improvement"]


def test_benchmark_endpoint_with_explicit_explain_plans() -> None:
    """Test comparing execution metrics using attached PostgreSQL EXPLAIN payloads."""
    orig_plan = [
        {
            "Plan": {
                "Node Type": "Seq Scan",
                "Relation Name": "orders",
                "Startup Cost": 0.0,
                "Total Cost": 1420.5,
                "Plan Rows": 100000,
            }
        }
    ]
    opt_plan = [
        {
            "Plan": {
                "Node Type": "Index Scan",
                "Relation Name": "orders",
                "Startup Cost": 0.42,
                "Total Cost": 318.7,
                "Plan Rows": 2100,
            }
        }
    ]

    payload = {
        "original_query": "SELECT * FROM orders WHERE created_at >= '2026-01-01';",
        "optimized_query": "SELECT id, user_id FROM orders WHERE created_at >= '2026-01-01';",
        "dialect": "postgres",
        "mode": "estimated",
        "original_plan": orig_plan,
        "optimized_plan": opt_plan,
    }

    response = client.post("/api/v1/benchmark", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["original_metrics"]["total_cost"] == 1420.5
    assert data["original_metrics"]["seq_scans"] == 1
    assert data["optimized_metrics"]["total_cost"] == 318.7
    assert data["optimized_metrics"]["index_scans"] == 1
    assert data["improvement"]["cost_reduction_percent"] > 70.0
    assert data["improvement"]["seq_scan_reduction"] == 1
    assert data["improvement"]["index_scan_gain"] == 1


def test_benchmark_endpoint_malformed_syntax_rejected() -> None:
    """Test that malformed SQL in benchmark endpoint is rejected with HTTP 422."""
    payload = {
        "original_query": "SELECT FROM WHERE;",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/benchmark", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    data = response.json()
    assert data["error"]["code"] == "INVALID_SQL_SYNTAX"


def test_benchmark_endpoint_multi_statement_rejected() -> None:
    """Test that multi-statement SQL in benchmark endpoint is rejected with HTTP 422."""
    payload = {
        "original_query": "SELECT 1; DROP TABLE users;",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/benchmark", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    data = response.json()
    assert data["error"]["code"] == "INVALID_SQL_SYNTAX"

