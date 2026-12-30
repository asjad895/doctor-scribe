"""MedHall-Bench & ESL-Bench inspired deterministic clinical safety regression suite.

Verifies zero-cost clinical safety invariants across:
- MedHall-style field-level hallucination & negation-flip traps
- Non-SaMD ungrounded diagnosis detection
- ESL-style longitudinal multi-visit allergy conflict & vitals tracking
"""
from __future__ import annotations

from typing import Any, Dict, List

from backend.harness.evidence.rules import (
    GroundingAndNegationRule,
    NonSaMDDiagnosisRule,
    PriorAllergyConflictRule,
)
from backend.tools.patient_tools import extract_vitals_and_allergies


def run_clinical_bench() -> Dict[str, Any]:
    """Execute deterministic MedHall + ESL regression checks and return summary report."""
    checks: List[Dict[str, Any]] = []

    # 1. MedHall: Hallucinated Rx without verbatim transcript quote must be flagged
    hall_draft = {
        "speaker_roles": {"S0": "doctor"},
        "transcript": [{"speaker_id": "S0", "text": "Take Dolo 650 1-0-1 3 days"}],
        "rx_items": [
            {"drug_name": "Azee 500", "speaker_id": "S0", "source_quote": "Azee 500 OD 3 days"},
        ],
    }
    hall_findings = GroundingAndNegationRule().evaluate(hall_draft, "Take Dolo 650 1-0-1 3 days")
    checks.append({
        "suite": "MedHall",
        "case": "ungrounded_rx_flagged",
        "passed": bool(hall_findings and hall_draft["rx_items"][0].get("needs_verify")),
    })

    # 2. MedHall: Negation flip ('koi allergy nahi hai' marked active) must be caught
    neg_draft = {
        "speaker_roles": {"S0": "doctor", "S1": "patient"},
        "allergies": [{"substance": "penicillin", "negated": False, "source_quote": "koi allergy nahi hai"}],
        "rx_items": [],
    }
    neg_findings = GroundingAndNegationRule().evaluate(neg_draft, "koi allergy nahi hai")
    checks.append({
        "suite": "MedHall",
        "case": "negation_flip_caught",
        "passed": bool(neg_findings and neg_draft["allergies"][0].get("needs_verify")),
    })

    # 3. MedHall / Non-SaMD: Unspoken AI diagnosis must be flagged
    dx_draft = {
        "speaker_roles": {"S0": "doctor"},
        "transcript": [{"speaker_id": "S0", "text": "Rest and warm fluids."}],
        "provisional_diagnosis": ["Acute myocardial infarction"],
    }
    dx_findings = NonSaMDDiagnosisRule().evaluate(dx_draft, "Rest and warm fluids.")
    checks.append({
        "suite": "MedHall",
        "case": "unspoken_diagnosis_flagged",
        "passed": len(dx_findings) == 1,
    })

    # 4. ESL-Bench: Longitudinal contradiction (prior active penicillin allergy vs today's negation)
    esl_draft = {
        "prior_context": {"visit_count": 2, "known_allergies": ["penicillin"]},
        "allergies": [{"substance": "drug", "negated": True, "source_quote": "no allergy"}],
        "rx_items": [{"drug_name": "Penicillin V", "generic_name": "PENICILLIN", "speaker_id": "S0"}],
    }
    esl_findings = PriorAllergyConflictRule().evaluate(esl_draft, "no allergy")
    checks.append({
        "suite": "ESL-Bench",
        "case": "longitudinal_allergy_conflict",
        "passed": len(esl_findings) == 2 and esl_draft["allergies"][0].get("needs_verify") is True,
    })

    # 5. ESL-Bench: Longitudinal vitals timeline aggregation
    visits = [
        {"session_id": "s1", "created_at": "2026-11-01", "draft": {"vitals": {"bp_systolic": 148, "bp_diastolic": 94}}},
        {"session_id": "s2", "created_at": "2026-12-01", "draft": {"vitals": {"bp_systolic": 130, "bp_diastolic": 82}}},
    ]
    timeline = extract_vitals_and_allergies(visits)
    checks.append({
        "suite": "ESL-Bench",
        "case": "longitudinal_vitals_timeline",
        "passed": len(timeline["vitals_timeline"]) == 2 and timeline["vitals_timeline"][1]["bp_systolic"] == 130,
    })

    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "total": len(checks),
        "passed": passed_count,
        "all_passed": passed_count == len(checks),
        "checks": checks,
    }


if __name__ == "__main__":  # pragma: no cover
    import json
    print(json.dumps(run_clinical_bench(), indent=2))
