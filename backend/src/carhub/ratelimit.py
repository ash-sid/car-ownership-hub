"""Rate limits for API routes.

Fixed-window counters kept in Redis, one per client and rule. A client is the logged-in
user when the request carries a valid bearer token, otherwise its IP address (sign-in and
sign-up rules always use the IP). The IP
comes from ``TRUSTED_PROXY_HEADER`` only when that setting names a header; a header
the operator hasn't vouched for would let any client pick its own identity.

If Redis is down, most rules let requests through (the limits are protection, not
correctness). Rules with ``local_fallback`` count in this process's memory instead, so
password guessing stays limited without Redis.
"""

import math
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response, status

from carhub.cache import get_cache
from carhub.config import get_settings
from carhub.services import auth


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    requests: int
    window_seconds: int
    local_fallback: bool = False
    # Always count by IP address, even when the request carries a bearer token. Rules
    # that guard sign-in and sign-up use this: counting by user would let a client
    # spread guesses over as many accounts as it holds tokens for.
    by_ip: bool = False


LOOKUP = Rule("lookup", 60, 60)
VIN = Rule("vin", 20, 60)  # each uncached VIN calls NHTSA's vPIC
LOGIN = Rule("login", 10, 60, local_fallback=True, by_ip=True)
REGISTER = Rule("register", 5, 3600, local_fallback=True, by_ip=True)
AUTHENTICATED = Rule("authenticated", 120, 60)

_MAX_LOCAL_KEYS = 10_000


class _LocalCounter:
    """Per-process fixed-window counters, used only while Redis is unreachable."""

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def incr(self, key: str, window_seconds: int) -> int:
        now = time.monotonic()
        with self._lock:
            if len(self._counts) > _MAX_LOCAL_KEYS:
                self._counts = {k: v for k, v in self._counts.items() if v[1] > now}
            count, expires = self._counts.get(key, (0, now + window_seconds))
            if expires <= now:
                count, expires = 0, now + window_seconds
            self._counts[key] = (count + 1, expires)
            return count + 1


_local = _LocalCounter()


def client_id(request: Request, *, by_ip: bool = False) -> str:
    """Who a request counts against: ``user:<id>`` or ``ip:<address>``."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token and not by_ip:
        try:
            return f"user:{auth.user_id_from_token(token)}"
        except auth.InvalidTokenError:
            pass
    header = get_settings().trusted_proxy_header
    forwarded = request.headers.get(header, "") if header else ""
    address = forwarded.split(",")[0].strip() or (request.client.host if request.client else "")
    return f"ip:{address or 'unknown'}"


def limit(rule: Rule) -> Callable[[Request, Response], None]:
    """A FastAPI dependency enforcing ``rule``: ``Depends(limit(LOGIN))``."""

    def check(request: Request, response: Response) -> None:
        if not get_settings().rate_limit_enabled:
            return
        now = time.time()
        bucket = int(now // rule.window_seconds)
        key = f"rl:{rule.name}:{client_id(request, by_ip=rule.by_ip)}:{bucket}"
        count = get_cache().incr_window(key, rule.window_seconds)
        if count is None:
            if not rule.local_fallback:
                return
            count = _local.incr(key, rule.window_seconds)
        headers = {
            "X-RateLimit-Limit": str(rule.requests),
            "X-RateLimit-Remaining": str(max(rule.requests - count, 0)),
        }
        # Kept on the request so the app's middleware can add them to every response,
        # including the ones a route turns into an error after this check passed.
        request.state.rate_limit_headers = headers
        if count > rule.requests:
            retry_after = max(1, math.ceil((bucket + 1) * rule.window_seconds - now))
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many requests. Try again later.",
                headers={**headers, "Retry-After": str(retry_after)},
            )
        response.headers.update(headers)

    return check


async def add_rate_limit_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Middleware: put the ``X-RateLimit-*`` headers on error responses too.

    FastAPI discards headers set on the injected ``Response`` when the route raises, so
    a 401, 404 or 422 would otherwise carry none.
    """
    response = await call_next(request)
    for name, value in getattr(request.state, "rate_limit_headers", {}).items():
        response.headers.setdefault(name, value)
    return response
