import io
from datetime import datetime, timedelta, timezone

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
async def test_separate_admin_and_agent_portals(client: AsyncClient):
    # Agent cannot log in via admin portal
    r1 = await client.post(
        "/api/v1/auth/admin/login",
        json={"email": "rahul@apex.com", "password": "Agent@123"},
    )
    assert r1.status_code == 403

    # Admin cannot log in via agent portal
    r2 = await client.post(
        "/api/v1/auth/agent/login",
        json={"email": "admin@apex.com", "password": "Admin@123"},
    )
    assert r2.status_code == 403


@pytest.mark.asyncio
async def test_multi_tenant_and_rbac_isolation(client: AsyncClient):
    apex_admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    apex_agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    bright_admin_tok = await _login(client, "admin", "admin@brightedu.com", "Admin@123")

    apex_leads = (
        await client.get(
            "/api/v1/leads", headers={"Authorization": f"Bearer {apex_admin_tok}"}
        )
    ).json()
    assert apex_leads["total"] == 6
    assert all("BrightEdu" not in item["name"] for item in apex_leads["items"])

    bright_leads = (
        await client.get(
            "/api/v1/leads", headers={"Authorization": f"Bearer {bright_admin_tok}"}
        )
    ).json()
    assert bright_leads["total"] == 1
    bright_lead_id = bright_leads["items"][0]["id"]

    # Cross-tenant access must fail with 404
    cross = await client.get(
        f"/api/v1/leads/{bright_lead_id}",
        headers={"Authorization": f"Bearer {apex_admin_tok}"},
    )
    assert cross.status_code == 404

    # Agent sees only own leads (Rahul has 3 seeded leads)
    agent_leads = (
        await client.get(
            "/api/v1/leads", headers={"Authorization": f"Bearer {apex_agent_tok}"}
        )
    ).json()
    assert agent_leads["total"] == 3


@pytest.mark.asyncio
async def test_lead_notes_disposition_followup_and_dpdp(client: AsyncClient):
    agent_tok = await _login(client, "agent", "rahul@apex.com", "Agent@123")
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")

    # Create lead + duplicate rejection
    create_res = await client.post(
        "/api/v1/leads",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"name": "Test Donor", "phone": "9988776655", "source": "Manual"},
    )
    assert create_res.status_code == 200
    lead_id = create_res.json()["id"]
    assert create_res.json()["phone"] == "+919988776655"

    dup_res = await client.post(
        "/api/v1/leads",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"name": "Dup Donor", "phone": "+91 99887 76655"},
    )
    assert dup_res.status_code == 409

    # Add note
    note_res = await client.post(
        f"/api/v1/leads/{lead_id}/notes",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={"note": "Sent brochure on email"},
    )
    assert note_res.status_code == 200

    # Submit disposition with tomorrow follow-up
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    disp_res = await client.post(
        f"/api/v1/leads/{lead_id}/disposition",
        headers={"Authorization": f"Bearer {agent_tok}"},
        json={
            "disposition_code": "CALLBACK",
            "note": "Call back tomorrow morning",
            "next_followup_at": tomorrow,
            "duration_sec": 95,
        },
    )
    assert disp_res.status_code == 200

    fu_res = await client.get(
        "/api/v1/followups?bucket=tomorrow",
        headers={"Authorization": f"Bearer {agent_tok}"},
    )
    assert fu_res.status_code == 200
    assert any(item["lead_id"] == lead_id for item in fu_res.json()["items"])

    # DPDP erasure
    erase_res = await client.post(
        f"/api/v1/leads/{lead_id}/dpdp-erase",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"reason": "Donor requested deletion"},
    )
    assert erase_res.status_code == 200


