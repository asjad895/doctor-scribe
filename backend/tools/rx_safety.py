"""Deterministic duplicate-salt and drug-allergy cross-reactivity checks.

Pure stdlib utility (zero external dependencies, never imports backend.harness.*).
Silent pass, verbose fail.
"""
from __future__ import annotations

import re
from typing import Dict, List, Set

_SPLIT_RE = re.compile(r"\s*(?:\+|/|&|,|\band\b)\s*", re.IGNORECASE)
_STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ug|g|gm|ml|l|iu|%|w/v|w/w|v/v|meq)\b",
    re.IGNORECASE,
)
_NOISE_WORDS = {
    "tablet",
    "tablets",
    "tab",
    "capsule",
    "capsules",
    "cap",
    "syrup",
    "suspension",
    "oral",
    "drops",
    "injection",
    "ip",
    "bp",
    "usp",
    "sr",
    "er",
    "xr",
    "dr",
    "dt",
}

# Compact high-confidence allergy class families (ordered tuples for deterministic alerts).
_ALLERGY_FAMILIES: Dict[str, tuple[str, ...]] = {
    "penicillin": (
        "penicillin",
        "amoxicillin",
        "amoxycillin",
        "ampicillin",
        "piperacillin",
        "cloxacillin",
        "flucloxacillin",
        "amoxyclav",
        "augmentin",
    ),
    "sulfa": (
        "sulfa",
        "sulfonamide",
        "sulfamethoxazole",
        "sulphamethoxazole",
        "sulfasalazine",
        "sulfadiazine",
        "cotrimoxazole",
        "bactrim",
        "septran",
    ),
    "nsaid": (
        "nsaid",
        "aspirin",
        "ibuprofen",
        "diclofenac",
        "naproxen",
        "aceclofenac",
        "mefenamic",
        "ketorolac",
        "piroxicam",
        "etoricoxib",
        "nimesulide",
    ),
    "cephalosporin": (
        "cephalosporin",
        "cefixime",
        "cefpodoxime",
        "cefuroxime",
        "ceftriaxone",
        "cephalexin",
        "cefadroxil",
    ),
    "macrolide": (
        "macrolide",
        "azithromycin",
        "clarithromycin",
        "erythromycin",
    ),
    "paracetamol": (
        "paracetamol",
        "acetaminophen",
    ),
}


def extract_salt_tokens(generic_name: str | None) -> List[str]:
    """Normalize a generic salt string (including combos) into unique uppercase salt tokens."""
    raw = str(generic_name or "").strip()
    if not raw:
        return []
    tokens: List[str] = []
    seen: Set[str] = set()
    for part in _SPLIT_RE.split(raw):
        cleaned = _STRENGTH_RE.sub("", part)
        cleaned = re.sub(r"[^a-zA-Z\s-]", " ", cleaned)
        words = [w for w in cleaned.lower().split() if w and w not in _NOISE_WORDS]
        salt = " ".join(words).strip().upper()
        if len(salt) >= 3 and salt not in seen:
            seen.add(salt)
            tokens.append(salt)
    return tokens


def find_duplicate_salts(rx_items: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Return duplicate generic salts shared by 2+ Rx items in the same prescription."""
    salt_map: Dict[str, List[int]] = {}
    for idx, item in enumerate(rx_items):
        for salt in extract_salt_tokens(str(item.get("generic_name") or "")):
            salt_map.setdefault(salt, []).append(idx)

    duplicates: List[Dict[str, object]] = []
    for salt, indices in salt_map.items():
        if len(indices) >= 2:
            drugs = [str(rx_items[i].get("drug_name") or "").strip() or f"Rx#{i + 1}" for i in indices]
            duplicates.append({"salt": salt, "indices": indices, "drugs": drugs})
    return duplicates


def find_allergy_conflicts(active_allergies: List[str], drug_text: str) -> List[str]:
    """Match active (non-negated) allergy strings against a drug's brand + generic text."""
    text = (drug_text or "").lower()
    if not text or not active_allergies:
        return []

    matches: List[str] = []
    seen: Set[str] = set()
    for allergy in active_allergies:
        a_norm = str(allergy or "").strip().lower()
        if len(a_norm) < 3:
            continue
        # Direct substring match
        if a_norm in text:
            if a_norm not in seen:
                seen.add(a_norm)
                matches.append(allergy)
            continue
        # Known class/family cross-reactivity check
        for family, members in _ALLERGY_FAMILIES.items():
            if family in a_norm or any(m in a_norm for m in members):
                hit = next((m for m in members if m in text), None)
                if hit and a_norm not in seen:
                    seen.add(a_norm)
                    matches.append(f"{allergy} (class match: {hit.upper()})")
                    break
    return matches
