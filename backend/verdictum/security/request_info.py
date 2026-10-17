"""Client metadata extraction (IP address, user agent) with safe proxy handling."""

from __future__ import annotations

import ipaddress
import re

from starlette.requests import Request

from verdictum.config import Settings

USER_AGENT_MAX = 300
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _valid_ip(value: str) -> str | None:
    candidate = value.strip()
    if candidate.startswith("[") and "]" in candidate:  # [IPv6]:port
        candidate = candidate[1 : candidate.index("]")]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _settings_of(request: Request) -> Settings | None:
    return getattr(request.app.state, "settings", None) if request.scope.get("app") is not None else None


def client_ip(request: Request, settings: Settings | None = None) -> str:
    """The client IP. ``X-Forwarded-For`` is honoured only when ``trust_proxy_headers`` is enabled.

    With N trusted proxies the client address is the N-th entry from the *right* (entries further left are
    supplied by the client and can be forged).
    """
    s = settings or _settings_of(request)
    if s is not None and s.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            parts = [p for p in (x.strip() for x in forwarded.split(",")) if p]
            if len(parts) >= s.trusted_proxy_count:
                ip = _valid_ip(parts[-s.trusted_proxy_count])
                if ip:
                    return ip
    if request.client and request.client.host:
        return _valid_ip(request.client.host) or request.client.host[:64]
    return "unknown"


def user_agent(request: Request) -> str | None:
    value = request.headers.get("user-agent")
    if not value:
        return None
    return _CONTROL_CHARS.sub("", value)[:USER_AGENT_MAX] or None
