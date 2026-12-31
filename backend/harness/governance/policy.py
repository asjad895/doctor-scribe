"""Policy Engine (PDP/PEP) enforcing clinical safety, DPDP, quota & export rules."""
from __future__ import annotations

from typing import Any, Dict, FrozenSet, Optional, Tuple

from pydantic import BaseModel

# Models explicitly blocked as primary extractors (20 RPD free-tier trap).
BLOCKED_PRIMARY_MODELS: FrozenSet[str] = frozenset({
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash",
    "gemini-2.5-flash-lite",
})


class PolicyDecision(BaseModel):
    allowed: bool
    reason: str
    rule: str


class PolicyEngine:
    """Deterministic Policy Enforcement Point for Doctor Scribe."""

    def check_model_allowed(self, model_name: str, *, role: str = "primary") -> Tuple[bool, str]:
        normalized = model_name.strip().lower()
        if role == "primary" and normalized in BLOCKED_PRIMARY_MODELS:
            return False, f"Model '{model_name}' is blocked as primary (20 RPD free-tier cap)."
        return True, "ok"

    def check_export_allowed(self, draft: Dict[str, Any], export_kind: str) -> Tuple[bool, str]:
        if not draft.get("doctor_approved", False):
            return False, f"Export '{export_kind}' blocked: explicit doctor approval is required."
        return True, "ok"

    def check_memory_write(self, tier: str, payload: Dict[str, Any]) -> Tuple[bool, str]:
        if "raw_audio" in payload or "audio_bytes" in payload:
            return False, "Memory write blocked: raw audio may never be stored in cross-session memory."
        if tier == "patient" and not payload.get("doctor_approved", False):
            return False, "Patient memory write blocked: only doctor-approved facts may be stored."
        return True, "ok"

    def check_tool_call(
        self,
        tool_name: str,
        params: Dict[str, Any],
        *,
        agent_id: Optional[str] = None,
        agent_registry: Any = None,
    ) -> Tuple[bool, str]:
        if not isinstance(params, dict):
            return False, f"Tool '{tool_name}' parameters must be a dict."
        if agent_id and agent_registry is not None:
            if not agent_registry.can_use_tool(agent_id, tool_name):
                return False, f"Tool '{tool_name}' blocked: agent '{agent_id}' lacks permission."
        return True, "ok"
