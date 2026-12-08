from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_timeline_event
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor, normalize_phone
from app.core.storage import storage_service
from app.core.tenant import TenantContext, require_module, require_tenant_user
from app.models.auth import User
from app.models.crm import CallLog, CallQaAnalysis, Disposition, Lead, LeadAssignment, LeadStatus
from app.modules.telephony.qa_service import run_call_qa_analysis

router = APIRouter(prefix="/calls", tags=["Call History & QA"])


class ManualCallCreate(BaseModel):
    name: str
    phone: str
    direction: str = "OUTBOUND"  # OUTBOUND | INBOUND
    calling_mode: str = "MANUAL_LOG"  # MANUAL_LOG | VIRTUAL | SIM
    duration_sec: int = 0
    disposition_code: Optional[str] = None
    note: Optional[str] = None
    save_as_lead: bool = True


@router.get("")
async def list_call_history(
    mode: Optional[str] = Query(None, pattern="^(VIRTUAL|SIM|MANUAL_LOG)$"),
    direction: Optional[str] = Query(None, pattern="^(OUTBOUND|INBOUND)$"),
    agent_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    conds = [CallLog.company_id == ctx.company_id]
    if not ctx.is_admin_or_manager:
        conds.append(CallLog.agent_id == ctx.user_id)
    elif agent_id:
        conds.append(CallLog.agent_id == agent_id)
    if mode:
        conds.append(CallLog.calling_mode == mode)
    if direction:
        conds.append(CallLog.direction == direction)

    rows = (
        await db.execute(
            select(CallLog, Lead, User, CallQaAnalysis)
            .outerjoin(Lead, CallLog.lead_id == Lead.id)
            .outerjoin(User, CallLog.agent_id == User.id)
            .outerjoin(
                CallQaAnalysis,
                and_(
                    CallQaAnalysis.call_id == CallLog.id,
                    CallQaAnalysis.company_id == ctx.company_id,
                ),
            )
            .where(and_(*conds))
            .order_by(desc(CallLog.started_at))
            .limit(limit)
        )
    ).all()

    qa_enabled = bool(ctx.enabled_modules.get("call_qa_ai", False))

    return {
        "qa_module_enabled": qa_enabled,
        "items": [
            {
                "id": c.id,
                "lead_id": c.lead_id,
                "lead_name": l.name if l else (c.contact_name or "Manual / Unknown"),
                "phone": get_phone_for_actor(
                    c.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "agent_id": c.agent_id,
                "agent_name": u.full_name if u else "System",
                "direction": c.direction,
                "calling_mode": c.calling_mode,
                "status": c.status,
                "started_at": c.started_at,
                "duration_sec": c.duration_sec,
                "sim_slot": c.sim_slot,
                "recording_status": c.recording_status,
                "has_recording": c.recording_status == "AVAILABLE" and bool(c.recording_url),
                "disposition_code": c.disposition_code,
                "disposition_note": c.disposition_note,
                "qa_score": qa.overall_score if (qa and qa_enabled) else None,
                "qa_sentiment": qa.sentiment if (qa and qa_enabled) else None,
            }
            for c, l, u, qa in rows
        ],
    }


@router.post("/manual")
async def create_manual_call_entry(
    body: ManualCallCreate,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Contact name is required")
    try:
        e164, last10 = normalize_phone(body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    lead = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id,
                Lead.deleted_at.is_(None),
                or_(Lead.phone_e164 == e164, Lead.phone_last10 == last10),
            )
        )
    ).scalar_one_or_none()

    if not lead and body.save_as_lead:
        default_st = (
            await db.execute(
                select(LeadStatus).where(
                    LeadStatus.company_id == ctx.company_id,
                    LeadStatus.is_default.is_(True),
                )
            )
        ).scalar_one_or_none()
        lead = Lead(
            company_id=ctx.company_id,
            name=body.name.strip(),
            phone_e164=e164,
            phone_last10=last10,
            source="Manual Call Entry",
            status_id=default_st.id if default_st else None,
            assigned_to=ctx.user_id,
        )
        db.add(lead)
        await db.flush()
        db.add(
            LeadAssignment(
                company_id=ctx.company_id,
                lead_id=lead.id,
                from_user_id=None,
                to_user_id=ctx.user_id,
                assigned_by_user_id=ctx.user_id,
                reason="Added from manual call entry",
                transfer_type="MANUAL",
            )
        )

    now = datetime.now(timezone.utc)
    disp_code = body.disposition_code.strip() if body.disposition_code else None
    mode = body.calling_mode.upper()
    if mode not in ("MANUAL_LOG", "VIRTUAL", "SIM"):
        mode = "MANUAL_LOG"
    direction = body.direction.upper()
    if direction not in ("OUTBOUND", "INBOUND"):
        direction = "OUTBOUND"

    call = CallLog(
        company_id=ctx.company_id,
        lead_id=lead.id if lead else None,
        agent_id=ctx.user_id,
        direction=direction,
        calling_mode=mode,
        phone_e164=e164,
        contact_name=body.name.strip(),
        status="COMPLETED" if body.duration_sec > 0 else "MISSED",
        started_at=now,
        ended_at=now,
        duration_sec=max(0, body.duration_sec),
        disposition_code=disp_code,
        disposition_note=body.note,
        disposition_submitted_at=now if disp_code else None,
    )
    db.add(call)
    await db.flush()

    if lead:
        lead.last_contacted_at = now
        if disp_code:
            disp = (
                await db.execute(
                    select(Disposition).where(
                        Disposition.company_id == ctx.company_id,
                        Disposition.code == disp_code,
                    )
                )
            ).scalar_one_or_none()
            if disp and disp.auto_status_id:
                lead.status_id = disp.auto_status_id
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="CALL",
            ref_id=call.id,
            summary=f"Manual {direction} call ({call.duration_sec}s)"
            + (f" — {disp_code}" if disp_code else "")
            + (f": {body.note}" if body.note else ""),
            payload={"call_id": call.id, "calling_mode": mode, "duration_sec": call.duration_sec},
        )

    await db.commit()
    return {
        "id": call.id,
        "lead_id": lead.id if lead else None,
        "lead_name": lead.name if lead else body.name.strip(),
        "phone": get_phone_for_actor(e164, actor_role=ctx.role, purpose="DISPLAY"),
    }


