import uuid
from typing import AsyncGenerator

from sqlalchemy import JSON, Text, event
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

settings = get_settings()

raw_db_url = settings.DATABASE_URL.strip()
if raw_db_url.startswith("postgres://"):
    raw_db_url = "postgresql+asyncpg://" + raw_db_url[len("postgres://") :]
elif raw_db_url.startswith("postgresql://"):
    raw_db_url = "postgresql+asyncpg://" + raw_db_url[len("postgresql://") :]

is_sqlite = raw_db_url.startswith("sqlite")

engine_kwargs = {"echo": False, "future": True}
if is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_size"] = 20
    engine_kwargs["max_overflow"] = 10

engine = create_async_engine(raw_db_url, **engine_kwargs)

if is_sqlite:
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

# Portable column types supporting both PostgreSQL 16 and local SQLite dev
JSONType = JSON().with_variant(JSONB(), "postgresql")
StringListType = JSON().with_variant(ARRAY(Text()), "postgresql")


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
