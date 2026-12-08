from typing import Any, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog
from app.models.crm import LeadTimelineEvent, Notification


async def write_audit_log(
    db: AsyncSession,
    *,
    company_id: Optional[str],
    actor_user_id: Optional[str],
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    entry = AuditLog(
        company_id=company_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        meta_data=metadata or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


async def add_timeline_event(
    db: AsyncSession,
    *,
    company_id: str,
    lead_id: str,
    actor_user_id: Optional[str],
    event_type: str,
    summary: str,
    ref_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> LeadTimelineEvent:
    ev = LeadTimelineEvent(
        company_id=company_id,
        lead_id=lead_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        ref_id=ref_id,
        summary=summary,
        payload=payload or {},
    )
    db.add(ev)
    return ev


async def create_notification(
    db: AsyncSession,
    *,
    company_id: str,
    user_id: str,
    notif_type: str,
    title: str,
    body: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
) -> Notification:
    n = Notification(
        company_id=company_id,
        user_id=user_id,
        type=notif_type,
        title=title,
        body=body,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(n)
    return n
