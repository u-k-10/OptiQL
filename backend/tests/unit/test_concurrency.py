import asyncio
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_concurrent_optimizations_and_benchmarks() -> None:
    """Verify system handles concurrent optimization and benchmark requests without race conditions or shared state contamination."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Generate distinct queries
        queries = [
            f"SELECT u.id, o.total_amount FROM users u, orders o WHERE u.id = o.user_id AND o.total_amount > {i * 100};"
            for i in range(15)
        ]

        async def run_optimize(query: str):
            res = await client.post(
                "/api/v1/optimize",
                json={"query": query, "dialect": "postgres"},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["status"] == "optimized"
            assert "INNER JOIN orders" in data["optimized_query"]
            return data

        async def run_benchmark(query: str):
            res = await client.post(
                "/api/v1/benchmark",
                json={"original_query": query, "dialect": "postgres", "mode": "estimated"},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["status"] == "compared"
            return data

        # Fire 30 concurrent tasks
        opt_tasks = [run_optimize(q) for q in queries]
        bench_tasks = [run_benchmark(q) for q in queries]

        results = await asyncio.gather(*(opt_tasks + bench_tasks))
        assert len(results) == 30


@pytest.mark.asyncio
async def test_concurrent_user_registrations_and_history() -> None:
    """Verify concurrent user registrations and history writes do not cross-contaminate user sessions."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        user_ids = [uuid.uuid4().hex[:8] for _ in range(5)]

        async def user_flow(uid: str):
            email = f"concurrent_user_{uid}@example.com"
            # 1. Register
            reg_res = await client.post(
                "/api/v1/auth/register",
                json={"email": email, "password": "SecurePassword123!"},
            )
            assert reg_res.status_code == 201
            token = reg_res.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 2. Optimize query to generate history
            opt_res = await client.post(
                "/api/v1/optimize",
                json={
                    "query": f"SELECT id FROM users WHERE status = '{uid}' AND TRUE;",
                    "dialect": "postgres",
                },
                headers=headers,
            )
            assert opt_res.status_code == 200

            # 3. Read history
            hist_res = await client.get("/api/v1/history", headers=headers)
            assert hist_res.status_code == 200
            hist_data = hist_res.json()
            assert hist_data["total"] == 1
            assert uid in hist_data["items"][0]["query_text"]

        await asyncio.gather(*[user_flow(uid) for uid in user_ids])
