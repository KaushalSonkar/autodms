"""In-memory sliding-window rate limiter middleware.

Note: For multi-worker / multi-dyno horizontal scaling in production, swap the
store with Redis (documented in README.md).
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._last_cleanup = time.monotonic()

    def allow(self, key: str, limit: int, window_seconds: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if now - self._last_cleanup > 300.0:
                stale_keys = [k for k, q in self._buckets.items() if not q or q[-1] < cutoff]
                for k in stale_keys:
                    del self._buckets[k]
                self._last_cleanup = now

            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        path = request.url.path

        if request.method == "OPTIONS" or path in {"/health", "/api/health"}:
            return await call_next(request)

        ip = get_client_ip(request)
        if path.startswith("/api/auth/"):
            limit = settings.auth_rate_limit_per_minute
            bucket_key = f"auth:{ip}"
        elif path.startswith("/api/webhooks/"):
            limit = max(settings.rate_limit_per_minute * 5, 600)
            bucket_key = f"webhook:{ip}"
        else:
            limit = settings.rate_limit_per_minute
            bucket_key = f"api:{ip}"

        if settings.environment == "test":
            return await call_next(request)

        allowed, retry_after = rate_limiter.allow(bucket_key, limit=limit)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down and try again shortly."},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
