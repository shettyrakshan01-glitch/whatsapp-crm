import io

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.database import AsyncSessionLocal, Base, engine
from app.core.seed import run_seed
from app.main import app


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def client():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as db:
        await run_seed(db)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def _login(client: AsyncClient, portal: str, email: str, password: str) -> str:
    res = await client.post(
        f"/api/v1/auth/{portal}/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.mark.asyncio
async def test_auto_dialer_queue_skip_and_disposition_gate(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    h = {"Authorization": f"Bearer {agent_tok}"}

    csv_bytes = b"Name,Phone\nQueue Lead 1,9844444441\nQueue Lead 2,9844444442\nQueue Lead 3,9844444443\n"
    create_res = await client.post(
        "/api/v1/auto-dialer/lists",
        headers=h,
        data={
            "name": "CSV Dialer Batch",
            "mode": "PROGRESSIVE",
            "countdown_sec": "5",
            "auto_start": "true",
        },
        files={"file": ("dialer.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert create_res.status_code == 200, create_res.text
    list_id = create_res.json()["id"]
    assert create_res.json()["total_count"] == 3
    assert create_res.json()["mode"] == "PROGRESSIVE"
    assert create_res.json()["countdown_sec"] == 5
    assert create_res.json()["status"] == "ACTIVE"

    lists_meta = (await client.get("/api/v1/auto-dialer/lists", headers=h)).json()
    assert len(lists_meta["stages"]) >= 1

    # Dial #1
    d1 = await client.post(f"/api/v1/auto-dialer/lists/{list_id}/next", headers=h)
    assert d1.status_code == 200
    call_id = d1.json()["call_id"]

    # Hangup #1 without disposition -> /next must block with 409
    await client.post(f"/api/v1/telephony/calls/{call_id}/hangup?duration_sec=22", headers=h)
    blocked = await client.post(f"/api/v1/auto-dialer/lists/{list_id}/next", headers=h)
    assert blocked.status_code == 409

    # Submit disposition -> unlocks queue
    await client.post(
        f"/api/v1/telephony/calls/{call_id}/disposition",
        headers=h,
        json={"disposition_code": "INTERESTED", "note": "Good"},
    )

    # Skip #2 and dial #3
    q_data = (await client.get(f"/api/v1/auto-dialer/lists/{list_id}", headers=h)).json()
    item2 = next(i for i in q_data["items"] if i["position"] == 2)
    skip_res = await client.post(f"/api/v1/auto-dialer/items/{item2['id']}/skip", headers=h)
    assert skip_res.status_code == 200

    d3 = await client.post(f"/api/v1/auto-dialer/lists/{list_id}/next", headers=h)
    assert d3.status_code == 200
    assert d3.json()["lead_name"] == "Queue Lead 3"

    # Clean up pending disposition on d3
    call3 = d3.json()["call_id"]
    await client.post(f"/api/v1/telephony/calls/{call3}/hangup?duration_sec=15", headers=h)
    await client.post(
        f"/api/v1/telephony/calls/{call3}/disposition",
        headers=h,
        json={"disposition_code": "CALLBACK"},
    )


@pytest.mark.asyncio
async def test_dashboards_productivity_whatsapp_analytics_and_exports(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")

    # Toggle presence for productivity log
    await client.post(
        "/api/v1/employees/me/presence",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"presence": "ON_BREAK"},
    )
    await client.post(
        "/api/v1/employees/me/presence",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"presence": "AVAILABLE"},
    )

    ag_dash = (
        await client.get(
            "/api/v1/analytics/agent-dashboard?range=7d",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()
    assert len(ag_dash["weekly_chart"]) == 7
    assert ag_dash["target"]["daily_target"] == 60

    ad_dash = (
        await client.get(
            "/api/v1/analytics/admin-dashboard?range=7d",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()
    assert ad_dash["cards"]["total_calls"] >= 7
    assert "unassigned_leads" in ad_dash["cards"]
    assert len(ad_dash["live_agents"]) >= 3
    assert len(ad_dash["leaderboard"]) >= 2
    assert len(ad_dash["agent_lead_allocation"]) >= 3
    assert "assigned_leads" in ad_dash["agent_lead_allocation"][0]
    assert "pending_leads" in ad_dash["agent_lead_allocation"][0]

    wa_ana = (
        await client.get(
            "/api/v1/analytics/whatsapp?range=7d",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()
    assert wa_ana["summary"]["sent"] >= 1
    assert wa_ana["summary"]["replies"] >= 1

    rep = (
        await client.get(
            "/api/v1/analytics/reports",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()
    assert len(rep["items"]) >= 3

    for fmt in ("csv", "xlsx", "pdf"):
        exp = await client.get(
            f"/api/v1/analytics/reports/export?format={fmt}",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert exp.status_code == 200
        assert len(exp.content) > 50
