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
async def test_wa_settings_and_template_permissions(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")

    test_res = await client.post(
        "/api/v1/whatsapp/settings/test-connection",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert test_res.status_code == 200
    assert test_res.json()["connected"] is True

    sync_res = await client.post(
        "/api/v1/whatsapp/templates/sync",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["synced"] >= 4

    admin_tpls = (
        await client.get(
            "/api/v1/whatsapp/templates",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()["items"]
    agent_tpls = (
        await client.get(
            "/api/v1/whatsapp/templates",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()["items"]
    assert len(admin_tpls) > len(agent_tpls)

    # Admin-only template cannot be sent by agent
    restricted = next(t for t in admin_tpls if not t["allowed_for_agents"] and t["status"] == "APPROVED")
    convs = (
        await client.get(
            "/api/v1/whatsapp/conversations",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()["items"]
    rohan_id = next(c["lead_id"] for c in convs if c["lead_name"] == "Rohan Kulkarni")

    forbidden = await client.post(
        "/api/v1/whatsapp/send-template",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"lead_id": rohan_id, "template_id": restricted["id"], "variables": ["Rohan", "Apex"]},
    )
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_24h_window_and_block_optout_enforcement(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    convs = (
        await client.get(
            "/api/v1/whatsapp/conversations",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()["items"]
    rohan = next(c for c in convs if c["lead_name"] == "Rohan Kulkarni")
    sneha = next(c for c in convs if c["lead_name"] == "Sneha Deshmukh")

    assert rohan["window_24h_open"] is True
    assert sneha["window_24h_open"] is False

    # Sneha (> 24h): free-form reply MUST fail
    expired = await client.post(
        "/api/v1/whatsapp/send-reply",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"lead_id": sneha["lead_id"], "msg_type": "TEXT", "text": "Hello Sneha"},
    )
    assert expired.status_code == 400
    assert expired.json()["detail"]["code"] == "WA_WINDOW_EXPIRED"

    # Sneha (> 24h): approved template MUST succeed
    tpls = (
        await client.get(
            "/api/v1/whatsapp/templates",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()["items"]
    welcome = next(t for t in tpls if t["name"] == "welcome_donor_utility")
    tpl_ok = await client.post(
        "/api/v1/whatsapp/send-template",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={
            "lead_id": sneha["lead_id"],
            "template_id": welcome["id"],
            "variables": ["Sneha", "Apex Health"],
        },
    )
    assert tpl_ok.status_code == 200

    # Rohan (inside 24h): free-form reply succeeds
    reply_ok = await client.post(
        "/api/v1/whatsapp/send-reply",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"lead_id": rohan["lead_id"], "msg_type": "TEXT", "text": "Sharing brochure now!"},
    )
    assert reply_ok.status_code == 200

    # Block lead -> blocks sending
    await client.post(
        f"/api/v1/whatsapp/leads/{rohan['lead_id']}/toggle-block",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )
    blocked = await client.post(
        "/api/v1/whatsapp/send-template",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={
            "lead_id": rohan["lead_id"],
            "template_id": welcome["id"],
            "variables": ["Rohan", "Apex Health"],
        },
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "WA_LEAD_BLOCKED"

    # Unblock again for remaining tests
    await client.post(
        f"/api/v1/whatsapp/leads/{rohan['lead_id']}/toggle-block",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )


@pytest.mark.asyncio
async def test_webhook_auto_responder_and_campaign_broadcast(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")

    # Simulate inbound keyword reply ("brochure") -> opens 24h window on Sneha & triggers auto-reply
    in_res = await client.post(
        "/api/v1/whatsapp/mock/simulate-inbound",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"phone": "9876543211", "text": "Please send brochure"},
    )
    assert in_res.status_code == 200
    assert in_res.json()["auto_reply_sent"] is not None

    # Now Sneha's 24h window must be open!
    convs = (
        await client.get(
            "/api/v1/whatsapp/conversations",
            headers={"Authorization": f"Bearer {agent_tok}"},
        )
    ).json()["items"]
    sneha = next(c for c in convs if c["lead_name"] == "Sneha Deshmukh")
    assert sneha["window_24h_open"] is True

    # Broadcast campaign with uploaded CSV (1 valid + 1 invalid)
    tpls = (
        await client.get(
            "/api/v1/whatsapp/templates",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()["items"]
    welcome = next(t for t in tpls if t["name"] == "welcome_donor_utility")

    csv_bytes = b"Name,Phone\nDonor One,9822222222\nBad Phone,12\n"
    camp_res = await client.post(
        "/api/v1/whatsapp/campaigns",
        headers={"Authorization": f"Bearer {admin_tok}"},
        data={
            "name": "Phase 3 Test Broadcast",
            "template_id": welcome["id"],
            "variables_json": "[]",
        },
        files={"file": ("broadcast.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert camp_res.status_code == 200, camp_res.text
    assert camp_res.json()["total_recipients"] == 2
    assert camp_res.json()["sent_count"] == 1
    assert camp_res.json()["failed_count"] == 1

    failed_csv = await client.get(
        f"/api/v1/whatsapp/campaigns/{camp_res.json()['id']}/failed-export",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert failed_csv.status_code == 200
    assert "Bad Phone" in failed_csv.text

    # Bulk message selected leads (template mode + 24h free-text mode)
    all_leads = (
        await client.get(
            "/api/v1/leads", headers={"Authorization": f"Bearer {admin_tok}"}
        )
    ).json()["items"]
    bulk_tpl_res = await client.post(
        "/api/v1/whatsapp/bulk-message",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "lead_ids": [l["id"] for l in all_leads[:3]],
            "template_id": welcome["id"],
        },
    )
    assert bulk_tpl_res.status_code == 200, bulk_tpl_res.text
    assert bulk_tpl_res.json()["sent"] >= 1

    bulk_txt_res = await client.post(
        "/api/v1/whatsapp/bulk-message",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "lead_ids": [sneha["lead_id"]],
            "message_text": "Bulk reply inside open 24h window",
        },
    )
    assert bulk_txt_res.status_code == 200, bulk_txt_res.text
    assert bulk_txt_res.json()["sent"] == 1
