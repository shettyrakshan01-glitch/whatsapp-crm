import io
from datetime import datetime, timezone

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
async def test_virtual_call_mandatory_disposition_gate_and_recording(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    leads = (
        await client.get("/api/v1/leads", headers={"Authorization": f"Bearer {agent_tok}"})
    ).json()["items"]
    lead_id = leads[0]["id"]

    # Initiate virtual call
    init_res = await client.post(
        "/api/v1/telephony/calls/initiate",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"lead_id": lead_id},
    )
    assert init_res.status_code == 200, init_res.text
    call_id = init_res.json()["call_id"]
    assert init_res.json()["calling_mode"] == "VIRTUAL"

    # Hangup -> generates mock WAV recording and puts call in pending disposition state
    hang_res = await client.post(
        f"/api/v1/telephony/calls/{call_id}/hangup?duration_sec=35",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )
    assert hang_res.status_code == 200
    assert hang_res.json()["recording_status"] == "AVAILABLE"

    # Mandatory disposition gate must block next call
    blocked = await client.post(
        "/api/v1/telephony/calls/initiate",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"lead_id": lead_id},
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "PENDING_DISPOSITION"

    # Recording stream returns WAV bytes
    rec = await client.get(
        f"/api/v1/calls/{call_id}/recording",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )
    assert rec.status_code == 200
    assert rec.content[:4] == b"RIFF"

    # Submit disposition -> unlocks next call
    disp = await client.post(
        f"/api/v1/telephony/calls/{call_id}/disposition",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"disposition_code": "INTERESTED", "note": "Good call"},
    )
    assert disp.status_code == 200
    assert disp.json()["unlocked"] is True

    pend = await client.get(
        "/api/v1/telephony/pending-disposition",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )
    assert pend.json()["pending"] is None


@pytest.mark.asyncio
async def test_inbound_virtual_call_routing_and_missed_followup(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    # Rohan Kulkarni (9876543210) is assigned to Rahul
    sim_res = await client.post(
        "/api/v1/telephony/mock/simulate-event",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"event": "INBOUND_CALL", "from_phone": "9876543210", "duration_sec": 0},
    )
    assert sim_res.status_code == 200
    assert sim_res.json()["lead_name"] == "Rohan Kulkarni"

    notifs = (
        await client.get(
            "/api/v1/notifications", headers={"Authorization": f"Bearer {agent_tok}"}
        )
    ).json()
    assert any(n["type"] == "MISSED_CALL" for n in notifs["items"])


