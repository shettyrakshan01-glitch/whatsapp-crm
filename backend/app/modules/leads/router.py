import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from openpyxl import Workbook
from pydantic import BaseModel
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_timeline_event, create_notification, write_audit_log
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor, normalize_phone
from app.core.realtime import realtime_hub
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import User
from app.models.crm import (
    CallLog,
    Disposition,
    DpdpErasureRequest,
    Followup,
    Lead,
    LeadAssignment,
    LeadStatus,
    LeadTimelineEvent,
)

router = APIRouter(prefix="/leads", tags=["Leads"])


class LeadCreate(BaseModel):
    name: str
    phone: str
    email: Optional[str] = None
    source: Optional[str] = "Manual"
    status_id: Optional[str] = None
    tags: List[str] = []
    custom_fields: Dict[str, Any] = {}
    assigned_to: Optional[str] = None
    note: Optional[str] = None
    dpdp_consent: bool = True
    allow_duplicate: bool = False


class LeadUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    source: Optional[str] = None
    status_id: Optional[str] = None
    tags: Optional[List[str]] = None
    custom_fields: Optional[Dict[str, Any]] = None
    wa_opt_in: Optional[bool] = None
    is_blocked: Optional[bool] = None
    is_paid: Optional[bool] = None


class NoteCreate(BaseModel):
    note: str


class DispositionSubmit(BaseModel):
    disposition_code: str
    note: Optional[str] = None
    next_followup_at: Optional[datetime] = None
    status_id: Optional[str] = None
    duration_sec: int = 0
    calling_mode: str = "MANUAL_LOG"  # VIRTUAL | SIM | MANUAL_LOG


class BulkAllocateRequest(BaseModel):
    lead_ids: List[str]
    mode: str = "EQUAL_SPLIT"  # SINGLE | EQUAL_SPLIT | CUSTOM_COUNT
    agent_ids: List[str] = []
    custom_counts: Dict[str, int] = {}
    reason: str = "Bulk allocation"


class TransferRequest(BaseModel):
    lead_ids: List[str]
    to_user_id: str
    reason: str


class AllocateUnassignedRequest(BaseModel):
    agent_ids: List[str]
    reason: str = "Equal split round-robin"


class TransferByAgentRequest(BaseModel):
    from_user_id: str
    to_user_id: str
    reason: str


class DpdpEraseRequest(BaseModel):
    reason: str = "Donor requested deletion under DPDP Act"


def _serialize_lead(
    lead: Lead,
    *,
    status_map: Dict[str, LeadStatus],
    user_map: Dict[str, User],
    actor_role: str,
) -> Dict[str, Any]:
    st = status_map.get(lead.status_id) if lead.status_id else None
    ag = user_map.get(lead.assigned_to) if lead.assigned_to else None
    return {
        "id": lead.id,
        "name": lead.name,
        "phone": get_phone_for_actor(lead.phone_e164, actor_role=actor_role, purpose="DISPLAY"),
        "email": lead.email,
        "source": lead.source,
        "status_id": lead.status_id,
        "status_name": st.name if st else "New",
        "status_slug": st.slug if st else "new",
        "status_color": st.color_badge if st else "blue",
        "tags": lead.tags or [],
        "custom_fields": lead.custom_fields or {},
        "assigned_to": lead.assigned_to,
        "assigned_agent_name": ag.full_name if ag else "Unassigned",
        "next_followup_at": lead.next_followup_at,
        "last_contacted_at": lead.last_contacted_at,
        "wa_opt_in": lead.wa_opt_in,
        "is_blocked": lead.is_blocked,
        "is_paid": lead.is_paid,
        "dpdp_consent_at": lead.dpdp_consent_at,
        "created_at": lead.created_at,
        "updated_at": lead.updated_at,
    }


async def _load_company_maps(db: AsyncSession, company_id: str):
    statuses = (
        await db.execute(
            select(LeadStatus)
            .where(LeadStatus.company_id == company_id)
            .order_by(LeadStatus.sort_order.asc())
        )
    ).scalars().all()
    users = (
        await db.execute(select(User).where(User.company_id == company_id))
    ).scalars().all()
    return {s.id: s for s in statuses}, {u.id: u for u in users}


