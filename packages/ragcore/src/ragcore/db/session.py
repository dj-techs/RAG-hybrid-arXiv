"""Async SQLAlchemy engine + session factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TypeAlias

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ragcore.settings import get_settings

AsyncSessionFactory: TypeAlias = async_sessionmaker[AsyncSession]

_engine: AsyncEngine | None = None
_factory: AsyncSessionFactory | None = None


def create_engine(url: str | None = None, *, echo: bool = False) -> AsyncEngine:
    """Build a fresh async engine. Prefer ``get_engine()`` outside tests."""
    settings = get_settings()
    return create_async_engine(
        url or settings.database_url,
        echo=echo,
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=300,
    )


def create_session_factory(engine: AsyncEngine) -> AsyncSessionFactory:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_engine()
    return _engine


def get_session_factory() -> AsyncSessionFactory:
    global _factory
    if _factory is None:
        _factory = create_session_factory(get_engine())
    return _factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency / generator for an async session."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Cleanly dispose the engine; call on shutdown."""
    global _engine, _factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _factory = None
