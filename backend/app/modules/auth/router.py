from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.activity import transition_agent_presence
from app.core.audit import write_audit_log
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.core.tenant import (
    TenantContext,
    get_current_context,
    require_roles,
    require_tenant_user,
)
from app.models.auth import (
    AuditLog,
    Company,
    LoginHistory,
    PasswordResetToken,
    Plan,
    User,
    UserSession,
)

router = APIRouter(prefix="/auth", tags=["Auth"])
settings = get_settings()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    company_slug: Optional[str] = None
    device_type: str = "WEB"
    fcm_token: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str


class PasswordResetRequestBody(BaseModel):
    email: EmailStr
    company_slug: Optional[str] = None


class PasswordResetConfirmBody(BaseModel):
    token: str
    new_password: str


async def _perform_login(
    *,
    db: AsyncSession,
    request: Request,
    body: LoginRequest,
    allowed_roles: tuple[str, ...],
    portal: str,
):
    query = select(User).where(User.email == body.email.lower().strip())
    if body.company_slug:
        comp_res = await db.execute(
            select(Company).where(Company.slug == body.company_slug.strip().lower())
        )
        comp = comp_res.scalar_one_or_none()
        if not comp:
            raise HTTPException(status_code=401, detail="Invalid company or credentials")
        query = query.where(User.company_id == comp.id)

    users = (await db.execute(query)).scalars().all()
    if len(users) > 1:
        raise HTTPException(
            status_code=400,
            detail="Multiple companies match this email; provide company_slug",
        )
    user = users[0] if users else None
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent", "")[:300]

    if not user or not verify_password(body.password, user.password_hash):
        db.add(
            LoginHistory(
                company_id=user.company_id if user else None,
                user_id=user.id if user else None,
                email=body.email.lower(),
                portal=portal,
                device_type=body.device_type,
                ip_address=ip,
                user_agent=ua,
                status="FAILED",
                failure_reason="Invalid credentials",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")

    if user.role not in allowed_roles:
        db.add(
            LoginHistory(
                company_id=user.company_id,
                user_id=user.id,
                email=user.email,
                portal=portal,
                device_type=body.device_type,
                ip_address=ip,
                user_agent=ua,
                status="FAILED",
                failure_reason=f"Role {user.role} cannot log in via {portal} portal",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Please use the appropriate login portal for role {user.role}",
        )

    company_name = None
    company_slug = None
    calling_mode = "VIRTUAL"
    enabled_modules = {}
    if user.company_id:
        row = (
            await db.execute(
                select(Company, Plan)
                .join(Plan, Company.plan_id == Plan.id)
                .where(Company.id == user.company_id)
            )
        ).first()
        if not row:
            raise HTTPException(status_code=403, detail="Company not found")
        comp, plan = row
        if comp.status != "ACTIVE":
            raise HTTPException(status_code=403, detail="Company suspended")
        company_name = comp.name
        company_slug = comp.slug
        calling_mode = comp.calling_mode
        enabled_modules = plan.enabled_modules or {}

    now = datetime.now(timezone.utc)
    session = UserSession(
        company_id=user.company_id,
        user_id=user.id,
        refresh_token_hash="pending",
        device_type=body.device_type,
        fcm_token=body.fcm_token,
        ip_address=ip,
        last_seen_at=now,
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(session)
    await db.flush()

    access_token = create_access_token(
        user.id,
        company_id=user.company_id,
        role=user.role,
        session_id=session.id,
    )
    refresh_token = create_refresh_token(
        user.id,
        company_id=user.company_id,
        session_id=session.id,
    )
    session.refresh_token_hash = hash_token(refresh_token)
    user.last_login_at = now
    await transition_agent_presence(db, user, "AVAILABLE")

    db.add(
        LoginHistory(
            company_id=user.company_id,
            user_id=user.id,
            email=user.email,
            portal=portal,
            device_type=body.device_type,
            ip_address=ip,
            user_agent=ua,
            status="SUCCESS",
        )
    )
    await write_audit_log(
        db,
        company_id=user.company_id,
        actor_user_id=user.id,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=user.id,
        metadata={"portal": portal, "device_type": body.device_type},
        ip_address=ip,
    )
    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "company_id": user.company_id,
            "company_name": company_name,
            "company_slug": company_slug,
            "calling_mode": calling_mode,
            "can_bulk_upload": bool(user.can_bulk_upload or user.role in ("ADMIN", "MANAGER")),
            "agent_presence": user.agent_presence,
            "enabled_modules": enabled_modules,
        },
    }


@router.post("/admin/login")
async def admin_login(
    body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    return await _perform_login(
        db=db,
        request=request,
        body=body,
        allowed_roles=("ADMIN", "MANAGER"),
        portal="ADMIN_PORTAL",
    )


@router.post("/agent/login")
async def agent_login(
    body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    return await _perform_login(
        db=db,
        request=request,
        body=body,
        allowed_roles=("AGENT",),
        portal="AGENT_PORTAL",
    )


@router.post("/superadmin/login")
async def superadmin_login(
    body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    return await _perform_login(
        db=db,
        request=request,
        body=body,
        allowed_roles=("SUPER_ADMIN",),
        portal="SUPERADMIN_PORTAL",
    )


@router.post("/refresh")
async def refresh_session(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    session_id = payload.get("sid")
    user_id = payload.get("sub")
    session = (
        await db.execute(select(UserSession).where(UserSession.id == session_id))
    ).scalar_one_or_none()

    if (
        not session
        or session.revoked_at is not None
        or session.refresh_token_hash != hash_token(body.refresh_token)
    ):
        raise HTTPException(status_code=401, detail="Session invalidated")

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User inactive")

    new_access = create_access_token(
        user.id, company_id=user.company_id, role=user.role, session_id=session.id
    )
    new_refresh = create_refresh_token(
        user.id, company_id=user.company_id, session_id=session.id
    )
    session.refresh_token_hash = hash_token(new_refresh)
    session.last_seen_at = datetime.now(timezone.utc)
    await db.commit()
    return {"access_token": new_access, "refresh_token": new_refresh, "token_type": "bearer"}


@router.post("/logout")
async def logout(
    ctx: TenantContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    session = (
        await db.execute(select(UserSession).where(UserSession.id == ctx.session_id))
    ).scalar_one_or_none()
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one_or_none()
    if user:
        await transition_agent_presence(db, user, "OFFLINE")
    await write_audit_log(
        db,
        company_id=ctx.company_id,
        actor_user_id=ctx.user_id,
        action="USER_LOGOUT",
        entity_type="session",
        entity_id=ctx.session_id,
    )
    await db.commit()
    return {"ok": True}


@router.get("/me")
async def get_me(
    ctx: TenantContext = Depends(get_current_context),
    db: AsyncSession = Depends(get_db),
):
    user = (await db.execute(select(User).where(User.id == ctx.user_id))).scalar_one()
    company_name = None
    company_slug = None
    calling_mode = "VIRTUAL"
    session_timeout = settings.SESSION_IDLE_TIMEOUT_MINUTES
    if ctx.company_id:
        comp = (
            await db.execute(select(Company).where(Company.id == ctx.company_id))
        ).scalar_one()
        company_name = comp.name
        company_slug = comp.slug
        calling_mode = comp.calling_mode
        session_timeout = comp.session_timeout_minutes

    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "role": user.role,
        "company_id": ctx.company_id,
        "company_name": company_name,
        "company_slug": company_slug,
        "calling_mode": calling_mode,
        "session_timeout_minutes": session_timeout,
        "can_bulk_upload": ctx.can_bulk_upload,
        "agent_presence": user.agent_presence,
        "enabled_modules": ctx.enabled_modules,
    }


@router.post("/password-reset/request")
async def request_password_reset(
    body: PasswordResetRequestBody, db: AsyncSession = Depends(get_db)
):
    q = select(User).where(User.email == body.email.lower().strip())
    if body.company_slug:
        comp = (
            await db.execute(select(Company).where(Company.slug == body.company_slug.lower()))
        ).scalar_one_or_none()
        if comp:
            q = q.where(User.company_id == comp.id)
    user = (await db.execute(q)).scalars().first()
    if not user:
        return {"ok": True, "message": "If the account exists, a reset token has been generated."}

    raw_token = generate_opaque_token(24)
    db.add(
        PasswordResetToken(
            company_id=user.company_id,
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
    )
    await db.commit()
    resp = {"ok": True, "message": "Password reset instructions generated."}
    if settings.ENV == "development":
        resp["dev_reset_token"] = raw_token
    return resp


@router.post("/password-reset/confirm")
async def confirm_password_reset(
    body: PasswordResetConfirmBody, db: AsyncSession = Depends(get_db)
):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    tok = (
        await db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == hash_token(body.token)
            )
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if not tok or tok.used_at is not None:
        raise HTTPException(status_code=400, detail="Invalid or used reset token")
    exp = tok.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=400, detail="Reset token expired")

    user = (await db.execute(select(User).where(User.id == tok.user_id))).scalar_one()
    user.password_hash = hash_password(body.new_password)
    tok.used_at = now
    await write_audit_log(
        db,
        company_id=user.company_id,
        actor_user_id=user.id,
        action="PASSWORD_RESET",
        entity_type="user",
        entity_id=user.id,
    )
    await db.commit()
    return {"ok": True}


@router.get("/login-history")
async def get_login_history(
    limit: int = 50,
    ctx: TenantContext = Depends(require_tenant_user),
    db: AsyncSession = Depends(get_db),
):
    q = select(LoginHistory).where(LoginHistory.company_id == ctx.company_id)
    if not ctx.is_admin_or_manager:
        q = q.where(LoginHistory.user_id == ctx.user_id)
    rows = (
        await db.execute(q.order_by(desc(LoginHistory.created_at)).limit(min(limit, 200)))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "email": r.email,
            "portal": r.portal,
            "device_type": r.device_type,
            "ip_address": r.ip_address,
            "status": r.status,
            "failure_reason": r.failure_reason,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/audit-logs")
async def get_audit_logs(
    limit: int = 100,
    ctx: TenantContext = Depends(require_roles("ADMIN", "MANAGER")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.company_id == ctx.company_id)
            .order_by(desc(AuditLog.created_at))
            .limit(min(limit, 300))
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "actor_user_id": r.actor_user_id,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "metadata": r.meta_data,
            "ip_address": r.ip_address,
            "created_at": r.created_at,
        }
        for r in rows
    ]
