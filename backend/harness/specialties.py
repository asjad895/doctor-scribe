"""Pluggable Specialty Packs for hospital/specialist customization.

Each SpecialtyPack bundles:
- `prompt_context`: injected into `<specialty_context>` in the user message (keeps system prompt static).
- `extra_rules`: deterministic `EvidenceRule` plugins appended to `EvidenceLedger` at validation time.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from backend.harness.contracts import EvidenceRule

_AGE_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(y|yr|yrs|year|years|m|mo|month|months|d|day|days)?", re.IGNORECASE)


class PediatricSafetyRule:
    """Deterministic pediatric checks: weight presence & adult-strength tablet verify tag."""

    name = "pediatric_safety"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        p_info = draft.get("patient_info") or {}
        rx_items = draft.get("rx_items") or []
        if not rx_items:
            return findings

        if not p_info.get("weight_kg"):
            missing = list(draft.get("missing_basics") or [])
            if "Weight (kg)" not in missing:
                missing.append("Weight (kg)")
                draft["missing_basics"] = missing
            findings.append({"rule": self.name, "field": "patient_info.weight_kg", "reason": "Pediatric weight_kg missing for dose verification."})

        age_str = str(p_info.get("age") or "").strip()
        is_child = False
        m = _AGE_NUM_RE.search(age_str)
        if m:
            val = float(m.group(1))
            unit = (m.group(2) or "y").lower()
            if unit.startswith(("m", "d")) or val < 12:
                is_child = True

        if is_child:
            for item in rx_items:
                strength = str(item.get("strength") or "").lower()
                if any(s in strength for s in ("500 mg", "650 mg", "1000 mg")):
                    item["needs_verify"] = True
                    reason = f"Pediatric patient ({age_str}): verify adult-strength {item.get('drug_name')} ({item.get('strength')})."
                    if not item.get("verify_reason"):
                        item["verify_reason"] = reason
                    findings.append({"rule": self.name, "field": "rx_items.strength", "reason": reason})
        return findings


class CardiologySafetyRule:
    """Deterministic cardiology checks: BP/Pulse completeness & hypertensive crisis alert."""

    name = "cardiology_safety"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        vitals = draft.get("vitals") or {}
        missing = list(draft.get("missing_basics") or [])
        for key, label in (("bp_systolic", "BP"), ("pulse", "Pulse")):
            if not vitals.get(key) and label not in missing:
                missing.append(label)
        draft["missing_basics"] = missing

        sbp = vitals.get("bp_systolic")
        dbp = vitals.get("bp_diastolic")
        if (isinstance(sbp, int) and sbp >= 160) or (isinstance(dbp, int) and dbp >= 100):
            red_flags = list(draft.get("red_flags") or [])
            flag = f"Elevated BP ({sbp or '?'}/{dbp or '?'} mmHg) — evaluate urgent control / red-flag symptoms."
            if flag not in red_flags:
                red_flags.append(flag)
                draft["red_flags"] = red_flags
        return findings


class ObgynSafetyRule:
    """Deterministic OB/GYN check: flag common pregnancy-sensitive drugs for verification."""

    name = "obgyn_safety"
    _SENSITIVE_KEYWORDS = ("valproate", "isotretinoin", "warfarin", "methotrexate", "atorvastatin", "losartan", "telmisartan")

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        for item in draft.get("rx_items") or []:
            text = f"{item.get('drug_name') or ''} {item.get('generic_name') or ''}".lower()
            if any(k in text for k in self._SENSITIVE_KEYWORDS):
                item["needs_verify"] = True
                reason = f"OB/GYN safety: verify pregnancy/lactation compatibility for {item.get('drug_name')}."
                item["verify_reason"] = f"{item.get('verify_reason')}; {reason}" if item.get("verify_reason") else reason
                findings.append({"rule": self.name, "field": "rx_items.drug_name", "reason": reason})
        return findings


@dataclass(frozen=True)
class SpecialtyPack:
    id: str
    label: str
    prompt_context: str = ""
    extra_rules: List[EvidenceRule] = field(default_factory=list)


SPECIALTY_PACKS: Dict[str, SpecialtyPack] = {
    "general_practice": SpecialtyPack(
        id="general_practice",
        label="General Practice",
        prompt_context="",
        extra_rules=[],
    ),
    "pediatrics": SpecialtyPack(
        id="pediatrics",
        label="Pediatrics",
        prompt_context=(
            "Pediatric OPD: Always extract patient age and weight_kg if mentioned. "
            "Prefer weight-appropriate dosing notes (syrup/drops ml or half-tablet) and flag adult-strength tablets for verification."
        ),
        extra_rules=[PediatricSafetyRule()],
    ),
    "cardiology": SpecialtyPack(
        id="cardiology",
        label="Cardiology",
        prompt_context=(
            "Cardiology OPD: Prioritize BP, Pulse, SpO2, chest pain/dyspnea/edema symptoms, "
            "and anticoagulant/antihypertensive/statin continuity."
        ),
        extra_rules=[CardiologySafetyRule()],
    ),
    "obgyn": SpecialtyPack(
        id="obgyn",
        label="OB/GYN",
        prompt_context=(
            "OB/GYN OPD: Capture gestational age/trimester or LMP if mentioned, "
            "and flag any pregnancy/lactation-sensitive medications for verification."
        ),
        extra_rules=[ObgynSafetyRule()],
    ),
}


def get_specialty_pack(specialty_id: str | None) -> SpecialtyPack:
    key = str(specialty_id or "general_practice").strip().lower()
    return SPECIALTY_PACKS.get(key, SPECIALTY_PACKS["general_practice"])


def list_specialties() -> List[Dict[str, str]]:
    return [{"id": p.id, "label": p.label} for p in SPECIALTY_PACKS.values()]
