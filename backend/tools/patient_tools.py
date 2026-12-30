"""Pure read-only patient record query utilities (never imports backend.harness.*)."""
from __future__ import annotations

from typing import Any, Dict, List


def _summarize_visit(visit: Dict[str, Any]) -> Dict[str, Any]:
    d = visit.get("draft") or {}
    vitals = d.get("vitals") or {}
    return {
        "session_id": visit.get("session_id"),
        "date": str(visit.get("created_at") or "")[:10],
        "complaints": [
            f"{c.get('symptom')} ({c.get('duration') or '—'})"
            for c in (d.get("chief_complaints") or [])
            if isinstance(c, dict)
        ],
        "vitals": {
            k: vitals[k]
            for k in ("bp_systolic", "bp_diastolic", "pulse", "temp", "spo2")
            if vitals.get(k) is not None
        },
        "allergies": [
            {
                "substance": a.get("substance"),
                "negated": bool(a.get("negated")),
                "source_quote": a.get("source_quote"),
            }
            for a in (d.get("allergies") or [])
            if isinstance(a, dict)
        ],
        "provisional_diagnosis": list(d.get("provisional_diagnosis") or []),
        "rx_items": [
            {
                "drug_name": r.get("drug_name"),
                "generic_name": r.get("generic_name"),
                "strength": r.get("strength"),
                "frequency": r.get("frequency"),
                "duration": r.get("duration"),
            }
            for r in (d.get("rx_items") or [])
            if isinstance(r, dict)
        ],
        "advice": list(d.get("advice") or []),
        "follow_up": d.get("follow_up"),
        "red_flags": list(d.get("red_flags") or []),
    }


def search_visits_records(
    visits: List[Dict[str, Any]],
    query: str = "",
    *,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Search approved visits by keyword (drug, symptom, diagnosis, date) or return latest."""
    q = query.strip().lower()
    summaries = [_summarize_visit(v) for v in visits]
    if not q:
        return summaries[:limit]
    terms = [t for t in q.split() if len(t) >= 2]
    matched: List[Dict[str, Any]] = []
    for item in summaries:
        blob = " ".join(
            [
                str(item.get("date") or ""),
                " ".join(item.get("complaints") or []),
                " ".join(item.get("provisional_diagnosis") or []),
                " ".join(f"{r.get('drug_name') or ''} {r.get('generic_name') or ''}" for r in item.get("rx_items") or []),
                " ".join(item.get("advice") or []),
                " ".join(item.get("red_flags") or []),
            ]
        ).lower()
        if any(term in blob for term in terms):
            matched.append(item)
    return (matched or summaries)[:limit]


def extract_vitals_and_allergies(visits: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a longitudinal timeline of vitals and confirmed/denied allergies."""
    vitals_timeline: List[Dict[str, Any]] = []
    allergies: List[Dict[str, Any]] = []
    for v in visits:
        s = _summarize_visit(v)
        if s["vitals"]:
            vitals_timeline.append({"date": s["date"], "session_id": s["session_id"], **s["vitals"]})
        for a in s["allergies"]:
            allergies.append({"date": s["date"], **a})
    return {
        "total_approved_visits": len(visits),
        "vitals_timeline": vitals_timeline,
        "allergies": allergies,
    }
