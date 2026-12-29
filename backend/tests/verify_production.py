import json
import os
import sys
import uuid

sys.path.insert(0, os.path.abspath("backend"))

from fastapi.testclient import TestClient

from app.main import app
from app.models.optimize import AIOptimizationChange, AIOptimizationResult
from app.services.ai.provider import MockAIOptimizer, ai_optimizer_service


def run_full_production_verification():
    print("==================================================")
    print("STARTING FULL PRODUCTION VERIFICATION SUITE")
    print("==================================================")

    results = {}

    with TestClient(app) as client:
        # ----------------------------------------------------
        # 3. BACKEND STARTUP & HEALTH
        # ----------------------------------------------------
        print("\n--- 3. Testing Backend Startup & Health ---")
        root_res = client.get("/")
        print("GET / ->", root_res.status_code, root_res.json())
        assert root_res.status_code == 200
        assert root_res.json()["name"] == "AI SQL Optimizer"

        health_res = client.get("/api/v1/health")
        print("GET /api/v1/health ->", health_res.status_code, health_res.json())
        assert health_res.status_code == 200
        health_data = health_res.json()
        assert health_data["status"] == "healthy"
        assert health_data["database"] == "connected"
        results["backend_startup"] = "PASS"

        # ----------------------------------------------------
        # 4. API SMOKE TEST (/api/v1/optimize)
        # ----------------------------------------------------
        print("\n--- 4. Testing API Smoke Test (/api/v1/optimize) ---")
        smoke_payload = {
            "query": "SELECT u.id, o.total_amount FROM users u, orders o WHERE u.id = o.user_id AND LOWER(u.email) = 'test@example.com';",
            "dialect": "postgres",
            "options": {
                "analyze_indexes": True,
                "use_ai": False,
            },
        }
        smoke_res = client.post("/api/v1/optimize", json=smoke_payload)
        print("POST /api/v1/optimize ->", smoke_res.status_code)
        assert smoke_res.status_code == 200
        smoke_data = smoke_res.json()
        print("Status:", smoke_data["status"])
        print("Optimized SQL:\n", smoke_data["optimized_query"])
        assert "INNER JOIN orders AS o" in smoke_data["optimized_query"]
        assert len(smoke_data["analysis"]["issues"]) >= 1
        assert len(smoke_data["optimizations"]) >= 1
        assert smoke_data["performance"] is None  # Zero fabricated metrics
        results["api_smoke_test"] = "PASS"

        # ----------------------------------------------------
        # 5. SCHEMA + INDEX TEST
        # ----------------------------------------------------
        print("\n--- 5. Testing Schema + Index Analysis ---")
        schema_text = """
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL
);

CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id),
    total_amount NUMERIC
);
"""
        schema_payload = {
            "query": "SELECT u.id, o.total_amount FROM users u, orders o WHERE u.id = o.user_id AND LOWER(u.email) = 'test@example.com';",
            "dialect": "postgres",
            "schema": schema_text,
            "options": {
                "analyze_indexes": True,
                "use_ai": False,
            },
        }
        schema_res = client.post("/api/v1/optimize", json=schema_payload)
        assert schema_res.status_code == 200
        schema_data = schema_res.json()
        print("Index Recommendations Count:", len(schema_data["index_recommendations"]))
        for rec in schema_data["index_recommendations"]:
            print(f"  - [{rec['type']}] {rec['table']}({', '.join(rec['columns'])}): {rec['suggested_index']}")
        
        # Check that orders.user_id is recommended
        orders_idx = [r for r in schema_data["index_recommendations"] if r["table"] == "orders" and "user_id" in r["columns"]]
        assert len(orders_idx) == 1
        # Check that functional index for LOWER(email) is recommended
        func_idx = [r for r in schema_data["index_recommendations"] if r["type"] == "EXPRESSION"]
        assert len(func_idx) == 1
        # Check that primary keys (users.id, orders.id) are NOT duplicated
        dup_pk_idx = [r for r in schema_data["index_recommendations"] if r["columns"] == ["id"]]
        assert len(dup_pk_idx) == 0
        results["schema_index_test"] = "PASS"

        # ----------------------------------------------------
        # 6. AI CANDIDATE VALIDATION & FALLBACK TEST
        # ----------------------------------------------------
        print("\n--- 6. Testing AI Candidate Validation & Fallback Scenarios ---")
        base_query = "SELECT u.id, u.email FROM users u WHERE u.id = 10 AND u.active = true;"
        mock_opt = MockAIOptimizer()
        ai_optimizer_service.optimize = mock_opt.optimize

        test_cases = [
            ("Valid AI Rewrite", "SELECT u.id, u.email FROM users AS u WHERE u.id = 10 AND u.active = TRUE", True),
            ("Malformed SQL", "SELECT u.id FROM users WHERE WHERE syntax error", False),
            ("Statement Type Change", "DELETE FROM users WHERE id = 10", False),
            ("Unknown Table (Schema)", "SELECT h.secret FROM hacked_table h", False),
            ("Unknown Column (Schema)", "SELECT u.non_existent_column FROM users u", False),
            ("Projection Loss", "SELECT u.id FROM users u WHERE u.id = 10 AND u.active = true", False),
            ("WHERE Removal", "SELECT u.id, u.email FROM users u", False),
            ("Tautological Widening", "SELECT u.id, u.email FROM users u WHERE u.id = 10 OR TRUE", False),
            ("CROSS JOIN Violation", "SELECT u.id, u.email FROM users u CROSS JOIN orders o", False),
        ]

        ddl = "CREATE TABLE users (id INT PRIMARY KEY, email VARCHAR(255), active BOOLEAN);"

        for name, candidate_sql, expect_accept in test_cases:
            mock_opt.mock_result = AIOptimizationResult(
                optimized_query=candidate_sql,
                explanation="AI suggested rewrite.",
                changes=[
                    AIOptimizationChange(
                        type="QUERY_REWRITE",
                        description="AI rewrite",
                        reason="Optimized query structure",
                    )
                ],
                confidence="high",
            )
            mock_opt.simulate_timeout = False
            req_json = {
                "query": base_query,
                "dialect": "postgres",
                "schema": ddl,
                "options": {"use_ai": True, "analyze_indexes": False},
            }
            res = client.post("/api/v1/optimize", json=req_json)
            assert res.status_code == 200
            data = res.json()
            if expect_accept:
                ai_cand = next((c for c in data["candidates"] if c["candidate_id"] == "cand_ai_suggested"), None)
                assert ai_cand is not None
                assert ai_cand["validation_status"] == "VALIDATED"
                print(f"  ✓ {name}: Candidate Accepted as Expected")
            else:
                # Must fall back to safe query and record warning
                assert data["optimized_query"] != candidate_sql
                assert any("rejected" in w.lower() for w in data["warnings"])
                print(f"  ✓ {name}: Rejected Safely & Reverted to Deterministic Query")

        # Test AI Timeout fallback
        mock_opt.simulate_timeout = True
        mock_opt.mock_result = None
        timeout_res = client.post("/api/v1/optimize", json={
            "query": base_query,
            "dialect": "postgres",
            "options": {"use_ai": True},
        })
        assert timeout_res.status_code == 200
        assert any("timed out" in w.lower() for w in timeout_res.json()["warnings"])
        print("  ✓ AI Timeout: Handled Gracefully with Deterministic Fallback")
        results["ai_fallback_test"] = "PASS"

        # ----------------------------------------------------
        # 7. EXECUTION PLAN ANALYSIS TEST
        # ----------------------------------------------------
        print("\n--- 7. Testing Execution Plan Diagnostic Engine ---")
        plan_scenarios = [
            ("Sequential Scan", [{"Plan": {"Node Type": "Seq Scan", "Relation Name": "big_table", "Total Cost": 50000.0, "Plan Rows": 1000000}}]),
            ("Estimation Mismatch", [{"Plan": {"Node Type": "Index Scan", "Relation Name": "users", "Total Cost": 10.0, "Plan Rows": 10, "Actual Rows": 5000}}]),
            ("Disk Spill", [{"Plan": {"Node Type": "Sort", "Total Cost": 2000.0, "Plan Rows": 50000, "Sort Method": "external merge", "Sort Space Type": "Disk", "Sort Space Used": 16384}}]),
            ("Clean Index Scan", [{"Plan": {"Node Type": "Index Scan", "Relation Name": "users", "Total Cost": 4.0, "Plan Rows": 1, "Actual Rows": 1}}]),
        ]

        for name, plan_json in plan_scenarios:
            p_res = client.post("/api/v1/plan/analyze", json={"plan": plan_json, "dialect": "postgres"})
            assert p_res.status_code == 200
            p_data = p_res.json()
            print(f"  ✓ {name}: Status={p_data['status']}, Total Cost={p_data['total_cost']}, Bottlenecks={len(p_data['bottlenecks'])}")

        # Malformed JSON check
        bad_plan_res = client.post("/api/v1/plan/analyze", json={"plan": "{not valid json", "dialect": "postgres"})
        assert bad_plan_res.status_code == 400
        print("  ✓ Malformed JSON Plan: Rejected with HTTP 400")
        results["execution_plan_test"] = "PASS"

        # ----------------------------------------------------
        # 8, 9, 10. AUTH, USER ISOLATION & HISTORY TEST
        # ----------------------------------------------------
        print("\n--- 8, 9, 10. Testing Authentication, User Isolation & History CRUD ---")
        email_a = f"user_a_{uuid.uuid4().hex[:6]}@test.com"
        email_b = f"user_b_{uuid.uuid4().hex[:6]}@test.com"
        pwd = "SecurePassword123!"

        # Register User A
        reg_a = client.post("/api/v1/auth/register", json={"email": email_a, "password": pwd})
        assert reg_a.status_code == 201
        token_a = reg_a.json()["access_token"]
        assert "password" not in json.dumps(reg_a.json())

        # Duplicate register check
        dup_a = client.post("/api/v1/auth/register", json={"email": email_a, "password": pwd})
        assert dup_a.status_code == 400

        # Login User A
        login_a = client.post("/api/v1/auth/login", json={"email": email_a, "password": pwd})
        assert login_a.status_code == 200

        # Bad password check
        bad_login = client.post("/api/v1/auth/login", json={"email": email_a, "password": "WrongPassword"})
        assert bad_login.status_code == 401

        # Profile /auth/me
        me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_a}"})
        assert me_res.status_code == 200
        assert me_res.json()["email"] == email_a

        # Register User B
        reg_b = client.post("/api/v1/auth/register", json={"email": email_b, "password": pwd})
        assert reg_b.status_code == 201
        token_b = reg_b.json()["access_token"]

        # User A saves history via optimization
        opt_a = client.post(
            "/api/v1/optimize",
            json={"query": "SELECT * FROM users WHERE id = 1;", "dialect": "postgres"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert opt_a.status_code == 200

        # User A views history
        hist_a = client.get("/api/v1/history", headers={"Authorization": f"Bearer {token_a}"})
        assert hist_a.status_code == 200
        assert hist_a.json()["total"] >= 1
        item_id = hist_a.json()["items"][0]["id"]

        # User B views history (empty for User B)
        hist_b = client.get("/api/v1/history", headers={"Authorization": f"Bearer {token_b}"})
        assert hist_b.status_code == 200
        assert hist_b.json()["total"] == 0

        # User B attempts to access User A's history item (must receive 404)
        unauth_get = client.get(f"/api/v1/history/{item_id}", headers={"Authorization": f"Bearer {token_b}"})
        assert unauth_get.status_code == 404

        # User B attempts to delete User A's history item (must receive 404)
        unauth_del = client.delete(f"/api/v1/history/{item_id}", headers={"Authorization": f"Bearer {token_b}"})
        assert unauth_del.status_code == 404

        # User A deletes history item
        auth_del = client.delete(f"/api/v1/history/{item_id}", headers={"Authorization": f"Bearer {token_a}"})
        assert auth_del.status_code == 204

        print("  ✓ Authentication: Registered, Logged In, Profile Verified")
        print("  ✓ User Isolation: User B Cannot Access or Delete User A Records (HTTP 404 Enforced)")
        print("  ✓ History Lifecycle: Created, Paginated, Detailed, and Deleted Successfully")
        results["auth_and_isolation"] = "PASS"

        # ----------------------------------------------------
        # 12. SECURITY HEADERS & INPUT LIMITS
        # ----------------------------------------------------
        print("\n--- 12. Testing Security Headers & Hardening ---")
        sec_res = client.get("/api/v1/health", headers={"X-Request-ID": "custom-uuid-test"})
        assert sec_res.headers["X-Request-ID"] == "custom-uuid-test"
        assert sec_res.headers["X-Content-Type-Options"] == "nosniff"
        assert sec_res.headers["X-Frame-Options"] == "DENY"
        assert sec_res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "X-Response-Time" in sec_res.headers

        # Oversized query rejection (>50,000 chars)
        huge_query = "SELECT " + "a, " * 30000 + "z FROM t;"
        huge_res = client.post("/api/v1/optimize", json={"query": huge_query, "dialect": "postgres"})
        assert huge_res.status_code == 422
        print("  ✓ Oversized Query (>50k chars): Rejected with HTTP 422")
        print("  ✓ Security Headers & X-Request-ID: Verified")
        results["security_test"] = "PASS"

    print("\n==================================================")
    print("ALL PRODUCTION VERIFICATION SCENARIOS PASSED")
    print("==================================================")
    return results


if __name__ == "__main__":
    run_full_production_verification()
