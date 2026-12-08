from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import and_, asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit_log
from app.core.database import get_db
from app.core.security import hash_password
from app.core.seed import seed_company_defaults
from app.core.tenant import TenantContext, require_super_admin
from app.models.auth import Company, Plan, User
from app.models.crm import CallLog, Lead
from app.models.whatsapp import WhatsAppMessage

router = APIRouter(prefix="/superadmin", tags=["Super Admin"])


class PlanCreate(BaseModel):
    name: str
    max_users: int = 25
    max_leads: int = 100000
    calling_mode_policy: str = "ADMIN_CHOICE"  # VIRTUAL_ONLY | SIM_ONLY | ADMIN_CHOICE
    enabled_modules: Dict[str, bool]
    price_monthly: int = 4999


class PlanUpdate(BaseModel):
    max_users: Optional[int] = None
    max_leads: Optional[int] = None
    calling_mode_policy: Optional[str] = None
    enabled_modules: Optional[Dict[str, bool]] = None
    price_monthly: Optional[int] = None
    is_active: Optional[bool] = None


class CompanyCreate(BaseModel):
    name: str
    slug: str
    plan_id: str
    calling_mode: str = "VIRTUAL"
    admin_name: str
    admin_email: EmailStr
    admin_password: str


class CompanyUpdate(BaseModel):
    plan_id: Optional[str] = None
    status: Optional[str] = None  # ACTIVE | SUSPENDED
    calling_mode: Optional[str] = None
    recording_retention_days: Optional[int] = None