async def _get_lead_for_actor(
    db: AsyncSession, ctx: TenantContext, lead_id: str
) -> Lead:
    q = select(Lead).where(
        Lead.id == lead_id,
        Lead.company_id == ctx.company_id,
        Lead.deleted_at.is_(None),
    )
    if not ctx.is_admin_or_manager:
        q = q.where(Lead.assigned_to == ctx.user_id)
    lead = (await db.execute(q)).scalar_one_or_none()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found or access denied")
    return lead


def _build_lead_filters(
    ctx: TenantContext,
    *,
    search: Optional[str],
    status_slug: Optional[str],
    status_map: Dict[str, LeadStatus],
    assigned_to: Optional[str],
    source: Optional[str],
    tag: Optional[str],
):
    conditions = [
        Lead.company_id == ctx.company_id,
        Lead.deleted_at.is_(None),
    ]
    if not ctx.is_admin_or_manager:
        conditions.append(Lead.assigned_to == ctx.user_id)
    elif assigned_to:
        if assigned_to == "UNASSIGNED":
            conditions.append(Lead.assigned_to.is_(None))
        else:
            conditions.append(Lead.assigned_to == assigned_to)

    if status_slug and status_slug.lower() != "all":
        matching_ids = [
            sid for sid, s in status_map.items() if s.slug.lower() == status_slug.lower()
        ]
        if matching_ids:
            conditions.append(Lead.status_id.in_(matching_ids))
        else:
            conditions.append(Lead.id == "__none__")

    if source:
        conditions.append(Lead.source == source)

    if search and search.strip():
        term = f"%{search.strip()}%"
        conditions.append(
            or_(
                Lead.name.ilike(term),
                Lead.phone_e164.ilike(term),
                Lead.phone_last10.ilike(term),
                Lead.email.ilike(term),
            )
        )
    _ = tag
    return conditions