@router.get("/{call_id}/recording")
async def get_call_recording(
    call_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(CallLog).where(
        CallLog.id == call_id, CallLog.company_id == ctx.company_id
    )
    if not ctx.is_admin_or_manager:
        q = q.where(CallLog.agent_id == ctx.user_id)
    call = (await db.execute(q)).scalar_one_or_none()
    if not call or not call.recording_url:
        raise HTTPException(status_code=404, detail="Recording not available")

    content, fname = storage_service.read_bytes(call.recording_url)
    media_type = "audio/wav" if fname.endswith(".wav") else "audio/mpeg"
    return Response(content=content, media_type=media_type)


@router.get("/{call_id}/qa")
async def get_call_qa(
    call_id: str,
    ctx: TenantContext = Depends(require_module("call_qa_ai")),
    db: AsyncSession = Depends(get_db),
):
    qa = (
        await db.execute(
            select(CallQaAnalysis).where(
                CallQaAnalysis.company_id == ctx.company_id,
                CallQaAnalysis.call_id == call_id,
            )
        )
    ).scalar_one_or_none()
    if not qa:
        raise HTTPException(status_code=404, detail="QA analysis not generated yet")
    return {
        "id": qa.id,
        "call_id": qa.call_id,
        "overall_score": qa.overall_score,
        "sentiment": qa.sentiment,
        "scores_breakdown": qa.scores_breakdown,
        "keyword_alerts": qa.keyword_alerts,
        "ai_summary": qa.ai_summary,
        "transcript": qa.transcript,
        "created_at": qa.created_at,
    }


@router.post("/{call_id}/qa/analyze")
async def trigger_call_qa_analysis(
    call_id: str,
    ctx: TenantContext = Depends(require_module("call_qa_ai")),
    db: AsyncSession = Depends(get_db),
):
    q = select(CallLog).where(
        CallLog.id == call_id, CallLog.company_id == ctx.company_id
    )
    if not ctx.is_admin_or_manager:
        q = q.where(CallLog.agent_id == ctx.user_id)
    call = (await db.execute(q)).scalar_one_or_none()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    lead_name = "Customer"
    if call.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == call.lead_id))).scalar_one_or_none()
        if lead:
            lead_name = lead.name

    agent_name = "Agent"
    if call.agent_id:
        ag = (await db.execute(select(User).where(User.id == call.agent_id))).scalar_one_or_none()
        if ag:
            agent_name = ag.full_name

    qa = await run_call_qa_analysis(db, call=call, lead_name=lead_name, agent_name=agent_name)
    await db.commit()
    return {
        "id": qa.id,
        "call_id": qa.call_id,
        "overall_score": qa.overall_score,
        "sentiment": qa.sentiment,
        "scores_breakdown": qa.scores_breakdown,
        "keyword_alerts": qa.keyword_alerts,
        "ai_summary": qa.ai_summary,
        "transcript": qa.transcript,
    }
