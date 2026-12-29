import uuid
from fastapi.testclient import TestClient
from app.main import app


def test_auth_register_and_login_flow() -> None:
    """Test full registration, login, and profile retrieval lifecycle."""
    unique_email = f"user_{uuid.uuid4().hex[:8]}@example.com"

    with TestClient(app) as client:
        # 1. Register new user
        reg_payload = {
            "email": unique_email,
            "password": "StrongPassword123!",
        }
        reg_res = client.post("/api/v1/auth/register", json=reg_payload)
        assert reg_res.status_code == 201
        reg_data = reg_res.json()
        assert "access_token" in reg_data
        assert reg_data["user"]["email"] == unique_email
        token = reg_data["access_token"]

        # 2. Duplicate registration should fail
        dup_res = client.post("/api/v1/auth/register", json=reg_payload)
        assert dup_res.status_code == 400
        assert "already exists" in dup_res.json()["error"]["message"]

        # 3. Login with correct password
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": "StrongPassword123!"},
        )
        assert login_res.status_code == 200
        assert "access_token" in login_res.json()

        # 4. Login with invalid password
        bad_login_res = client.post(
            "/api/v1/auth/login",
            json={"email": unique_email, "password": "WrongPassword!"},
        )
        assert bad_login_res.status_code == 401

        # 5. Fetch profile with valid token
        me_res = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["email"] == unique_email

        # 6. Fetch profile with invalid token
        bad_me_res = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid.token.payload"},
        )
        assert bad_me_res.status_code == 401


def test_auth_expired_and_wrong_secret_tokens() -> None:
    """Test that expired tokens and tokens signed with wrong secret are rejected with 401."""
    import datetime
    import jwt

    with TestClient(app) as client:
        # 1. Expired token
        expired_payload = {
            "sub": "user@example.com",
            "user_id": 1,
            "exp": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1),
        }
        expired_token = jwt.encode(
            expired_payload,
            "test-secret-key-at-least-32-chars-long",
            algorithm="HS256",
        )
        res1 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert res1.status_code == 401

        # 2. Wrong secret token
        valid_payload = {
            "sub": "user@example.com",
            "user_id": 1,
            "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1),
        }
        wrong_secret_token = jwt.encode(
            valid_payload,
            "wrong-secret-key-at-least-32-characters-123456",
            algorithm="HS256",
        )
        res2 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {wrong_secret_token}"})
        assert res2.status_code == 401

