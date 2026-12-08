from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import Company
from app.models.crm import Disposition, Followup, Lead, LeadCustomField, LeadStatus
from app.models.whatsapp import WhatsAppConversation

router = APIRouter(tags=["Settings & Summary"])


class LeadStatusCreate(BaseModel):
    name: str
    color_badge: str = "blue"
    is_converted_stage: bool = False


class CustomFieldCreate(BaseModel):
    field_key: str
    label: str
    field_type: str = "TEXT"
    options: List[str] = []
    is_required: bool = False


class CompanySettingsUpdate(BaseModel):
    calling_mode: Optional[str] = None
    session_timeout_minutes: Optional[int] = None
    recording_retention_days: Optional[int] = None
    consent_announcement_enabled: Optional[bool] = None


@router.get("/dashboard/summary")
async def get_phase1_dashboard_summary(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow_start = today_start + timedelta(days=1)

    lead_conds = [Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)]
    fu_conds = [Followup.company_id == ctx.company_id, Followup.status == "PENDING"]
    if not ctx.is_admin_or_manager:
        lead_conds.append(Lead.assigned_to == ctx.user_id)
        fu_conds.append(Followup.assigned_to == ctx.user_id)

    total_leads = (
        await db.execute(select(func.count(Lead.id)).where(and_(*lead_conds)))
    ).scalar_one()

    converted_stage_ids = (
        await db.execute(
            select(LeadStatus.id).where(
                LeadStatus.company_id == ctx.company_id,
                LeadStatus.is_converted_stage.is_(True),
            )
        )
    ).scalars().all()

    converted_leads = 0
    if converted_stage_ids:
        converted_leads = (
            await db.execute(
                select(func.count(Lead.id)).where(
                    and_(*lead_conds, Lead.status_id.in_(converted_stage_ids))
                )
            )
        ).scalar_one()

    due_today = (
        await db.execute(
            select(func.count(Followup.id)).where(
                and_(
                    *fu_conds,
                    Followup.scheduled_at >= today_start,
                    Followup.scheduled_at < tomorrow_start,
                )
            )
        )
    ).scalar_one()

    overdue = (
        await db.execute(
            select(func.count(Followup.id)).where(
                and_(*fu_conds, Followup.scheduled_at < now)
            )
        )
    ).scalar_one()

    # Distribution by status
    statuses = (
        await db.execute(
            select(LeadStatus)
            .where(LeadStatus.company_id == ctx.company_id)
            .order_by(LeadStatus.sort_order.asc())
        )
    ).scalars().all()
    dist_rows = (
        await db.execute(
            select(Lead.status_id, func.count(Lead.id))
            .where(and_(*lead_conds))
            .group_by(Lead.status_id)
        )
    ).all()
    dist_map = {sid: cnt for sid, cnt in dist_rows}

    conv_conds = [WhatsAppConversation.company_id == ctx.company_id]
    if not ctx.is_admin_or_manager:
        conv_conds.append(WhatsAppConversation.assigned_to == ctx.user_id)
    inbox_unread = (
        await db.execute(
            select(func.coalesce(func.sum(WhatsAppConversation.unread_count), 0)).where(
                and_(*conv_conds)
            )
        )
    ).scalar_one()

    return {
        "cards": {
            "total_leads": total_leads,
            "converted_leads": converted_leads,
            "followups_due_today": due_today,
            "overdue_followups": overdue,
        },
        "status_distribution": [
            {
                "id": s.id,
                "name": s.name,
                "slug": s.slug,
                "color_badge": s.color_badge,
                "count": dist_map.get(s.id, 0),
                "percentage": round((dist_map.get(s.id, 0) / total_leads) * 100, 1)
                if total_leads
                else 0,
            }
            for s in statuses
        ],
        "sidebar_counts": {
            "leads": total_leads,
            "followups": due_today + overdue,
            "inbox_unread": int(inbox_unread or 0),
        },
    }


