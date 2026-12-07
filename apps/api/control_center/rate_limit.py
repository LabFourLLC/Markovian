from __future__ import annotations

import asyncio
import hashlib
import time
from collections import defaultdict, deque
from collections.abc import Callable
from http.cookies import SimpleCookie

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from control_center.config import get_settings


class SlidingWindowLimiter:
    """Small in-process limiter for the single-API private deployment."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def allow(self, key: str, *, limit: int, window_seconds: float = 60.0) -> bool:
        if limit <= 0:
            return True
        now = self._clock()
        cutoff = now - window_seconds
        async with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            if len(self._events) > 10_000:
                stale = [name for name, values in self._events.items() if not values]
                for name in stale:
                    self._events.pop(name, None)
            return True


def rate_limit_for_path(path: str, settings) -> tuple[str, int]:
    # Credential and OIDC endpoints get the strict brute-force limit.
    # Read-only session checks are normal application traffic; counting them
    # as login attempts makes ordinary navigation look like a logout.
    auth_sensitive = path in {
        "/api/v1/auth/login",
        "/api/v1/auth/setup",
        "/api/v1/auth/change-password",
    } or path.startswith("/api/v1/auth/oidc/")
    if auth_sensitive:
        return "auth", settings.rate_limit_auth_per_minute
    if path == "/api/v1/integrations/github/webhook":
        return "webhook", settings.rate_limit_webhook_per_minute
    return "api", settings.rate_limit_api_per_minute


class RateLimitMiddleware:
    def __init__(self, app) -> None:
        self.app = app
        self.limiter = SlidingWindowLimiter()

    async def __call__(self, scope, receive, send) -> None:
        settings = get_settings()
        if scope["type"] != "http" or not settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        if path in {"/api/v1/health", "/api/v1/ready"}:
            await self.app(scope, receive, send)
            return
        category, limit = rate_limit_for_path(path, settings)
        headers = Headers(scope=scope)
        client = scope.get("client") or ("unknown", 0)
        client_ip = str(client[0])
        if settings.rate_limit_trust_proxy:
            forwarded = headers.get("x-forwarded-for", "")
            if forwarded:
                client_ip = forwarded.split(",", 1)[0].strip()
        identity = f"ip:{client_ip}"
        if category == "api":
            # The browser reaches the API through the Next.js proxy, so an
            # IP-only key would put every user in one bucket. Scope normal API
            # traffic to the session cookie when one is present.
            try:
                cookies = SimpleCookie()
                cookies.load(headers.get("cookie", ""))
                morsel = cookies.get(settings.session_cookie_name)
                if morsel and morsel.value:
                    digest = hashlib.sha256(morsel.value.encode("utf-8")).hexdigest()
                    identity = f"session:{digest}"
            except Exception:
                pass
        allowed = await self.limiter.allow(f"{category}:{identity}", limit=limit)
        if not allowed:
            response = JSONResponse(
                {"detail": "Rate limit exceeded"},
                status_code=429,
                headers={"Retry-After": "60"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
