from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.activity import transition_agent_presence
from app.core.audit import add_timeline_event, create_notification, write_audit_log
from app.core.database import get_db
from app.core.realtime import realtime_hub
from app.core.security import hash_password
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import Company, Plan, User
from app.models.crm import Followup, Lead, LeadAssignment, LeadStatus

router = APIRouter(prefix="/employees", tags=["Employees"])


class EmployeeCreate(BaseModel):
    full_name: str
    email: EmailStr
    phone: Optional[str] = None
    password: str
    role: str = "AGENT"  # ADMIN | MANAGER | AGENT
    can_bulk_upload: bool = False
    daily_call_target: int = 60


class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    can_bulk_upload: Optional[bool] = None
    is_active: Optional[bool] = None
    daily_call_target: Optional[int] = None


class OffboardTransferRequest(BaseModel):
    target_user_id: Optional[str] = None  # single target agent
    target_user_ids: Optional[List[str]] = None  # equal split among multiple
    reason: str = "Employee offboarding lead transfer"
    deactivate_employee: bool = True


class PresenceUpdate(BaseModel):
    presence: str  # AVAILABLE | ON_BREAK | OFFLINE


@router.get("")
async def list_employees(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    users = (
        await db.execute(
            select(User)
            .where(User.company_id == ctx.company_id)
            .order_by(User.full_name.asc())
        )
    ).scalars().all()

    lead_counts_rows = (
        await db.execute(
            select(Lead.assigned_to, func.count(Lead.id))
            .where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                Lead.assigned_to.is_not(None),
            )
            .group_by(Lead.assigned_to)
        )
    ).all()
    lead_counts: Dict[str, int] = {uid: cnt for uid, cnt in lead_counts_rows if uid}

    contacted_rows = (
        await db.execute(
            select(Lead.assigned_to, func.count(Lead.id))
            .where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                Lead.assigned_to.is_not(None),
                Lead.last_contacted_at.is_not(None),
            )
            .group_by(Lead.assigned_to)
        )
    ).all()
    contacted_counts: Dict[str, int] = {uid: cnt for uid, cnt in contacted_rows if uid}

    conv_stage_ids = (
        await db.execute(
            select(LeadStatus.id).where(
                LeadStatus.company_id == ctx.company_id,
                LeadStatus.is_converted_stage.is_(True),
            )
        )
    ).scalars().all()
    converted_counts: Dict[str, int] = {}
    if conv_stage_ids:
        conv_rows = (
            await db.execute(
                select(Lead.assigned_to, func.count(Lead.id))
                .where(
                    Lead.company_id == ctx.company_id,
                    Lead.deleted_at.is_(None),
                    Lead.assigned_to.is_not(None),
                    Lead.status_id.in_(conv_stage_ids),
                )
                .group_by(Lead.assigned_to)
            )
        ).all()
        converted_counts = {uid: cnt for uid, cnt in conv_rows if uid}

    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "phone": u.phone,
            "role": u.role,
            "can_bulk_upload": bool(u.can_bulk_upload or u.role in ("ADMIN", "MANAGER")),
            "agent_presence": u.agent_presence,
            "daily_call_target": u.daily_call_target,
            "is_active": u.is_active,
            "last_login_at": u.last_login_at,
            "assigned_leads_count": lead_counts.get(u.id, 0),
            "contacted_leads_count": contacted_counts.get(u.id, 0),
            "pending_leads_count": max(
                0, lead_counts.get(u.id, 0) - contacted_counts.get(u.id, 0)
            ),
            "converted_leads_count": converted_counts.get(u.id, 0),
        }
        for u in users
    ]


