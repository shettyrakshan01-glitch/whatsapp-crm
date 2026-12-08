from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.realtime import realtime_hub
from app.core.security import decode_token
from app.core.tenant import TenantContext, require_tenant_user
from app.models.auth import UserSession
from app.models.crm import Notification

router = APIRouter(tags=["Notifications & Realtime"])


class DeviceRegisterRequest(BaseModel):
    fcm_token: str
    device_type: str = "ANDROID"


@router.post("/notifications/register-device")
async def register_fcm_device(
    body: DeviceRegisterRequest,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    sess = (
        await db.execute(
            select(UserSession).where(UserSession.id == ctx.session_id)
        )
    ).scalar_one_or_none()
    if sess:
        sess.fcm_token = body.fcm_token
        sess.device_type = body.device_type
        await db.commit()
    return {"ok": True}


@router.get("/notifications")
async def list_notifications(
    limit: int = 30,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Notification)
            .where(
                Notification.company_id == ctx.company_id,
                Notification.user_id == ctx.user_id,
            )
            .order_by(desc(Notification.created_at))
            .limit(min(limit, 100))
        )
    ).scalars().all()
    unread = (
        await db.execute(
            select(func.count(Notification.id)).where(
                Notification.company_id == ctx.company_id,
                Notification.user_id == ctx.user_id,
                Notification.is_read.is_(False),
            )
        )
    ).scalar_one()

    return {
        "unread_count": unread,
        "items": [
            {
                "id": n.id,
                "type": n.type,
                "title": n.title,
                "body": n.body,
                "entity_type": n.entity_type,
                "entity_id": n.entity_id,
                "is_read": n.is_read,
                "created_at": n.created_at,
            }
            for n in rows
        ],
    }


@router.post("/notifications/{notif_id}/read")
async def mark_notification_read(
    notif_id: str,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        update(Notification)
        .where(
            Notification.id == notif_id,
            Notification.company_id == ctx.company_id,
            Notification.user_id == ctx.user_id,
        )
        .values(is_read=True)
    )
    await db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        update(Notification)
        .where(
            Notification.company_id == ctx.company_id,
            Notification.user_id == ctx.user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    await db.commit()
    return {"ok": True}


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str):
    payload = decode_token(token)
    if not payload or not payload.get("cid") or not payload.get("sub"):
        await websocket.close(code=4001)
        return
    company_id = payload["cid"]
    user_id = payload["sub"]
    await realtime_hub.connect(company_id, user_id, websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        await realtime_hub.disconnect(company_id, user_id, websocket)
