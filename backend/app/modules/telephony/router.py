from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from pydantic import BaseModel
from sqlalchemy import and_, asc, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.activity import transition_agent_presence
from app.core.audit import add_timeline_event, create_notification, write_audit_log
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor, normalize_phone
from app.core.realtime import realtime_hub
from app.core.storage import storage_service
from app.core.tenant import TenantContext, require_roles, require_tenant_user
from app.models.auth import Company, Plan, User
from app.models.crm import (
    CallLog,
    Disposition,
    Followup,
    Lead,
    LeadStatus,
    LeadTimelineEvent,
    TelephonyConfig,
)
from app.modules.notifications.fcm import dispatch_push_notification
from app.modules.telephony.mock_provider import (
    generate_mock_wav_bytes,
    get_telephony_provider,
)

router = APIRouter(prefix="/telephony", tags=["Telephony & Calling"])


class InitiateCallRequest(BaseModel):
    lead_id: Optional[str] = None
    phone: Optional[str] = None
    name: Optional[str] = None
    save_as_lead: bool = False
    calling_mode: Optional[str] = None


class CallDispositionRequest(BaseModel):
    disposition_code: str
    note: Optional[str] = None
    next_followup_at: Optional[datetime] = None
    status_id: Optional[str] = None
    customer_name: Optional[str] = None


class MockSimulateRequest(BaseModel):
    event: str  # CONNECTED | COMPLETED | MISSED | INBOUND_CALL
    call_id: Optional[str] = None
    from_phone: Optional[str] = None
    duration_sec: int = 42


class SimCallItem(BaseModel):
    dedup_key: str
    phone: str
    direction: str = "OUTBOUND"
    status: str = "COMPLETED"
    started_at: datetime
    ended_at: Optional[datetime] = None
    duration_sec: int = 0
    sim_slot: Optional[int] = None


class SimSyncRequest(BaseModel):
    calls: List[SimCallItem]


class TelephonySettingsUpdate(BaseModel):
    provider: Optional[str] = None
    virtual_number: Optional[str] = None
    calling_mode: Optional[str] = None
    manual_dialing_enabled: Optional[bool] = None
    working_hours: Optional[Dict[str, Any]] = None
    daily_dialer_limit: Optional[int] = None


async def _get_or_create_config(db: AsyncSession, company_id: str) -> TelephonyConfig:
    cfg = (
        await db.execute(
            select(TelephonyConfig).where(TelephonyConfig.company_id == company_id)
        )
    ).scalar_one_or_none()
    if not cfg:
        cfg = TelephonyConfig(company_id=company_id, provider="MOCK")
        db.add(cfg)
        await db.flush()
    return cfg


async def _get_pending_disposition_call(
    db: AsyncSession, company_id: str, agent_id: str
) -> Optional[CallLog]:
    return (
        await db.execute(
            select(CallLog)
            .where(
                CallLog.company_id == company_id,
                CallLog.agent_id == agent_id,
                CallLog.status.in_(["COMPLETED", "MISSED", "BUSY", "NO_ANSWER"]),
                CallLog.disposition_submitted_at.is_(None),
            )
            .order_by(desc(CallLog.started_at))
            .limit(1)
        )
    ).scalar_one_or_none()


def _within_working_hours(cfg: TelephonyConfig) -> bool:
    wh = cfg.working_hours or {}
    if not wh.get("enabled"):
        return True
    now_local = datetime.now().strftime("%H:%M")
    start = wh.get("start", "00:00")
    end = wh.get("end", "23:59")
    return start <= now_local <= end


