"""Deterministic clinical safety rules executed by EvidenceLedger (silent pass, verbose fail)."""
from __future__ import annotations

from typing import Any, Dict, List

from backend.tools.drug_lookup import IndianDrugCatalog
from backend.tools.quote_verify import (
    check_allergy_negation_flip,
    check_rx_speaker_attribution,
    verify_quote_speaker_turn,
    verify_source_quote,
)
from backend.tools.rule65_math import calculate_total_quantity, infer_unit_label
from backend.tools.rx_safety import find_allergy_conflicts, find_duplicate_salts


_HOME_CARE_TERMS = {"warm fluids", "rest", "plenty of fluids", "steam", "salt water gargle", "hydration"}


class DrugAndRule65Rule:
    """Enforces FR-08 (ALL CAPS generic salt) and FR-09 (Rule 65 total quantity)."""

    name = "drug_and_rule65"

    def __init__(self, catalog: IndianDrugCatalog) -> None:
        self._catalog = catalog

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        advice: List[str] = list(draft.get("advice") or [])
        kept_rx: List[Dict[str, Any]] = []
        for item in draft.get("rx_items") or []:
            brand = str(item.get("drug_name") or "").strip()
            # Move non-drug home-care advice out of Rx table deterministically.
            if brand.lower() in _HOME_CARE_TERMS:
                if brand not in advice:
                    advice.append(brand)
                continue
            hit = self._catalog.lookup(brand)
            if hit:
                # Always overwrite LLM generic name with verified ALL CAPS salt.
                item["generic_name"] = hit["generic_name"]
                if not item.get("strength") and hit.get("strength"):
                    item["strength"] = hit["strength"]
            else:
                item["needs_verify"] = True
                reason = f"Brand '{brand}' not verified in drug catalog"
                item["verify_reason"] = (
                    f"{item.get('verify_reason')}; {reason}" if item.get("verify_reason") else reason
                )
                findings.append({"rule": self.name, "field": "drug_name", "reason": reason})

            dose_hint = f"{item.get('notes') or ''} {item.get('source_quote') or ''}".strip()
            unit_label = infer_unit_label(brand, dose_hint)
            qty = calculate_total_quantity(
                item.get("frequency"),
                item.get("duration"),
                unit_label=unit_label,
                dose_hint=dose_hint,
            )
            if qty:
                item["total_quantity"] = qty
            kept_rx.append(item)
        draft["rx_items"] = kept_rx
        draft["advice"] = advice
        return findings


class GroundingAndNegationRule:
    """Checks verbatim source_quote, allergy negation flips & >2 speaker attribution."""

    name = "grounding_and_negation"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        speaker_roles = draft.get("speaker_roles") or {}

        normalized_allergies: List[Dict[str, Any]] = []
        for allergy in draft.get("allergies") or []:
            if isinstance(allergy, str):
                allergy = {"substance": allergy, "source_quote": "", "negated": False, "needs_verify": True}
            elif not isinstance(allergy, dict):
                continue
            normalized_allergies.append(allergy)
            q_err = verify_source_quote(allergy.get("source_quote"), raw_transcript_text)
            if q_err:
                findings.append({"rule": self.name, "field": "allergies", "reason": q_err})
            n_err = check_allergy_negation_flip(allergy)
            if n_err:
                allergy["needs_verify"] = True
                findings.append({"rule": self.name, "field": "allergies", "reason": n_err})
        draft["allergies"] = normalized_allergies

        for item in draft.get("rx_items") or []:
            issues: List[str] = []
            q_err = verify_source_quote(item.get("source_quote"), raw_transcript_text)
            if q_err:
                issues.append(q_err)
            s_err = check_rx_speaker_attribution(item, speaker_roles)
            if s_err:
                issues.append(s_err)
            t_err = verify_quote_speaker_turn(
                item.get("source_quote"),
                item.get("speaker_id"),
                draft.get("transcript") or [],
                speaker_roles,
            )
            if t_err:
                issues.append(t_err)
            if issues:
                item["needs_verify"] = True
                existing = item.get("verify_reason")
                joined = "; ".join(issues)
                item["verify_reason"] = f"{existing}; {joined}" if existing else joined
                for msg in issues:
                    findings.append({"rule": self.name, "field": "rx_items", "reason": msg})
        return findings


