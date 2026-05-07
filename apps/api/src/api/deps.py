"""FastAPI dependencies: db session, api-key auth, request context."""

from __future__ import annotations

import uuid
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.errors import AuthError
from ragcore.db.models import ApiKey, Tenant
from ragcore.db.session import get_session

_hasher = PasswordHasher()


async def db_session() -> AsyncSession:
    async for session in get_session():
        return session
    raise RuntimeError("session generator did not yield")


# Reusable annotated alias for routers.
DbSession = Annotated[AsyncSession, Depends(db_session)]


class CurrentTenant:
    def __init__(self, tenant: Tenant, key: ApiKey):
        self.tenant = tenant
        self.api_key = key

    @property
    def id(self) -> uuid.UUID:
        return self.tenant.id


async def current_tenant(
    request: Request,
    session: DbSession,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> CurrentTenant:
    """Resolve the API key into a tenant. Raises AuthError on bad/missing keys."""
    if not x_api_key:
        raise AuthError("Missing X-API-Key header")
    if "." not in x_api_key:
        raise AuthError("Malformed API key")
    prefix, _ = x_api_key.split(".", 1)

    rows = await session.execute(
        select(ApiKey, Tenant).join(Tenant, ApiKey.tenant_id == Tenant.id).where(
            ApiKey.prefix == prefix, ApiKey.revoked_at.is_(None)
        )
    )
    candidates = rows.all()
    for key_row, tenant in candidates:
        try:
            _hasher.verify(key_row.hashed_key, x_api_key)
        except VerifyMismatchError:
            continue
        request.state.tenant_id = str(tenant.id)
        return CurrentTenant(tenant=tenant, key=key_row)

    raise AuthError("Invalid API key")


CurrentTenantDep = Annotated[CurrentTenant, Depends(current_tenant)]
