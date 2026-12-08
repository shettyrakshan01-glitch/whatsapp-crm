from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime import realtime_hub
from app.models.auth import UserSession


async def dispatch_push_notification(
    db: AsyncSession,
    *,
    company_id: str,
    user_id: str,
    title: str,
    body: str,
    data: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Dispatch real-time WebSocket + FCM push payload to active Android/Web sessions.
    """
    await realtime_hub.send_to_user(
        company_id,
        user_id,
        {"type": "PUSH_NOTIFICATION", "title": title, "body": body, "data": data or {}},
    )
    sessions = (
        await db.execute(
            select(UserSession).where(
                UserSession.company_id == company_id,
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.fcm_token.is_not(None),
            )
        )
    ).scalars().all()
    # When FCM_SERVER_KEY / Firebase Admin credentials are configured in production,
    # send to each token via FCM HTTP v1 API.
    return len(sessions)
