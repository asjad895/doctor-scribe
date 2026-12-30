"""Per-encounter operational budgets for Doctor Scribe."""
from __future__ import annotations

import time
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, Field


class EncounterBudgetPolicy(BaseModel):
    """Hard per-visit ceilings aligned with the 5-8s SLA and 1-retry cap."""

    max_wall_time_sec: float = Field(default=25.0, ge=1.0)
    max_retries_per_provider: int = Field(default=1, ge=0, le=2)
    max_cost_inr: float = Field(default=5.0, ge=0.0)
    max_tts_chars: int = Field(default=400, ge=0)


class EncounterBudgetTracker:
    """Tracks live latency, retries, and estimated cost for one encounter."""

    def __init__(self, policy: Optional[EncounterBudgetPolicy] = None) -> None:
        self.policy = policy or EncounterBudgetPolicy()
        self.started_at: float = time.monotonic()
        self.cost_inr: float = 0.0
        self.provider_attempts: Dict[str, int] = {}
        self.stop_reason: Optional[str] = None

    def record_attempt(self, provider_name: str) -> int:
        count = self.provider_attempts.get(provider_name, 0) + 1
        self.provider_attempts[provider_name] = count
        return count

    def record_cost(self, amount_inr: float) -> None:
        self.cost_inr = round(self.cost_inr + max(0.0, float(amount_inr)), 4)

    @property
    def elapsed_sec(self) -> float:
        return round(max(0.0, time.monotonic() - self.started_at), 3)

    def check_limits(self) -> Tuple[bool, Optional[str]]:
        if self.elapsed_sec > self.policy.max_wall_time_sec:
            self.stop_reason = (
                f"wall_time_exceeded ({self.elapsed_sec:.2f}s > {self.policy.max_wall_time_sec:.2f}s)"
            )
            return False, self.stop_reason
        if self.cost_inr > self.policy.max_cost_inr:
            self.stop_reason = (
                f"cost_exceeded (INR {self.cost_inr:.2f} > INR {self.policy.max_cost_inr:.2f})"
            )
            return False, self.stop_reason
        return True, None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "elapsed_sec": self.elapsed_sec,
            "cost_inr": self.cost_inr,
            "provider_attempts": dict(self.provider_attempts),
            "stop_reason": self.stop_reason,
            "policy": self.policy.model_dump(),
        }
