"""Patient Portal helpers: HMAC-signed expiring magic-link tokens + Grade-6 plain-language summaries.

Pure module (never imports `backend.harness.*`). All patient-facing outputs MUST come
exclusively from `doctor_approved == true` drafts enforced by the API/PEP layer.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple

_logger = logging.getLogger("doctor_scribe.patient_portal")
_PROCESS_FALLBACK_SECRET = secrets.token_urlsafe(32)
_REVOKED_JTIS: set[str] = set()
_WARNED_SECRET_FALLBACK = False


def _get_signing_secret() -> bytes:
    global _WARNED_SECRET_FALLBACK
    dedicated = (os.getenv("PORTAL_TOKEN_SECRET") or "").strip()
    if dedicated:
        return dedicated.encode("utf-8")
    if not _WARNED_SECRET_FALLBACK:
        _WARNED_SECRET_FALLBACK = True
        _logger.warning(
            "PORTAL_TOKEN_SECRET is unset; falling back to secondary/process secret. "
            "Set a dedicated PORTAL_TOKEN_SECRET in production to avoid key reuse."
        )
    raw = os.getenv("DOCTOR_SCRIBE_API_KEY") or _PROCESS_FALLBACK_SECRET
    return raw.encode("utf-8")


def revoke_portal_token_id(jti: str) -> None:
    """Revoke a portal token by its `jti` claim so forwarded links stop working immediately."""
    cleaned = (jti or "").strip()
    if cleaned:
        _REVOKED_JTIS.add(cleaned)


def is_portal_token_revoked(jti: str) -> bool:
    return (jti or "").strip() in _REVOKED_JTIS


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def issue_portal_token(
    *,
    patient_id: str,
    session_id: str,
    ttl_seconds: int = 30 * 24 * 3600,
) -> Tuple[str, int]:
    """Return `(signed_token, expires_at_unix)` with unique `jti` for instant revocation."""
    exp = int(time.time()) + max(60, int(ttl_seconds))
    jti = secrets.token_urlsafe(12)
    payload = json.dumps(
        {"p": patient_id, "s": session_id, "exp": exp, "jti": jti},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    body = _b64url_encode(payload)
    sig = hmac.new(_get_signing_secret(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}", exp


def verify_portal_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify HMAC signature, expiration, and revocation (`jti`)."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    body, sig_part = parts
    expected_sig = _b64url_encode(
        hmac.new(_get_signing_secret(), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_part, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    exp = int(payload.get("exp") or 0)
    if exp <= int(time.time()):
        return None
    jti = str(payload.get("jti") or "").strip()
    if jti and is_portal_token_revoked(jti):
        return None
    pid = str(payload.get("p") or "").strip()
    sid = str(payload.get("s") or "").strip()
    if not pid:
        return None
    return {"patient_id": pid, "session_id": sid, "exp": exp, "jti": jti}


def _parse_schedule(freq: str) -> Dict[str, Any]:
    """Convert `1-0-1`, `OD`, `BD`, `TDS`, `SOS` into visual morning/afternoon/night slots."""
    raw = (freq or "").strip().upper()
    parts = raw.replace("–", "-").split("-")
    if len(parts) == 3 and all(p.strip().replace("/", "").isdigit() for p in parts):
        m, a, n = (p.strip() not in ("", "0") for p in parts)
        return {"morning": m, "afternoon": a, "night": n, "as_needed": False}
    if "TDS" in raw or "TID" in raw:
        return {"morning": True, "afternoon": True, "night": True, "as_needed": False}
    if "BD" in raw or "BID" in raw:
        return {"morning": True, "afternoon": False, "night": True, "as_needed": False}
    if "OD" in raw or "QD" in raw:
        return {"morning": True, "afternoon": False, "night": False, "as_needed": False}
    if "SOS" in raw or "PRN" in raw:
        return {"morning": False, "afternoon": False, "night": False, "as_needed": True}
    return {"morning": False, "afternoon": False, "night": False, "as_needed": False}


def _slot_label(sched: Dict[str, Any], lang: str) -> str:
    if sched.get("as_needed"):
        return {"en": "Only if needed", "hinglish": "Sirf zaroorat par", "hi": "केवल ज़रूरत पड़ने पर"}.get(lang, "Only if needed")
    slots: List[str] = []
    if sched.get("morning"):
        slots.append({"en": "Morning", "hinglish": "Subah", "hi": "सुबह"}.get(lang, "Morning"))
    if sched.get("afternoon"):
        slots.append({"en": "Afternoon", "hinglish": "Dopahar", "hi": "दोपहर"}.get(lang, "Afternoon"))
    if sched.get("night"):
        slots.append({"en": "Night", "hinglish": "Raat", "hi": "रात"}.get(lang, "Night"))
    return " · ".join(slots) if slots else "—"


def _timing_label(timing: str, lang: str) -> str:
    t = (timing or "").strip().lower()
    if "before" in t or "empty" in t or "ac" == t:
        return {"en": "Before food", "hinglish": "Khaane se pehle", "hi": "खाने से पहले"}.get(lang, "Before food")
    if "after" in t or "pc" == t:
        return {"en": "After food", "hinglish": "Khaane ke baad", "hi": "खाने के बाद"}.get(lang, "After food")
    return timing.replace("_", " ").strip() or "—"


def build_grade6_patient_summary(
    draft: Dict[str, Any],
    *,
    lang: str = "hinglish",
    portal_url: str = "",
) -> Dict[str, Any]:
    """Build a plain-language Grade-6 visit summary from an approved EncounterDraft."""
    lang_key = lang if lang in ("en", "hinglish", "hi") else "hinglish"
    p_info = draft.get("patient_info") or {}
    name = str(p_info.get("name") or "").strip() or (
        {"en": "there", "hinglish": "ji", "hi": "जी"}[lang_key]
    )

    medicines: List[Dict[str, Any]] = []
    for item in draft.get("rx_items") or []:
        if not isinstance(item, dict):
            continue
        sched = _parse_schedule(str(item.get("frequency") or ""))
        medicines.append(
            {
                "drug_name": str(item.get("drug_name") or "").strip(),
                "generic_name": str(item.get("generic_name") or "").strip(),
                "strength": str(item.get("strength") or "").strip(),
                "duration": str(item.get("duration") or "").strip(),
                "total_quantity": str(item.get("total_quantity") or "").strip(),
                "notes": str(item.get("notes") or "").strip(),
                "schedule": sched,
                "schedule_label": _slot_label(sched, lang_key),
                "timing_label": _timing_label(str(item.get("timing") or ""), lang_key),
            }
        )

    advice = [str(a).strip() for a in (draft.get("advice") or []) if str(a).strip()]
    follow_up = str(draft.get("follow_up") or "").strip()
    red_flags = [str(r).strip() for r in (draft.get("red_flags") or []) if str(r).strip()]

    greeting = {
        "en": f"Hello {name}, here is your prescription summary:",
        "hinglish": f"Namaste {name}, aapke parchi ka simple summary:",
        "hi": f"नमस्ते {name}, आपके पर्चे का सरल सारांश:",
    }[lang_key]

    lines = [greeting]
    if medicines:
        for idx, med in enumerate(medicines, start=1):
            label = med["drug_name"] or med["generic_name"]
            dur = f" ({med['duration']})" if med["duration"] else ""
            lines.append(f"{idx}. {label} — {med['schedule_label']}, {med['timing_label']}{dur}")
    if advice:
        adv_head = {"en": "Care tips", "hinglish": "Salah", "hi": "सलाह"}[lang_key]
        lines.append(f"{adv_head}: {'; '.join(advice)}")
    if follow_up:
        fu_head = {"en": "Next visit", "hinglish": "Follow-up", "hi": "अगली भेंट"}[lang_key]
        lines.append(f"{fu_head}: {follow_up}")
    if red_flags:
        rf_head = {"en": "Urgent warning signs", "hinglish": "Turant dikhayein agar", "hi": "तुरंत दिखाएँ यदि"}[lang_key]
        lines.append(f"{rf_head}: {'; '.join(red_flags)}")
    if portal_url:
        link_head = {"en": "Open full visit card", "hinglish": "Poora parcha dekhein", "hi": "पूरा पर्चा देखें"}[lang_key]
        lines.append(f"{link_head}: {portal_url}")

    return {
        "lang": lang_key,
        "greeting": greeting,
        "medicines": medicines,
        "advice": advice,
        "follow_up": follow_up,
        "red_flags": red_flags,
        "summary_text": "\n".join(lines),
    }


_EMERGENCY_PATTERNS = (
    "chest pain",
    "seene mein dard",
    "chhati mein dard",
    "breathing",
    "saans",
    "breathless",
    "faint",
    "behosh",
    "unconscious",
    "severe bleeding",
    "seizure",
    "stroke",
    "suicid",
)


def detect_patient_red_flag(question: str) -> Optional[str]:
    """Return matched emergency keyword if a patient message warrants urgent escalation."""
    q = (question or "").strip().lower()
    if not q:
        return None
    for kw in _EMERGENCY_PATTERNS:
        if kw in q:
            return kw
    return None


def build_patient_chat_fallback(
    question: str,
    draft: Dict[str, Any],
    *,
    lang: str = "hinglish",
    doctor_name: str = "your doctor",
) -> str:
    """Deterministic safe grounded answer when answering strictly from an approved visit."""
    summary = build_grade6_patient_summary(draft, lang=lang)
    q = (question or "").strip().lower()
    # Check if patient asked about a specific medicine from this visit
    for med in summary["medicines"]:
        name = (med["drug_name"] or med["generic_name"]).lower()
        gen = med["generic_name"].lower()
        if (name and name.split()[0] in q) or (gen and gen.split()[0] in q):
            dur = f" for {med['duration']}" if med["duration"] else ""
            note = f" Note: {med['notes']}" if med["notes"] else ""
            return (
                f"From your approved prescription: {med['drug_name'] or med['generic_name']} "
                f"({med['schedule_label']}, {med['timing_label']}{dur}).{note} "
                f"Do not change the dose without asking {doctor_name}."
            )
    if any(w in q for w in ("follow", "next", "kab", "visit", "revisit")):
        fu = summary["follow_up"] or "Not specified — please check with the clinic."
        return f"Follow-up from your approved prescription: {fu}."
    if any(w in q for w in ("advice", "food", "eat", "diet", "khana", "khaana", "salah")):
        adv = "; ".join(summary["advice"]) or "No specific diet notes recorded."
        return f"Care advice from {doctor_name}: {adv}."
    return (
        f"I can only explain what is in your approved prescription from {doctor_name}. "
        f"For new symptoms, dose changes, or other medicines, please contact the clinic."
    )