@router.get("/settings")
async def get_telephony_settings(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    comp = (
        await db.execute(select(Company).where(Company.id == ctx.company_id))
    ).scalar_one()
    cfg = await _get_or_create_config(db, ctx.company_id)
    await db.commit()
    return {
        "calling_mode": comp.calling_mode,
        "provider": cfg.provider,
        "virtual_number": cfg.virtual_number,
        "manual_dialing_enabled": cfg.manual_dialing_enabled,
        "working_hours": cfg.working_hours,
        "daily_dialer_limit": cfg.daily_dialer_limit,
        "is_active": cfg.is_active,
    }


@router.patch("/settings")
async def update_telephony_settings(
    body: TelephonySettingsUpdate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    comp_row = (
        await db.execute(
            select(Company, Plan)
            .join(Plan, Company.plan_id == Plan.id)
            .where(Company.id == ctx.company_id)
        )
    ).first()
    comp, plan = comp_row
    cfg = await _get_or_create_config(db, ctx.company_id)

    if body.calling_mode in ("VIRTUAL", "SIM"):
        if plan.calling_mode_policy == "VIRTUAL_ONLY" and body.calling_mode != "VIRTUAL":
            raise HTTPException(
                status_code=403,
                detail="Your plan restricts calling mode to Virtual Number only",
            )
        if plan.calling_mode_policy == "SIM_ONLY" and body.calling_mode != "SIM":
            raise HTTPException(
                status_code=403,
                detail="Your plan restricts calling mode to SIM Mode only",
            )
        comp.calling_mode = body.calling_mode
    if body.provider and body.provider.upper() in (
        "MOCK",
        "EXOTEL",
        "MYOPERATOR",
        "KNOWLARITY",
        "OZONETEL",
    ):
        cfg.provider = body.provider.upper()
    if body.virtual_number:
        cfg.virtual_number = body.virtual_number.strip()
    if body.manual_dialing_enabled is not None:
        cfg.manual_dialing_enabled = body.manual_dialing_enabled
    if body.working_hours is not None:
        cfg.working_hours = body.working_hours
    if body.daily_dialer_limit is not None:
        cfg.daily_dialer_limit = max(1, min(5000, body.daily_dialer_limit))

    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="TELEPHONY_SETTINGS_UPDATED",
        entity_type="telephony_config",
        entity_id=cfg.id,
        metadata=body.model_dump(exclude_none=True),
    )
    await db.commit()
    return {"ok": True}


@router.get("/pending-disposition")
async def get_pending_disposition(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    pending = await _get_pending_disposition_call(db, ctx.company_id, ctx.user_id)
    if not pending:
        return {"pending": None}
    lead = None
    if pending.lead_id:
        lead = (
            await db.execute(select(Lead).where(Lead.id == pending.lead_id))
        ).scalar_one_or_none()
    return {
        "pending": {
            "call_id": pending.id,
            "lead_id": pending.lead_id,
            "lead_name": lead.name if lead else (pending.contact_name or "Manual Number"),
            "phone": get_phone_for_actor(
                pending.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
            ),
            "status": pending.status,
            "calling_mode": pending.calling_mode,
            "duration_sec": pending.duration_sec,
            "started_at": pending.started_at,
        }
    }


@router.post("/calls/initiate")
async def initiate_virtual_call(
    body: InitiateCallRequest,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    # Mandatory disposition gate: block next call until previous disposition is submitted
    pending = await _get_pending_disposition_call(db, ctx.company_id, ctx.user_id)
    if pending:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PENDING_DISPOSITION",
                "message": "Submit disposition for your last call before placing a new call",
                "call_id": pending.id,
                "lead_id": pending.lead_id,
            },
        )

    cfg = await _get_or_create_config(db, ctx.company_id)
    if not _within_working_hours(cfg):
        raise HTTPException(
            status_code=403, detail="Calling is outside configured company working hours"
        )

    lead: Optional[Lead] = None
    if body.lead_id:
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
        target_phone = get_phone_for_actor(
            lead.phone_e164, actor_role=ctx.role, purpose="PROVIDER"
        )
    elif body.phone:
        if not cfg.manual_dialing_enabled and not ctx.is_admin_or_manager:
            raise HTTPException(
                status_code=403, detail="Manual dialing is disabled by Admin"
            )
        try:
            target_phone, last10 = normalize_phone(body.phone)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        lead = (
            await db.execute(
                select(Lead).where(
                    Lead.company_id == ctx.company_id,
                    Lead.deleted_at.is_(None),
                    or_(Lead.phone_e164 == target_phone, Lead.phone_last10 == last10),
                )
            )
        ).scalar_one_or_none()
        if not lead and body.save_as_lead and body.name and body.name.strip():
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
                phone_e164=target_phone,
                phone_last10=last10,
                source="Manual Dial",
                status_id=default_st.id if default_st else None,
                assigned_to=ctx.user_id,
            )
            db.add(lead)
            await db.flush()
            await add_timeline_event(
                db,
                company_id=ctx.company_id,
                lead_id=lead.id,
                actor_user_id=ctx.user_id,
                event_type="NOTE",
                summary="Created from Manual Dialer",
            )
    else:
        raise HTTPException(status_code=400, detail="lead_id or phone is required")

    agent = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    effective_mode = "SIM" if (body.calling_mode or "").upper() == "SIM" else "VIRTUAL"
    now = datetime.now(timezone.utc)

    if effective_mode == "SIM":
        provider_name = "PHONE_SIM"
        provider_call_id = f"sim-{ctx.user_id[:8]}-{int(now.timestamp() * 1000)}"
        initial_status = "DIALING"
    else:
        provider = get_telephony_provider(cfg.provider)
        bridge = await provider.initiate_bridge_call(
            agent_phone=agent.phone or "+919800000000",
            lead_phone=target_phone,
            virtual_number=cfg.virtual_number,
            callback_url=f"/api/v1/telephony/webhooks/{cfg.provider.lower()}",
            credentials=cfg.credentials or {},
        )
        provider_name = cfg.provider
        provider_call_id = bridge.provider_call_id
        initial_status = bridge.status

    clean_name = body.name.strip() if body.name and body.name.strip() else None
    call = CallLog(
        company_id=ctx.company_id,
        lead_id=lead.id if lead else None,
        agent_id=ctx.user_id,
        direction="OUTBOUND",
        calling_mode=effective_mode,
        provider_call_id=provider_call_id,
        phone_e164=target_phone,
        contact_name=clean_name,
        status=initial_status,
        started_at=now,
    )
    db.add(call)
    await transition_agent_presence(db, agent, "ON_CALL")
    await db.commit()

    display_name = lead.name if lead else (clean_name or "Manual Number")
    await realtime_hub.broadcast_company(
        ctx.company_id,
        {
            "type": "CALL_STARTED",
            "call_id": call.id,
            "agent_id": ctx.user_id,
            "lead_name": display_name,
            "status": call.status,
        },
    )

    return {
        "call_id": call.id,
        "provider_call_id": call.provider_call_id,
        "provider": provider_name,
        "calling_mode": effective_mode,
        "status": call.status,
        "lead_id": lead.id if lead else None,
        "lead_name": display_name,
        "phone": get_phone_for_actor(
            target_phone, actor_role=ctx.role, purpose="DISPLAY"
        ),
        "dial_phone": get_phone_for_actor(
            target_phone, actor_role=ctx.role, purpose="PROVIDER"
        ),
        "virtual_number": "Phone SIM" if effective_mode == "SIM" else cfg.virtual_number,
    }