@router.get("")
async def list_leads(
    search: Optional[str] = None,
    status_slug: Optional[str] = None,
    assigned_to: Optional[str] = None,
    source: Optional[str] = None,
    tag: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    status_map, user_map = await _load_company_maps(db, ctx.company_id)
    conditions = _build_lead_filters(
        ctx,
        search=search,
        status_slug=status_slug,
        status_map=status_map,
        assigned_to=assigned_to,
        source=source,
        tag=tag,
    )

    total = (
        await db.execute(select(func.count(Lead.id)).where(and_(*conditions)))
    ).scalar_one()

    rows = (
        await db.execute(
            select(Lead)
            .where(and_(*conditions))
            .order_by(desc(Lead.updated_at), desc(Lead.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    items = [
        _serialize_lead(l, status_map=status_map, user_map=user_map, actor_role=ctx.role)
        for l in rows
    ]
    if tag:
        items = [it for it in items if tag.lower() in [t.lower() for t in it["tags"]]]

    # Status tab counts for left column
    base_conditions = [Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)]
    if not ctx.is_admin_or_manager:
        base_conditions.append(Lead.assigned_to == ctx.user_id)
    elif assigned_to and assigned_to != "UNASSIGNED":
        base_conditions.append(Lead.assigned_to == assigned_to)

    count_rows = (
        await db.execute(
            select(Lead.status_id, func.count(Lead.id))
            .where(and_(*base_conditions))
            .group_by(Lead.status_id)
        )
    ).all()
    counts_by_slug: Dict[str, int] = {"all": sum(c for _, c in count_rows)}
    for sid, cnt in count_rows:
        st = status_map.get(sid)
        if st:
            counts_by_slug[st.slug] = cnt

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "status_counts": counts_by_slug,
        "statuses": [
            {
                "id": s.id,
                "name": s.name,
                "slug": s.slug,
                "color_badge": s.color_badge,
                "is_default": s.is_default,
            }
            for s in status_map.values()
        ],
    }


@router.get("/export")
async def export_leads(
    format: str = Query("csv", pattern="^(csv|xlsx|pdf)$"),
    search: Optional[str] = None,
    status_slug: Optional[str] = None,
    assigned_to: Optional[str] = None,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    status_map, user_map = await _load_company_maps(db, ctx.company_id)
    conditions = _build_lead_filters(
        ctx,
        search=search,
        status_slug=status_slug,
        status_map=status_map,
        assigned_to=assigned_to,
        source=None,
        tag=None,
    )
    rows = (
        await db.execute(
            select(Lead).where(and_(*conditions)).order_by(desc(Lead.created_at)).limit(5000)
        )
    ).scalars().all()

    data = [
        _serialize_lead(l, status_map=status_map, user_map=user_map, actor_role=ctx.role)
        for l in rows
    ]

    headers = ["Name", "Phone", "Email", "Status", "Assigned Agent", "Source", "Tags"]
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        for d in data:
            writer.writerow(
                [
                    d["name"],
                    d["phone"] or "",
                    d["email"] or "",
                    d["status_name"],
                    d["assigned_agent_name"],
                    d["source"] or "",
                    ", ".join(d["tags"]),
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="leads_export.csv"'},
        )

    if format == "xlsx":
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"
        ws.append(headers)
        for d in data:
            ws.append(
                [
                    d["name"],
                    d["phone"] or "",
                    d["email"] or "",
                    d["status_name"],
                    d["assigned_agent_name"],
                    d["source"] or "",
                    ", ".join(d["tags"]),
                ]
            )
        out = io.BytesIO()
        wb.save(out)
        return Response(
            content=out.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="leads_export.xlsx"'},
        )

    # PDF export
    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=landscape(A4))
    y = 550
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, "PulseDesk CRM - Leads Export")
    y -= 28
    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "Name | Phone | Status | Assigned Agent | Source")
    y -= 16
    c.setFont("Helvetica", 9)
    for d in data[:200]:
        if y < 40:
            c.showPage()
            y = 550
        line = f"{d['name']} | {d['phone'] or ''} | {d['status_name']} | {d['assigned_agent_name']} | {d['source'] or ''}"
        c.drawString(40, y, line[:120])
        y -= 14
    c.save()
    return Response(
        content=pdf_buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="leads_export.pdf"'},
    )


@router.post("")
async def create_lead(
    body: LeadCreate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        e164, last10 = normalize_phone(body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not body.allow_duplicate:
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
            raise HTTPException(
                status_code=409,
                detail=f"Duplicate phone number matches existing lead '{existing.name}'",
            )

    status_id = body.status_id
    if not status_id:
        default_st = (
            await db.execute(
                select(LeadStatus).where(
                    LeadStatus.company_id == ctx.company_id,
                    LeadStatus.is_default.is_(True),
                )
            )
        ).scalar_one_or_none()
        status_id = default_st.id if default_st else None

    assigned_to = body.assigned_to if ctx.is_admin_or_manager else ctx.user_id
    now = datetime.now(timezone.utc)
    lead = Lead(
        company_id=ctx.company_id,
        name=body.name.strip(),
        phone_e164=e164,
        phone_last10=last10,
        email=body.email,
        source=body.source,
        status_id=status_id,
        tags=body.tags,
        custom_fields=body.custom_fields,
        assigned_to=assigned_to,
        dpdp_consent_at=now if body.dpdp_consent else None,
        dpdp_consent_source="Manual Entry" if body.dpdp_consent else None,
    )
    db.add(lead)
    await db.flush()

    if assigned_to:
        db.add(
            LeadAssignment(
                company_id=ctx.company_id,
                lead_id=lead.id,
                from_user_id=None,
                to_user_id=assigned_to,
                assigned_by_user_id=ctx.user_id,
                reason="Lead created",
                transfer_type="MANUAL",
            )
        )
        if assigned_to != ctx.user_id:
            await create_notification(
                db,
                company_id=ctx.company_id,
                user_id=assigned_to,
                notif_type="LEAD_ASSIGNED",
                title="New lead assigned",
                body=f"{lead.name} has been assigned to you.",
                entity_type="lead",
                entity_id=lead.id,
            )

    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="NOTE",
        summary=body.note or f"Lead created (source: {body.source or 'Manual'})",
        payload={"note": body.note} if body.note else {},
    )
    await db.commit()

    status_map, user_map = await _load_company_maps(db, ctx.company_id)
    return _serialize_lead(lead, status_map=status_map, user_map=user_map, actor_role=ctx.role)


@router.get("/allocation-summary")
async def get_allocation_summary(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    unassigned_count = (
        await db.execute(
            select(func.count(Lead.id)).where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                Lead.assigned_to.is_(None),
            )
        )
    ).scalar_one()
    total_leads = (
        await db.execute(
            select(func.count(Lead.id)).where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
            )
        )
    ).scalar_one()
    recent_rows = (
        await db.execute(
            select(LeadAssignment)
            .where(LeadAssignment.company_id == ctx.company_id)
            .order_by(desc(LeadAssignment.created_at))
            .limit(8)
        )
    ).scalars().all()
    _, user_map = await _load_company_maps(db, ctx.company_id)

    return {
        "unassigned_count": unassigned_count,
        "total_leads": total_leads,
        "recent_allocations": [
            {
                "id": r.id,
                "transfer_type": r.transfer_type,
                "from_user_name": user_map[r.from_user_id].full_name
                if r.from_user_id and r.from_user_id in user_map
                else "Unassigned",
                "to_user_name": user_map[r.to_user_id].full_name
                if r.to_user_id and r.to_user_id in user_map
                else "Unknown",
                "reason": r.reason,
                "created_at": r.created_at,
            }
            for r in recent_rows
        ],
    }


@router.get("/{lead_id}")
async def get_lead_detail(
    lead_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_for_actor(db, ctx, lead_id)
    status_map, user_map = await _load_company_maps(db, ctx.company_id)

    events = (
        await db.execute(
            select(LeadTimelineEvent)
            .where(
                LeadTimelineEvent.company_id == ctx.company_id,
                LeadTimelineEvent.lead_id == lead.id,
            )
            .order_by(desc(LeadTimelineEvent.created_at))
            .limit(200)
        )
    ).scalars().all()

    assignments = (
        await db.execute(
            select(LeadAssignment)
            .where(
                LeadAssignment.company_id == ctx.company_id,
                LeadAssignment.lead_id == lead.id,
            )
            .order_by(desc(LeadAssignment.created_at))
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
        "lead": _serialize_lead(
            lead, status_map=status_map, user_map=user_map, actor_role=ctx.role
        ),
        "timeline": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "summary": e.summary,
                "payload": e.payload,
                "actor_name": user_map[e.actor_user_id].full_name
                if e.actor_user_id in user_map
                else "System",
                "created_at": e.created_at,
            }
            for e in events
        ],
        "assignment_history": [
            {
                "id": a.id,
                "from_agent": user_map[a.from_user_id].full_name
                if a.from_user_id in user_map
                else "Unassigned",
                "to_agent": user_map[a.to_user_id].full_name
                if a.to_user_id in user_map
                else "Unassigned",
                "assigned_by": user_map[a.assigned_by_user_id].full_name
                if a.assigned_by_user_id in user_map
                else "System",
                "reason": a.reason,
                "transfer_type": a.transfer_type,
                "created_at": a.created_at,
            }
            for a in assignments
        ],
        "dispositions": [
            {
                "id": d.id,
                "code": d.code,
                "label": d.label,
                "requires_followup": d.requires_followup,
                "auto_status_id": d.auto_status_id,
            }
            for d in dispositions
        ],
    }


@router.patch("/{lead_id}")
async def update_lead(
    lead_id: str,
    body: LeadUpdate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_for_actor(db, ctx, lead_id)
    status_map, user_map = await _load_company_maps(db, ctx.company_id)

    if body.name is not None:
        lead.name = body.name.strip()
    if body.phone is not None:
        e164, last10 = normalize_phone(body.phone)
        lead.phone_e164 = e164
        lead.phone_last10 = last10
    if body.email is not None:
        lead.email = body.email
    if body.source is not None:
        lead.source = body.source
    if body.tags is not None:
        lead.tags = body.tags
    if body.custom_fields is not None:
        merged = dict(lead.custom_fields or {})
        merged.update(body.custom_fields)
        lead.custom_fields = merged
    if body.wa_opt_in is not None:
        lead.wa_opt_in = body.wa_opt_in
        lead.wa_opt_in_at = datetime.now(timezone.utc) if body.wa_opt_in else None
    if body.is_blocked is not None:
        lead.is_blocked = body.is_blocked
    if body.is_paid is not None:
        lead.is_paid = body.is_paid

    if body.status_id is not None and body.status_id != lead.status_id:
        old_st = status_map.get(lead.status_id)
        new_st = status_map.get(body.status_id)
        if not new_st:
            raise HTTPException(status_code=400, detail="Invalid status_id")
        lead.status_id = new_st.id
        if new_st.is_converted_stage:
            lead.is_paid = True
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="STATUS_CHANGE",
            summary=f"Status changed from {old_st.name if old_st else 'None'} to {new_st.name}",
            payload={"from_status": old_st.name if old_st else None, "to_status": new_st.name},
        )
        if lead.assigned_to and lead.assigned_to != ctx.user_id:
            await create_notification(
                db,
                company_id=ctx.company_id,
                user_id=lead.assigned_to,
                notif_type="STATUS_CHANGED",
                title=f"Lead status updated: {lead.name}",
                body=f"Status changed to {new_st.name}",
                entity_type="lead",
                entity_id=lead.id,
            )

    await db.commit()
    return _serialize_lead(lead, status_map=status_map, user_map=user_map, actor_role=ctx.role)


@router.post("/{lead_id}/notes")
async def add_note(
    lead_id: str,
    body: NoteCreate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_for_actor(db, ctx, lead_id)
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="Note cannot be empty")
    lead.last_contacted_at = datetime.now(timezone.utc)
    ev = await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="NOTE",
        summary=body.note.strip(),
        payload={"note": body.note.strip()},
    )
    await db.commit()
    return {"id": ev.id, "summary": ev.summary, "created_at": ev.created_at}


@router.post("/{lead_id}/disposition")
async def submit_disposition(
    lead_id: str,
    body: DispositionSubmit,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_for_actor(db, ctx, lead_id)
    disp = (
        await db.execute(
            select(Disposition).where(
                Disposition.company_id == ctx.company_id,
                Disposition.code == body.disposition_code,
            )
        )
    ).scalar_one_or_none()
    if not disp:
        raise HTTPException(status_code=400, detail="Invalid disposition code")

    now = datetime.now(timezone.utc)
    call = CallLog(
        company_id=ctx.company_id,
        lead_id=lead.id,
        agent_id=ctx.user_id,
        direction="OUTBOUND",
        calling_mode=body.calling_mode,
        phone_e164=lead.phone_e164,
        status="COMPLETED",
        started_at=now,
        ended_at=now,
        duration_sec=max(0, body.duration_sec),
        disposition_code=disp.code,
        disposition_note=body.note,
        disposition_submitted_at=now,
    )
    db.add(call)
    await db.flush()

    lead.last_contacted_at = now
    new_status_id = body.status_id or disp.auto_status_id
    if new_status_id and new_status_id != lead.status_id:
        lead.status_id = new_status_id
        st = (
            await db.execute(
                select(LeadStatus).where(
                    LeadStatus.id == new_status_id, LeadStatus.company_id == ctx.company_id
                )
            )
        ).scalar_one_or_none()
        if st and st.is_converted_stage:
            lead.is_paid = True

    if body.next_followup_at:
        lead.next_followup_at = body.next_followup_at
        db.add(
            Followup(
                company_id=ctx.company_id,
                lead_id=lead.id,
                assigned_to=lead.assigned_to or ctx.user_id,
                scheduled_at=body.next_followup_at,
                status="PENDING",
                source="DISPOSITION",
                note=body.note or f"Follow-up after {disp.label}",
            )
        )

    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="DISPOSITION",
        ref_id=call.id,
        summary=f"Disposition: {disp.label}" + (f" — {body.note}" if body.note else ""),
        payload={
            "disposition_code": disp.code,
            "disposition_label": disp.label,
            "note": body.note,
            "next_followup_at": body.next_followup_at.isoformat() if body.next_followup_at else None,
            "duration_sec": body.duration_sec,
        },
    )
    await db.commit()
    return {"ok": True, "call_id": call.id, "disposition": disp.label}


async def _execute_allocation(
    db: AsyncSession,
    *,
    ctx: TenantContext,
    assignments_plan: List[tuple[Lead, str]],
    user_map: Dict[str, User],
    reason: str,
    transfer_type: str,
    audit_action: str,
    audit_mode: str,
) -> Dict[str, Any]:
    counts_per_agent: Dict[str, int] = {}
    for lead, to_uid in assignments_plan:
        from_uid = lead.assigned_to
        lead.assigned_to = to_uid
        counts_per_agent[to_uid] = counts_per_agent.get(to_uid, 0) + 1
        db.add(
            LeadAssignment(
                company_id=ctx.company_id,
                lead_id=lead.id,
                from_user_id=from_uid,
                to_user_id=to_uid,
                assigned_by_user_id=ctx.user_id,
                reason=reason,
                transfer_type=transfer_type,
            )
        )
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="ASSIGNMENT",
            summary=f"Allocated to {user_map[to_uid].full_name} ({reason})",
            payload={"from_user_id": from_uid, "to_user_id": to_uid},
        )

    for uid, cnt in counts_per_agent.items():
        await create_notification(
            db,
            company_id=ctx.company_id,
            user_id=uid,
            notif_type="LEAD_ASSIGNED",
            title=f"{cnt} new leads assigned",
            body=reason,
            entity_type="leads",
        )
        await realtime_hub.send_to_user(
            ctx.company_id,
            uid,
            {"type": "NOTIFICATION", "title": f"{cnt} new leads assigned"},
        )

    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action=audit_action,
        entity_type="lead",
        metadata={"mode": audit_mode, "counts": counts_per_agent},
    )
    await db.commit()
    return {"ok": True, "allocated": len(assignments_plan), "distribution": counts_per_agent}