class PriorAllergyConflictRule:
    """Cross-checks today's draft against prior approved active allergies (HITL safety gate)."""

    name = "prior_allergy_conflict"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        prior_ctx = draft.get("prior_context") or {}
        known_allergies = [
            str(a).strip() for a in (prior_ctx.get("known_allergies") or []) if str(a).strip()
        ]
        if not known_allergies:
            return []

        findings: List[Dict[str, Any]] = []
        known_lower = [a.lower() for a in known_allergies]

        # 1. Flag contradiction if today's consult negated an allergy that was active in prior approved visits.
        for allergy in draft.get("allergies") or []:
            if not isinstance(allergy, dict) or not allergy.get("negated", False):
                continue
            sub = str(allergy.get("substance") or "").strip().lower()
            if sub in {"drug", "all", "any", "medication", "medicine"} or any(
                k in sub or sub in k for k in known_lower if sub
            ):
                allergy["needs_verify"] = True
                reason = (
                    f"Prior approved record lists active allergy ({', '.join(known_allergies)}), "
                    "but today's consult negated allergies — confirm with patient."
                )
                findings.append({"rule": self.name, "field": "allergies", "reason": reason})

        # 2. Flag any Rx item matching a known prior active allergy.
        for item in draft.get("rx_items") or []:
            drug_text = f"{item.get('drug_name') or ''} {item.get('generic_name') or ''}".lower()
            matched = [a for a in known_allergies if a.lower() in drug_text]
            if matched:
                item["needs_verify"] = True
                reason = f"Matches prior recorded allergy ({', '.join(matched)}) — verify before sign-off"
                existing = item.get("verify_reason")
                item["verify_reason"] = f"{existing}; {reason}" if existing else reason
                findings.append({"rule": self.name, "field": "rx_items", "reason": reason})

        return findings


class NonSaMDDiagnosisRule:
    """Non-SaMD boundary (local-ambient-scribe pattern): diagnoses must trace to doctor speech."""

    name = "non_samd_diagnosis"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        diagnoses = [str(dx).strip() for dx in (draft.get("provisional_diagnosis") or []) if str(dx).strip()]
        if not diagnoses:
            return []

        roles = draft.get("speaker_roles") or {}
        turns = draft.get("transcript") or []
        doctor_turns = [
            str(t.get("text") or "")
            for t in turns
            if str(roles.get(str(t.get("speaker_id") or "")) or t.get("role") or "").lower() == "doctor"
        ]
        search_corpus = (" ".join(doctor_turns) if doctor_turns else raw_transcript_text).lower()

        findings: List[Dict[str, Any]] = []
        for dx in diagnoses:
            tokens = [tok for tok in dx.lower().replace("/", " ").split() if len(tok) >= 4]
            if tokens and not any(tok in search_corpus for tok in tokens):
                findings.append(
                    {
                        "rule": self.name,
                        "field": "provisional_diagnosis",
                        "reason": f"Diagnosis '{dx}' was not explicitly stated by the doctor — confirm before sign-off.",
                    }
                )
        return findings


class DrugConflictSafetyRule:
    """Flags current-visit allergy cross-reactivity and duplicate generic salts (silent pass)."""

    name = "drug_conflict_safety"

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        rx_items = draft.get("rx_items") or []
        if not rx_items:
            return []

        findings: List[Dict[str, Any]] = []

        # 1. Active (non-negated) allergies from today's consult vs prescribed drugs.
        active_allergies: List[str] = []
        for allergy in draft.get("allergies") or []:
            if isinstance(allergy, dict) and not allergy.get("negated", False):
                sub = str(allergy.get("substance") or "").strip()
                if sub:
                    active_allergies.append(sub)
            elif isinstance(allergy, str) and allergy.strip():
                active_allergies.append(allergy.strip())

        if active_allergies:
            for item in rx_items:
                drug_text = f"{item.get('drug_name') or ''} {item.get('generic_name') or ''}".strip()
                hits = find_allergy_conflicts(active_allergies, drug_text)
                if hits:
                    item["needs_verify"] = True
                    reason = f"Allergy conflict ({', '.join(hits)}) — verify before sign-off"
                    existing = item.get("verify_reason")
                    item["verify_reason"] = f"{existing}; {reason}" if existing else reason
                    findings.append({"rule": self.name, "field": "rx_items", "reason": reason})

        # 2. Duplicate generic salts across multiple items in the same prescription.
        for dup in find_duplicate_salts(rx_items):
            indices = dup["indices"]
            salt = dup["salt"]
            drugs = dup["drugs"]
            reason = f"Duplicate salt {salt} across {', '.join(drugs)} — check cumulative dose"
            for idx in indices:
                item = rx_items[idx]
                item["needs_verify"] = True
                existing = item.get("verify_reason")
                if not existing or reason not in existing:
                    item["verify_reason"] = f"{existing}; {reason}" if existing else reason
            findings.append({"rule": self.name, "field": "rx_items", "reason": reason})

        return findings
