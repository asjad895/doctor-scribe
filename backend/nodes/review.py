"""Human-in-the-loop doctor review (interrupt) & export nodes."""
from __future__ import annotations

from typing import Any, Dict

from langgraph.types import interrupt


def doctor_review_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Pause in place (zero compute) until the doctor approves the draft."""
    decision = interrupt({"session_id": state.get("session_id"), "draft": state.get("draft")})
    approved_draft = dict(decision.get("approved_draft") or state.get("draft") or {})
    approved_draft["doctor_approved"] = bool(decision.get("doctor_approved", False))
    return {"draft": approved_draft, "doctor_approved": approved_draft["doctor_approved"]}


def export_node(state: Dict[str, Any]) -> Dict[str, Any]:
    return {"doctor_approved": bool(state.get("doctor_approved", False))}