@pytest.mark.asyncio
async def test_bulk_upload_allocation_and_undo(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")
    employees = (
        await client.get(
            "/api/v1/employees", headers={"Authorization": f"Bearer {admin_tok}"}
        )
    ).json()
    agents = [e for e in employees if e["role"] == "AGENT"]
    assert len(agents) >= 2

    csv_content = (
        "Name,Phone,Email,City\n"
        "Bulk One,9811111111,b1@example.com,Delhi\n"
        "Bulk Two,9811111112,b2@example.com,Mumbai\n"
        "Dup Existing,9876543210,dup@example.com,Pune\n"
        "Bad Row,123,bad@example.com,Goa\n"
    ).encode("utf-8")

    up_res = await client.post(
        "/api/v1/imports/upload",
        headers={"Authorization": f"Bearer {admin_tok}"},
        files={"file": ("batch1.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert up_res.status_code == 200, up_res.text
    batch_id = up_res.json()["batch_id"]
    mapping = up_res.json()["suggested_mapping"]
    assert mapping["phone"] == "Phone"

    prev_res = await client.post(
        f"/api/v1/imports/{batch_id}/preview",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"column_mapping": mapping},
    )
    assert prev_res.status_code == 200
    assert prev_res.json()["valid_rows"] == 2
    assert prev_res.json()["duplicate_rows"] == 1
    assert prev_res.json()["invalid_rows"] == 1

    exec_res = await client.post(
        f"/api/v1/imports/{batch_id}/execute",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "column_mapping": mapping,
            "duplicate_policy": "SKIP",
            "assignment_mode": "EQUAL_SPLIT",
            "agent_ids": [agents[0]["id"], agents[1]["id"]],
            "batch_name": "Test Batch 1",
        },
    )
    assert exec_res.status_code == 200

    status_res = await client.get(
        f"/api/v1/imports/{batch_id}/status",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert status_res.json()["status"] == "COMPLETED"
    assert status_res.json()["imported_rows"] == 2
    assert status_res.json()["has_error_report"] is True

    # Undo import
    undo_res = await client.post(
        f"/api/v1/imports/{batch_id}/undo",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert undo_res.status_code == 200
    assert undo_res.json()["removed_leads"] == 2


@pytest.mark.asyncio
async def test_transfer_offboard_and_export(client: AsyncClient):
    admin_tok = await _login(client, "admin", "admin@apex.com", "Admin@123")

    # Create temporary employee and allocate a lead to them, then offboard-transfer
    emp_res = await client.post(
        "/api/v1/employees",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "full_name": "Temp Agent",
            "email": "temp@apex.com",
            "phone": "9800000099",
            "password": "TempUser@123",
            "role": "AGENT",
        },
    )
    assert emp_res.status_code == 200
    temp_id = emp_res.json()["id"]

    lead_res = await client.post(
        "/api/v1/leads",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"name": "Offboard Test Lead", "phone": "9777777777", "assigned_to": temp_id},
    )
    assert lead_res.status_code == 200
    lead_id = lead_res.json()["id"]

    employees = (
        await client.get(
            "/api/v1/employees", headers={"Authorization": f"Bearer {admin_tok}"}
        )
    ).json()
    rahul = next(e for e in employees if e["email"] == "rahul@apex.com")

    off_res = await client.post(
        f"/api/v1/employees/{temp_id}/offboard-transfer",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"target_user_id": rahul["id"], "reason": "Left company", "deactivate_employee": True},
    )
    assert off_res.status_code == 200
    assert off_res.json()["transferred_count"] == 1

    detail = (
        await client.get(
            f"/api/v1/leads/{lead_id}",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).json()
    assert detail["lead"]["assigned_to"] == rahul["id"]
    assert any(a["transfer_type"] == "OFFBOARD_ALL" for a in detail["assignment_history"])

    # Export CSV, XLSX, PDF
    for fmt in ("csv", "xlsx", "pdf"):
        exp = await client.get(
            f"/api/v1/leads/export?format={fmt}",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert exp.status_code == 200
        assert len(exp.content) > 50

    # Lead Allocation Engine endpoints: allocation-summary, allocate-unassigned, transfer-by-agent
    priya = next(e for e in employees if e["email"] == "priya@apex.com")
    unassigned_res = await client.post(
        "/api/v1/leads",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"name": "Pool Lead 1", "phone": "9666666661"},
    )
    assert unassigned_res.status_code == 200
    sum_res = await client.get(
        "/api/v1/leads/allocation-summary",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sum_res.status_code == 200
    assert sum_res.json()["unassigned_count"] >= 1

    split_res = await client.post(
        "/api/v1/leads/allocate-unassigned",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"agent_ids": [rahul["id"], priya["id"]], "reason": "Test equal split"},
    )
    assert split_res.status_code == 200
    assert split_res.json()["allocated"] >= 1

    tr_agent_res = await client.post(
        "/api/v1/leads/transfer-by-agent",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "from_user_id": priya["id"],
            "to_user_id": rahul["id"],
            "reason": "Shift handoff test",
        },
    )
    assert tr_agent_res.status_code == 200
    assert tr_agent_res.json()["transferred_count"] >= 1