@router.get("/overview")
async def superadmin_overview(
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    _ = ctx
    total_companies = (await db.execute(select(func.count(Company.id)))).scalar_one()
    active_companies = (
        await db.execute(
            select(func.count(Company.id)).where(Company.status == "ACTIVE")
        )
    ).scalar_one()
    total_users = (
        await db.execute(select(func.count(User.id)).where(User.company_id.is_not(None)))
    ).scalar_one()
    total_leads = (
        await db.execute(select(func.count(Lead.id)).where(Lead.deleted_at.is_(None)))
    ).scalar_one()
    total_calls = (await db.execute(select(func.count(CallLog.id)))).scalar_one()
    total_wa = (await db.execute(select(func.count(WhatsAppMessage.id)))).scalar_one()

    return {
        "total_companies": total_companies,
        "active_companies": active_companies,
        "total_users": total_users,
        "total_leads": total_leads,
        "total_calls": total_calls,
        "total_wa_messages": total_wa,
    }


@router.get("/plans")
async def list_plans(
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    _ = ctx
    plans = (
        await db.execute(select(Plan).order_by(asc(Plan.price_monthly)))
    ).scalars().all()
    return {
        "items": [
            {
                "id": p.id,
                "name": p.name,
                "max_users": p.max_users,
                "max_leads": p.max_leads,
                "calling_mode_policy": p.calling_mode_policy,
                "enabled_modules": p.enabled_modules,
                "price_monthly": p.price_monthly,
                "is_active": p.is_active,
            }
            for p in plans
        ]
    }


@router.post("/plans")
async def create_plan(
    body: PlanCreate,
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    dup = (
        await db.execute(select(Plan).where(Plan.name == body.name.strip()))
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Plan name already exists")
    if body.calling_mode_policy not in ("VIRTUAL_ONLY", "SIM_ONLY", "ADMIN_CHOICE"):
        raise HTTPException(status_code=400, detail="Invalid calling_mode_policy")

    p = Plan(
        name=body.name.strip(),
        max_users=body.max_users,
        max_leads=body.max_leads,
        calling_mode_policy=body.calling_mode_policy,
        enabled_modules=body.enabled_modules,
        price_monthly=body.price_monthly,
    )
    db.add(p)
    await db.flush()
    await write_audit_log(
        db,
        company_id=None,
        actor_user_id=ctx.user_id,
        action="PLAN_CREATED",
        entity_type="plan",
        entity_id=p.id,
        metadata={"name": p.name},
    )
    await db.commit()
    return {"id": p.id, "name": p.name}


@router.patch("/plans/{plan_id}")
async def update_plan(
    plan_id: str,
    body: PlanUpdate,
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    plan = (await db.execute(select(Plan).where(Plan.id == plan_id))).scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    if body.max_users is not None:
        plan.max_users = body.max_users
    if body.max_leads is not None:
        plan.max_leads = body.max_leads
    if body.calling_mode_policy in ("VIRTUAL_ONLY", "SIM_ONLY", "ADMIN_CHOICE"):
        plan.calling_mode_policy = body.calling_mode_policy
        # Align companies under fixed policy
        if body.calling_mode_policy != "ADMIN_CHOICE":
            fixed = "VIRTUAL" if body.calling_mode_policy == "VIRTUAL_ONLY" else "SIM"
            comps = (
                await db.execute(select(Company).where(Company.plan_id == plan.id))
            ).scalars().all()
            for c in comps:
                c.calling_mode = fixed
    if body.enabled_modules is not None:
        plan.enabled_modules = body.enabled_modules
    if body.price_monthly is not None:
        plan.price_monthly = body.price_monthly
    if body.is_active is not None:
        plan.is_active = body.is_active

    await write_audit_log(
        db,
        company_id=None,
        actor_user_id=ctx.user_id,
        action="PLAN_UPDATED",
        entity_type="plan",
        entity_id=plan.id,
        metadata=body.model_dump(exclude_none=True),
    )
    await db.commit()
    return {"ok": True}


@router.get("/companies")
async def list_companies(
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    _ = ctx
    rows = (
        await db.execute(
            select(Company, Plan)
            .join(Plan, Company.plan_id == Plan.id)
            .order_by(desc(Company.created_at))
        )
    ).all()

    user_counts = dict(
        (
            await db.execute(
                select(User.company_id, func.count(User.id))
                .where(User.company_id.is_not(None), User.is_active.is_(True))
                .group_by(User.company_id)
            )
        ).all()
    )
    lead_counts = dict(
        (
            await db.execute(
                select(Lead.company_id, func.count(Lead.id))
                .where(Lead.deleted_at.is_(None))
                .group_by(Lead.company_id)
            )
        ).all()
    )
    call_counts = dict(
        (
            await db.execute(
                select(CallLog.company_id, func.count(CallLog.id)).group_by(CallLog.company_id)
            )
        ).all()
    )
    wa_counts = dict(
        (
            await db.execute(
                select(WhatsAppMessage.company_id, func.count(WhatsAppMessage.id)).group_by(
                    WhatsAppMessage.company_id
                )
            )
        ).all()
    )

    return {
        "items": [
            {
                "id": comp.id,
                "name": comp.name,
                "slug": comp.slug,
                "status": comp.status,
                "calling_mode": comp.calling_mode,
                "recording_retention_days": comp.recording_retention_days,
                "plan_id": plan.id,
                "plan_name": plan.name,
                "calling_mode_policy": plan.calling_mode_policy,
                "max_users": plan.max_users,
                "max_leads": plan.max_leads,
                "users_count": user_counts.get(comp.id, 0),
                "leads_count": lead_counts.get(comp.id, 0),
                "calls_count": call_counts.get(comp.id, 0),
                "wa_messages_count": wa_counts.get(comp.id, 0),
                "created_at": comp.created_at,
            }
            for comp, plan in rows
        ]
    }


@router.post("/companies")
async def create_company(
    body: CompanyCreate,
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    slug = body.slug.strip().lower()
    dup = (
        await db.execute(select(Company).where(Company.slug == slug))
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Company slug already exists")

    plan = (
        await db.execute(select(Plan).where(Plan.id == body.plan_id))
    ).scalar_one_or_none()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    calling_mode = body.calling_mode.upper()
    if plan.calling_mode_policy == "VIRTUAL_ONLY":
        calling_mode = "VIRTUAL"
    elif plan.calling_mode_policy == "SIM_ONLY":
        calling_mode = "SIM"

    comp = Company(
        name=body.name.strip(),
        slug=slug,
        plan_id=plan.id,
        calling_mode=calling_mode,
    )
    db.add(comp)
    await db.flush()

    await seed_company_defaults(db, comp.id)

    admin_user = User(
        company_id=comp.id,
        email=body.admin_email.lower().strip(),
        password_hash=hash_password(body.admin_password),
        full_name=body.admin_name.strip(),
        role="ADMIN",
        can_bulk_upload=True,
    )
    db.add(admin_user)
    await write_audit_log(
        db,
        company_id=comp.id,
        actor_user_id=ctx.user_id,
        action="COMPANY_CREATED",
        entity_type="company",
        entity_id=comp.id,
        metadata={"slug": comp.slug, "plan": plan.name},
    )
    await db.commit()
    return {"id": comp.id, "slug": comp.slug, "admin_email": admin_user.email}


@router.patch("/companies/{company_id}")
async def update_company(
    company_id: str,
    body: CompanyUpdate,
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(select(Company).where(Company.id == company_id))
    ).scalar_one_or_none()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    if body.plan_id:
        plan = (
            await db.execute(select(Plan).where(Plan.id == body.plan_id))
        ).scalar_one_or_none()
        if not plan:
            raise HTTPException(status_code=404, detail="Plan not found")
        comp.plan_id = plan.id
        if plan.calling_mode_policy == "VIRTUAL_ONLY":
            comp.calling_mode = "VIRTUAL"
        elif plan.calling_mode_policy == "SIM_ONLY":
            comp.calling_mode = "SIM"

    if body.status in ("ACTIVE", "SUSPENDED"):
        comp.status = body.status
    if body.calling_mode in ("VIRTUAL", "SIM"):
        comp.calling_mode = body.calling_mode
    if body.recording_retention_days is not None:
        comp.recording_retention_days = max(7, min(3650, body.recording_retention_days))

    await write_audit_log(
        db,
        company_id=comp.id,
        actor_user_id=ctx.user_id,
        action="COMPANY_UPDATED",
        entity_type="company",
        entity_id=comp.id,
        metadata=body.model_dump(exclude_none=True),
    )
    await db.commit()
    return {"ok": True}


@router.post("/maintenance/purge-expired-recordings")
async def purge_expired_recordings(
    ctx: TenantContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    _ = ctx
    companies = (await db.execute(select(Company))).scalars().all()
    now = datetime.now(timezone.utc)
    purged_total = 0

    for comp in companies:
        cutoff = now - timedelta(days=comp.recording_retention_days)
        calls = (
            await db.execute(
                select(CallLog).where(
                    and_(
                        CallLog.company_id == comp.id,
                        CallLog.started_at < cutoff,
                        CallLog.recording_status == "AVAILABLE",
                    )
                )
            )
        ).scalars().all()
        for c in calls:
            c.recording_url = None
            c.recording_status = "EXPIRED_PURGED"
            purged_total += 1

    await db.commit()
    return {"ok": True, "purged_recordings": purged_total}