async def _execute_transfer(
    db: AsyncSession,
    *,
    ctx: TenantContext,
    leads: List[Lead],
    target: User,
    reason: str,
    transfer_type: str,
    audit_action: str,
) -> Dict[str, Any]:
    for lead in leads:
        from_uid = lead.assigned_to
        lead.assigned_to = target.id
        db.add(
            LeadAssignment(
                company_id=ctx.company_id,
                lead_id=lead.id,
                from_user_id=from_uid,
                to_user_id=target.id,
                assigned_by_user_id=ctx.user_id,
                reason=reason,
                transfer_type=transfer_type,
            )
        )
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="ASSIGNMENT",
            summary=f"Transferred to {target.full_name} — Reason: {reason}",
            payload={"from_user_id": from_uid, "to_user_id": target.id, "reason": reason},
        )

        # Transfer pending follow-ups to new agent so history + tasks stay intact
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
            fu.assigned_to = target.id

    await create_notification(
        db,
        company_id=ctx.company_id,
        user_id=target.id,
        notif_type="LEAD_ASSIGNED",
        title=f"{len(leads)} lead(s) transferred to you",
        body=f"Reason: {reason}",
        entity_type="leads",
    )
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action=audit_action,
        entity_type="lead",
        metadata={"count": len(leads), "to_user_id": target.id, "reason": reason},
    )
    await db.commit()
    return {"ok": True, "transferred_count": len(leads)}


