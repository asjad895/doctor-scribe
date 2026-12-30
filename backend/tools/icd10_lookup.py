"""Deterministic ICD-10 clinical code lookup for Indian OPD diagnoses.

Never imports backend.harness.*.
"""
from __future__ import annotations

from typing import Dict, Optional

try:
    from rapidfuzz import fuzz, process  # type: ignore
except ImportError:  # pragma: no cover
    fuzz = None
    process = None

_ICD10_CATALOG: Dict[str, Dict[str, str]] = {
    "viral fever": {"code": "B34.9", "display": "Viral infection, unspecified"},
    "acute viral fever": {"code": "B34.9", "display": "Viral infection, unspecified"},
    "upper respiratory tract infection": {"code": "J06.9", "display": "Acute upper respiratory infection, unspecified"},
    "urti": {"code": "J06.9", "display": "Acute upper respiratory infection, unspecified"},
    "acute viral uri": {"code": "J06.9", "display": "Acute upper respiratory infection, unspecified"},
    "pharyngitis": {"code": "J02.9", "display": "Acute pharyngitis, unspecified"},
    "acute pharyngitis": {"code": "J02.9", "display": "Acute pharyngitis, unspecified"},
    "tonsillitis": {"code": "J03.90", "display": "Acute tonsillitis, unspecified"},
    "acute bronchitis": {"code": "J20.9", "display": "Acute bronchitis, unspecified"},
    "asthma": {"code": "J45.909", "display": "Unspecified asthma, uncomplicated"},
    "acute gastritis": {"code": "K29.00", "display": "Acute gastritis without bleeding"},
    "gastritis": {"code": "K29.70", "display": "Gastritis, unspecified, without bleeding"},
    "gerd": {"code": "K21.9", "display": "Gastro-esophageal reflux disease without esophagitis"},
    "acid peptic disease": {"code": "K29.70", "display": "Gastritis / acid peptic disease"},
    "acute gastroenteritis": {"code": "A09", "display": "Infectious gastroenteritis and colitis, unspecified"},
    "type 2 diabetes mellitus": {"code": "E11.9", "display": "Type 2 diabetes mellitus without complications"},
    "type 2 diabetes": {"code": "E11.9", "display": "Type 2 diabetes mellitus without complications"},
    "diabetes mellitus": {"code": "E11.9", "display": "Type 2 diabetes mellitus without complications"},
    "hypertension": {"code": "I10", "display": "Essential (primary) hypertension"},
    "essential hypertension": {"code": "I10", "display": "Essential (primary) hypertension"},
    "urinary tract infection": {"code": "N39.0", "display": "Urinary tract infection, site not specified"},
    "uti": {"code": "N39.0", "display": "Urinary tract infection, site not specified"},
    "migraine": {"code": "G43.909", "display": "Migraine, unspecified, not intractable"},
    "dengue": {"code": "A90", "display": "Dengue fever [classical dengue]"},
    "typhoid": {"code": "A01.00", "display": "Typhoid fever, unspecified"},
    "allergic rhinitis": {"code": "J30.9", "display": "Allergic rhinitis, unspecified"},
    "anemia": {"code": "D64.9", "display": "Anemia, unspecified"},
    "hypothyroidism": {"code": "E03.9", "display": "Hypothyroidism, unspecified"},
}


def lookup_icd10(diagnosis: str, *, min_score: int = 82) -> Optional[Dict[str, str]]:
    """Return {'code', 'display', 'matched_term'} for a diagnosis, or None."""
    key = " ".join(str(diagnosis or "").strip().lower().split())
    if not key:
        return None
    if key in _ICD10_CATALOG:
        return {**_ICD10_CATALOG[key], "matched_term": key}
    for term, entry in _ICD10_CATALOG.items():
        if len(term) >= 4 and (term in key or key in term):
            return {**entry, "matched_term": term}
    if process is not None and fuzz is not None:
        hit = process.extractOne(key, list(_ICD10_CATALOG.keys()), scorer=fuzz.token_sort_ratio)
        if hit and hit[1] >= min_score:
            return {**_ICD10_CATALOG[hit[0]], "matched_term": hit[0]}
    return None
