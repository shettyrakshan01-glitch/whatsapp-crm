import csv
import hashlib
import hmac
import io
import json
import mimetypes
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from openpyxl import load_workbook
from pydantic import BaseModel
from sqlalchemy import and_, asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_timeline_event, create_notification, write_audit_log
from app.core.database import get_db
from app.core.phone_accessor import get_phone_for_actor, normalize_phone
from app.core.realtime import realtime_hub
from app.core.storage import storage_service
from app.core.tenant import TenantContext, require_module, require_roles, require_tenant_user
from app.models.auth import Company, User
from app.models.crm import Lead, LeadStatus
from app.models.whatsapp import (
    WhatsAppAccount,
    WhatsAppAutoResponder,
    WhatsAppCampaign,
    WhatsAppCampaignRecipient,
    WhatsAppConversation,
    WhatsAppMessage,
    WhatsAppTemplate,
)
from app.modules.notifications.fcm import dispatch_push_notification
from app.modules.whatsapp.client import (
    extract_placeholder_count,
    render_template_body,
    wa_client,
)
from app.modules.whatsapp.window_guard import (
    assert_can_message_lead,
    compute_24h_window,
)

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp Cloud API"])


class WaSettingsUpdate(BaseModel):
    provider_mode: str = "MOCK"  # MOCK | META
    phone_number_id: str
    waba_id: str
    access_token: Optional[str] = None
    webhook_verify_token: str = "pulsedesk-verify-token"
    app_secret: Optional[str] = None


class TemplateCreate(BaseModel):
    name: str
    language: str = "en_US"
    category: str = "UTILITY"  # MARKETING | UTILITY | AUTHENTICATION
    header_type: Optional[str] = None  # NONE | TEXT | IMAGE | PDF | VIDEO
    header_text: Optional[str] = None
    header_media_url: Optional[str] = None
    header_media_filename: Optional[str] = None
    body_text: str
    footer_text: Optional[str] = None
    buttons: List[Dict[str, Any]] = []
    allowed_for_agents: bool = True
    save_as_draft: bool = False


class TemplateUpdate(BaseModel):
    allowed_for_agents: Optional[bool] = None
    status: Optional[str] = None


class SendTemplateRequest(BaseModel):
    lead_id: str
    template_id: str
    variables: List[str] = []


class SendReplyRequest(BaseModel):
    lead_id: str
    msg_type: str = "TEXT"  # TEXT | IMAGE | PDF | VIDEO
    text: Optional[str] = None
    media_url: Optional[str] = None
    media_filename: Optional[str] = None


class BulkMessageRequest(BaseModel):
    lead_ids: List[str]
    template_id: Optional[str] = None
    message_text: Optional[str] = None
    variables: List[str] = []


class ReassignChatRequest(BaseModel):
    to_user_id: str


class MockInboundRequest(BaseModel):
    lead_id: Optional[str] = None
    phone: Optional[str] = None
    text: str = "Hello, please send me the details"
    button_payload: Optional[str] = None


class MockStatusRequest(BaseModel):
    message_id: str
    status: str  # SENT | DELIVERED | READ | FAILED
    failure_reason: Optional[str] = None


class AutoResponderCreate(BaseModel):
    name: str
    trigger_type: str  # WELCOME | AWAY | KEYWORD
    keywords: List[str] = []
    reply_text: str
    is_active: bool = True


class CampaignCreateJson(BaseModel):
    name: str
    template_id: str
    lead_ids: Optional[List[str]] = None
    status_slug: Optional[str] = None
    variables: List[str] = []
    scheduled_at: Optional[datetime] = None


async def _get_or_create_wa_account(db: AsyncSession, company_id: str) -> WhatsAppAccount:
    acc = (
        await db.execute(
            select(WhatsAppAccount).where(WhatsAppAccount.company_id == company_id)
        )
    ).scalar_one_or_none()
    if not acc:
        acc = WhatsAppAccount(company_id=company_id)
        db.add(acc)
        await db.flush()
    return acc


async def _get_or_create_conversation(
    db: AsyncSession, company_id: str, lead: Lead
) -> WhatsAppConversation:
    conv = (
        await db.execute(
            select(WhatsAppConversation).where(
                WhatsAppConversation.company_id == company_id,
                WhatsAppConversation.lead_id == lead.id,
            )
        )
    ).scalar_one_or_none()
    if not conv:
        conv = WhatsAppConversation(
            company_id=company_id,
            lead_id=lead.id,
            assigned_to=lead.assigned_to,
        )
        db.add(conv)
        await db.flush()
    return conv


async def _get_lead_checked(db: AsyncSession, ctx: TenantContext, lead_id: str) -> Lead:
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


