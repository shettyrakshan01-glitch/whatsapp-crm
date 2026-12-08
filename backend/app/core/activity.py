from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AgentActivityLog, User


async def transition_agent_presence(
    db: AsyncSession, user: User, new_status: str
) -> None:
    """Close previous activity interval and open a new one for productivity tracking."""
    if not user.company_id:
        return
    now = datetime.now(timezone.utc)
    open_log = (
        await db.execute(
            select(AgentActivityLog)
            .where(
                AgentActivityLog.company_id == user.company_id,
                AgentActivityLog.user_id == user.id,
                AgentActivityLog.ended_at.is_(None),
            )
            .order_by(desc(AgentActivityLog.started_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    if open_log:
        st = (
            open_log.started_at
            if open_log.started_at.tzinfo is not None
            else open_log.started_at.replace(tzinfo=timezone.utc)
        )
        open_log.ended_at = now
        open_log.duration_sec = max(0, int((now - st).total_seconds()))

    user.agent_presence = new_status
    user.presence_updated_at = now
    db.add(
        AgentActivityLog(
            company_id=user.company_id,
            user_id=user.id,
            status=new_status,
            started_at=now,
        )
    )
