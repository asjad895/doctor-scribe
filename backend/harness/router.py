"""Strategy/Chain fallback router with CircuitBreaker, max-1-retry & idempotency."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple, TypeVar

from backend.harness.config import HarnessSettings
from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.tools.registry import CircuitBreaker

T = TypeVar("T")


@dataclass
class RouteOutcome:
    """Result returned by ProviderRouter.run_chain()."""

    ok: bool
    provider_name: Optional[str] = None
    value: Any = None
    attempts: List[str] = field(default_factory=list)
    errors: Dict[str, str] = field(default_factory=dict)
    idempotency_key: str = ""


class ProviderRouter:
    """Executes an ordered fallback chain of providers with strict reliability caps."""

    def __init__(self, *, failure_threshold: int = 3, cooldown_seconds: float = 60.0) -> None:
        self._breakers: Dict[str, CircuitBreaker] = {}
        self._failure_threshold = failure_threshold
        self._cooldown_seconds = cooldown_seconds

    def _breaker(self, name: str) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(
                failure_threshold=self._failure_threshold,
                cooldown_seconds=self._cooldown_seconds,
            )
        return self._breakers[name]

    async def run_chain(
        self,
        providers: List[Tuple[str, Callable[[str], Awaitable[T]]]],
        *,
        budget: Optional[EncounterBudgetTracker] = None,
        idempotency_key: Optional[str] = None,
        max_retries_per_provider: Optional[int] = None,
    ) -> RouteOutcome:
        idem = idempotency_key or uuid.uuid4().hex
        retries = (
            HarnessSettings.from_env().max_retries_per_provider
            if max_retries_per_provider is None
            else max_retries_per_provider
        )
        attempts: List[str] = []
        errors: Dict[str, str] = {}

        for name, call in providers:
            breaker = self._breaker(name)
            if breaker.is_open():
                errors[name] = "circuit_breaker_open"
                continue

            for _ in range(1 + max(0, retries)):
                if budget is not None:
                    within, stop_reason = budget.check_limits()
                    if not within:
                        return RouteOutcome(
                            ok=False,
                            attempts=attempts,
                            errors={**errors, "_budget": stop_reason or "budget_exceeded"},
                            idempotency_key=idem,
                        )
                    budget.record_attempt(name)

                attempts.append(name)
                try:
                    value = await call(idem)
                    breaker.record_success()
                    return RouteOutcome(
                        ok=True,
                        provider_name=name,
                        value=value,
                        attempts=attempts,
                        errors=errors,
                        idempotency_key=idem,
                    )
                except Exception as exc:
                    errors[name] = str(exc)

            breaker.record_failure()

        return RouteOutcome(
            ok=False,
            attempts=attempts,
            errors=errors,
            idempotency_key=idem,
        )