# ---------------------------------------------------------------------------
# 1. Settings & Connection Test
# ---------------------------------------------------------------------------
@router.get("/settings")
async def get_wa_settings(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    await db.commit()
    return {
        "provider_mode": acc.provider_mode,
        "phone_number_id": acc.phone_number_id,
        "waba_id": acc.waba_id,
        "has_access_token": bool(acc.access_token),
        "webhook_verify_token": acc.webhook_verify_token,
        "display_phone": acc.display_phone,
        "connection_status": acc.connection_status,
        "last_tested_at": acc.last_tested_at,
    }


@router.put("/settings")
async def update_wa_settings(
    body: WaSettingsUpdate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    acc.provider_mode = body.provider_mode.upper()
    acc.phone_number_id = body.phone_number_id.strip()
    acc.waba_id = body.waba_id.strip()
    if body.access_token:
        acc.access_token = body.access_token.strip()
    acc.webhook_verify_token = body.webhook_verify_token.strip()
    if body.app_secret is not None:
        acc.app_secret = body.app_secret.strip() or None
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="WHATSAPP_SETTINGS_UPDATED",
        entity_type="whatsapp_account",
        entity_id=acc.id,
        metadata={"provider_mode": acc.provider_mode, "phone_number_id": acc.phone_number_id},
    )
    await db.commit()
    return {"ok": True}


@router.post("/settings/test-connection")
async def test_wa_connection(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    res = await wa_client.test_connection(
        provider_mode=acc.provider_mode,
        phone_number_id=acc.phone_number_id,
        waba_id=acc.waba_id,
        access_token=acc.access_token,
    )
    acc.last_tested_at = datetime.now(timezone.utc)
    acc.connection_status = "CONNECTED" if res.get("connected") else "DISCONNECTED"
    if res.get("display_phone"):
        acc.display_phone = res["display_phone"]
    await db.commit()
    return res


# ---------------------------------------------------------------------------
# 2. Template Manager
# ---------------------------------------------------------------------------
@router.get("/templates")
async def list_templates(
    only_approved: bool = False,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    conds = [WhatsAppTemplate.company_id == ctx.company_id]
    if only_approved:
        conds.append(WhatsAppTemplate.status == "APPROVED")
    if not ctx.is_admin_or_manager:
        conds.append(WhatsAppTemplate.allowed_for_agents.is_(True))
        conds.append(WhatsAppTemplate.status == "APPROVED")

    rows = (
        await db.execute(
            select(WhatsAppTemplate)
            .where(and_(*conds))
            .order_by(asc(WhatsAppTemplate.name))
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": t.id,
                "name": t.name,
                "language": t.language,
                "category": t.category,
                "status": t.status,
                "header_type": t.header_type or "NONE",
                "header_text": t.header_text,
                "header_media_url": t.header_media_url,
                "header_media_filename": t.header_media_filename,
                "body_text": t.body_text,
                "footer_text": t.footer_text,
                "buttons": t.buttons or [],
                "placeholder_count": extract_placeholder_count(t.body_text),
                "allowed_for_agents": t.allowed_for_agents,
            }
            for t in rows
        ]
    }


@router.post("/templates/sync")
async def sync_templates(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    remote = await wa_client.sync_templates(
        provider_mode=acc.provider_mode,
        waba_id=acc.waba_id,
        access_token=acc.access_token,
    )
    upserted = 0
    for item in remote:
        existing = (
            await db.execute(
                select(WhatsAppTemplate).where(
                    WhatsAppTemplate.company_id == ctx.company_id,
                    WhatsAppTemplate.name == item["name"],
                    WhatsAppTemplate.language == item["language"],
                )
            )
        ).scalar_one_or_none()
        if existing:
            existing.status = item["status"]
            existing.body_text = item["body_text"]
            existing.category = item["category"]
            existing.buttons = item.get("buttons", [])
        else:
            db.add(
                WhatsAppTemplate(
                    company_id=ctx.company_id,
                    wa_account_id=acc.id,
                    meta_template_id=item.get("meta_template_id"),
                    name=item["name"],
                    language=item["language"],
                    category=item["category"],
                    status=item["status"],
                    body_text=item["body_text"],
                    buttons=item.get("buttons", []),
                    allowed_for_agents=item["status"] == "APPROVED",
                )
            )
        upserted += 1
    await db.commit()
    return {"ok": True, "synced": upserted}


@router.post("/templates")
async def create_template(
    body: TemplateCreate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    slug_name = body.name.strip().lower().replace(" ", "_")
    dup = (
        await db.execute(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.company_id == ctx.company_id,
                WhatsAppTemplate.name == slug_name,
                WhatsAppTemplate.language == body.language,
            )
        )
    ).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=409, detail="Template name already exists")

    if body.save_as_draft:
        initial_status = "DRAFT"
    else:
        # In MOCK mode, newly submitted templates auto-approve for testing; in META mode they start PENDING
        initial_status = "APPROVED" if acc.provider_mode == "MOCK" else "PENDING"

    htype = (body.header_type or "NONE").upper()
    tpl = WhatsAppTemplate(
        company_id=ctx.company_id,
        wa_account_id=acc.id,
        meta_template_id=f"mock_sub_{uuid.uuid4().hex[:8]}",
        name=slug_name,
        language=body.language,
        category=body.category.upper(),
        status=initial_status,
        header_type=None if htype == "NONE" else htype,
        header_text=body.header_text.strip() if body.header_text else None,
        header_media_url=body.header_media_url,
        header_media_filename=body.header_media_filename,
        body_text=body.body_text.strip(),
        footer_text=body.footer_text.strip() if body.footer_text else None,
        buttons=body.buttons[:3],
        allowed_for_agents=body.allowed_for_agents,
    )
    db.add(tpl)
    await db.commit()
    return {"id": tpl.id, "name": tpl.name, "status": tpl.status}


@router.post("/templates/{template_id}/submit")
async def submit_draft_template(
    template_id: str,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    tpl = (
        await db.execute(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.id == template_id,
                WhatsAppTemplate.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    acc = await _get_or_create_wa_account(db, ctx.company_id)
    tpl.status = "APPROVED" if acc.provider_mode == "MOCK" else "PENDING"
    await db.commit()
    return {"ok": True, "status": tpl.status}


@router.patch("/templates/{template_id}")
async def update_template(
    template_id: str,
    body: TemplateUpdate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    tpl = (
        await db.execute(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.id == template_id,
                WhatsAppTemplate.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    if body.allowed_for_agents is not None:
        tpl.allowed_for_agents = body.allowed_for_agents
    if body.status in ("DRAFT", "APPROVED", "PENDING", "REJECTED"):
        tpl.status = body.status
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# 3. Media Upload & Serving
# ---------------------------------------------------------------------------
@router.post("/media/upload")
async def upload_wa_media(
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(require_module("whatsapp")),
):
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Media exceeds 50 MB limit")
    fname = file.filename or "attachment"
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else "bin"
    img_exts = ("png", "jpg", "jpeg", "webp", "gif", "svg", "bmp", "avif", "heic", "heif", "ico")
    vid_exts = ("mp4", "webm", "mov", "m4v", "mkv", "avi", "3gp")
    msg_type = "IMAGE" if ext in img_exts else "VIDEO" if ext in vid_exts else "PDF"
    rel = storage_service.save_bytes(
        f"{ctx.company_id}/wa_media/{uuid.uuid4().hex}_{fname}", content
    )
    return {
        "media_url": f"/api/v1/whatsapp/media/{rel}",
        "filename": fname,
        "msg_type": msg_type,
    }


@router.get("/media/{company_id}/wa_media/{filename}")
async def serve_wa_media(company_id: str, filename: str):
    content, _ = storage_service.read_bytes(f"{company_id}/wa_media/{filename}")
    ext = filename.rsplit(".", 1)[-1].lower()
    explicit = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "gif": "image/gif",
        "svg": "image/svg+xml",
        "bmp": "image/bmp",
        "avif": "image/avif",
        "pdf": "application/pdf",
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "m4v": "video/mp4",
    }
    guessed, _ = mimetypes.guess_type(filename)
    mt = explicit.get(ext) or guessed or "application/octet-stream"
    return Response(content=content, media_type=mt)


# ---------------------------------------------------------------------------
# 4. Shared 3-Column Inbox + Sending + 24-hour Rule
# ---------------------------------------------------------------------------
@router.get("/conversations")
async def list_conversations(
    filter: str = Query("all", pattern="^(all|unread|paid|blocked)$"),
    search: Optional[str] = None,
    assigned_to: Optional[str] = None,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    conds = [Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)]
    if not ctx.is_admin_or_manager:
        conds.append(Lead.assigned_to == ctx.user_id)
    elif assigned_to:
        conds.append(Lead.assigned_to == assigned_to)

    if filter == "paid":
        conds.append(Lead.is_paid.is_(True))
    elif filter == "blocked":
        conds.append(Lead.is_blocked.is_(True))
    elif filter == "unread":
        conds.append(WhatsAppConversation.unread_count > 0)

    if search and search.strip():
        term = f"%{search.strip()}%"
        conds.append(
            or_(
                Lead.name.ilike(term),
                Lead.phone_e164.ilike(term),
                Lead.phone_last10.ilike(term),
            )
        )

    rows = (
        await db.execute(
            select(Lead, WhatsAppConversation, User, LeadStatus)
            .outerjoin(
                WhatsAppConversation,
                and_(
                    WhatsAppConversation.lead_id == Lead.id,
                    WhatsAppConversation.company_id == ctx.company_id,
                ),
            )
            .outerjoin(User, Lead.assigned_to == User.id)
            .outerjoin(LeadStatus, Lead.status_id == LeadStatus.id)
            .where(and_(*conds))
            .order_by(
                desc(WhatsAppConversation.last_message_at),
                desc(Lead.updated_at),
            )
            .limit(150)
        )
    ).all()

    items = []
    for lead, conv, agent, st in rows:
        win_open, win_sec = compute_24h_window(conv.last_inbound_at if conv else None)
        items.append(
            {
                "lead_id": lead.id,
                "conversation_id": conv.id if conv else None,
                "lead_name": lead.name,
                "phone": get_phone_for_actor(
                    lead.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
                ),
                "status_name": st.name if st else "New",
                "assigned_to": lead.assigned_to,
                "assigned_agent_name": agent.full_name if agent else "Unassigned",
                "is_paid": lead.is_paid,
                "is_blocked": lead.is_blocked,
                "wa_opt_in": lead.wa_opt_in,
                "unread_count": conv.unread_count if conv else 0,
                "last_message_preview": conv.last_message_preview if conv else "No messages yet",
                "last_message_at": conv.last_message_at if conv else None,
                "window_24h_open": win_open,
                "window_remaining_sec": win_sec,
            }
        )

    return {"items": items}


@router.get("/conversations/{lead_id}")
async def get_conversation_detail(
    lead_id: str,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, lead_id)
    conv = await _get_or_create_conversation(db, ctx.company_id, lead)
    if conv.unread_count > 0:
        conv.unread_count = 0
        await db.commit()

    msgs = (
        await db.execute(
            select(WhatsAppMessage)
            .where(
                WhatsAppMessage.company_id == ctx.company_id,
                WhatsAppMessage.conversation_id == conv.id,
            )
            .order_by(asc(WhatsAppMessage.created_at))
            .limit(300)
        )
    ).scalars().all()

    users = (
        await db.execute(select(User).where(User.company_id == ctx.company_id))
    ).scalars().all()
    umap = {u.id: u.full_name for u in users}
    st = (
        await db.execute(select(LeadStatus).where(LeadStatus.id == lead.status_id))
    ).scalar_one_or_none()
    win_open, win_sec = compute_24h_window(conv.last_inbound_at)

    return {
        "lead": {
            "id": lead.id,
            "name": lead.name,
            "phone": get_phone_for_actor(
                lead.phone_e164, actor_role=ctx.role, purpose="DISPLAY"
            ),
            "email": lead.email,
            "source": lead.source,
            "status_name": st.name if st else "New",
            "assigned_to": lead.assigned_to,
            "assigned_agent_name": umap.get(lead.assigned_to, "Unassigned"),
            "is_paid": lead.is_paid,
            "is_blocked": lead.is_blocked,
            "wa_opt_in": lead.wa_opt_in,
            "tags": lead.tags or [],
        },
        "window_24h_open": win_open,
        "window_remaining_sec": win_sec,
        "last_inbound_at": conv.last_inbound_at,
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "msg_type": m.msg_type,
                "content_text": m.content_text,
                "media_url": m.media_url,
                "media_filename": m.media_filename,
                "status": m.status,
                "failure_reason": m.failure_reason,
                "button_payload": m.button_payload,
                "sender_name": umap.get(m.sender_user_id, lead.name if m.direction == "INBOUND" else "System"),
                "created_at": m.created_at,
            }
            for m in msgs
        ],
    }


@router.post("/send-template")
async def send_template_message(
    body: SendTemplateRequest,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, body.lead_id)
    conv = await _get_or_create_conversation(db, ctx.company_id, lead)
    assert_can_message_lead(lead, is_template=True, last_inbound_at=conv.last_inbound_at)

    tpl = (
        await db.execute(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.id == body.template_id,
                WhatsAppTemplate.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    if tpl.status != "APPROVED":
        raise HTTPException(status_code=400, detail="Only APPROVED templates can be sent")
    if not ctx.is_admin_or_manager and not tpl.allowed_for_agents:
        raise HTTPException(status_code=403, detail="Template is restricted to Admin use")

    acc = await _get_or_create_wa_account(db, ctx.company_id)
    raw_phone = get_phone_for_actor(lead.phone_e164, actor_role=ctx.role, purpose="PROVIDER")
    send_res = await wa_client.send_template(
        provider_mode=acc.provider_mode,
        phone_number_id=acc.phone_number_id,
        access_token=acc.access_token,
        to_phone_e164=raw_phone,
        template_name=tpl.name,
        language=tpl.language,
        variables=body.variables,
    )

    rendered = render_template_body(tpl.body_text, body.variables)
    now = datetime.now(timezone.utc)
    msg = WhatsAppMessage(
        company_id=ctx.company_id,
        conversation_id=conv.id,
        lead_id=lead.id,
        sender_user_id=ctx.user_id,
        direction="OUTBOUND",
        msg_type="TEMPLATE",
        template_id=tpl.id,
        content_text=rendered,
        media_url=tpl.header_media_url,
        media_filename=tpl.header_media_filename,
        wamid=send_res.wamid,
        status=send_res.status,
        failure_reason=send_res.failure_reason,
    )
    db.add(msg)
    conv.last_message_at = now
    conv.last_message_preview = rendered[:250]
    lead.last_contacted_at = now
    await db.flush()

    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="WA_OUT",
        ref_id=msg.id,
        summary=f"WhatsApp Template ({tpl.name}): {rendered[:180]}",
        payload={"message_id": msg.id, "template_name": tpl.name, "status": msg.status},
    )
    await db.commit()
    return {"id": msg.id, "status": msg.status, "wamid": msg.wamid, "content_text": rendered}


@router.post("/send-reply")
async def send_freeform_reply(
    body: SendReplyRequest,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, body.lead_id)
    conv = await _get_or_create_conversation(db, ctx.company_id, lead)
    assert_can_message_lead(lead, is_template=False, last_inbound_at=conv.last_inbound_at)

    acc = await _get_or_create_wa_account(db, ctx.company_id)
    raw_phone = get_phone_for_actor(lead.phone_e164, actor_role=ctx.role, purpose="PROVIDER")
    send_res = await wa_client.send_freeform(
        provider_mode=acc.provider_mode,
        phone_number_id=acc.phone_number_id,
        access_token=acc.access_token,
        to_phone_e164=raw_phone,
        msg_type=body.msg_type.upper(),
        text=body.text,
        media_url=body.media_url,
        filename=body.media_filename,
    )

    now = datetime.now(timezone.utc)
    preview = body.text or f"[{body.msg_type.upper()}] {body.media_filename or ''}"
    msg = WhatsAppMessage(
        company_id=ctx.company_id,
        conversation_id=conv.id,
        lead_id=lead.id,
        sender_user_id=ctx.user_id,
        direction="OUTBOUND",
        msg_type=body.msg_type.upper(),
        content_text=body.text,
        media_url=body.media_url,
        media_filename=body.media_filename,
        wamid=send_res.wamid,
        status=send_res.status,
        failure_reason=send_res.failure_reason,
    )
    db.add(msg)
    conv.last_message_at = now
    conv.last_message_preview = preview[:250]
    lead.last_contacted_at = now
    await db.flush()

    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="WA_OUT",
        ref_id=msg.id,
        summary=f"WhatsApp Reply: {preview[:180]}",
        payload={"message_id": msg.id, "msg_type": msg.msg_type, "status": msg.status},
    )
    await db.commit()
    return {"id": msg.id, "status": msg.status, "wamid": msg.wamid}


@router.post("/bulk-message")
async def send_bulk_whatsapp_messages(
    body: BulkMessageRequest,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    if not body.lead_ids:
        raise HTTPException(status_code=400, detail="Select at least one lead")
    if not body.template_id and not (body.message_text and body.message_text.strip()):
        raise HTTPException(
            status_code=400, detail="Select an approved template or enter a message"
        )

    tpl = None
    if body.template_id:
        tpl = (
            await db.execute(
                select(WhatsAppTemplate).where(
                    WhatsAppTemplate.id == body.template_id,
                    WhatsAppTemplate.company_id == ctx.company_id,
                )
            )
        ).scalar_one_or_none()
        if not tpl:
            raise HTTPException(status_code=404, detail="Template not found")
        if tpl.status != "APPROVED":
            raise HTTPException(status_code=400, detail="Only APPROVED templates can be sent")
        if not ctx.is_admin_or_manager and not tpl.allowed_for_agents:
            raise HTTPException(status_code=403, detail="Template is restricted to Admin use")

    comp = (
        await db.execute(select(Company).where(Company.id == ctx.company_id))
    ).scalar_one_or_none()
    company_name = comp.name if comp else "PulseDesk"
    acc = await _get_or_create_wa_account(db, ctx.company_id)

    conds = [
        Lead.company_id == ctx.company_id,
        Lead.id.in_(body.lead_ids),
        Lead.deleted_at.is_(None),
    ]
    if not ctx.is_admin_or_manager:
        conds.append(Lead.assigned_to == ctx.user_id)
    leads = (await db.execute(select(Lead).where(and_(*conds)))).scalars().all()
    if not leads:
        raise HTTPException(status_code=404, detail="No accessible leads found")

    now = datetime.now(timezone.utc)
    sent_cnt = skipped_optout = skipped_window = failed_cnt = 0

    for lead in leads:
        if lead.is_blocked or not lead.wa_opt_in:
            skipped_optout += 1
            continue

        conv = await _get_or_create_conversation(db, ctx.company_id, lead)
        raw_phone = get_phone_for_actor(
            lead.phone_e164, actor_role=ctx.role, purpose="PROVIDER"
        )

        if tpl:
            ph_count = extract_placeholder_count(tpl.body_text)
            auto_defaults = [lead.name or "Customer", company_name, "today"]
            vars_used = (
                body.variables[:ph_count]
                if body.variables
                else [auto_defaults[i] if i < len(auto_defaults) else f"Detail {i + 1}" for i in range(ph_count)]
            )
            send_res = await wa_client.send_template(
                provider_mode=acc.provider_mode,
                phone_number_id=acc.phone_number_id,
                access_token=acc.access_token,
                to_phone_e164=raw_phone,
                template_name=tpl.name,
                language=tpl.language,
                variables=vars_used,
            )
            rendered = render_template_body(tpl.body_text, vars_used)
            msg = WhatsAppMessage(
                company_id=ctx.company_id,
                conversation_id=conv.id,
                lead_id=lead.id,
                sender_user_id=ctx.user_id,
                direction="OUTBOUND",
                msg_type="TEMPLATE",
                template_id=tpl.id,
                content_text=rendered,
                media_url=tpl.header_media_url,
                media_filename=tpl.header_media_filename,
                wamid=send_res.wamid,
                status=send_res.status,
                failure_reason=send_res.failure_reason,
            )
            summary_txt = f"Bulk WhatsApp Template ({tpl.name}): {rendered[:150]}"
        else:
            win_open, _ = compute_24h_window(conv.last_inbound_at)
            if not win_open:
                skipped_window += 1
                continue
            text_val = (body.message_text or "").strip()
            send_res = await wa_client.send_freeform(
                provider_mode=acc.provider_mode,
                phone_number_id=acc.phone_number_id,
                access_token=acc.access_token,
                to_phone_e164=raw_phone,
                msg_type="TEXT",
                text=text_val,
            )
            rendered = text_val
            msg = WhatsAppMessage(
                company_id=ctx.company_id,
                conversation_id=conv.id,
                lead_id=lead.id,
                sender_user_id=ctx.user_id,
                direction="OUTBOUND",
                msg_type="TEXT",
                content_text=rendered,
                wamid=send_res.wamid,
                status=send_res.status,
                failure_reason=send_res.failure_reason,
            )
            summary_txt = f"Bulk WhatsApp Message: {rendered[:150]}"

        db.add(msg)
        await db.flush()
        if send_res.status == "FAILED":
            failed_cnt += 1
        else:
            sent_cnt += 1
            conv.last_message_at = now
            conv.last_message_preview = rendered[:250]
            lead.last_contacted_at = now
            await add_timeline_event(
                db,
                company_id=ctx.company_id,
                lead_id=lead.id,
                actor_user_id=ctx.user_id,
                event_type="WA_OUT",
                ref_id=msg.id,
                summary=summary_txt,
                payload={"message_id": msg.id, "bulk": True, "status": msg.status},
            )

    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="WHATSAPP_BULK_MESSAGE",
        entity_type="whatsapp",
        metadata={
            "total": len(leads),
            "sent": sent_cnt,
            "skipped_optout": skipped_optout,
            "skipped_window": skipped_window,
            "template_id": body.template_id,
        },
    )
    await db.commit()
    return {
        "ok": True,
        "total": len(leads),
        "sent": sent_cnt,
        "skipped_blocked_or_optout": skipped_optout,
        "skipped_outside_24h": skipped_window,
        "failed": failed_cnt,
    }


@router.post("/conversations/{lead_id}/reassign")
async def reassign_conversation(
    lead_id: str,
    body: ReassignChatRequest,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, lead_id)
    conv = await _get_or_create_conversation(db, ctx.company_id, lead)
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

    lead.assigned_to = target.id
    conv.assigned_to = target.id
    await create_notification(
        db,
        company_id=ctx.company_id,
        user_id=target.id,
        notif_type="CHAT_ASSIGNED",
        title=f"WhatsApp chat assigned: {lead.name}",
        body="Open Shared Inbox to reply.",
        entity_type="whatsapp",
        entity_id=lead.id,
    )
    await db.commit()
    return {"ok": True}


@router.post("/leads/{lead_id}/toggle-paid")
async def toggle_lead_paid(
    lead_id: str,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, lead_id)
    lead.is_paid = not lead.is_paid
    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="STATUS_CHANGE",
        summary=f"Marked as {'Paid' if lead.is_paid else 'Unpaid'} from WhatsApp Inbox",
    )
    await db.commit()
    return {"is_paid": lead.is_paid}


@router.post("/leads/{lead_id}/toggle-block")
async def toggle_lead_block(
    lead_id: str,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, lead_id)
    lead.is_blocked = not lead.is_blocked
    await add_timeline_event(
        db,
        company_id=ctx.company_id,
        lead_id=lead.id,
        actor_user_id=ctx.user_id,
        event_type="STATUS_CHANGE",
        summary=f"Lead {'Blocked (DND)' if lead.is_blocked else 'Unblocked'} on WhatsApp",
    )
    await db.commit()
    return {"is_blocked": lead.is_blocked}


@router.post("/leads/{lead_id}/toggle-opt-in")
async def toggle_lead_opt_in(
    lead_id: str,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    lead = await _get_lead_checked(db, ctx, lead_id)
    lead.wa_opt_in = not lead.wa_opt_in
    lead.wa_opt_in_at = datetime.now(timezone.utc) if lead.wa_opt_in else None
    await db.commit()
    return {"wa_opt_in": lead.wa_opt_in}


# ---------------------------------------------------------------------------
# 5. Inbound Processing, Auto-Responder & Meta Webhook + Mock Simulator
# ---------------------------------------------------------------------------
async def _process_inbound_message(
    db: AsyncSession,
    *,
    company_id: str,
    from_phone: str,
    text: str,
    wamid: str,
    button_payload: Optional[str] = None,
) -> Dict[str, Any]:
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

    if not lead:
        # Auto-create lead if unknown WhatsApp inbound arrives
        default_st = (
            await db.execute(
                select(LeadStatus).where(
                    LeadStatus.company_id == company_id,
                    LeadStatus.is_default.is_(True),
                )
            )
        ).scalar_one_or_none()
        lead = Lead(
            company_id=company_id,
            name=f"WA Lead {last10}",
            phone_e164=e164,
            phone_last10=last10,
            source="WhatsApp Inbound",
            status_id=default_st.id if default_st else None,
            wa_opt_in=True,
            wa_opt_in_at=datetime.now(timezone.utc),
        )
        db.add(lead)
        await db.flush()

    conv = await _get_or_create_conversation(db, company_id, lead)
    prior_inbound = (
        await db.execute(
            select(func.count(WhatsAppMessage.id)).where(
                WhatsAppMessage.conversation_id == conv.id,
                WhatsAppMessage.direction == "INBOUND",
            )
        )
    ).scalar_one()

    now = datetime.now(timezone.utc)
    inbound_msg = WhatsAppMessage(
        company_id=company_id,
        conversation_id=conv.id,
        lead_id=lead.id,
        direction="INBOUND",
        msg_type="TEXT",
        content_text=text,
        wamid=wamid,
        status="DELIVERED",
        button_payload=button_payload,
    )
    db.add(inbound_msg)
    conv.last_message_at = now
    conv.last_inbound_at = now
    conv.unread_count = (conv.unread_count or 0) + 1
    conv.last_message_preview = text[:250]

    await add_timeline_event(
        db,
        company_id=company_id,
        lead_id=lead.id,
        actor_user_id=None,
        event_type="WA_IN",
        ref_id=inbound_msg.id,
        summary=f"WhatsApp Reply from {lead.name}: {text[:180]}",
        payload={"button_payload": button_payload} if button_payload else {},
    )

    # Handle explicit opt-out keyword
    lower_txt = text.strip().lower()
    if lower_txt in ("stop", "unsubscribe", "optout"):
        lead.wa_opt_in = False

    # Auto-Responder evaluation
    auto_reply_sent = None
    if not lead.is_blocked and lead.wa_opt_in:
        rules = (
            await db.execute(
                select(WhatsAppAutoResponder).where(
                    WhatsAppAutoResponder.company_id == company_id,
                    WhatsAppAutoResponder.is_active.is_(True),
                )
            )
        ).scalars().all()
        matched_rule = None
        for r in rules:
            if r.trigger_type == "KEYWORD" and any(
                kw.lower() in lower_txt for kw in (r.keywords or [])
            ):
                matched_rule = r
                break
        if not matched_rule and prior_inbound == 0:
            matched_rule = next((r for r in rules if r.trigger_type == "WELCOME"), None)
        if matched_rule:
            ar_msg = WhatsAppMessage(
                company_id=company_id,
                conversation_id=conv.id,
                lead_id=lead.id,
                direction="OUTBOUND",
                msg_type="TEXT",
                content_text=matched_rule.reply_text,
                wamid=f"wamid.auto.{uuid.uuid4().hex[:12]}",
                status="DELIVERED",
            )
            db.add(ar_msg)
            auto_reply_sent = matched_rule.reply_text
            conv.last_message_preview = matched_rule.reply_text[:250]

    if lead.assigned_to:
        await create_notification(
            db,
            company_id=company_id,
            user_id=lead.assigned_to,
            notif_type="WA_REPLY",
            title=f"WhatsApp reply from {lead.name}",
            body=text[:150],
            entity_type="whatsapp",
            entity_id=lead.id,
        )
        await dispatch_push_notification(
            db,
            company_id=company_id,
            user_id=lead.assigned_to,
            title=f"WhatsApp: {lead.name}",
            body=text[:150],
            data={"lead_id": lead.id},
        )
        await realtime_hub.send_to_user(
            company_id,
            lead.assigned_to,
            {"type": "WA_INBOUND", "lead_id": lead.id, "text": text},
        )

    await db.commit()
    return {
        "ok": True,
        "lead_id": lead.id,
        "message_id": inbound_msg.id,
        "auto_reply_sent": auto_reply_sent,
    }


@router.get("/webhook")
async def verify_meta_webhook(
    hub_mode: str = Query(..., alias="hub.mode"),
    hub_verify_token: str = Query(..., alias="hub.verify_token"),
    hub_challenge: str = Query(..., alias="hub.challenge"),
    db: AsyncSession = Depends(get_db),
):
    acc = (
        await db.execute(
            select(WhatsAppAccount).where(
                WhatsAppAccount.webhook_verify_token == hub_verify_token
            )
        )
    ).scalar_one_or_none()
    if hub_mode == "subscribe" and acc:
        return Response(content=hub_challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="Webhook verify token mismatch")


@router.post("/webhook")
async def receive_meta_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()
    payload = await request.json()
    entries = payload.get("entry") or []
    processed = 0

    for entry in entries:
        for change in entry.get("changes", []):
            val = change.get("value") or {}
            pn_id = (val.get("metadata") or {}).get("phone_number_id")
            acc = (
                await db.execute(
                    select(WhatsAppAccount).where(
                        WhatsAppAccount.phone_number_id == pn_id
                    )
                )
            ).scalar_one_or_none()
            if not acc:
                continue

            if acc.app_secret:
                sig = request.headers.get("x-hub-signature-256", "")
                expected = "sha256=" + hmac.new(
                    acc.app_secret.encode("utf-8"), raw, hashlib.sha256
                ).hexdigest()
                if not hmac.compare_digest(sig, expected):
                    raise HTTPException(status_code=401, detail="Invalid Meta signature")

            for msg in val.get("messages", []):
                sender = msg.get("from", "")
                wamid = msg.get("id", f"wamid.{uuid.uuid4().hex[:12]}")
                text = (msg.get("text") or {}).get("body") or (
                    msg.get("button") or {}
                ).get("text") or "[Media]"
                btn_payload = (msg.get("button") or {}).get("payload")
                await _process_inbound_message(
                    db,
                    company_id=acc.company_id,
                    from_phone=sender,
                    text=text,
                    wamid=wamid,
                    button_payload=btn_payload,
                )
                processed += 1

            for st in val.get("statuses", []):
                wamid = st.get("id")
                status_val = str(st.get("status", "")).upper()
                db_msg = (
                    await db.execute(
                        select(WhatsAppMessage).where(WhatsAppMessage.wamid == wamid)
                    )
                ).scalar_one_or_none()
                if db_msg and status_val in ("SENT", "DELIVERED", "READ", "FAILED"):
                    db_msg.status = status_val
                    if status_val == "FAILED":
                        errs = st.get("errors") or [{}]
                        db_msg.failure_reason = errs[0].get("title") or "Delivery failed"
                    await db.commit()
                    processed += 1

    return {"ok": True, "processed": processed}


@router.post("/mock/simulate-inbound")
async def mock_simulate_inbound_reply(
    body: MockInboundRequest,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    phone = body.phone
    if body.lead_id:
        lead = await _get_lead_checked(db, ctx, body.lead_id)
        phone = lead.phone_e164
    if not phone:
        raise HTTPException(status_code=400, detail="lead_id or phone required")

    return await _process_inbound_message(
        db,
        company_id=ctx.company_id,
        from_phone=phone,
        text=body.text,
        wamid=f"wamid.sim.{uuid.uuid4().hex[:12]}",
        button_payload=body.button_payload,
    )


@router.post("/mock/simulate-status")
async def mock_simulate_status(
    body: MockStatusRequest,
    ctx: TenantContext = Depends(require_module("whatsapp")),
    db: AsyncSession = Depends(get_db),
):
    msg = (
        await db.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.id == body.message_id,
                WhatsAppMessage.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    msg.status = body.status.upper()
    if body.failure_reason:
        msg.failure_reason = body.failure_reason
    await db.commit()
    return {"ok": True, "status": msg.status}


# ---------------------------------------------------------------------------
# 6. Auto-Responders & Broadcast Campaigns (Admin)
# ---------------------------------------------------------------------------
@router.get("/auto-responders")
async def list_auto_responders(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(WhatsAppAutoResponder).where(
                WhatsAppAutoResponder.company_id == ctx.company_id
            )
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "name": r.name,
                "trigger_type": r.trigger_type,
                "keywords": r.keywords or [],
                "reply_text": r.reply_text,
                "is_active": r.is_active,
            }
            for r in rows
        ]
    }


@router.post("/auto-responders")
async def create_auto_responder(
    body: AutoResponderCreate,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    rule = WhatsAppAutoResponder(
        company_id=ctx.company_id,
        name=body.name.strip(),
        trigger_type=body.trigger_type.upper(),
        keywords=[k.strip().lower() for k in body.keywords if k.strip()],
        reply_text=body.reply_text.strip(),
        is_active=body.is_active,
    )
    db.add(rule)
    await db.commit()
    return {"id": rule.id}


@router.patch("/auto-responders/{rule_id}/toggle")
async def toggle_auto_responder(
    rule_id: str,
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    rule = (
        await db.execute(
            select(WhatsAppAutoResponder).where(
                WhatsAppAutoResponder.id == rule_id,
                WhatsAppAutoResponder.company_id == ctx.company_id,
            )
        )
    ).scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Auto-responder not found")
    rule.is_active = not rule.is_active
    await db.commit()
    return {"is_active": rule.is_active}


@router.get("/campaigns")
async def list_campaigns(
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    camps = (
        await db.execute(
            select(WhatsAppCampaign)
            .where(WhatsAppCampaign.company_id == ctx.company_id)
            .order_by(desc(WhatsAppCampaign.created_at))
        )
    ).scalars().all()
    tpls = (
        await db.execute(
            select(WhatsAppTemplate).where(WhatsAppTemplate.company_id == ctx.company_id)
        )
    ).scalars().all()
    tmap = {t.id: t.name for t in tpls}

    return {
        "items": [
            {
                "id": c.id,
                "name": c.name,
                "template_name": tmap.get(c.template_id, "Template"),
                "status": c.status,
                "scheduled_at": c.scheduled_at,
                "total_recipients": c.total_recipients,
                "sent_count": c.sent_count,
                "delivered_count": c.delivered_count,
                "read_count": c.read_count,
                "failed_count": c.failed_count,
                "created_at": c.created_at,
            }
            for c in camps
        ]
    }


@router.post("/campaigns")
async def create_and_send_campaign(
    name: str = Form(...),
    template_id: str = Form(...),
    status_slug: Optional[str] = Form(None),
    variables_json: str = Form("[]"),
    scheduled_at: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    ctx: TenantContext = Depends(require_roles("ADMIN")),
    db: AsyncSession = Depends(get_db),
):
    tpl = (
        await db.execute(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.id == template_id,
                WhatsAppTemplate.company_id == ctx.company_id,
                WhatsAppTemplate.status == "APPROVED",
            )
        )
    ).scalar_one_or_none()
    if not tpl:
        raise HTTPException(status_code=404, detail="Approved template not found")

    acc = await _get_or_create_wa_account(db, ctx.company_id)
    base_vars: List[str] = json.loads(variables_json or "[]")
    sched_dt = datetime.fromisoformat(scheduled_at) if scheduled_at else None

    targets: List[Dict[str, Any]] = []
    if file and file.filename:
        raw = await file.read()
        if file.filename.lower().endswith(".csv"):
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig", errors="replace")))
            for r in reader:
                targets.append(
                    {
                        "phone": r.get("Phone") or r.get("phone") or r.get("Mobile") or "",
                        "name": r.get("Name") or r.get("name") or "Recipient",
                        "lead_id": None,
                        "blocked": False,
                        "opt_in": True,
                    }
                )
        elif file.filename.lower().endswith(".xlsx"):
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            ws = wb.active
            it = ws.iter_rows(values_only=True)
            hdrs = [str(c).strip().lower() if c else "" for c in (next(it, ()) or ())]
            p_idx = next((i for i, h in enumerate(hdrs) if "phone" in h or "mobile" in h), 0)
            n_idx = next((i for i, h in enumerate(hdrs) if "name" in h), None)
            for row in it:
                p_val = str(row[p_idx]) if p_idx < len(row) and row[p_idx] else ""
                n_val = str(row[n_idx]) if n_idx is not None and n_idx < len(row) and row[n_idx] else "Recipient"
                if p_val:
                    targets.append({"phone": p_val, "name": n_val, "lead_id": None, "blocked": False, "opt_in": True})
            wb.close()
    else:
        conds = [Lead.company_id == ctx.company_id, Lead.deleted_at.is_(None)]
        if status_slug and status_slug != "all":
            st = (
                await db.execute(
                    select(LeadStatus).where(
                        LeadStatus.company_id == ctx.company_id,
                        LeadStatus.slug == status_slug,
                    )
                )
            ).scalar_one_or_none()
            if st:
                conds.append(Lead.status_id == st.id)
        leads = (await db.execute(select(Lead).where(and_(*conds)).limit(2000))).scalars().all()
        for l in leads:
            targets.append(
                {
                    "phone": l.phone_e164,
                    "name": l.name,
                    "lead_id": l.id,
                    "blocked": l.is_blocked,
                    "opt_in": l.wa_opt_in,
                }
            )

    camp = WhatsAppCampaign(
        company_id=ctx.company_id,
        name=name.strip(),
        template_id=tpl.id,
        created_by=ctx.user_id,
        scheduled_at=sched_dt,
        status="SCHEDULED" if (sched_dt and sched_dt > datetime.now(timezone.utc)) else "COMPLETED",
        total_recipients=len(targets),
    )
    db.add(camp)
    await db.flush()

    sent_cnt = deliv_cnt = fail_cnt = 0
    for t in targets:
        try:
            e164, _ = normalize_phone(t["phone"])
        except ValueError as exc:
            fail_cnt += 1
            db.add(
                WhatsAppCampaignRecipient(
                    company_id=ctx.company_id,
                    campaign_id=camp.id,
                    lead_id=t["lead_id"],
                    phone_e164=str(t["phone"])[:24],
                    recipient_name=t["name"],
                    status="FAILED",
                    error_reason=str(exc),
                )
            )
            continue

        if t["blocked"] or not t["opt_in"]:
            fail_cnt += 1
            db.add(
                WhatsAppCampaignRecipient(
                    company_id=ctx.company_id,
                    campaign_id=camp.id,
                    lead_id=t["lead_id"],
                    phone_e164=e164,
                    recipient_name=t["name"],
                    status="FAILED",
                    error_reason="Lead blocked or opted out",
                )
            )
            continue

        vars_for_rec = base_vars if base_vars else [t["name"], "PulseDesk Partner", "Today"]
        if camp.status == "SCHEDULED":
            db.add(
                WhatsAppCampaignRecipient(
                    company_id=ctx.company_id,
                    campaign_id=camp.id,
                    lead_id=t["lead_id"],
                    phone_e164=e164,
                    recipient_name=t["name"],
                    variables={"vals": vars_for_rec},
                    status="SCHEDULED",
                )
            )
            continue

        res = await wa_client.send_template(
            provider_mode=acc.provider_mode,
            phone_number_id=acc.phone_number_id,
            access_token=acc.access_token,
            to_phone_e164=e164,
            template_name=tpl.name,
            language=tpl.language,
            variables=vars_for_rec,
        )
        if res.ok:
            sent_cnt += 1
            if res.status == "DELIVERED":
                deliv_cnt += 1
        else:
            fail_cnt += 1
        db.add(
            WhatsAppCampaignRecipient(
                company_id=ctx.company_id,
                campaign_id=camp.id,
                lead_id=t["lead_id"],
                phone_e164=e164,
                recipient_name=t["name"],
                variables={"vals": vars_for_rec},
                status=res.status,
                error_reason=res.failure_reason,
            )
        )

    camp.sent_count = sent_cnt
    camp.delivered_count = deliv_cnt
    camp.failed_count = fail_cnt
    await db.commit()
    return {
        "id": camp.id,
        "status": camp.status,
        "total_recipients": camp.total_recipients,
        "sent_count": camp.sent_count,
        "delivered_count": camp.delivered_count,
        "failed_count": camp.failed_count,
    }


@router.get("/campaigns/{campaign_id}/failed-export")
async def export_failed_campaign_recipients(
    campaign_id: str,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(WhatsAppCampaignRecipient).where(
                WhatsAppCampaignRecipient.company_id == ctx.company_id,
                WhatsAppCampaignRecipient.campaign_id == campaign_id,
                WhatsAppCampaignRecipient.status == "FAILED",
            )
        )
    ).scalars().all()

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Name", "Phone", "Status", "Error Reason"])
    for r in rows:
        w.writerow(
            [
                r.recipient_name or "",
                get_phone_for_actor(r.phone_e164, actor_role=ctx.role, purpose="EXPORT"),
                r.status,
                r.error_reason or "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="campaign_{campaign_id[:8]}_failed.csv"'},
    )
