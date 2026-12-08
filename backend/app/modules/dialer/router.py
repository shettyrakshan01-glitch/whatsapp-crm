import csv
import io
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel
from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.activity import transition_agent_presence
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor, normalize_phone
from app.core.tenant import TenantContext, require_module
from app.models.auth import User
from app.models.crm import (
    AutoDialerItem,
    AutoDialerList,
    CallLog,
    Lead,
    LeadStatus,
    TelephonyConfig,
)
from app.modules.telephony.mock_provider import get_telephony_provider
from app.modules.telephony.router import (
    _get_or_create_config,
    _get_pending_disposition_call,
    _within_working_hours,
)

router = APIRouter(prefix="/auto-dialer", tags=["Auto-Dialer"])


class ListStateUpdate(BaseModel):
    status: Optional[str] = None  # ACTIVE | PAUSED | COMPLETED
    countdown_sec: Optional[int] = None


@router.get("/lists")
async def list_auto_dialer_lists(
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    lists = (
        await db.execute(
            select(AutoDialerList)
            .where(AutoDialerList.company_id == ctx.company_id)
            .order_by(desc(AutoDialerList.created_at))
        )
    ).scalars().all()
    stages = (
        await db.execute(
            select(LeadStatus)
            .where(LeadStatus.company_id == ctx.company_id)
            .order_by(asc(LeadStatus.sort_order))
        )
    ).scalars().all()

    return {
        "items": [
            {
                "id": l.id,
                "name": l.name,
                "total_count": l.total_count,
                "completed_count": l.completed_count,
                "status": l.status,
                "mode": l.mode,
                "countdown_sec": l.countdown_sec,
                "target_stage_slug": l.target_stage_slug,
                "created_at": l.created_at,
            }
            for l in lists
        ],
        "stages": [
            {"id": s.id, "name": s.name, "slug": s.slug}
            for s in stages
        ],
    }


@router.post("/lists")
async def create_auto_dialer_list(
    name: str = Form(...),
    status_slug: Optional[str] = Form(None),
    target_stage_slug: Optional[str] = Form(None),
    mode: str = Form("PREVIEW"),
    countdown_sec: int = Form(8),
    auto_start: bool = Form(False),
    file: Optional[UploadFile] = File(None),
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    effective_stage = target_stage_slug or status_slug
    normalized_mode = mode.upper() if mode.upper() in ("PREVIEW", "PROGRESSIVE") else "PREVIEW"
    clamped_delay = max(1, min(120, countdown_sec))
    leads_to_queue: list[Lead] = []

    if file and file.filename:
        raw = await file.read()
        rows_data: list[tuple[str, str]] = []
        if file.filename.lower().endswith(".csv"):
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
            for r in reader:
                p = r.get("Phone") or r.get("phone") or r.get("Mobile") or ""
                n = r.get("Name") or r.get("name") or "Dialer Lead"
                if p:
                    rows_data.append((p, n))
        elif file.filename.lower().endswith(".xlsx"):
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            hdrs = [str(c).strip().lower() if c else "" for c in (next(it, ()) or ())]
            p_idx = next((i for i, h in enumerate(hdrs) if "phone" in h or "mobile" in h), 0)
            n_idx = next((i for i, h in enumerate(hdrs) if "name" in h), None)
            for row in it:
                pv = str(row[p_idx]) if p_idx < len(row) and row[p_idx] else ""
                nv = str(row[n_idx]) if n_idx is not None and n_idx < len(row) and row[n_idx] else "Dialer Lead"
                if pv:
                    rows_data.append((pv, nv))
            wb.close()

        default_st = (
            await db.execute(
                select(LeadStatus).where(
                    LeadStatus.company_id == ctx.company_id,
                    LeadStatus.is_default.is_(True),
                )
            )
        ).scalar_one_or_none()

        for raw_p, raw_n in rows_data:
            try:
                e164, last10 = normalize_phone(raw_p)
            except ValueError:
                continue
            existing = (
                await db.execute(
                    select(Lead).where(
                        Lead.company_id == ctx.company_id,
                        Lead.deleted_at.is_(None),
                        or_(Lead.phone_e164 == e164, Lead.phone_last10 == last10),
                    )
                )
            ).scalar_one_or_none()
            if existing:
                leads_to_queue.append(existing)
            else:
                new_l = Lead(
                    company_id=ctx.company_id,
                    name=raw_n.strip(),
                    phone_e164=e164,
                    phone_last10=last10,
                    source=f"Auto-Dialer: {name}",
                    status_id=default_st.id if default_st else None,
                    assigned_to=ctx.user_id if not ctx.is_admin_or_manager else None,
                )
                db.add(new_l)
                await db.flush()
                leads_to_queue.append(new_l)
    else:
        conds = [Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)]
        if not ctx.is_admin_or_manager:
            conds.append(Lead.assigned_to == ctx.user_id)
        if effective_stage and effective_stage != "all":
            st = (
                await db.execute(
                    select(LeadStatus).where(
                        LeadStatus.company_id == ctx.company_id,
                        LeadStatus.slug == effective_stage,
                    )
                )
            ).scalar_one_or_none()
            if st:
                conds.append(Lead.status_id == st.id)
        leads_to_queue = (
            await db.execute(select(Lead).where(and_(*conds)).limit(1000))
        ).scalars().all()

    if not leads_to_queue:
        raise HTTPException(status_code=400, detail="No valid leads found for dialer list")

    d_list = AutoDialerList(
        company_id=ctx.company_id,
        name=name.strip(),
        created_by=ctx.user_id,
        total_count=len(leads_to_queue),
        completed_count=0,
        status="ACTIVE" if auto_start else "PAUSED",
        mode=normalized_mode,
        countdown_sec=clamped_delay,
        target_stage_slug=effective_stage or "all",
    )
    db.add(d_list)
    await db.flush()

    for pos, lead in enumerate(leads_to_queue, start=1):
        db.add(
            AutoDialerItem(
                company_id=ctx.company_id,
                list_id=d_list.id,
                lead_id=lead.id,
                assigned_to=lead.assigned_to,
                position=pos,
                state="QUEUED",
            )
        )
    await db.commit()
    return {
        "id": d_list.id,
        "name": d_list.name,
        "total_count": d_list.total_count,
        "status": d_list.status,
        "mode": d_list.mode,
        "countdown_sec": d_list.countdown_sec,
        "target_stage_slug": d_list.target_stage_slug,
    }


@router.get("/lists/{list_id}")
async def get_auto_dialer_queue(
    list_id: str,
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    d_list = (
        await db.execute(
            select(AutoDialerList).where(
                AutoDialerList.id == list_id,
                AutoDialerList.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not d_list:
        raise HTTPException(status_code=404, detail="Auto-dialer list not found")

    cfg = await _get_or_create_config(db, ctx.company_id)
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    calls_today = (
        await db.execute(
            select(func.count(CallLog.id)).where(
                CallLog.company_id == ctx.company_id,
                CallLog.agent_id == ctx.user_id,
                CallLog.started_at >= today_start,
            )
        )
    ).scalar_one()

    conds = [
        AutoDialerItem.company_id == ctx.company_id,
        AutoDialerItem.list_id == d_list.id,
    ]
    if not ctx.is_admin_or_manager:
        conds.append(
            or_(
                AutoDialerItem.assigned_to == ctx.user_id,
                AutoDialerItem.assigned_to.is_(None),
            )
        )

    rows = (
        await db.execute(
            select(AutoDialerItem, Lead, LeadStatus)
            .join(Lead, AutoDialerItem.lead_id == Lead.id)
            .outerjoin(LeadStatus, Lead.status_id == LeadStatus.id)
            .where(and_(*conds))
            .order_by(asc(AutoDialerItem.position))
            .limit(200)
        )
    ).all()

    return {
        "list": {
            "id": d_list.id,
            "name": d_list.name,
            "status": d_list.status,
            "mode": d_list.mode,
            "countdown_sec": d_list.countdown_sec,
            "target_stage_slug": d_list.target_stage_slug,
            "total_count": d_list.total_count,
            "completed_count": d_list.completed_count,
        },
        "limits": {
            "calls_today": calls_today,
            "daily_dialer_limit": cfg.daily_dialer_limit,
            "within_working_hours": _within_working_hours(cfg),
        },
        "items": [
            {
                "id": item.id,
                "position": item.position,
                "state": item.state,
                "lead_id": lead.id,
                "lead_name": lead.name,
                "phone": get_phone_for_actor(
                    lead.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "status_name": st.name if st else "New",
            }
            for item, lead, st in rows
        ],
    }


@router.patch("/lists/{list_id}/state")
async def set_list_state(
    list_id: str,
    body: ListStateUpdate,
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    d_list = (
        await db.execute(
            select(AutoDialerList).where(
                AutoDialerList.id == list_id,
                AutoDialerList.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not d_list:
        raise HTTPException(status_code=404, detail="Auto-dialer list not found")
    if body.status is not None:
        if body.status not in ("ACTIVE", "PAUSED", "COMPLETED"):
            raise HTTPException(status_code=400, detail="Invalid state")
        d_list.status = body.status
    if body.countdown_sec is not None:
        d_list.countdown_sec = max(1, min(120, body.countdown_sec))
    await db.commit()
    return {"status": d_list.status, "countdown_sec": d_list.countdown_sec}


@router.post("/lists/{list_id}/next")
async def dial_next_lead(
    list_id: str,
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    pending = await _get_pending_disposition_call(db, ctx.company_id, ctx.user_id)
    if pending:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PENDING_DISPOSITION",
                "message": "Submit disposition for the current call before dialing the next lead",
                "call_id": pending.id,
            },
        )

    d_list = (
        await db.execute(
            select(AutoDialerList).where(
                AutoDialerList.id == list_id,
                AutoDialerList.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not d_list:
        raise HTTPException(status_code=404, detail="List not found")

    cfg = await _get_or_create_config(db, ctx.company_id)
    if not _within_working_hours(cfg):
        raise HTTPException(status_code=403, detail="Outside Admin-configured working hours")

    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    calls_today = (
        await db.execute(
            select(func.count(CallLog.id)).where(
                CallLog.company_id == ctx.company_id,
                CallLog.agent_id == ctx.user_id,
                CallLog.started_at >= today_start,
            )
        )
    ).scalar_one()
    if calls_today >= cfg.daily_dialer_limit:
        raise HTTPException(
            status_code=403,
            detail=f"Daily auto-dialer limit ({cfg.daily_dialer_limit}) reached",
        )

    conds = [
        AutoDialerItem.company_id == ctx.company_id,
        AutoDialerItem.list_id == d_list.id,
        AutoDialerItem.state == "QUEUED",
    ]
    if not ctx.is_admin_or_manager:
        conds.append(
            or_(
                AutoDialerItem.assigned_to == ctx.user_id,
                AutoDialerItem.assigned_to.is_(None),
            )
        )

    row = (
        await db.execute(
            select(AutoDialerItem, Lead)
            .join(Lead, AutoDialerItem.lead_id == Lead.id)
            .where(and_(*conds))
            .order_by(asc(AutoDialerItem.position))
            .limit(1)
        )
    ).first()

    if not row:
        d_list.status = "COMPLETED"
        await db.commit()
        return {"completed": True, "message": "All queued leads in this list are finished"}

    item, lead = row
    agent = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    target_phone = get_phone_for_actor(
        lead.phone_e164, actor_role=ctx.role, purpose="PROVIDER"
    )
    provider = get_telephony_provider(cfg.provider)
    bridge = await provider.initiate_bridge_call(
        agent_phone=agent.phone or "+919800000000",
        lead_phone=target_phone,
        virtual_number=cfg.virtual_number,
        callback_url=f"/api/v1/telephony/webhooks/{cfg.provider.lower()}",
        credentials=cfg.credentials or {},
    )

    call = CallLog(
        company_id=ctx.company_id,
        lead_id=lead.id,
        agent_id=ctx.user_id,
        direction="OUTBOUND",
        calling_mode="VIRTUAL",
        provider_call_id=bridge.provider_call_id,
        phone_e164=target_phone,
        status=bridge.status,
        started_at=datetime.now(timezone.utc),
    )
    db.add(call)
    await db.flush()

    item.state = "DONE"
    item.last_call_id = call.id
    d_list.status = "ACTIVE"
    d_list.completed_count = (d_list.completed_count or 0) + 1
    await transition_agent_presence(db, agent, "ON_CALL")
    await db.commit()

    return {
        "completed": False,
        "item_id": item.id,
        "call_id": call.id,
        "provider_call_id": call.provider_call_id,
        "calling_mode": "VIRTUAL",
        "provider": cfg.provider,
        "status": call.status,
        "lead_id": lead.id,
        "lead_name": lead.name,
        "phone": get_phone_for_actor(
            target_phone, actor_role=ctx.role, purpose="DISPLAY"
        ),
        "virtual_number": cfg.virtual_number,
    }


@router.post("/items/{item_id}/skip")
async def skip_dialer_item(
    item_id: str,
    ctx: TenantContext = Depends(require_module("auto_dialer")),
    db: AsyncSession = Depends(get_db),
):
    item = (
        await db.execute(
            select(AutoDialerItem).where(
                AutoDialerItem.id == item_id,
                AutoDialerItem.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Queue item not found")
    item.state = "SKIPPED"
    d_list = (
        await db.execute(select(AutoDialerList).where(AutoDialerList.id == item.list_id))
    ).scalar_one()
    d_list.completed_count = (d_list.completed_count or 0) + 1
    await db.commit()
    return {"ok": True}
