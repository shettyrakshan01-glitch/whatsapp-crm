from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.seed import run_seed
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.calls.router import router as calls_router
from app.modules.dialer.router import router as dialer_router
from app.modules.employees.router import router as employees_router
from app.modules.followups.router import router as followups_router
from app.modules.imports.router import router as imports_router
from app.modules.leads.router import router as leads_router
from app.modules.notifications.router import router as notifications_router
from app.modules.settings.router import router as settings_router
from app.modules.superadmin.router import router as superadmin_router
from app.modules.telephony.router import router as telephony_router
from app.modules.whatsapp.router import router as whatsapp_router

import app.models  # noqa: F401

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if settings.DATABASE_URL.startswith("sqlite"):
            cols = (await conn.execute(text("PRAGMA table_info(calls)"))).fetchall()
            if not any(c[1] == "contact_name" for c in cols):
                await conn.execute(text("ALTER TABLE calls ADD COLUMN contact_name VARCHAR(180)"))
            tpl_cols = (await conn.execute(text("PRAGMA table_info(whatsapp_templates)"))).fetchall()
            if not any(c[1] == "header_text" for c in tpl_cols):
                await conn.execute(text("ALTER TABLE whatsapp_templates ADD COLUMN header_text VARCHAR(250)"))
            if not any(c[1] == "footer_text" for c in tpl_cols):
                await conn.execute(text("ALTER TABLE whatsapp_templates ADD COLUMN footer_text VARCHAR(160)"))
            if not any(c[1] == "header_media_url" for c in tpl_cols):
                await conn.execute(text("ALTER TABLE whatsapp_templates ADD COLUMN header_media_url VARCHAR(500)"))
            if not any(c[1] == "header_media_filename" for c in tpl_cols):
                await conn.execute(text("ALTER TABLE whatsapp_templates ADD COLUMN header_media_filename VARCHAR(200)"))
            dialer_cols = (await conn.execute(text("PRAGMA table_info(auto_dialer_lists)"))).fetchall()
            if not any(c[1] == "mode" for c in dialer_cols):
                await conn.execute(text("ALTER TABLE auto_dialer_lists ADD COLUMN mode VARCHAR(24) NOT NULL DEFAULT 'PREVIEW'"))
            if not any(c[1] == "countdown_sec" for c in dialer_cols):
                await conn.execute(text("ALTER TABLE auto_dialer_lists ADD COLUMN countdown_sec INTEGER NOT NULL DEFAULT 8"))
            if not any(c[1] == "target_stage_slug" for c in dialer_cols):
                await conn.execute(text("ALTER TABLE auto_dialer_lists ADD COLUMN target_stage_slug VARCHAR(60)"))
        else:
            await conn.execute(
                text("ALTER TABLE calls ADD COLUMN IF NOT EXISTS contact_name VARCHAR(180)")
            )
            await conn.execute(
                text("ALTER TABLE whatsapp_templates ADD COLUMN IF NOT EXISTS header_text VARCHAR(250)")
            )
            await conn.execute(
                text("ALTER TABLE whatsapp_templates ADD COLUMN IF NOT EXISTS footer_text VARCHAR(160)")
            )
            await conn.execute(
                text("ALTER TABLE whatsapp_templates ADD COLUMN IF NOT EXISTS header_media_url VARCHAR(500)")
            )
            await conn.execute(
                text("ALTER TABLE whatsapp_templates ADD COLUMN IF NOT EXISTS header_media_filename VARCHAR(200)")
            )
            await conn.execute(
                text("ALTER TABLE auto_dialer_lists ADD COLUMN IF NOT EXISTS mode VARCHAR(24) NOT NULL DEFAULT 'PREVIEW'")
            )
            await conn.execute(
                text("ALTER TABLE auto_dialer_lists ADD COLUMN IF NOT EXISTS countdown_sec INTEGER NOT NULL DEFAULT 8")
            )
            await conn.execute(
                text("ALTER TABLE auto_dialer_lists ADD COLUMN IF NOT EXISTS target_stage_slug VARCHAR(60)")
            )
    async with AsyncSessionLocal() as db:
        await run_seed(db)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "phase": 1}


API_PREFIX = "/api/v1"
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(employees_router, prefix=API_PREFIX)
app.include_router(leads_router, prefix=API_PREFIX)
app.include_router(followups_router, prefix=API_PREFIX)
app.include_router(imports_router, prefix=API_PREFIX)
app.include_router(notifications_router, prefix=API_PREFIX)
app.include_router(settings_router, prefix=API_PREFIX)
app.include_router(telephony_router, prefix=API_PREFIX)
app.include_router(calls_router, prefix=API_PREFIX)
app.include_router(whatsapp_router, prefix=API_PREFIX)
app.include_router(dialer_router, prefix=API_PREFIX)
app.include_router(analytics_router, prefix=API_PREFIX)
app.include_router(superadmin_router, prefix=API_PREFIX)