@router.post("/allocate")
async def bulk_allocate_leads(
    body: BulkAllocateRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    if not body.lead_ids:
        raise HTTPException(status_code=400, detail="lead_ids required")

    leads = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id,
                Lead.id.in_(body.lead_ids),
                Lead.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    if not leads:
        raise HTTPException(status_code=404, detail="No matching leads found")

    target_ids = (
        list(body.custom_counts.keys()) if body.mode == "CUSTOM_COUNT" else body.agent_ids
    )
    if not target_ids:
        raise HTTPException(status_code=400, detail="Select at least one employee")

    users = (
        await db.execute(
            select(User).where(
                User.company_id == ctx.company_id,
                User.id.in_(target_ids),
                User.is_active.is_(True),
            )
        )
    ).scalars().all()
    user_map = {u.id: u for u in users}
    if len(user_map) != len(set(target_ids)):
        raise HTTPException(status_code=404, detail="Invalid or inactive target employee")

    assignments_plan: List[tuple[Lead, str]] = []
    if body.mode == "SINGLE":
        for l in leads:
            assignments_plan.append((l, target_ids[0]))
    elif body.mode == "EQUAL_SPLIT":
        for idx, l in enumerate(leads):
            assignments_plan.append((l, target_ids[idx % len(target_ids)]))
    elif body.mode == "CUSTOM_COUNT":
        cursor = 0
        for uid, cnt in body.custom_counts.items():
            for _ in range(max(0, cnt)):
                if cursor >= len(leads):
                    break
                assignments_plan.append((leads[cursor], uid))
                cursor += 1
    else:
        raise HTTPException(status_code=400, detail="Invalid allocation mode")

    return await _execute_allocation(
        db,
        ctx=ctx,
        assignments_plan=assignments_plan,
        user_map=user_map,
        reason=body.reason,
        transfer_type="BULK_ALLOCATE",
        audit_action="BULK_ALLOCATE_LEADS",
        audit_mode=body.mode,
    )


@router.post("/allocate-unassigned")
async def allocate_unassigned_leads(
    body: AllocateUnassignedRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    if not body.agent_ids:
        raise HTTPException(status_code=400, detail="Select at least one telecaller")

    users = (
        await db.execute(
            select(User).where(
                User.company_id == ctx.company_id,
                User.id.in_(body.agent_ids),
                User.is_active.is_(True),
            )
        )
    ).scalars().all()
    user_map = {u.id: u for u in users}
    if len(user_map) != len(set(body.agent_ids)):
        raise HTTPException(status_code=404, detail="Invalid or inactive target employee")

    leads = (
        await db.execute(
            select(Lead)
            .where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                Lead.assigned_to.is_(None),
            )
            .order_by(Lead.created_at.asc())
        )
    ).scalars().all()
    if not leads:
        raise HTTPException(status_code=400, detail="No unassigned leads available to distribute")

    assignments_plan = [
        (lead, body.agent_ids[idx % len(body.agent_ids)]) for idx, lead in enumerate(leads)
    ]
    return await _execute_allocation(
        db,
        ctx=ctx,
        assignments_plan=assignments_plan,
        user_map=user_map,
        reason=body.reason.strip() or "Equal split round-robin",
        transfer_type="EQUAL_SPLIT",
        audit_action="ALLOCATE_UNASSIGNED_EQUAL_SPLIT",
        audit_mode="EQUAL_SPLIT",
    )


@router.post("/transfer")
async def transfer_leads(
    body: TransferRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="Transfer reason is required")
    target = (
        await db.execute(
            select(User).where(
                User.id == body.to_user_id,
                User.company_id == ctx.company_id,
                User.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Target employee not found")

    leads = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id,
                Lead.id.in_(body.lead_ids),
                Lead.deleted_at.is_(None),
            )
        )
    ).scalars().all()

    return await _execute_transfer(
        db,
        ctx=ctx,
        leads=leads,
        target=target,
        reason=body.reason.strip(),
        transfer_type="TRANSFER",
        audit_action="TRANSFER_LEADS",
    )


@router.post("/transfer-by-agent")
async def transfer_all_leads_between_agents(
    body: TransferByAgentRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="Transfer reason is required")
    if body.from_user_id == body.to_user_id:
        raise HTTPException(status_code=400, detail="Source and target agents must be different")

    target = (
        await db.execute(
            select(User).where(
                User.id == body.to_user_id,
                User.company_id == ctx.company_id,
                User.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Target employee not found")

    leads = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id,
                Lead.assigned_to == body.from_user_id,
                Lead.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    if not leads:
        raise HTTPException(status_code=400, detail="Selected source agent has 0 assigned leads")

    return await _execute_transfer(
        db,
        ctx=ctx,
        leads=leads,
        target=target,
        reason=body.reason.strip(),
        transfer_type="AGENT_TRANSFER",
        audit_action="TRANSFER_ALL_BY_AGENT",
    )


@router.post("/{lead_id}/dpdp-erase")
async def dpdp_erase_lead(
    lead_id: str,
    body: DpdpEraseRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_for_actor(db, ctx, lead_id)
    now = datetime.now(timezone.utc)
    lead.name = f"Erased Donor ({lead.id[:6]})"
    lead.phone_e164 = f"+00000{lead.id[:8]}"
    lead.phone_last10 = "0000000000"
    lead.email = None
    lead.custom_fields = {}
    lead.is_blocked = True
    lead.wa_opt_in = False
    lead.deleted_at = now

    db.add(
        DpdpErasureRequest(
            company_id=ctx.company_id,
            lead_id=lead.id,
            requested_by=ctx.user_id,
            reason=body.reason,
        )
    )
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="DPDP_ERASURE",
        entity_type="lead",
        entity_id=lead.id,
        metadata={"reason": body.reason},
    )
    await db.commit()
    return {"ok": True, "message": "Lead anonymized and erased under DPDP Act"}
