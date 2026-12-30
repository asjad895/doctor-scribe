"""Deterministic Indian drug brand -> ALL CAPS generic salt resolver (FR-08).

Uses junioralive/Indian-Medicine-Dataset CSV if provided, with a small built-in
seed map for zero-setup demos. Uses RapidFuzz when installed, else difflib.
Never imports backend.harness.*.
"""
from __future__ import annotations

import csv
import difflib
from pathlib import Path
from typing import Dict, Optional, Tuple

try:
    from rapidfuzz import fuzz, process  # type: ignore

    _HAS_RAPIDFUZZ = True
except ImportError:
    _HAS_RAPIDFUZZ = False

# Minimal seed catalog for offline/demo runs when the full CSV is not yet downloaded.
_SEED_BRAND_MAP: Dict[str, Tuple[str, str]] = {
    "dolo 650": ("PARACETAMOL", "650 mg"),
    "crocin 500": ("PARACETAMOL", "500 mg"),
    "calpol 500": ("PARACETAMOL", "500 mg"),
    "augmentin 625": ("AMOXICILLIN 500 MG + CLAVULANIC ACID 125 MG", "625 mg"),
    "pan d": ("PANTOPRAZOLE 40 MG + DOMPERIDONE 30 MG", "40/30 mg"),
    "pan-d": ("PANTOPRAZOLE 40 MG + DOMPERIDONE 30 MG", "40/30 mg"),
    "pantocid d": ("PANTOPRAZOLE 40 MG + DOMPERIDONE 30 MG", "40/30 mg"),
    "azee 500": ("AZITHROMYCIN", "500 mg"),
    "montair lc": ("MONTELUKAST 10 MG + LEVOCETIRIZINE 5 MG", "10/5 mg"),
    "cetirizine 10": ("CETIRIZINE", "10 mg"),
    "allegra 120": ("FEXOFENADINE", "120 mg"),
    "metformin 500": ("METFORMIN", "500 mg"),
    "telma 40": ("TELMISARTAN", "40 mg"),
    "saline nasal drops": ("SODIUM CHLORIDE (0.65% W/V)", ""),
}


class IndianDrugCatalog:
    """In-memory exact + fuzzy lookup mapping Indian brands to ALL CAPS generics."""

    def __init__(self, csv_path: Optional[Path | str] = None, *, min_score: float = 85.0) -> None:
        self._min_score = min_score
        self._brands: Dict[str, Tuple[str, str]] = dict(_SEED_BRAND_MAP)
        if csv_path:
            self.load_csv(csv_path)

    def load_csv(self, csv_path: Path | str) -> int:
        path = Path(csv_path)
        if not path.exists():
            return 0
        loaded = 0
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = (row.get("name") or row.get("brand_name") or "").strip().lower()
                salt = (
                    row.get("short_composition1")
                    or row.get("composition")
                    or row.get("generic_name")
                    or ""
                ).strip()
                salt2 = (row.get("short_composition2") or "").strip()
                if not name or not salt:
                    continue
                generic = f"{salt} + {salt2}".upper() if salt2 else salt.upper()
                self._brands[name] = (generic, "")
                loaded += 1
        return loaded

    def lookup(self, brand_name: str) -> Optional[Dict[str, object]]:
        """Return verified ALL CAPS generic info or None if below fuzzy threshold."""
        key = (brand_name or "").strip().lower()
        if not key:
            return None

        if key in self._brands:
            generic, strength = self._brands[key]
            return {"generic_name": generic, "strength": strength or None, "score": 100.0}

        choices = list(self._brands.keys())
        if _HAS_RAPIDFUZZ:
            hit = process.extractOne(key, choices, scorer=fuzz.WRatio)
            if hit and hit[1] >= self._min_score:
                generic, strength = self._brands[hit[0]]
                return {"generic_name": generic, "strength": strength or None, "score": round(float(hit[1]), 1)}
            return None

        matches = difflib.get_close_matches(key, choices, n=1, cutoff=self._min_score / 100.0)
        if matches:
            ratio = difflib.SequenceMatcher(None, key, matches[0]).ratio() * 100.0
            generic, strength = self._brands[matches[0]]
            return {"generic_name": generic, "strength": strength or None, "score": round(ratio, 1)}
        return None
