"""Reusable, scope-governed memory manager assignable to any harness agent.

Supported memory scopes (least-privilege):
- `session_turns`: Short-term rolling chat window (`user`/`assistant` turns).
- `doctor_preferences`: Per-doctor formatting, formulary, and specialty settings.
- `patient_approved_history`: Longitudinal approved OPD visits & allergies for one patient.
- `approved_visit_only`: Strictly the single linked approved prescription (zero cross-visit access).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

VALID_MEMORY_SCOPES: tuple[str, ...] = (
    "session_turns",
    "doctor_preferences",
    "patient_approved_history",
    "approved_visit_only",
)


@dataclass(frozen=True)
class MemoryPolicy:
    """Declarative memory access policy assigned to an AgentSpec."""

    scopes: tuple[str, ...] = ()
    max_turns: int = 6
    read_only: bool = True

    def allows(self, scope: str) -> bool:
        return scope in self.scopes


class AgentMemoryManager:
    """Small harness utility enforcing memory scope & turn-window limits for any agent."""

    def __init__(self, policy: MemoryPolicy) -> None:
        self.policy = policy

    def allows_scope(self, scope: str) -> bool:
        return self.policy.allows(scope)

    def window_turns(
        self,
        history: Optional[Sequence[Dict[str, str]]],
    ) -> List[Tuple[str, str]]:
        """Return bounded, sanitized `(role, text)` pairs if `session_turns` is permitted."""
        if not self.allows_scope("session_turns") or not history:
            return []
        limit = max(0, int(self.policy.max_turns))
        if limit == 0:
            return []
        out: List[Tuple[str, str]] = []
        for turn in list(history)[-limit:]:
            if not isinstance(turn, dict):
                continue
            role = str(turn.get("role") or "").strip().lower()
            text = str(turn.get("text") or "").strip()
            if text and role in ("user", "assistant"):
                out.append((role, text))
        return out
