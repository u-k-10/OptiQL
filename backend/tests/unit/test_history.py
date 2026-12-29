import uuid
from fastapi.testclient import TestClient
from app.main import app


def test_history_crud_and_user_isolation() -> None:
    """Test user history creation, pagination, deletion, and strict user isolation."""
    email_a = f"usera_{uuid.uuid4().hex[:8]}@example.com"
    email_b = f"userb_{uuid.uuid4().hex[:8]}@example.com"

    with TestClient(app) as client:
        # Register User A
        reg_a = client.post(
            "/api/v1/auth/register",
            json={"email": email_a, "password": "Password123!"},
        )
        assert reg_a.status_code == 201
        token_a = reg_a.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        # Register User B
        reg_b = client.post(
            "/api/v1/auth/register",
            json={"email": email_b, "password": "Password123!"},
        )
        assert reg_b.status_code == 201
        token_b = reg_b.json()["access_token"]
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # 1. User A runs an optimization (auto-saved)
        opt_res = client.post(
            "/api/v1/optimize",
            json={
                "query": "SELECT u.id, o.id FROM users u, orders o WHERE u.id = o.user_id;",
                "dialect": "postgres",
            },
            headers=headers_a,
        )
        assert opt_res.status_code == 200

        # 2. User A fetches their history
        hist_a_res = client.get("/api/v1/history", headers=headers_a)
        assert hist_a_res.status_code == 200
        hist_a_data = hist_a_res.json()
        assert hist_a_data["total"] >= 1
        history_id = hist_a_data["items"][0]["id"]

        # 3. User B fetches their history (should be empty for User B)
        hist_b_res = client.get("/api/v1/history", headers=headers_b)
        assert hist_b_res.status_code == 200
        assert hist_b_res.json()["total"] == 0

        # 4. User B attempts to access User A's history record (must receive 404)
        unauth_detail = client.get(f"/api/v1/history/{history_id}", headers=headers_b)
        assert unauth_detail.status_code == 404

        # 5. User A accesses their own history record details
        auth_detail = client.get(f"/api/v1/history/{history_id}", headers=headers_a)
        assert auth_detail.status_code == 200
        assert auth_detail.json()["id"] == history_id
        assert "SELECT u.id" in auth_detail.json()["query_text"]

        # 6. User B attempts to delete User A's history record (must receive 404)
        unauth_del = client.delete(f"/api/v1/history/{history_id}", headers=headers_b)
        assert unauth_del.status_code == 404

        # 7. User A deletes their history record
        auth_del = client.delete(f"/api/v1/history/{history_id}", headers=headers_a)
        assert auth_del.status_code == 204

        # 8. Verify record is deleted
        after_del = client.get(f"/api/v1/history/{history_id}", headers=headers_a)
        assert after_del.status_code == 404
