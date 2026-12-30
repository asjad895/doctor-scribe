"""Rule 65(10)(c) deterministic dispensing quantity calculator (FR-09).

Never imports backend.harness.*.
"""
from __future__ import annotations

import re
from typing import Optional

_SHORTHAND_DAILY = {
    "OD": 1,
    "ONCE DAILY": 1,
    "ONCE A DAY": 1,
    "DAILY": 1,
    "EVERY MORNING": 1,
    "SUBAH": 1,
    "BD": 2,
    "BID": 2,
    "TWICE DAILY": 2,
    "TWICE A DAY": 2,
    "SUBAH-SHAAM": 2,
    "TDS": 3,
    "TID": 3,
    "THRICE DAILY": 3,
    "THRICE A DAY": 3,
    "QID": 4,
    "FOUR TIMES A DAY": 4,
    "HS": 1,
    "AT NIGHT": 1,
    "BEDTIME": 1,
    "RAAT KO": 1,
    "STAT": 1,
    "SOS": 1,
}

_NUMERIC_PATTERN = re.compile(
    r"^\s*(\d+(?:\.\d+)?|1/2)\s*-\s*(\d+(?:\.\d+)?|1/2)\s*-\s*(\d+(?:\.\d+)?|1/2)(?:\s*-\s*(\d+(?:\.\d+)?|1/2))?\s*$"
)
_DURATION_PATTERN = re.compile(
    r"(\d+)\s*(day|days|din|d|week|weeks|hafte|hafta|wk|wks|month|months|mahina|mahine|mo)\b",
    re.IGNORECASE,
)
_HALF_PATTERN = re.compile(r"\b(half|1/2|0\.5|aadha|aadhi)\b|आधी|आधा", re.IGNORECASE)
_DOUBLE_PATTERN = re.compile(r"\b(2\s*(?:tabs?|tablets?|caps?|capsules?|goli)|two\s+(?:tablets?|capsules?)|do\s+goli)\b", re.IGNORECASE)
_HINDI_NUMS = {
    "ek": 1, "one": 1,
    "do": 2, "two": 2,
    "teen": 3, "tin": 3, "three": 3,
    "chaar": 4, "char": 4, "four": 4,
    "paanch": 5, "panch": 5, "five": 5,
    "chhe": 6, "che": 6, "six": 6,
    "saat": 7, "sat": 7, "seven": 7,
    "aath": 8, "ath": 8, "eight": 8,
    "nau": 9, "nine": 9,
    "das": 10, "ten": 10,
}


def _replace_number_words(text: str) -> str:
    tokens = text.lower().split()
    return " ".join(str(_HINDI_NUMS.get(t, t)) for t in tokens)


def _parse_part(part: str) -> float:
    return 0.5 if part == "1/2" else float(part)


def parse_doses_per_day(frequency: Optional[str]) -> Optional[float]:
    """Return doses per day from Indian OPD shorthand (e.g. '1-0-1', '1/2-0-1/2', 'BD', 'TDS')."""
    if not frequency:
        return None
    freq = frequency.strip().upper()
    if freq in _SHORTHAND_DAILY:
        return float(_SHORTHAND_DAILY[freq])
    match = _NUMERIC_PATTERN.match(freq)
    if match:
        return sum(_parse_part(g) for g in match.groups() if g is not None)
    return None


def parse_duration_days(duration: Optional[str]) -> Optional[int]:
    """Convert duration string (e.g. '3 days', 'paanch din', '1 week') to integer days."""
    if not duration:
        return None
    normalized = _replace_number_words(duration)
    match = _DURATION_PATTERN.search(normalized)
    if not match:
        return None
    value = int(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith(("w", "h")):
        return value * 7
    if unit.startswith(("mo", "ma")):
        return value * 30
    return value


def infer_unit_label(
    drug_name: Optional[str] = None,
    dose_hint: Optional[str] = None,
    default: str = "tablets",
) -> str:
    """Infer dispensing unit label from drug name or dosage hint."""
    text = f"{drug_name or ''} {dose_hint or ''}".lower()
    if any(k in text for k in ("drop", "drops", "syrup", "suspension", "solution", "elixir", "tonic")):
        return "bottle"
    if any(k in text for k in ("cream", "ointment", "gel", "lotion")):
        return "tube"
    if any(k in text for k in ("inhaler", "spray", "nasal spray")):
        return "unit"
    if any(k in text for k in ("cap", "capsule", "capsules", "rotacap")):
        return "capsules"
    return default


def parse_dose_multiplier(dose_hint: Optional[str]) -> float:
    """Return per-dose unit multiplier (e.g. 0.5 for 'half tablet', 2.0 for '2 tablets')."""
    if not dose_hint:
        return 1.0
    if _HALF_PATTERN.search(dose_hint):
        return 0.5
    if _DOUBLE_PATTERN.search(dose_hint):
        return 2.0
    return 1.0


def calculate_total_quantity(
    frequency: Optional[str],
    duration: Optional[str],
    *,
    unit_label: str = "units",
    dose_hint: Optional[str] = None,
) -> Optional[str]:
    """Compute Rule 65(10)(c) total quantity (e.g. '6 tablets'). Returns None if unclear."""
    per_day = parse_doses_per_day(frequency)
    days = parse_duration_days(duration)
    if per_day is None or days is None or per_day <= 0 or days <= 0:
        return None
    is_sos = (frequency or "").strip().upper() == "SOS"
    if unit_label in ("bottle", "tube", "unit"):
        return f"1 {unit_label} (PRN)" if is_sos else f"1 {unit_label}"
    multiplier = parse_dose_multiplier(dose_hint)
    total = per_day * multiplier * days
    qty_str = str(int(total)) if total.is_integer() else f"{total:.1f}"
    if is_sos:
        return f"{qty_str} {unit_label} (max/PRN)"
    return f"{qty_str} {unit_label}"
