"""Deterministic safety validation node + conditional routing to repair or review."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Dict, List

from backend.background import get_doctor_settings
from backend.harness.complexity import ComplexityPolicy
from backend.harness.config import HarnessSettings
from backend.harness.evidence.ledger import EvidenceLedger
from backend.harness.specialties import get_specialty_pack
from backend.tools.clinical_reference import check_ayush_interactions, check_rx_openfda_safety
from backend.tools.evidence_linker import build_evidence_map

_MAX_REPAIR_ATTEMPTS = 1
_COMPLEXITY_POLICY = ComplexityPolicy()


def _transcript_to_text(turns: List[Dict[str, Any]]) -> str:
    return "\n".join(str(t.get("text", "")).strip() for t in turns if str(t.get("text", "")).strip())


def _find_missing_speaker_roles(draft: Dict[str, Any], transcript: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    speaker_ids = {str(t.get("speaker_id") or "").strip() for t in transcript if str(t.get("speaker_id") or "").strip()}
    if len(speaker_ids) <= 1:
        return []
    roles = draft.get("speaker_roles") or {}
    missing = sorted(sid for sid in speaker_ids if not str(roles.get(sid) or "").strip())
    if not missing:
        return []
    return [
        {
            "rule": "speaker_roles_complete",
            "field": "speaker_roles",
            "reason": f"Missing speaker role assignment for: {', '.join(missing)}",
            "severity": "hard",
        }
    ]


def _classify_findings(findings: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    tagged: List[Dict[str, Any]] = []
    hard: List[Dict[str, Any]] = []
    for item in findings:
        entry = dict(item)
        # Grounding, negation flips, speaker mismatches, and missing roles can be repaired by an LLM.
        # Drug catalog misses (drug_and_rule65) are advisory: an LLM cannot invent missing CSV rows.
        is_hard = entry.get("rule") in {"grounding_and_negation", "speaker_roles_complete"}
        entry["severity"] = "hard" if is_hard else "advisory"
        tagged.append(entry)
        if is_hard:
            hard.append(entry)
    return tagged, hard


def make_validate_node(
    ledger: EvidenceLedger,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    async def validate_node(state: Dict[str, Any]) -> Dict[str, Any]:
        draft = dict(state.get("draft") or {})
        if state.get("prior_context") and not draft.get("prior_context"):
            draft["prior_context"] = state["prior_context"]
        transcript = state.get("transcript") or draft.get("transcript") or []
        transcript_text = _transcript_to_text(transcript)
        raw_findings = ledger.verify(draft, transcript_text)
        doctor_id = str(state.get("doctor_id") or "DR-DEFAULT")
        specialty_id = state.get("specialty") or get_doctor_settings(doctor_id).get("specialty")
        for extra_rule in get_specialty_pack(specialty_id).extra_rules:
            raw_findings.extend(extra_rule.evaluate(draft, transcript_text) or [])
        raw_findings.extend(_find_missing_speaker_roles(draft, transcript))
        if state.get("plan_part") is None and state.get("intake_part") is not None:
            raw_findings.append(
                {
                    "rule": "plan_extract_incomplete",
                    "field": "rx_items",
                    "reason": "Prescription & advice extraction timed out; please review transcript and add medicines if needed.",
                }
            )
        findings, hard_findings = _classify_findings(raw_findings)
        settings_cfg = HarnessSettings.from_env()
        openfda_findings: List[Dict[str, Any]] = []
        if settings_cfg.enable_openfda_enrichment:
            openfda_findings = await asyncio.to_thread(
                check_rx_openfda_safety, draft.get("rx_items") or []
            )
            findings.extend(openfda_findings)
        ayush_findings: List[Dict[str, Any]] = []
        if settings_cfg.enable_ayush_checks:
            transcript_text = " ".join(str(t.get("text") or "") for t in transcript if isinstance(t, dict))
            ayush_findings = check_ayush_interactions(draft.get("rx_items") or [], transcript_text)
            findings.extend(ayush_findings)
        draft["evidence_map"] = build_evidence_map(draft, transcript)

        audit = dict(draft.get("audit") or {})
        audit["warnings_count"] = len(findings)
        audit["hard_findings_count"] = len(hard_findings)
        audit["openfda_warnings_count"] = len(openfda_findings)
        audit["ayush_warnings_count"] = len(ayush_findings)
        audit["repair_count"] = int(state.get("repair_count") or 0)
        audit["complexity"] = _COMPLEXITY_POLICY.assess(transcript, draft).to_dict()
        draft["audit"] = audit

        return {
            "draft": draft,
            "findings": findings,
            "hard_findings": hard_findings,
        }

    return validate_node


def route_after_validate(state: Dict[str, Any]) -> str:
    repair_count = int(state.get("repair_count") or 0)
    hard_findings = state.get("hard_findings") or []
    if hard_findings and repair_count < _MAX_REPAIR_ATTEMPTS:
        return "repair"
    return "doctor_review"
