"""Token-bucket rate limiter, keyed by API-key prefix or IP, backed by Redis.

Defaults to 60 req/min per key for unauthenticated paths and 600 req/min
for authenticated keys. Skips ``/health`` and ``/metrics``.
"""

from __future__ import annotations

import time

from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from ragcore.settings import get_settings

EXEMPT_PATHS = {"/health", "/metrics", "/", "/docs", "/openapi.json"}

# Returns 1 if allowed, 0 otherwise. ARGV: now, capacity, refill_per_sec, cost.
LUA_TOKEN_BUCKET = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local refill = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then tokens = capacity end
if ts == nil then ts = now end
local delta = math.max(0, now - ts)
tokens = math.min(capacity, tokens + delta * refill)
local allowed = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
end
redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, 600)
return allowed
"""


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self._redis: Redis | None = None
        self._script_sha: str | None = None

    async def _get_redis(self) -> Redis:
        if self._redis is None:
            self._redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
            self._script_sha = await self._redis.script_load(LUA_TOKEN_BUCKET)
        return self._redis

    @staticmethod
    def _key(request: Request) -> tuple[str, int, float]:
        """Returns (cache_key, capacity, refill_per_sec)."""
        api_key = request.headers.get("X-API-Key", "")
        if api_key:
            # Use the first 12 chars to avoid logging the full key in errors.
            return f"rl:k:{api_key[:12]}", 600, 10.0  # 600/min
        ip = request.client.host if request.client else "unknown"
        return f"rl:ip:{ip}", 60, 1.0  # 60/min

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path in EXEMPT_PATHS:
            return await call_next(request)

        try:
            redis = await self._get_redis()
            key, capacity, refill = self._key(request)
            allowed = await redis.evalsha(
                self._script_sha,  # type: ignore[arg-type]
                1,
                key,
                str(time.time()),
                str(capacity),
                str(refill),
                "1",
            )
        except Exception:
            # Fail open if redis is down — preferable to taking the API down.
            return await call_next(request)

        if not int(allowed):
            rid = getattr(request.state, "request_id", None)
            return JSONResponse(
                status_code=429,
                content={"error": "Rate limit exceeded", "code": "RATE_LIMITED", "request_id": rid},
                headers={"Retry-After": "1"},
            )

        response: Response = await call_next(request)
        return response
