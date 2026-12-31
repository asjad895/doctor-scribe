"""Verbatim source_quote & English/Hinglish negation/allergy checks.

Silent pass, verbose fail. Never imports backend.harness.*.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

_NEGATION_RE = re.compile(
    r"(?:\b(?:no|denies|denied|not|never|without|nahi|nahin|na|mat\s+dena|koi\s+nahi)\b"
    r"|नहीं|नही|मत\s*देना|कोई\s+\S+\s+नहीं|बिना)",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def verify_source_quote(source_quote: Optional[str], raw_transcript: str) -> Optional[str]:
    """Return None on pass, or a concise reason string on failure."""
    quote = _normalize(source_quote or "")
    if not quote:
        return "Missing source_quote for clinical verification"
    if quote not in _normalize(raw_transcript):
        return f"Ungrounded source_quote not found verbatim in transcript: '{source_quote}'"
    return None


def detect_negation(text: Optional[str]) -> bool:
    """Return True if English or Hinglish negation markers appear in the snippet."""
    if not text:
        return False
    return bool(_NEGATION_RE.search(text))


def check_allergy_negation_flip(allergy: Dict[str, object]) -> Optional[str]:
    """Flag potential negation flip if an allergy says negated=False but quote contains negation."""
    quote = str(allergy.get("source_quote") or "")
    is_negated = bool(allergy.get("negated", False))
    if not is_negated and detect_negation(quote):
        return f"Possible negation flip in allergy '{allergy.get('substance')}' — quote has negation marker"
    return None


def check_rx_speaker_attribution(
    rx_item: Dict[str, object],
    speaker_roles: Dict[str, str],
) -> Optional[str]:
    """Ensure only doctor-attributed turns populate prescriptions (>2 speaker safety)."""
    speaker_id = str(rx_item.get("speaker_id") or "").strip()
    if not speaker_id:
        return "Missing speaker_id on prescription item"
    role = (speaker_roles.get(speaker_id) or "unknown").lower()
    if role != "doctor":
        return f"Prescription attributed to non-doctor speaker ({speaker_id}:{role}) — verify"
    return None


def verify_quote_speaker_turn(
    source_quote: Optional[str],
    speaker_id: Optional[str],
    transcript: List[Dict[str, object]],
    speaker_roles: Dict[str, str],
) -> Optional[str]:
    """Flag if an Rx source_quote only appears in non-doctor turns despite doctor speaker_id."""
    quote = _normalize(source_quote or "")
    if not quote or not transcript:
        return None

    matching_turns = [t for t in transcript if quote in _normalize(str(t.get("text") or ""))]
    if not matching_turns:
        return None

    claimed = str(speaker_id or "").strip()
    for turn in matching_turns:
        t_spk = str(turn.get("speaker_id") or "").strip()
        t_role = (speaker_roles.get(t_spk) or str(turn.get("role") or "unknown")).lower()
        if t_spk == claimed or t_role == "doctor":
            return None

    first_spk = str(matching_turns[0].get("speaker_id") or "unknown").strip()
    first_role = (speaker_roles.get(first_spk) or str(matching_turns[0].get("role") or "unknown")).lower()
    return f"Quote appears under non-doctor speaker turn ({first_spk}:{first_role}) while attributed to {claimed or 'unknown'} — verify"
