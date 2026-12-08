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
async def test_call_qa_gated_by_plan(client: AsyncClient):
    # Apex Health (Enterprise: call_qa_ai=True) -> QA analyze succeeds
    apex_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    calls = (
        await client.get("/api/v1/calls", headers={"Authorization": f"Bearer {apex_tok}"})
    ).json()
    assert calls["qa_module_enabled"] is True
    call_id = calls["items"][0]["id"]

    qa_res = await client.post(
        f"/api/v1/calls/{call_id}/qa/analyze",
        headers={"Authorization": f"Bearer {apex_tok}"},
    )
    assert qa_res.status_code == 200
    assert qa_res.json()["overall_score"] >= 50
    assert len(qa_res.json()["transcript"]) >= 2

    # BrightEdu (Growth: call_qa_ai=False) -> QA endpoint returns 403
    bright_tok = await _login(client, "admin", "admin@brightedu.com", "Admin@123")
    b_calls = (
        await client.get("/api/v1/calls", headers={"Authorization": f"Bearer {bright_tok}"})
    ).json()
    assert b_calls["qa_module_enabled"] is False
    denied = await client.post(
        f"/api/v1/calls/{call_id}/qa/analyze",
        headers={"Authorization": f"Bearer {bright_tok}"},
    )
    assert denied.status_code == 403


@pytest.mark.asyncio
async def test_superadmin_plans_companies_policy_and_retention(client: AsyncClient):
    # Regular admin cannot access superadmin endpoints
    apex_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    forb = await client.get(
        "/api/v1/superadmin/overview",
        headers={"Authorization": f"Bearer {apex_tok}"},
    )
    assert forb.status_code == 403

    sa_tok = await _login(client, "superadmin", "superadmin@pulsedesk.com", "SuperAdmin@123")
    sa_h = {"Authorization": f"Bearer {sa_tok}"}

    ov = (await client.get("/api/v1/superadmin/overview", headers=sa_h)).json()
    assert ov["total_companies"] >= 2

    # Create a VIRTUAL_ONLY plan
    plan_res = await client.post(
        "/api/v1/superadmin/plans",
        headers=sa_h,
        json={
            "name": "Virtual Pro",
            "max_users": 15,
            "max_leads": 40000,
            "calling_mode_policy": "VIRTUAL_ONLY",
            "enabled_modules": {
                "leads": True,
                "followups": True,
                "bulk_import": True,
                "telecalling": True,
                "whatsapp": True,
                "auto_dialer": True,
                "call_qa_ai": True,
            },
            "price_monthly": 4999,
        },
    )
    assert plan_res.status_code == 200
    v_plan_id = plan_res.json()["id"]

    # Onboard new client company under Virtual Pro plan
    comp_res = await client.post(
        "/api/v1/superadmin/companies",
        headers=sa_h,
        json={
            "name": "SolarGrid Energy",
            "slug": "solargrid",
            "plan_id": v_plan_id,
            "calling_mode": "SIM",  # Should be forced to VIRTUAL by VIRTUAL_ONLY policy
            "admin_name": "Riya Singh",
            "admin_email": "admin@solargrid.com",
            "admin_password": "Solar@123",
        },
    )
    assert comp_res.status_code == 200
    comp_id = comp_res.json()["id"]

    solar_tok = await _login(client, "admin", "admin@solargrid.com", "Solar@123")
    # Switching to SIM must be blocked by plan calling_mode_policy
    mode_err = await client.patch(
        "/api/v1/telephony/settings",
        headers={"Authorization": f"Bearer {solar_tok}"},
        json={"calling_mode": "SIM"},
    )
    assert mode_err.status_code == 403

    # Suspend company -> blocks access
    await client.patch(
        f"/api/v1/superadmin/companies/{comp_id}",
        headers=sa_h,
        json={"status": "SUSPENDED"},
    )
    blocked_login = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": "admin@solargrid.com", "password": "Solar@123"},
    )
    assert blocked_login.status_code == 403

    # Recording retention purge endpoint
    purge = await client.post("/api/v1/superadmin/maintenance/purge-expired-recordings", headers=sa_h)
    assert purge.status_code == 200
