from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_token
from app.models.auth import Company, Plan, User, UserSession

settings = get_settings()
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class TenantContext:
    user_id: str
    company_id: Optional[str]
    role: str  # SUPER_ADMIN | ADMIN | MANAGER | AGENT
    email: str
    full_name: str
    session_id: str
    can_bulk_upload: bool
    permissions: dict
    enabled_modules: dict

    @property
    def is_admin_or_manager(self) -> bool:
        return self.role in ("ADMIN", "MANAGER")

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"

    @property
    def is_super_admin(self) -> bool:
        return self.role == "SUPER_ADMIN"


async def get_current_context(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    token: Optional[str] = credentials.credentials if credentials else None
    if not token:
        token = request.query_params.get("token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        )

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    if not user_id or not session_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token",
        )

    session_res = await db.execute(
        select(UserSession).where(UserSession.id == session_id)
    )
    user_session = session_res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not user_session or user_session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked or expired",
        )

    expires_at = user_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired",
        )

    user_res = await db.execute(select(User).where(User.id == user_id))
    user = user_res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account inactive or missing",
        )

    enabled_modules: dict = {}
    timeout_minutes = settings.SESSION_IDLE_TIMEOUT_MINUTES
    if user.company_id:
        comp_res = await db.execute(
            select(Company, Plan)
            .join(Plan, Company.plan_id == Plan.id)
            .where(Company.id == user.company_id)
        )
        row = comp_res.first()
        if not row:
            raise HTTPException(status_code=403, detail="Company not found")
        company, plan = row
        if company.status != "ACTIVE":
            raise HTTPException(status_code=403, detail="Company account suspended")
        enabled_modules = plan.enabled_modules or {}
        timeout_minutes = company.session_timeout_minutes

    last_seen = user_session.last_seen_at
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    if now - last_seen > timedelta(minutes=timeout_minutes):
        user_session.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session timed out due to inactivity",
        )

    user_session.last_seen_at = now
    await db.commit()

    return TenantContext(
        user_id=user.id,
        company_id=user.company_id,
        role=user.role,
        email=user.email,
        full_name=user.full_name,
        session_id=user_session.id,
        can_bulk_upload=bool(user.can_bulk_upload or user.role in ("ADMIN", "MANAGER")),
        permissions=user.permissions or {},
        enabled_modules=enabled_modules,
    )


def require_tenant_user(ctx: TenantContext = Depends(get_current_context)) -> TenantContext:
    if not ctx.company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant company context required",
        )
    return ctx


def require_roles(*allowed_roles: str):
    def _dep(ctx: TenantContext = Depends(require_tenant_user)) -> TenantContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )
        return ctx

    return _dep


def require_module(module_key: str):
    def _dep(ctx: TenantContext = Depends(require_tenant_user)) -> TenantContext:
        if ctx.enabled_modules and not ctx.enabled_modules.get(module_key, True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Module '{module_key}' is disabled for your plan",
            )
        return ctx

    return _dep


def require_super_admin(ctx: TenantContext = Depends(get_current_context)) -> TenantContext:
    if not ctx.is_super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin privileges required",
        )
    return ctx
