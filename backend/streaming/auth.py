"""Short-lived, single-use WebSocket ticket store and authorization helper.

Browsers cannot send custom HTTP headers on `new WebSocket(...)`. Issuing a 60s,
single-use `ws_ticket` over authenticated HTTPS avoids putting permanent API keys
in WebSocket URLs (where reverse proxies and access logs could capture them).
"""
from __future__ import annotations

import hmac
import secrets
import time
from typing import Dict, Mapping, Optional, Tuple


class WsTicketStore:
    """In-memory single-use ticket store scoped to `session_id` with TTL pruning."""

    def __init__(self, *, ttl_seconds: float = 60.0) -> None:
        self.ttl_seconds = float(ttl_seconds)
        self._tickets: Dict[str, Tuple[str, float]] = {}

    def _prune(self, now: float) -> None:
        expired = [k for k, (_, exp) in self._tickets.items() if exp <= now]
        for k in expired:
            self._tickets.pop(k, None)

    def issue(self, session_id: str) -> str:
        """Issue a fresh CSPRNG ticket bound to `session_id`."""
        now = time.monotonic()
        self._prune(now)
        ticket = secrets.token_urlsafe(32)
        self._tickets[ticket] = (session_id, now + self.ttl_seconds)
        return ticket

    def consume(self, session_id: str, ticket: Optional[str]) -> bool:
        """Atomically consume a ticket; returns True only if valid, unexpired, and bound to `session_id`."""
        if not ticket:
            return False
        now = time.monotonic()
        self._prune(now)
        entry = self._tickets.pop(ticket, None)
        if not entry:
            return False
        bound_session_id, expires_at = entry
        return expires_at > now and hmac.compare_digest(bound_session_id, session_id)

    def active_count(self) -> int:
        """Return count of currently unexpired tickets (primarily for diagnostics/tests)."""
        self._prune(time.monotonic())
        return len(self._tickets)


def authorize_websocket(
    *,
    session_id: str,
    expected_api_key: Optional[str],
    ticket_store: WsTicketStore,
    headers: Mapping[str, str],
    query_params: Mapping[str, str],
) -> bool:
    """Authorize a WS handshake via ticket (preferred), headers, or legacy query param.

    When `expected_api_key` is unset (open local dev mode), all connections are allowed.
    """
    if not expected_api_key:
        return True

    ws_ticket = query_params.get("ws_ticket")
    if ticket_store.consume(session_id, ws_ticket):
        return True

    token = headers.get("x-api-key") or query_params.get("api_key")
    if not token:
        auth = headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    return bool(token and hmac.compare_digest(token, expected_api_key))