@router.get("/settings/metadata")
async def get_crm_metadata(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(select(Company).where(Company.id == ctx.company_id))
    ).scalar_one()
    statuses = (
        await db.execute(
            select(LeadStatus)
            .where(LeadStatus.company_id == ctx.company_id)
            .order_by(LeadStatus.sort_order.asc())
        )
    ).scalars().all()
    custom_fields = (
        await db.execute(
            select(LeadCustomField).where(
                LeadCustomField.company_id == ctx.company_id,
                LeadCustomField.is_active.is_(True),
            )
        )
    ).scalars().all()
    dispositions = (
        await db.execute(
            select(Disposition)
            .where(
                Disposition.company_id == ctx.company_id,
                Disposition.is_active.is_(True),
            )
            .order_by(Disposition.sort_order.asc())
        )
    ).scalars().all()

    return {
        "company": {
            "id": comp.id,
            "name": comp.name,
            "slug": comp.slug,
            "calling_mode": comp.calling_mode,
            "session_timeout_minutes": comp.session_timeout_minutes,
            "recording_retention_days": comp.recording_retention_days,
            "consent_announcement_enabled": comp.consent_announcement_enabled,
        },
        "statuses": [
            {
                "id": s.id,
                "name": s.name,
                "slug": s.slug,
                "color_badge": s.color_badge,
                "is_default": s.is_default,
                "is_converted_stage": s.is_converted_stage,
            }
            for s in statuses
        ],
        "custom_fields": [
            {
                "id": f.id,
                "field_key": f.field_key,
                "label": f.label,
                "field_type": f.field_type,
                "options": f.options,
                "is_required": f.is_required,
            }
            for f in custom_fields
        ],
        "dispositions": [
            {
                "id": d.id,
                "code": d.code,
                "label": d.label,
                "requires_followup": d.requires_followup,
            }
            for d in dispositions
        ],
    }


@router.post("/settings/statuses")
async def create_lead_status(
    body: LeadStatusCreate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    slug = body.name.strip().lower().replace(" ", "-")
    dup = (
        await db.execute(
            select(LeadStatus).where(
                LeadStatus.company_id == ctx.company_id, LeadStatus.slug == slug
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Status already exists")
    st = LeadStatus(
        company_id=ctx.company_id,
        name=body.name.strip(),
        slug=slug,
        color_badge=body.color_badge,
        is_converted_stage=body.is_converted_stage,
        sort_order=50,
    )
    db.add(st)
    await db.commit()
    return {"id": st.id, "name": st.name, "slug": st.slug}


@router.post("/settings/custom-fields")
async def create_custom_field(
    body: CustomFieldCreate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    key = body.field_key.strip().lower().replace(" ", "_")
    dup = (
        await db.execute(
            select(LeadCustomField).where(
                LeadCustomField.company_id == ctx.company_id,
                LeadCustomField.field_key == key,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Custom field key already exists")
    cf = LeadCustomField(
        company_id=ctx.company_id,
        field_key=key,
        label=body.label.strip(),
        field_type=body.field_type,
        options=body.options,
        is_required=body.is_required,
    )
    db.add(cf)
    await db.commit()
    return {"id": cf.id, "field_key": cf.field_key, "label": cf.label}


@router.patch("/settings/company")
async def update_company_settings(
    body: CompanySettingsUpdate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(select(Company).where(Company.id == ctx.company_id))
    ).scalar_one()
    if body.calling_mode in ("VIRTUAL", "SIM"):
        comp.calling_mode = body.calling_mode
    if body.session_timeout_minutes is not None:
        comp.session_timeout_minutes = max(5, min(1440, body.session_timeout_minutes))
    if body.recording_retention_days is not None:
        comp.recording_retention_days = max(7, min(3650, body.recording_retention_days))
    if body.consent_announcement_enabled is not None:
        comp.consent_announcement_enabled = body.consent_announcement_enabled
    await db.commit()
    return {"ok": True}
