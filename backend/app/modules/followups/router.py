from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_timeline_event
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor
from app.core.tenant import TenantContext, require_tenant_user
from app.models.auth import User
from app.models.crm import Followup, Lead, LeadStatus

router = APIRouter(prefix="/followups", tags=["Followups"])


class FollowupCreate(BaseModel):
    lead_id: str
    scheduled_at: datetime
    note: Optional[str] = None


class FollowupUpdate(BaseModel):
    status: Optional[str] = None  # COMPLETED | CANCELLED | PENDING
    scheduled_at: Optional[datetime] = None
    note: Optional[str] = None


@router.get("")
async def list_followups(
    bucket: str = Query("all", pattern="^(today|tomorrow|overdue|upcoming|all)$"),
    assigned_to: Optional[str] = None,
    status_filter: str = Query("PENDING"),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)
    day_after_start = today_start + timedelta(days=2)

    base_conds = [
        Followup.company_id == ctx.company_id,
        Lead.deleted_at.is_(None),
    ]
    if status_filter != "ALL":
        base_conds.append(Followup.status == status_filter)
    if not ctx.is_admin_or_manager:
        base_conds.append(Followup.assigned_to == ctx.user_id)
    elif assigned_to:
        base_conds.append(Followup.assigned_to == assigned_to)

    rows = (
        await db.execute(
            select(Followup, Lead, User, LeadStatus)
            .join(Lead, Followup.lead_id == Lead.id)
            .outerjoin(User, Followup.assigned_to == User.id)
            .outerjoin(LeadStatus, Lead.status_id == LeadStatus.id)
            .where(and_(*base_conds))
            .order_by(asc(Followup.scheduled_at))
        )
    ).all()

    counts = {"today": 0, "tomorrow": 0, "overdue": 0, "all": len(rows)}
    items = []
    for fu, lead, agent, st in rows:
        sched = fu.scheduled_at
        if sched.tzinfo is None:
            sched = sched.replace(tzinfo=timezone.utc)

        is_overdue = fu.status == "PENDING" and sched < now
        is_today = today_start <= sched < tomorrow_start
        is_tomorrow = tomorrow_start <= sched < day_after_start

        if is_overdue:
            counts["overdue"] += 1
        if is_today:
            counts["today"] += 1
        if is_tomorrow:
            counts["tomorrow"] += 1

        include = (
            bucket == "all"
            or (bucket == "overdue" and is_overdue)
            or (bucket == "today" and is_today)
            or (bucket == "tomorrow" and is_tomorrow)
            or (bucket == "upcoming" and sched >= now)
        )
        if not include:
            continue

        items.append(
            {
                "id": fu.id,
                "lead_id": lead.id,
                "lead_name": lead.name,
                "lead_phone": get_phone_for_actor(
                    lead.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "lead_status": st.name if st else "New",
                "assigned_to": fu.assigned_to,
                "assigned_agent_name": agent.full_name if agent else "Unassigned",
                "scheduled_at": sched,
                "status": fu.status,
                "source": fu.source,
                "note": fu.note,
                "is_overdue": is_overdue,
            }
        )

    return {"items": items, "counts": counts}


@router.post("")
async def create_followup(
    body: FollowupCreate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(Lead).where(
        Lead.id == body.lead_id,
        Lead.company_id == ctx.company_id,
        Lead.deleted_at.is_(None),
    )
    if not ctx.is_admin_or_manager:
        q = q.where(Lead.assigned_to == ctx.user_id)
    lead = (await db.execute(q)).scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    fu = Followup(
        company_id=ctx.company_id,
        lead_id=lead.id,
        assigned_to=lead.assigned_to or ctx.user_id,
        scheduled_at=body.scheduled_at,
        status="PENDING",
        source="MANUAL",
        note=body.note,
    )
    lead.next_followup_at = body.scheduled_at
    db.add(fu)
    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="FOLLOWUP",
        summary=f"Follow-up scheduled for {body.scheduled_at.strftime('%d %b %Y %H:%M')}"
        + (f" — {body.note}" if body.note else ""),
        payload={"scheduled_at": body.scheduled_at.isoformat(), "note": body.note},
    )
    await db.commit()
    return {"id": fu.id, "scheduled_at": fu.scheduled_at}


@router.patch("/{followup_id}")
async def update_followup(
    followup_id: str,
    body: FollowupUpdate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(Followup).where(
        Followup.id == followup_id, Followup.company_id == ctx.company_id
    )
    if not ctx.is_admin_or_manager:
        q = q.where(Followup.assigned_to == ctx.user_id)
    fu = (await db.execute(q)).scalar_one_or_none()
    if not fu:
        raise HTTPException(status_code=404, detail="Follow-up not found")

    if body.status:
        fu.status = body.status
        if body.status == "COMPLETED":
            fu.completed_at = datetime.now(timezone.utc)
    if body.scheduled_at:
        fu.scheduled_at = body.scheduled_at
        lead = (await db.execute(select(Lead).where(Lead.id == fu.lead_id))).scalar_one_or_none()
        if lead:
            lead.next_followup_at = body.scheduled_at
    if body.note is not None:
        fu.note = body.note

    await db.commit()
    return {"ok": True}
