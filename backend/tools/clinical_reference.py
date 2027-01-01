"""Read-only clinical reference lookups via openFDA Drug Labels and NRCeS BHTS (ABDM).

Never imports backend.harness.*. Bounded timeouts and concise output for LLM context.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import httpx

_OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"
_NRCES_BHTS_BASE = "https://www.nrces.in/bhts/api/v1/ts/fhir"

_FDA_CACHE: Dict[str, Dict[str, Any]] = {}
_ABDM_CACHE: Dict[str, Dict[str, Any]] = {}

# Indian generic names that use a different INN/USAN name on US FDA labels.
_INN_TO_USAN: Dict[str, str] = {
    "paracetamol": "acetaminophen",
    "salbutamol": "albuterol",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "frusemide": "furosemide",
    "lignocaine": "lidocaine",
    "pethidine": "meperidine",
}


def _clean_salt_query(generic_salt: str) -> str:
    """Strip strength numbers/units (e.g. 'PARACETAMOL 650 MG' -> 'paracetamol')."""
    base = re.split(r"\s+\d+|\s*\+", (generic_salt or "").strip(), maxsplit=1)[0].strip().lower()
    return _INN_TO_USAN.get(base, base)


def _snippet(items: Any, max_chars: int = 420) -> Optional[str]:
    if not items:
        return None
    text = " ".join(str(x).strip() for x in items if str(x).strip()) if isinstance(items, list) else str(items).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    return text[:max_chars] + ("..." if len(text) > max_chars else "")


def lookup_drug_safety_label(
    generic_salt: str,
    *,
    timeout: float = 5.0,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Query openFDA Drug Label API by generic salt for boxed warnings, contraindications & interactions."""
    query = _clean_salt_query(generic_salt)
    if not query:
        return {"found": False, "query": generic_salt, "error": "Empty generic salt"}
    if use_cache and query in _FDA_CACHE:
        return dict(_FDA_CACHE[query])

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(
                _OPENFDA_LABEL_URL,
                params={"search": f'openfda.generic_name:"{query}"', "limit": 1},
            )
            if resp.status_code == 404:
                result = {"found": False, "query": query, "source": "openfda"}
                if use_cache:
                    _FDA_CACHE[query] = dict(result)
                return result
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        return {"found": False, "query": query, "source": "openfda", "error": str(exc)}

    results = payload.get("results") or []
    if not results:
        result = {"found": False, "query": query, "source": "openfda"}
        if use_cache:
            _FDA_CACHE[query] = dict(result)
        return result

    row = results[0]
    openfda = row.get("openfda") or {}
    result = {
        "found": True,
        "source": "openfda",
        "query": query,
        "generic_name": (openfda.get("generic_name") or [query])[0],
        "boxed_warning": _snippet(row.get("boxed_warning")),
        "contraindications": _snippet(row.get("contraindications")),
        "drug_interactions": _snippet(row.get("drug_interactions")),
        "warnings": _snippet(row.get("warnings_and_cautions") or row.get("warnings")),
    }
    if use_cache:
        _FDA_CACHE[query] = dict(result)
    return result


def check_rx_openfda_safety(
    rx_items: List[Dict[str, Any]],
    *,
    timeout: float = 3.5,
) -> List[Dict[str, Any]]:
    """Enrich Rx items with advisory openFDA boxed warnings & pairwise drug-drug interactions.

    Never mutates drug names/doses and never raises on network errors.
    """
    if not rx_items:
        return []

    findings: List[Dict[str, Any]] = []
    salts: List[str] = []
    labels: Dict[str, Dict[str, Any]] = {}

    for item in rx_items:
        salt = _clean_salt_query(str(item.get("generic_name") or item.get("drug_name") or ""))
        salts.append(salt)
        if salt and salt not in labels:
            labels[salt] = lookup_drug_safety_label(salt, timeout=timeout)

    for idx, item in enumerate(rx_items):
        salt = salts[idx]
        if not salt:
            continue
        label = labels.get(salt) or {}
        if not label.get("found"):
            continue

        if label.get("boxed_warning"):
            note = f"openFDA Boxed Warning ({salt.upper()}): {label['boxed_warning']}"
            item["safety_note"] = note
            findings.append(
                {
                    "rule": "openfda_safety_label",
                    "field": "rx_items",
                    "severity": "advisory",
                    "reason": note,
                }
            )

        interactions_text = str(label.get("drug_interactions") or "").lower()
        if interactions_text:
            for other_idx, other_salt in enumerate(salts):
                if other_idx == idx or not other_salt or other_salt == salt:
                    continue
                if re.search(rf"\b{re.escape(other_salt)}\b", interactions_text):
                    msg = (
                        f"openFDA interaction note: {salt.upper()} label mentions "
                        f"{other_salt.upper()} — verify before signing."
                    )
                    existing = item.get("verify_reason")
                    item["verify_reason"] = f"{existing}; {msg}" if existing else msg
                    item["needs_verify"] = True
                    findings.append(
                        {
                            "rule": "openfda_interaction",
                            "field": "rx_items",
                            "severity": "advisory",
                            "reason": msg,
                        }
                    )

    return findings


def lookup_abdm_terminology(
    term: str,
    *,
    count: int = 5,
    timeout: float = 5.0,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Query NRCeS BHTS (ABDM Snowstorm FHIR R4) ValueSet/$expand for Indian SNOMED CT / clinical concepts."""
    cleaned = (term or "").strip()
    if not cleaned:
        return {"found": False, "query": term, "source": "nrces_bhts", "matches": []}
    cache_key = f"{cleaned.lower()}:{max(1, min(15, int(count)))}"
    if use_cache and cache_key in _ABDM_CACHE:
        return dict(_ABDM_CACHE[cache_key])

    url = f"{_NRCES_BHTS_BASE}/ValueSet/$expand"
    params = {
        "url": "http://snomed.info/sct?fhir_vs",
        "filter": cleaned,
        "count": max(1, min(15, int(count))),
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, params=params, headers={"Accept": "application/fhir+json"})
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        return {"found": False, "query": cleaned, "source": "nrces_bhts", "matches": [], "error": str(exc)}

    contains: List[Dict[str, Any]] = ((payload.get("expansion") or {}).get("contains")) or []
    matches = [
        {
            "code": str(item.get("code") or ""),
            "display": str(item.get("display") or ""),
            "system": str(item.get("system") or "http://snomed.info/sct"),
        }
        for item in contains
        if item.get("code") or item.get("display")
    ]
    result = {
        "found": bool(matches),
        "source": "nrces_bhts",
        "query": cleaned,
        "matches": matches,
    }
    if use_cache:
        _ABDM_CACHE[cache_key] = dict(result)
    return result
