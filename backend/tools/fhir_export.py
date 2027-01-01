"""Deterministic FHIR R4 Bundle builder for doctor-approved OPD drafts.

Produces FHIR R4 `Bundle` (`type: collection`) containing `Patient`,
`Condition` (provisional diagnoses), `AllergyIntolerance`, and
`MedicationRequest` resources. Never imports backend.harness.*.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from backend.tools.clinical_reference import lookup_abdm_terminology
from backend.tools.icd10_lookup import lookup_icd10


def build_fhir_bundle(
    draft: Dict[str, Any],
    *,
    patient_id: str = "PAT-UNKNOWN",
    enrich_with_abdm: bool = False,
) -> Dict[str, Any]:
    """Convert a doctor-approved EncounterDraft dict into a FHIR R4 Bundle."""
    p_info = draft.get("patient_info") or {}
    pat_ref = f"Patient/{patient_id}"
    entries: List[Dict[str, Any]] = []

    patient_resource: Dict[str, Any] = {
        "resourceType": "Patient",
        "id": patient_id,
    }
    if p_info.get("name"):
        patient_resource["name"] = [{"text": str(p_info["name"])}]
    if p_info.get("sex"):
        sex_l = str(p_info["sex"]).strip().lower()
        gender = "male" if sex_l in ("m", "male") else ("female" if sex_l in ("f", "female") else "other")
        patient_resource["gender"] = gender
    entries.append({"resource": patient_resource})

    for dx in draft.get("provisional_diagnosis") or []:
        code_obj: Dict[str, Any] = {"text": str(dx)}
        codings: List[Dict[str, Any]] = []
        icd = lookup_icd10(str(dx))
        if icd:
            codings.append(
                {
                    "system": "http://hl7.org/fhir/sid/icd-10",
                    "code": icd["code"],
                    "display": icd["display"],
                }
            )
        if enrich_with_abdm:
            snomed = lookup_abdm_terminology(str(dx), count=1)
            if snomed.get("found") and snomed.get("matches"):
                m = snomed["matches"][0]
                codings.append(
                    {
                        "system": m.get("system") or "http://snomed.info/sct",
                        "code": m["code"],
                        "display": m["display"],
                    }
                )
        if codings:
            code_obj["coding"] = codings
        entries.append(
            {
                "resource": {
                    "resourceType": "Condition",
                    "id": f"cond-{uuid.uuid4().hex[:8]}",
                    "subject": {"reference": pat_ref},
                    "code": code_obj,
                    "clinicalStatus": {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/condition-clinical",
                                "code": "active",
                            }
                        ]
                    },
                }
            }
        )

    for alg in draft.get("allergies") or []:
        if not isinstance(alg, dict):
            continue
        substance = str(alg.get("substance") or "").strip()
        if not substance:
            continue
        negated = bool(alg.get("negated", False))
        entries.append(
            {
                "resource": {
                    "resourceType": "AllergyIntolerance",
                    "id": f"alg-{uuid.uuid4().hex[:8]}",
                    "patient": {"reference": pat_ref},
                    "code": {"text": substance},
                    "verificationStatus": {
                        "coding": [
                            {
                                "system": "http://terminology.hl7.org/CodeSystem/allergyintolerance-verification",
                                "code": "refuted" if negated else "unconfirmed",
                            }
                        ]
                    },
                }
            }
        )

    for item in draft.get("rx_items") or []:
        drug = str(item.get("drug_name") or "").strip()
        if not drug:
            continue
        generic = str(item.get("generic_name") or "").strip()
        med_text = f"{drug} ({generic})" if generic else drug
        dosage_parts = [
            p for p in (item.get("strength"), item.get("frequency"), item.get("timing"), item.get("duration")) if p
        ]
        if item.get("notes"):
            dosage_parts.append(str(item["notes"]))
        med_cc: Dict[str, Any] = {"text": med_text}
        if enrich_with_abdm and (generic or drug):
            snomed_med = lookup_abdm_terminology(generic or drug, count=1)
            if snomed_med.get("found") and snomed_med.get("matches"):
                m = snomed_med["matches"][0]
                med_cc["coding"] = [
                    {
                        "system": m.get("system") or "http://snomed.info/sct",
                        "code": m["code"],
                        "display": m["display"],
                    }
                ]
        med_req: Dict[str, Any] = {
            "resourceType": "MedicationRequest",
            "id": f"med-{uuid.uuid4().hex[:8]}",
            "status": "active",
            "intent": "order",
            "subject": {"reference": pat_ref},
            "medicationCodeableConcept": med_cc,
            "dosageInstruction": [{"text": " · ".join(str(p) for p in dosage_parts)}] if dosage_parts else [],
        }
        if item.get("total_quantity"):
            med_req["dispenseRequest"] = {"quantity": {"unit": str(item["total_quantity"])}}
        entries.append({"resource": med_req})

    return {
        "resourceType": "Bundle",
        "id": f"bundle-{uuid.uuid4().hex[:8]}",
        "type": "collection",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "entry": entries,
    }


def validate_fhir_bundle(bundle: Dict[str, Any]) -> List[str]:
    """Return a list of structural FHIR R4 errors (empty list = valid)."""
    errors: List[str] = []
    if bundle.get("resourceType") != "Bundle":
        errors.append("Root resourceType must be 'Bundle'.")
    entries = bundle.get("entry")
    if not isinstance(entries, list) or not entries:
        errors.append("Bundle.entry must be a non-empty list.")
        return errors
    for idx, entry in enumerate(entries):
        res = (entry or {}).get("resource") or {}
        rtype = res.get("resourceType")
        if not rtype:
            errors.append(f"entry[{idx}] missing resourceType.")
        elif rtype == "MedicationRequest":
            if not res.get("status") or not res.get("intent"):
                errors.append(f"entry[{idx}] MedicationRequest missing status/intent.")
            if not (res.get("medicationCodeableConcept") or {}).get("text"):
                errors.append(f"entry[{idx}] MedicationRequest missing medication text.")
        elif rtype == "Condition" and not (res.get("code") or {}).get("text"):
            errors.append(f"entry[{idx}] Condition missing code.text.")
    return errors