@router.post("/calls/{call_id}/hangup")
async def hangup_call(
    call_id: str,
    duration_sec: int = Query(default=18, ge=0),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    call = (
        await db.execute(
            select(CallLog).where(
                CallLog.id == call_id, CallLog.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    cfg = await _get_or_create_config(db, ctx.company_id)
    if call.calling_mode != "SIM" and call.provider_call_id:
        provider = get_telephony_provider(cfg.provider)
        await provider.hangup_call(
            provider_call_id=call.provider_call_id, credentials=cfg.credentials or {}
        )

    now = datetime.now(timezone.utc)
    call.status = "COMPLETED" if duration_sec > 0 else "MISSED"
    call.ended_at = now
    call.duration_sec = duration_sec

    if (
        call.calling_mode != "SIM"
        and cfg.provider == "MOCK"
        and duration_sec > 0
        and not call.recording_url
    ):
        wav = generate_mock_wav_bytes(duration_sec=2.5)
        rel = storage_service.save_bytes(
            f"{ctx.company_id}/recordings/{call.id}.wav", wav
        )
        call.recording_url = rel
        call.recording_status = "AVAILABLE"

    if call.lead_id:
        lead = (await db.execute(select(Lead).where(Lead.id == call.lead_id))).scalar_one_or_none()
        if lead:
            lead.last_contacted_at = now
            await add_timeline_event(
                db,
                company_id=ctx.company_id,
                lead_id=lead.id,
                actor_user_id=ctx.user_id,
                event_type="CALL",
                ref_id=call.id,
                summary=f"{call.calling_mode} {call.direction} call ({call.status}, {call.duration_sec}s)",
                payload={
                    "call_id": call.id,
                    "calling_mode": call.calling_mode,
                    "direction": call.direction,
                    "status": call.status,
                    "duration_sec": call.duration_sec,
                    "has_recording": call.recording_status == "AVAILABLE",
                },
            )

    await db.commit()
    return {
        "call_id": call.id,
        "status": call.status,
        "duration_sec": call.duration_sec,
        "recording_status": call.recording_status,
        "requires_disposition": True,
    }


@router.post("/calls/{call_id}/disposition")
async def submit_call_disposition(
    call_id: str,
    body: CallDispositionRequest,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    call = (
        await db.execute(
            select(CallLog).where(
                CallLog.id == call_id, CallLog.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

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
    call.disposition_code = disp.code
    call.disposition_note = body.note
    call.disposition_submitted_at = now

    clean_customer_name = (
        body.customer_name.strip()
        if body.customer_name and body.customer_name.strip()
        else None
    )
    if clean_customer_name:
        call.contact_name = clean_customer_name
        if not call.lead_id and call.phone_e164:
            e164, last10 = normalize_phone(call.phone_e164)
            existing_lead = (
                await db.execute(
                    select(Lead).where(
                        Lead.company_id == ctx.company_id,
                        Lead.deleted_at.is_(None),
                        or_(Lead.phone_e164 == e164, Lead.phone_last10 == last10),
                    )
                )
            ).scalar_one_or_none()
            if existing_lead:
                if existing_lead.name in ("Manual Number", "Unknown", ""):
                    existing_lead.name = clean_customer_name
                call.lead_id = existing_lead.id
            else:
                default_st = (
                    await db.execute(
                        select(LeadStatus).where(
                            LeadStatus.company_id == ctx.company_id,
                            LeadStatus.is_default.is_(True),
                        )
                    )
                ).scalar_one_or_none()
                new_lead = Lead(
                    company_id=ctx.company_id,
                    name=clean_customer_name,
                    phone_e164=e164,
                    phone_last10=last10,
                    source="Phone SIM Call" if call.calling_mode == "SIM" else "Manual Dial",
                    status_id=body.status_id
                    or disp.auto_status_id
                    or (default_st.id if default_st else None),
                    assigned_to=ctx.user_id,
                    last_contacted_at=now,
                )
                db.add(new_lead)
                await db.flush()
                call.lead_id = new_lead.id
                await add_timeline_event(
                    db,
                    company_id=ctx.company_id,
                    lead_id=new_lead.id,
                    actor_user_id=ctx.user_id,
                    event_type="NOTE",
                    summary=f"Lead created from post-call disposition ({clean_customer_name})",
                )
        elif call.lead_id:
            lead_for_name = (
                await db.execute(select(Lead).where(Lead.id == call.lead_id))
            ).scalar_one_or_none()
            if lead_for_name and lead_for_name.name in ("Manual Number", "Unknown", ""):
                lead_for_name.name = clean_customer_name

    agent = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    if agent.agent_presence == "ON_CALL":
        await transition_agent_presence(db, agent, "AVAILABLE")

    if call.lead_id:
        lead = (
            await db.execute(select(Lead).where(Lead.id == call.lead_id))
        ).scalar_one_or_none()
        if lead:
            lead.last_contacted_at = now
            new_status_id = body.status_id or disp.auto_status_id
            if new_status_id and new_status_id != lead.status_id:
                lead.status_id = new_status_id
                st = (
                    await db.execute(
                        select(LeadStatus).where(LeadStatus.id == new_status_id)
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
                summary=f"Call Disposition: {disp.label}"
                + (f" — {body.note}" if body.note else ""),
                payload={
                    "call_id": call.id,
                    "disposition_code": disp.code,
                    "disposition_label": disp.label,
                    "note": body.note,
                    "duration_sec": call.duration_sec,
                    "calling_mode": call.calling_mode,
                    "has_recording": call.recording_status == "AVAILABLE",
                },
            )

    await db.commit()
    return {"ok": True, "call_id": call.id, "unlocked": True}


async def _handle_inbound_virtual_call(
    db: AsyncSession,
    *,
    company_id: str,
    from_phone: str,
    provider_call_id: str,
    status: str,
    duration_sec: int,
):
    e164, last10 = normalize_phone(from_phone)
    lead = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == company_id,
                Lead.deleted_at.is_(None),
                or_(Lead.phone_e164 == e164, Lead.phone_last10 == last10),
            )
        )
    ).scalar_one_or_none()

    target_agent_id: Optional[str] = lead.assigned_to if lead else None
    if not target_agent_id:
        # Round-robin pick an available active agent
        agents = (
            await db.execute(
                select(User)
                .where(
                    User.company_id == company_id,
                    User.role == "AGENT",
                    User.is_active.is_(True),
                )
                .order_by(asc(User.id))
            )
        ).scalars().all()
        if agents:
            avail = [a for a in agents if a.agent_presence == "AVAILABLE"]
            pool = avail or agents
            target_agent_id = pool[int(datetime.now().timestamp()) % len(pool)].id

    last_note = None
    lead_status_name = "Unknown Caller"
    if lead:
        st = (
            await db.execute(select(LeadStatus).where(LeadStatus.id == lead.status_id))
        ).scalar_one_or_none()
        lead_status_name = st.name if st else "New"
        last_ev = (
            await db.execute(
                select(LeadTimelineEvent)
                .where(LeadTimelineEvent.lead_id == lead.id)
                .order_by(desc(LeadTimelineEvent.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if last_ev:
            last_note = last_ev.summary

    now = datetime.now(timezone.utc)
    call = CallLog(
        company_id=company_id,
        lead_id=lead.id if lead else None,
        agent_id=target_agent_id,
        direction="INBOUND",
        calling_mode="VIRTUAL",
        provider_call_id=provider_call_id,
        phone_e164=e164,
        status=status,
        started_at=now,
        ended_at=now if status in ("COMPLETED", "MISSED") else None,
        duration_sec=duration_sec,
    )
    db.add(call)
    await db.flush()

    if target_agent_id:
        popup_payload = {
            "type": "INCOMING_CALL_POPUP",
            "call_id": call.id,
            "lead_id": lead.id if lead else None,
            "lead_name": lead.name if lead else "Unknown Number",
            "phone": get_phone_for_actor(e164, actor_role="AGENT", purpose="DISPLAY"),
            "status": lead_status_name,
            "last_note": last_note or "No prior notes",
            "call_status": status,
        }
        await realtime_hub.send_to_user(company_id, target_agent_id, popup_payload)

        if status == "MISSED":
            if lead:
                db.add(
                    Followup(
                        company_id=company_id,
                        lead_id=lead.id,
                        assigned_to=target_agent_id,
                        scheduled_at=now + timedelta(minutes=15),
                        status="PENDING",
                        source="MISSED_CALL",
                        note=f"Auto follow-up: Missed inbound call from {lead.name}",
                    )
                )
            await create_notification(
                db,
                company_id=company_id,
                user_id=target_agent_id,
                notif_type="MISSED_CALL",
                title=f"Missed call: {lead.name if lead else e164}",
                body="Auto follow-up scheduled in 15 mins.",
                entity_type="lead" if lead else "call",
                entity_id=lead.id if lead else call.id,
            )
            await dispatch_push_notification(
                db,
                company_id=company_id,
                user_id=target_agent_id,
                title=f"Missed call from {lead.name if lead else e164}",
                body="Tap to call back",
                data={"call_id": call.id, "lead_id": lead.id if lead else ""},
            )

    if lead:
        await add_timeline_event(
            db,
            company_id=company_id,
            lead_id=lead.id,
            actor_user_id=target_agent_id,
            event_type="CALL",
            ref_id=call.id,
            summary=f"Inbound Virtual call ({status})",
            payload={"call_id": call.id, "direction": "INBOUND", "status": status},
        )
    await db.commit()
    return {
        "call_id": call.id,
        "routed_to_agent_id": target_agent_id,
        "lead_id": lead.id if lead else None,
        "lead_name": lead.name if lead else "Unknown Number",
        "lead_status": lead_status_name,
        "last_note": last_note,
    }


@router.post("/webhooks/{provider_name}")
async def telephony_webhook(
    provider_name: str, request: Request, db: AsyncSession = Depends(get_db)
):
    raw_body = await request.body()
    payload = await request.json()
    provider = get_telephony_provider(provider_name)
    ev = provider.parse_webhook(payload)

    call = (
        await db.execute(
            select(CallLog).where(CallLog.provider_call_id == ev.provider_call_id)
        )
    ).scalar_one_or_none()

    if call:
        cfg = await _get_or_create_config(db, call.company_id)
        headers = {k.lower(): v for k, v in request.headers.items()}
        if not provider.verify_webhook(
            headers=headers, raw_body=raw_body, secret=cfg.webhook_secret
        ):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

        now = datetime.now(timezone.utc)
        call.status = ev.status
        if ev.status == "CONNECTED" and not call.answered_at:
            call.answered_at = now
        if ev.status in ("COMPLETED", "MISSED", "BUSY", "FAILED"):
            call.ended_at = now
            call.duration_sec = ev.duration_sec
        if ev.recording_bytes:
            rel = storage_service.save_bytes(
                f"{call.company_id}/recordings/{call.id}.{ev.recording_ext}",
                ev.recording_bytes,
            )
            call.recording_url = rel
            call.recording_status = "AVAILABLE"
        await db.commit()
        return {"ok": True, "call_id": call.id}

    # Inbound call lookup by company virtual_number
    cfg = (
        await db.execute(
            select(TelephonyConfig).where(
                TelephonyConfig.virtual_number == ev.virtual_number
            )
        )
    ).scalar_one_or_none()
    if not cfg:
        raise HTTPException(status_code=404, detail="Matching call or virtual number not found")

    res = await _handle_inbound_virtual_call(
        db,
        company_id=cfg.company_id,
        from_phone=ev.from_number,
        provider_call_id=ev.provider_call_id,
        status=ev.status,
        duration_sec=ev.duration_sec,
    )
    return {"ok": True, **res}


@router.post("/mock/simulate-event")
async def mock_simulate_event(
    body: MockSimulateRequest,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    """Dev/Demo helper to trigger Mock Telephony state transitions or incoming calls."""
    if body.event == "INBOUND_CALL":
        phone = body.from_phone or "9876543210"
        res = await _handle_inbound_virtual_call(
            db,
            company_id=ctx.company_id,
            from_phone=phone,
            provider_call_id=f"mock_in_{int(datetime.now().timestamp())}",
            status="MISSED" if body.duration_sec == 0 else "RINGING",
            duration_sec=body.duration_sec,
        )
        return {"ok": True, **res}

    if not body.call_id:
        raise HTTPException(status_code=400, detail="call_id required")
    call = (
        await db.execute(
            select(CallLog).where(
                CallLog.id == body.call_id, CallLog.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    now = datetime.now(timezone.utc)
    if body.event == "CONNECTED":
        call.status = "CONNECTED"
        call.answered_at = now
    elif body.event in ("COMPLETED", "MISSED"):
        call.status = body.event
        call.ended_at = now
        call.duration_sec = body.duration_sec if body.event == "COMPLETED" else 0
        if body.event == "COMPLETED":
            wav = generate_mock_wav_bytes(duration_sec=2.5)
            rel = storage_service.save_bytes(
                f"{ctx.company_id}/recordings/{call.id}.wav", wav
            )
            call.recording_url = rel
            call.recording_status = "AVAILABLE"
        if call.lead_id:
            await add_timeline_event(
                db,
                company_id=ctx.company_id,
                lead_id=call.lead_id,
                actor_user_id=ctx.user_id,
                event_type="CALL",
                ref_id=call.id,
                summary=f"Virtual call {call.status} ({call.duration_sec}s)",
                payload={"call_id": call.id, "status": call.status, "duration_sec": call.duration_sec},
            )
    await db.commit()
    return {
        "ok": True,
        "call_id": call.id,
        "status": call.status,
        "recording_status": call.recording_status,
    }


@router.get("/sim/crm-numbers")
async def get_crm_numbers_for_sim_filter(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Provides normalized CRM lead numbers to the Android app so it can filter
    READ_CALL_LOG on-device and NEVER upload personal calls.
    """
    q = select(Lead.id, Lead.name, Lead.phone_last10, Lead.phone_e164).where(
        Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)
    )
    if not ctx.is_admin_or_manager:
        q = q.where(Lead.assigned_to == ctx.user_id)
    rows = (await db.execute(q)).all()
    return {
        "items": [
            {
                "lead_id": r[0],
                "lead_name": r[1],
                "phone_last10": r[2],
                "phone": get_phone_for_actor(
                    r[3], actor_role=ctx.role, purpose="SIM_MATCH"
                ),
            }
            for r in rows
        ]
    }


@router.post("/sim/sync-calls")
async def sync_sim_calls(
    body: SimSyncRequest,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Syncs SIM calls from Android offline queue.
    Double-checks against CRM leads so non-CRM personal numbers are never stored.
    Deduplicates via (company_id, dedup_key).
    """
    leads = (
        await db.execute(
            select(Lead).where(
                Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)
            )
        )
    ).scalars().all()
    by_last10 = {l.phone_last10: l for l in leads}

    synced = []
    skipped_personal = 0
    deduped = 0

    for item in body.calls:
        try:
            e164, last10 = normalize_phone(item.phone)
        except ValueError:
            skipped_personal += 1
            continue

        lead = by_last10.get(last10)
        if not lead:
            # Never store personal/non-CRM calls
            skipped_personal += 1
            continue

        existing = (
            await db.execute(
                select(CallLog).where(
                    CallLog.company_id == ctx.company_id,
                    CallLog.dedup_key == item.dedup_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            deduped += 1
            synced.append({"call_id": existing.id, "lead_id": lead.id, "dedup_key": item.dedup_key})
            continue

        call = CallLog(
            company_id=ctx.company_id,
            lead_id=lead.id,
            agent_id=ctx.user_id,
            direction=item.direction.upper(),
            calling_mode="SIM",
            dedup_key=item.dedup_key,
            phone_e164=e164,
            status=item.status.upper(),
            started_at=item.started_at,
            ended_at=item.ended_at or item.started_at,
            duration_sec=max(0, item.duration_sec),
            sim_slot=item.sim_slot,
            recording_status="NO_RECORDING",
        )
        db.add(call)
        await db.flush()

        lead.last_contacted_at = item.started_at
        await add_timeline_event(
            db,
            company_id=ctx.company_id,
            lead_id=lead.id,
            actor_user_id=ctx.user_id,
            event_type="CALL",
            ref_id=call.id,
            summary=f"SIM {call.direction} call ({call.status}, {call.duration_sec}s)",
            payload={
                "call_id": call.id,
                "calling_mode": "SIM",
                "sim_slot": item.sim_slot,
                "duration_sec": call.duration_sec,
            },
        )
        if call.status == "MISSED" and call.direction == "INBOUND":
            db.add(
                Followup(
                    company_id=ctx.company_id,
                    lead_id=lead.id,
                    assigned_to=ctx.user_id,
                    scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=15),
                    status="PENDING",
                    source="MISSED_CALL",
                    note=f"Missed SIM call from {lead.name}",
                )
            )
        synced.append({"call_id": call.id, "lead_id": lead.id, "dedup_key": item.dedup_key})

    await db.commit()
    return {
        "ok": True,
        "synced_count": len(synced),
        "deduped_count": deduped,
        "ignored_non_crm_count": skipped_personal,
        "synced": synced,
    }


@router.post("/sim/upload-recording/{call_id}")
async def upload_sim_recording(
    call_id: str,
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    call = (
        await db.execute(
            select(CallLog).where(
                CallLog.id == call_id, CallLog.company_id == ctx.company_id
            )
        )
    ).scalar_one_or_none()
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")

    content = await file.read()
    ext = (file.filename or "audio.m4a").rsplit(".", 1)[-1].lower()
    rel = storage_service.save_bytes(
        f"{ctx.company_id}/recordings/{call.id}.{ext}", content
    )
    call.recording_url = rel
    call.recording_status = "AVAILABLE"
    await db.commit()
    return {"ok": True, "recording_status": "AVAILABLE"}