@router.post("")
async def create_employee(
    body: EmployeeCreate,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    if body.role not in ("ADMIN", "MANAGER", "AGENT"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if body.role == "ADMIN" and not ctx.is_admin:
        raise HTTPException(status_code=403, detail="Only Admin can create another Admin")

    comp_row = (
        await db.execute(
            select(Company, Plan)
            .join(Plan, Company.plan_id == Plan.id)
            .where(Company.id == ctx.company_id)
        )
    ).first()
    _, plan = comp_row
    current_count = (
        await db.execute(
            select(func.count(User.id)).where(
                User.company_id == ctx.company_id, User.is_active.is_(True)
            )
        )
    ).scalar_one()
    if current_count >= plan.max_users:
        raise HTTPException(
            status_code=403,
            detail=f"Plan user limit reached ({plan.max_users} active users)",
        )

    dup = (
        await db.execute(
            select(User).where(
                User.company_id == ctx.company_id,
                User.email == body.email.lower().strip(),
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Employee email already exists")

    user = User(
        company_id=ctx.company_id,
        full_name=body.full_name.strip(),
        email=body.email.lower().strip(),
        phone=body.phone,
        password_hash=hash_password(body.password),
        role=body.role,
        can_bulk_upload=body.can_bulk_upload,
        daily_call_target=body.daily_call_target,
    )
    db.add(user)
    await db.flush()
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="EMPLOYEE_CREATED",
        entity_type="user",
        entity_id=user.id,
        metadata={"email": user.email, "role": user.role},
    )
    await db.commit()
    return {"id": user.id, "email": user.email, "role": user.role}


@router.patch("/{employee_id}")
async def update_employee(
    employee_id: str,
    body: EmployeeUpdate,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    user = (
        await db.execute(
            select(User).where(
                User.id == employee_id, User.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="Employee not found")

    if body.full_name is not None:
        user.full_name = body.full_name.strip()
    if body.phone is not None:
        user.phone = body.phone
    if body.role is not None:
        if body.role not in ("ADMIN", "MANAGER", "AGENT"):
            raise HTTPException(status_code=400, detail="Invalid role")
        if body.role == "ADMIN" and not ctx.is_admin:
            raise HTTPException(status_code=403, detail="Only Admin can promote to Admin")
        user.role = body.role
    if body.can_bulk_upload is not None:
        user.can_bulk_upload = body.can_bulk_upload
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.daily_call_target is not None:
        user.daily_call_target = body.daily_call_target

    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="EMPLOYEE_UPDATED",
        entity_type="user",
        entity_id=user.id,
        metadata=body.model_dump(exclude_none=True),
    )
    await db.commit()
    return {"ok": True}


@router.post("/me/presence")
async def update_my_presence(
    body: PresenceUpdate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    if body.presence not in ("AVAILABLE", "ON_BREAK", "OFFLINE"):
        raise HTTPException(status_code=400, detail="Invalid presence")
    user = (
        await db.execute(
            select(User).where(User.id == ctx.user_id, User.company_id == ctx.company_id)
        )
    ).scalar_one()
    await transition_agent_presence(db, user, body.presence)
    await db.commit()
    await realtime_hub.broadcast_company(
        ctx.company_id,
        {
            "type": "PRESENCE_UPDATE",
            "user_id": user.id,
            "presence": user.agent_presence,
            "presence_updated_at": user.presence_updated_at.isoformat()
            if user.presence_updated_at
            else None,
        },
    )
    return {"agent_presence": user.agent_presence}


@router.post("/{employee_id}/offboard-transfer")
async def offboard_transfer_all_leads(
    employee_id: str,
    body: OffboardTransferRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    source_user = (
        await db.execute(
            select(User).where(User.id == employee_id, User.company_id == ctx.company_id)
        )
    ).scalar_one_or_none()
    if not source_user:
        raise HTTPException(status_code=404, detail="Source employee not found")

    targets: List[str] = []
    if body.target_user_id:
        targets = [body.target_user_id]
    elif body.target_user_ids:
        targets = body.target_user_ids

    if not targets:
        raise HTTPException(status_code=400, detail="At least one target employee is required")
    if employee_id in targets:
        raise HTTPException(status_code=400, detail="Cannot transfer leads to the departing employee")

    valid_targets = (
        await db.execute(
            select(User).where(
                User.company_id == ctx.company_id,
                User.id.in_(targets),
                User.is_active.is_(True),
            )
        )
    ).scalars().all()
    if len(valid_targets) != len(set(targets)):
        raise HTTPException(status_code=404, detail="One or more target employees invalid/inactive")

    target_name_map = {u.id: u.full_name for u in valid_targets}

    leads = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id,
                Lead.assigned_to == employee_id,
                Lead.deleted_at.is_(None),
            )
        )
    ).scalars().all()

    transferred_per_target: Dict[str, int] = {t: 0 for t in targets}
    for idx, lead in enumerate(leads):
        to_id = targets[idx % len(targets)]
        lead.assigned_to = to_id
        transferred_per_target[to_id] += 1

        db.add(
            LeadAssignment(
                company_id=ctx.company_id,
                lead_id=lead.id,
                from_user_id=employee_id,
                to_user_id=to_id,
                assigned_by_user_id=ctx.user_id,
                reason=body.reason,
                transfer_type="OFFBOARD_ALL",
            )
        )
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="ASSIGNMENT",
            summary=f"Offboarding transfer from {source_user.full_name} to {target_name_map[to_id]} ({body.reason})",
            payload={"from_user_id": employee_id, "to_user_id": to_id, "reason": body.reason},
        )

        # Also reassign pending followups on this lead
        pending_fus = (
            await db.execute(
                select(Followup).where(
                    Followup.company_id == ctx.company_id,
                    Followup.lead_id == lead.id,
                    Followup.status == "PENDING",
                )
            )
        ).scalars().all()
        for fu in pending_fus:
            fu.assigned_to = to_id

    for tid, count in transferred_per_target.items():
        if count > 0:
            await create_notification(
                db,
                company_id=ctx.company_id,
                user_id=tid,
                notif_type="LEAD_ASSIGNED",
                title=f"{count} leads transferred to you",
                body=f"Transferred from {source_user.full_name}: {body.reason}",
                entity_type="leads",
            )

    if body.deactivate_employee and source_user.id != ctx.user_id:
        source_user.is_active = False
        source_user.agent_presence = "OFFLINE"

    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="OFFBOARD_LEAD_TRANSFER",
        entity_type="user",
        entity_id=employee_id,
        metadata={
            "transferred_count": len(leads),
            "targets": transferred_per_target,
            "deactivated": body.deactivate_employee,
        },
    )
    await db.commit()
    return {
        "ok": True,
        "transferred_count": len(leads),
        "distribution": transferred_per_target,
        "deactivated": source_user.is_active is False,
    }
