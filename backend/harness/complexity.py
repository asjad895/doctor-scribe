"""Adaptive Complexity Policy (MDAgents pattern) for routing routine vs. complex OPD visits."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_SELF_CORRECTION_RE = re.compile(r"(—\s*no|no,\s*\d+|nahi\s+paanch|actually\s+)", re.IGNORECASE)
_ALLERGY_RE = re.compile(r"\b(allergy|allergic|rash|penicillin|sulfa|एलर्जी)\b", re.IGNORECASE)
_PEDIATRIC_RE = re.compile(r"\b(\d+\s*(year|yr|month|mo)\s*old|\d+\s*kg|half\s+tablet|आधी)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ComplexityAssessment:
    level: str  # "routine" | "complex"
    reasons: List[str] = field(default_factory=list)
    escalate_ai_judges: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "reasons": list(self.reasons),
            "escalate_ai_judges": self.escalate_ai_judges,
        }


class ComplexityPolicy:
    """Deterministic complexity classifier — keeps routine refills fast & escalates risky visits."""

    def assess(
        self,
        transcript: List[Dict[str, Any]],
        draft: Optional[Dict[str, Any]] = None,
    ) -> ComplexityAssessment:
        reasons: List[str] = []
        speakers = {str(t.get("speaker_id") or "").strip() for t in transcript if str(t.get("speaker_id") or "").strip()}
        if len(speakers) >= 3:
            reasons.append(f"multi_speaker ({len(speakers)} speakers)")

        full_text = " ".join(str(t.get("text") or "") for t in transcript)
        if _ALLERGY_RE.search(full_text):
            reasons.append("allergy_mentioned")
        if _PEDIATRIC_RE.search(full_text):
            reasons.append("pediatric_or_fraction_dose")
        if _SELF_CORRECTION_RE.search(full_text):
            reasons.append("self_correction_cue")

        if draft:
            rx_count = len(draft.get("rx_items") or [])
            if rx_count >= 2:
                reasons.append(f"polypharmacy ({rx_count} rx)")
            if any(isinstance(a, dict) and not a.get("negated", False) for a in (draft.get("allergies") or [])):
                if "active_allergy" not in reasons:
                    reasons.append("active_allergy")

        is_complex = len(reasons) > 0
        return ComplexityAssessment(
            level="complex" if is_complex else "routine",
            reasons=reasons,
            escalate_ai_judges=is_complex,
        )
