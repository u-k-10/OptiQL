from unittest.mock import patch
from fastapi import status
from fastapi.testclient import TestClient
from app.core.config import settings
from app.models.optimize import (
    AIOptimizationChange,
    AIOptimizationResult,
)


def test_optimize_valid_query(client: TestClient) -> None:
    """Test valid PostgreSQL query submission returns 200, status analyzed, and AST structure."""
    payload = {
        "query": "SELECT id, name FROM users WHERE active = true;",
        "dialect": "postgres",
        "options": {
            "analyze_indexes": False,
            "use_ai": False,
        },
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "analyzed"
    assert data["original_query"] == "SELECT id, name FROM users WHERE active = true;"
    assert data["dialect"] == "postgres"
    assert data["optimized_query"] is None
    assert data["analysis"] is not None
    assert data["analysis"]["structure"]["query_type"] == "SELECT"
    assert data["analysis"]["structure"]["tables"] == ["users"]
    assert "id" in data["analysis"]["structure"]["columns"]
    assert "name" in data["analysis"]["structure"]["columns"]
    assert "active" in data["analysis"]["structure"]["columns"]
    assert data["analysis"]["structure"]["has_where"] is True
    assert data["analysis"]["formatted_query"] is not None
    assert data["optimizations"] == []
    assert data["index_recommendations"] == []
    assert "message" in data


def test_optimize_deterministic_join_rewrite(client: TestClient) -> None:
    """Test that implicit comma join with WHERE predicate is deterministically rewritten."""
    payload = {
        "query": "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id AND u.active = true;",
        "dialect": "postgres",
        "options": {
            "analyze_indexes": False,
            "use_ai": False,
        },
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "optimized"
    assert data["optimized_query"] is not None
    assert "INNER JOIN orders" in data["optimized_query"]
    assert "ON u.id = o.user_id" in data["optimized_query"]
    assert len(data["optimizations"]) == 1
    assert data["optimizations"][0]["rule_id"] == "IMPLICIT_JOIN_TO_EXPLICIT_JOIN"


def test_optimize_query_detects_issues(client: TestClient) -> None:
    """Test that queries with SELECT * and function predicates return detected issues."""
    payload = {
        "query": "SELECT * FROM users WHERE LOWER(email) = 'test@example.com';",
        "dialect": "postgres",
        "options": {
            "analyze_indexes": False,
            "use_ai": False,
        },
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["status"] == "analyzed"
    issues = data["analysis"]["issues"]
    issue_types = [i["type"] for i in issues]
    assert "SELECT_STAR" in issue_types
    assert "FUNCTION_ON_FILTER_COLUMN" in issue_types


def test_optimize_schema_and_index_recommendation(client: TestClient) -> None:
    """Test full schema parsing and index recommendation through API."""
    payload = {
        "query": "SELECT id, email FROM users WHERE email = 'test@example.com';",
        "dialect": "postgres",
        "schema": "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255));",
        "options": {
            "analyze_indexes": True,
            "use_ai": False,
        },
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert len(data["index_recommendations"]) == 1
    rec = data["index_recommendations"][0]
    assert rec["table"] == "users"
    assert rec["columns"] == ["email"]
    assert rec["type"] == "BTREE"


def test_optimize_with_mocked_ai_rewrite(client: TestClient) -> None:
    """Test AI integration when AI suggests a candidate rewrite.

    With the carve-out removed and runtime execution-equivalence wired in, the
    AI projection-narrowing rewrite (`SELECT *` -> `SELECT id, name`) is
    REJECTED: it changes the result schema (3 output columns -> 2). The system
    fails closed — the deterministic baseline is retained, the rejection is
    surfaced as a warning, and the AI explanation is still returned.
    """
    canned_ai_result = AIOptimizationResult(
        optimized_query="SELECT id, name FROM users WHERE active = TRUE;",
        explanation="Eliminated wildcard projection and selected application columns.",
        changes=[
            AIOptimizationChange(
                type="QUERY_REWRITE",
                description="Replaced wildcard with specific columns.",
                reason="Reduces payload overhead.",
            )
        ],
        confidence="medium",
    )

    payload = {
        "query": "SELECT * FROM users WHERE active = true;",
        "dialect": "postgres",
        "schema": "CREATE TABLE users (id INT PRIMARY KEY, name VARCHAR(100), active BOOLEAN);",
        "options": {
            "analyze_indexes": False,
            "use_ai": True,
        },
    }

    with patch("app.api.v1.endpoints.optimize.ai_optimizer_service.optimize", return_value=canned_ai_result):
        response = client.post("/api/v1/optimize", json=payload)

    assert response.status_code == status.HTTP_200_OK
    data = response.json()

    # Fail-closed: projection-changing AI rewrite rejected, baseline retained.
    assert data["status"] == "analyzed"
    assert data["optimized_query"] is None
    assert data["selected_candidate_id"] == "cand_baseline"

    ai_candidates = [c for c in data["candidates"] if c["candidate_type"] == "AI_SUGGESTED"]
    assert len(ai_candidates) == 1
    assert ai_candidates[0]["validation_status"] == "REJECTED"
    assert "execution-equivalence" in (ai_candidates[0]["validation_reason"] or "")
    assert any("AI suggested rewrite was rejected" in w for w in data["warnings"])

    # AI explanation is still surfaced (advisory only).
    assert data["ai_explanation"] is not None



def test_optimize_with_rejected_ai_rewrite_fallback(client: TestClient) -> None:
    """Test that invalid AI candidate SQL is rejected and falls back safely to original/deterministic query."""
    canned_ai_result = AIOptimizationResult(
        optimized_query="SELECT nonexistent_column FROM users;",
        explanation="Attempted rewrite with non-existent column.",
        changes=[],
        confidence="low",
    )

    payload = {
        "query": "SELECT id FROM users;",
        "dialect": "postgres",
        "schema": "CREATE TABLE users (id INT PRIMARY KEY);",
        "options": {
            "analyze_indexes": False,
            "use_ai": True,
        },
    }

    with patch("app.api.v1.endpoints.optimize.ai_optimizer_service.optimize", return_value=canned_ai_result):
        response = client.post("/api/v1/optimize", json=payload)

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "analyzed"
    assert data["optimized_query"] is None
    assert any("AI suggested rewrite was rejected" in w for w in data["warnings"])


def test_optimize_query_whitespace_trimming(client: TestClient) -> None:
    """Test that valid queries with surrounding whitespace are accepted and cleanly trimmed."""
    payload = {
        "query": "   SELECT 1;   \n\t",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_200_OK

    data = response.json()
    assert data["original_query"] == "SELECT 1;"
    assert data["status"] == "analyzed"


def test_optimize_empty_query_rejected(client: TestClient) -> None:
    """Test that empty string query is rejected with 422."""
    payload = {
        "query": "",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_whitespace_only_query_rejected(client: TestClient) -> None:
    """Test that whitespace-only query is rejected with 422."""
    payload = {
        "query": "    \n\t   ",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_missing_query_field_rejected(client: TestClient) -> None:
    """Test that payload missing 'query' field is rejected with 422."""
    payload = {
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_unsupported_dialect_rejected(client: TestClient) -> None:
    """Test that unsupported SQL dialect (e.g. oracle) is rejected with 422."""
    payload = {
        "query": "SELECT 1 FROM DUAL;",
        "dialect": "oracle",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_invalid_option_types_rejected(client: TestClient) -> None:
    """Test that non-boolean option values are rejected with 422."""
    payload = {
        "query": "SELECT 1;",
        "options": {
            "use_ai": "yes",  # Invalid type (expects boolean)
        },
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_extra_fields_forbidden(client: TestClient) -> None:
    """Test that unexpected extra fields in request payload are rejected with 422."""
    payload = {
        "query": "SELECT 1;",
        "unexpected_extra_field": "disallowed",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_excessive_query_length_rejected(client: TestClient) -> None:
    """Test that queries exceeding MAX_QUERY_LENGTH are rejected with 422."""
    huge_query = "SELECT " + ("a" * (settings.MAX_QUERY_LENGTH + 10))
    payload = {
        "query": huge_query,
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_excessive_schema_length_rejected(client: TestClient) -> None:
    """Test that schemas exceeding MAX_SCHEMA_LENGTH are rejected with 422."""
    huge_schema = "CREATE TABLE test (" + ("col INT, " * (settings.MAX_SCHEMA_LENGTH // 5)) + "id INT);"
    payload = {
        "query": "SELECT 1;",
        "schema": huge_schema,
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"


def test_optimize_malformed_syntax_error(client: TestClient) -> None:
    """Test that malformed SQL syntax returns structured 422 error."""
    payload = {
        "query": "SELECT FROM WHERE;",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "INVALID_SQL_SYNTAX"
    assert "Invalid SQL syntax" in data["error"]["message"]


def test_optimize_multi_statement_error(client: TestClient) -> None:
    """Test that multi-statement SQL returns structured 422 error."""
    payload = {
        "query": "SELECT 1; SELECT 2;",
        "dialect": "postgres",
    }
    response = client.post("/api/v1/optimize", json=payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    data = response.json()
    assert "error" in data
    assert data["error"]["code"] == "INVALID_SQL_SYNTAX"
    assert "Multiple SQL statements detected" in data["error"]["message"]