@pytest.mark.asyncio
async def test_sim_mode_crm_only_filter_dedup_and_recording(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")

    crm_nums = (
        await client.get(
            "/api/v1/telephony/sim/crm-numbers",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()
    assert len(crm_nums["items"]) >= 3

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "calls": [
            {
                "dedup_key": "sim_9876543210_1001",
                "phone": "9876543210",
                "direction": "OUTBOUND",
                "status": "COMPLETED",
                "started_at": now_iso,
                "duration_sec": 48,
                "sim_slot": 1,
            },
            {
                "dedup_key": "sim_personal_9999999999_1002",
                "phone": "9999999999",  # Not in CRM -> must be discarded!
                "direction": "OUTBOUND",
                "status": "COMPLETED",
                "started_at": now_iso,
                "duration_sec": 120,
                "sim_slot": 2,
            },
        ]
    }
    sync1 = await client.post(
        "/api/v1/telephony/sim/sync-calls",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json=payload,
    )
    assert sync1.status_code == 200
    assert sync1.json()["synced_count"] == 1
    assert sync1.json()["ignored_non_crm_count"] == 1
    sim_call_id = sync1.json()["synced"][0]["call_id"]

    # Repeat sync -> deduped
    sync2 = await client.post(
        "/api/v1/telephony/sim/sync-calls",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"calls": [payload["calls"][0]]},
    )
    assert sync2.json()["deduped_count"] == 1

    # Upload SIM recording best-effort
    up = await client.post(
        f"/api/v1/telephony/sim/upload-recording/{sim_call_id}",
        headers={"Authorization": f"Bearer {agent_tok}"},
        files={"file": ("call_rec.m4a", io.BytesIO(b"FAKEAUDIOBYTES"), "audio/mp4")},
    )
    assert up.status_code == 200
    assert up.json()["recording_status"] == "AVAILABLE"

    # Verify Call History mode filter
    sim_hist = (
        await client.get(
            "/api/v1/calls?mode=SIM",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()
    assert any(c["id"] == sim_call_id and c["calling_mode"] == "SIM" for c in sim_hist["items"])


@pytest.mark.asyncio
async def test_manual_dialing_admin_toggle(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    agent_tok = await _login(client, "agent", "priya@apex.com", "Agent@123")

    # Disable manual dialing
    await client.patch(
        "/api/v1/telephony/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"manual_dialing_enabled": False},
    )
    blocked = await client.post(
        "/api/v1/telephony/calls/initiate",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"phone": "9812345678"},
    )
    assert blocked.status_code == 403

    # Re-enable manual dialing
    await client.patch(
        "/api/v1/telephony/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"manual_dialing_enabled": True},
    )


@pytest.mark.asyncio
async def test_manual_number_with_name_and_manual_call_log(client: AsyncClient):
    agent_tok = await _login(client, "agent", "priya@apex.com", "Agent@123")
    h = {"Authorization": f"Bearer {agent_tok}"}

    # Manual dial with contact name + save_as_lead=True
    dial = await client.post(
        "/api/v1/telephony/calls/initiate",
        headers=h,
        json={"phone": "9812345678", "name": "Suresh Kumar", "save_as_lead": True},
    )
    assert dial.status_code == 200, dial.text
    assert dial.json()["lead_name"] == "Suresh Kumar"
    assert dial.json()["lead_id"] is not None

    cid = dial.json()["call_id"]
    await client.post(f"/api/v1/telephony/calls/{cid}/hangup?duration_sec=20", headers=h)
    await client.post(
        f"/api/v1/telephony/calls/{cid}/disposition",
        headers=h,
        json={"disposition_code": "INTERESTED"},
    )

    # Manual call log entry from /calls page
    manual = await client.post(
        "/api/v1/calls/manual",
        headers=h,
        json={
            "name": "Deepa Rao",
            "phone": "9833334444",
            "direction": "INBOUND",
            "calling_mode": "MANUAL_LOG",
            "duration_sec": 75,
            "disposition_code": "CALLBACK",
            "note": "Called manually",
            "save_as_lead": True,
        },
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["lead_name"] == "Deepa Rao"

    hist = (await client.get("/api/v1/calls", headers=h)).json()["items"]
    names = [c["lead_name"] for c in hist]
    assert "Suresh Kumar" in names
    assert "Deepa Rao" in names


@pytest.mark.asyncio
async def test_phone_sim_initiate_and_disposition_customer_name_save(client: AsyncClient):
    agent_tok = await _login(client, "agent", "priya@apex.com", "Agent@123")
    h = {"Authorization": f"Bearer {agent_tok}"}

    # Dial unknown number via Phone SIM without entering name upfront
    dial = await client.post(
        "/api/v1/telephony/calls/initiate",
        headers=h,
        json={"phone": "9844556677", "calling_mode": "SIM"},
    )
    assert dial.status_code == 200, dial.text
    data = dial.json()
    assert data["calling_mode"] == "SIM"
    assert data["lead_id"] is None
    assert data["dial_phone"] == "+919844556677"

    cid = data["call_id"]
    hang = await client.post(f"/api/v1/telephony/calls/{cid}/hangup?duration_sec=27", headers=h)
    assert hang.status_code == 200
    assert hang.json()["duration_sec"] == 27

    # Submit disposition with customer_name -> auto-creates & links Lead profile!
    disp = await client.post(
        f"/api/v1/telephony/calls/{cid}/disposition",
        headers=h,
        json={
            "disposition_code": "INTERESTED",
            "customer_name": "Vikram Deshmukh",
            "note": "Called via Phone SIM",
        },
    )
    assert disp.status_code == 200, disp.text
    assert disp.json()["unlocked"] is True

    leads = (await client.get("/api/v1/leads?search=Vikram", headers=h)).json()["items"]
    assert any(l["name"] == "Vikram Deshmukh" and "9844556677" in l["phone"] for l in leads)
