"""Deterministic LOINC & UCUM lab-report normalizer (Mirobody pattern).

Never imports backend.harness.*.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_LOINC_TABLE: Dict[str, Dict[str, str]] = {
    "hemoglobin": {"loinc": "718-7", "standard_name": "Hemoglobin", "ucum_unit": "g/dL"},
    "hb": {"loinc": "718-7", "standard_name": "Hemoglobin", "ucum_unit": "g/dL"},
    "fasting blood sugar": {"loinc": "1558-6", "standard_name": "Fasting Glucose", "ucum_unit": "mg/dL"},
    "fbs": {"loinc": "1558-6", "standard_name": "Fasting Glucose", "ucum_unit": "mg/dL"},
    "blood glucose fasting": {"loinc": "1558-6", "standard_name": "Fasting Glucose", "ucum_unit": "mg/dL"},
    "hba1c": {"loinc": "4548-4", "standard_name": "Hemoglobin A1c", "ucum_unit": "%"},
    "total cholesterol": {"loinc": "2093-3", "standard_name": "Total Cholesterol", "ucum_unit": "mg/dL"},
    "creatinine": {"loinc": "2160-0", "standard_name": "Serum Creatinine", "ucum_unit": "mg/dL"},
    "serum creatinine": {"loinc": "2160-0", "standard_name": "Serum Creatinine", "ucum_unit": "mg/dL"},
    "tsh": {"loinc": "3016-3", "standard_name": "TSH", "ucum_unit": "mIU/L"},
    "platelets": {"loinc": "777-3", "standard_name": "Platelet Count", "ucum_unit": "10*3/uL"},
    "platelet count": {"loinc": "777-3", "standard_name": "Platelet Count", "ucum_unit": "10*3/uL"},
    "wbc": {"loinc": "6690-2", "standard_name": "WBC Count", "ucum_unit": "10*3/uL"},
}

_LINE_RE = re.compile(
    r"^\s*([A-Za-z0-9\s\-/]+?)\s*[:\-]\s*(\d+(?:\.\d+)?)\s*([A-Za-z%/^*0-9]+)?",
    re.MULTILINE,
)


def normalize_lab_indicator(name: str, value: Any, unit: Optional[str] = None) -> Dict[str, Any]:
    """Map an extracted lab reading to LOINC code & UCUM unit where known."""
    key = " ".join(str(name or "").strip().lower().split())
    hit = _LOINC_TABLE.get(key)
    if not hit:
        for term, entry in _LOINC_TABLE.items():
            if len(term) >= 3 and (term in key or key in term):
                hit = entry
                break
    return {
        "test_name": hit["standard_name"] if hit else str(name or "").strip(),
        "raw_name": str(name or "").strip(),
        "loinc_code": hit["loinc"] if hit else None,
        "value": value,
        "unit": hit["ucum_unit"] if hit else (str(unit or "").strip() or None),
        "raw_unit": str(unit or "").strip() or None,
    }


def parse_lab_report_text(raw_text: str) -> List[Dict[str, Any]]:
    """Deterministic parser for plain-text lab lines like 'HbA1c: 7.4 %'."""
    results: List[Dict[str, Any]] = []
    for match in _LINE_RE.finditer(raw_text or ""):
        name = match.group(1).strip()
        val_str = match.group(2)
        unit = (match.group(3) or "").strip() or None
        val: Any = float(val_str) if "." in val_str else int(val_str)
        results.append(normalize_lab_indicator(name, val, unit))
    return results
