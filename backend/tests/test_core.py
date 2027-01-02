"""Zero-LLM unit tests for Doctor Scribe core tools, harness, and edit diffing."""
from __future__ import annotations

import asyncio

from backend.background import classify_edits
from backend.harness.governance.policy import PolicyEngine
from backend.harness.router import ProviderRouter
from backend.tools.drug_lookup import IndianDrugCatalog
from backend.tools.quote_verify import (
    check_allergy_negation_flip,
    check_rx_speaker_attribution,
    detect_negation,
    verify_source_quote,
)
from backend.tools.rule65_math import calculate_total_quantity


def test_rule65_math_shorthand() -> None:
    assert calculate_total_quantity("1-0-1", "3 days", unit_label="tablets") == "6 tablets"
    assert calculate_total_quantity("TDS", "5 days", unit_label="tablets") == "15 tablets"
    assert calculate_total_quantity("OD", "1 week", unit_label="tablets") == "7 tablets"
    assert calculate_total_quantity("1-0-0", "paanch din", unit_label="tablets") == "5 tablets"
    assert calculate_total_quantity("1-0-1", "teen din", unit_label="tablets") == "6 tablets"
    assert calculate_total_quantity("SOS", "3 days", unit_label="tablets") == "3 tablets (max/PRN)"
    assert calculate_total_quantity("1-0-1", None) is None


def test_vitals_schema_typed_ints_and_null_cleanup() -> None:
    from backend.schemas import EncounterDraftSchema

    parsed = EncounterDraftSchema.model_validate(
        {
            "patient_info": {"name": "str|null", "age": "42", "sex": "null"},
            "vitals": {"bp_systolic": 130, "bp_diastolic": 80, "pulse": 76, "temp": "str|null", "spo2": 98},
        }
    )
    assert parsed.patient_info.name is None
    assert parsed.patient_info.sex is None
    assert parsed.patient_info.age == "42"
    assert parsed.vitals.bp_systolic == 130
    assert parsed.vitals.bp_diastolic == 80
    assert parsed.vitals.pulse == 76
    assert parsed.vitals.temp is None
    assert parsed.vitals.spo2 == 98


def test_evaluator_identity_keys_and_pass() -> None:
    from backend.evals import DraftEvaluator

    draft = {
        "transcript": [{"speaker_id": "S0", "text": "Dolo 650 1-0-1 3 days"}],
        "allergies": [{"substance": "penicillin", "negated": True, "source_quote": "koi allergy nahi hai"}],
        "rx_items": [
            {
                "drug_name": "Dolo 650",
                "generic_name": "PARACETAMOL",
                "total_quantity": "6 tablets",
                "source_quote": "Dolo 650 1-0-1 3 days",
            }
        ],
    }
    report = DraftEvaluator().evaluate(
        draft, session_id="ses_1", doctor_id="DR-1", patient_id="PAT-1"
    ).to_dict()
    assert report["session_id"] == "ses_1"
    assert report["doctor_id"] == "DR-1"
    assert report["patient_id"] == "PAT-1"
    assert report["passed"] is True


def test_quote_verify_and_negation() -> None:
    transcript = "Nahi doctor, koi allergy nahi hai. Dolo 650 subah-shaam teen din lo."
    assert verify_source_quote("Dolo 650 subah-shaam teen din lo", transcript) is None
    assert verify_source_quote("Augmentin 625", transcript) is not None
    assert detect_negation("koi allergy nahi hai") is True
    assert detect_negation("कोई एलर्जी नहीं है") is True
    assert detect_negation("यह दवाई मत देना") is True
    assert check_allergy_negation_flip(
        {"substance": "penicillin", "negated": False, "source_quote": "penicillin allergy nahi hai"}
    ) is not None
    assert check_allergy_negation_flip(
        {"substance": "penicillin", "negated": False, "source_quote": "कोई एलर्जी नहीं है"}
    ) is not None


def test_speaker_attribution_guard() -> None:
    roles = {"S0": "doctor", "S1": "patient", "S2": "attendant"}
    assert check_rx_speaker_attribution({"speaker_id": "S0"}, roles) is None
    assert check_rx_speaker_attribution({"speaker_id": "S2"}, roles) is not None


def test_drug_catalog_lookup_and_fuzzy() -> None:
    catalog = IndianDrugCatalog()
    hit = catalog.lookup("dolo 650")
    assert hit is not None
    assert hit["generic_name"] == "PARACETAMOL"

    fuzzy = catalog.lookup("augmntin 625")
    assert fuzzy is not None
    assert "AMOXICILLIN" in str(fuzzy["generic_name"])
    assert catalog.lookup("completelyunknownxyz") is None


def test_policy_engine_rules() -> None:
    policy = PolicyEngine()
    assert policy.check_model_allowed("gemini-2.5-flash-lite", role="primary")[0] is False
    assert policy.check_model_allowed("gemini-3.5-flash-lite", role="primary")[0] is True
    assert policy.check_export_allowed({"doctor_approved": False}, "whatsapp")[0] is False
    assert policy.check_export_allowed({"doctor_approved": True}, "whatsapp")[0] is True
    assert policy.check_memory_write("doctor", {"raw_audio": b"abc"})[0] is False
    assert policy.check_memory_write("patient", {"doctor_approved": False})[0] is False
    assert policy.check_memory_write("patient", {"doctor_approved": True})[0] is True


def test_provider_router_fallback_and_retry_cap() -> None:
    calls: list[str] = []

    async def fail_primary(_idem: str) -> str:
        calls.append("primary")
        raise RuntimeError("timeout")

    async def ok_fallback(_idem: str) -> str:
        calls.append("fallback")
        return "ok"

    router = ProviderRouter()
    outcome = asyncio.run(
        router.run_chain([("primary", fail_primary), ("fallback", ok_fallback)], max_retries_per_provider=1)
    )
    assert outcome.ok is True
    assert outcome.provider_name == "fallback"
    assert calls == ["primary", "primary", "fallback"]


def test_classify_edits() -> None:
    raw = {"rx_items": [{"drug_name": "Dolo 600", "strength": "600 mg", "frequency": "BD", "timing": "after_food"}]}
    app = {"rx_items": [{"drug_name": "Dolo 650", "strength": "650 mg", "frequency": "1-0-1", "timing": "after_food"}]}
    cats = {e["category"] for e in classify_edits(raw, app)}
    assert cats == {"spelling_brand", "factual_error", "preference_style"}


def test_string_allergy_does_not_crash_grounding_rule() -> None:
    from backend.harness.evidence.rules import GroundingAndNegationRule

    draft = {"allergies": ["penicillin"], "rx_items": [], "speaker_roles": {}}
    findings = GroundingAndNegationRule().evaluate(draft, "Patient has penicillin allergy.")
    assert isinstance(draft["allergies"][0], dict)
    assert draft["allergies"][0]["substance"] == "penicillin"
    assert draft["allergies"][0]["needs_verify"] is True
    assert len(findings) >= 1


def test_transcribe_node_passthrough_and_routing() -> None:
    from backend.nodes.transcribe import make_transcribe_node, route_after_transcribe

    node = make_transcribe_node(ProviderRouter())
    turns = [{"speaker_id": "S0", "text": "Bukhar hai"}]
    out = asyncio.run(node({"transcript": turns, "audio_bytes": b"raw"}))
    assert out["transcript"] == turns
    assert out["audio_bytes"] is None
    assert route_after_transcribe(out) == "triage"
    assert route_after_transcribe({"transcript": []}) == "__end__"


def test_rule65_math_fractions_and_units() -> None:
    from backend.tools.rule65_math import infer_unit_label

    assert calculate_total_quantity("1/2-0-1/2", "3 days", unit_label="tablets") == "3 tablets"
    assert (
        calculate_total_quantity("1-0-1", "3 days", unit_label="tablets", dose_hint="half tablet, sirf bukhar hone par")
        == "3 tablets"
    )
    assert calculate_total_quantity("1-0-1", "3 days", unit_label="tablets", dose_hint="aadha goli") == "3 tablets"
    assert calculate_total_quantity("1-0-1", "3 days", unit_label="tablets", dose_hint="2 tablets") == "12 tablets"
    assert infer_unit_label("Saline nasal drops") == "bottle"
    assert calculate_total_quantity("1-0-1", "5 days", unit_label="bottle") == "1 bottle"
    assert calculate_total_quantity("SOS", "5 days", unit_label="bottle") == "1 bottle (PRN)"


def test_trace_ses_e2e_trace_02_rx_and_notes() -> None:
    from backend.harness.evidence.rules import DrugAndRule65Rule, GroundingAndNegationRule

    raw_transcript = (
        "Doctor, Aarav, 6 year old male, weight 20 kg, temp 100.4 F.\n"
        "Kya problem hai beta?\n"
        "Naak band hai aur khansi hai.\n"
        "Doctor, koi drug allergy nahi hai. Raat ko sone mein dikkat hoti hai.\n"
        "Saline nasal drops zaroorat padne par aur warm fluids dena. "
        "Crocin 500 half tablet subah-shaam sirf bukhar hone par teen din. "
        "Agar saans tez chale toh turant aana."
    )
    draft = {
        "speaker_roles": {"S0": "doctor", "S1": "patient", "S2": "attendant", "S3": "nurse"},
        "allergies": [
            {
                "substance": "drug",
                "severity": None,
                "negated": True,
                "source_quote": "koi drug allergy nahi hai",
                "needs_verify": False,
            }
        ],
        "rx_items": [
            {
                "drug_name": "Saline nasal drops",
                "generic_name": None,
                "strength": None,
                "frequency": "SOS",
                "timing": None,
                "duration": None,
                "total_quantity": None,
                "notes": None,
                "speaker_id": "S0",
                "needs_verify": False,
                "verify_reason": None,
                "source_quote": "Saline nasal drops zaroorat padne par",
            },
            {
                "drug_name": "Crocin 500",
                "generic_name": "Paracetamol",
                "strength": "500 mg",
                "frequency": "1-0-1",
                "timing": None,
                "duration": "3 days",
                "total_quantity": None,
                "notes": "half tablet, sirf bukhar hone par",
                "speaker_id": "S0",
                "needs_verify": True,
                "verify_reason": "Crocin 500 half tablet prescribed for a 6 year old child (20 kg), dose needs clinical verification.",
                "source_quote": "Crocin 500 half tablet subah-shaam sirf bukhar hone par teen din.",
            },
        ],
        "advice": ["Warm fluids dena"],
    }

    f1 = DrugAndRule65Rule(IndianDrugCatalog()).evaluate(draft, raw_transcript)
    f2 = GroundingAndNegationRule().evaluate(draft, raw_transcript)
    assert f1 == []
    assert f2 == []
    assert draft["rx_items"][0]["generic_name"] == "SODIUM CHLORIDE (0.65% W/V)"
    assert draft["rx_items"][0]["total_quantity"] is None
    assert draft["rx_items"][1]["generic_name"] == "PARACETAMOL"
    assert draft["rx_items"][1]["total_quantity"] == "3 tablets"
    assert draft["rx_items"][1]["notes"] == "half tablet, sirf bukhar hone par"


def test_format_transcript_includes_role_hint_and_timestamp() -> None:
    from backend.prompts.extraction import format_transcript

    formatted = format_transcript([
        {
            "speaker_id": "S3",
            "role": "nurse",
            "text": "Temp 100.4 F.",
            "metadata": {"start_sec": 12.4, "end_sec": 16.0},
        },
        {
            "speaker_id": "S0",
            "role": None,
            "text": "Crocin 500 half tablet.",
        },
    ])
    assert "[S3 | role_hint: nurse | @00:12]: Temp 100.4 F." in formatted
    assert "[S0]: Crocin 500 half tablet." in formatted


def test_doctor_settings_and_memory_passed_to_extraction(tmp_path) -> None:
    from backend.background import format_doctor_preferences, post_approve_orchestrator, save_doctor_settings
    from backend.prompts.extraction import build_extraction_user_message

    db = tmp_path / "test_mem.sqlite"
    save_doctor_settings("DR-42", {"freq_format": "BD"}, db_path=db)
    post_approve_orchestrator(
        session_id="ses_mem_1",
        doctor_id="DR-42",
        patient_id="PAT-1",
        raw_draft={"rx_items": [{"drug_name": "Dolo 600", "frequency": "1-0-1", "timing": "after_food"}]},
        approved_draft={
            "doctor_approved": True,
            "rx_items": [{"drug_name": "Dolo 650", "frequency": "BD", "timing": "after_food"}],
        },
        db_path=db,
    )
    prefs = format_doctor_preferences("DR-42", db_path=db)
    assert prefs is not None
    assert "Preferred dosing format: BD" in prefs
    assert "Dolo 600" in prefs and "Dolo 650" in prefs
    msg = build_extraction_user_message([{"speaker_id": "S0", "text": "Dolo 650"}], doctor_preferences=prefs)
    assert "<doctor_preferences>" in msg
    assert "Preferred dosing format: BD" in msg


def test_clinic_formulary_template_and_fhir_bundle(tmp_path) -> None:
    from backend.background import format_doctor_preferences, get_doctor_keyterms, save_doctor_settings
    from backend.tools.fhir_export import build_fhir_bundle

    db = tmp_path / "test_p15.sqlite"
    save_doctor_settings(
        "DR-55",
        {"consult_template": "pediatric", "clinic_formulary": "Crocin 500, Saline nasal drops"},
        db_path=db,
    )
    assert get_doctor_keyterms("DR-55", db_path=db) == ["Crocin 500", "Saline nasal drops"]
    prefs = format_doctor_preferences("DR-55", db_path=db)
    assert prefs is not None
    assert "Consultation template: pediatric" in prefs
    assert "Crocin 500, Saline nasal drops" in prefs

    bundle = build_fhir_bundle(
        {
            "patient_info": {"name": "Aarav", "sex": "male"},
            "provisional_diagnosis": ["Upper respiratory tract infection"],
            "allergies": [{"substance": "drug", "negated": True}],
            "rx_items": [
                {
                    "drug_name": "Crocin 500",
                    "generic_name": "PARACETAMOL",
                    "strength": "500 mg",
                    "frequency": "1-0-1",
                    "duration": "3 days",
                    "notes": "half tablet, sirf bukhar hone par",
                    "total_quantity": "3 tablets",
                }
            ],
        },
        patient_id="PAT-DEMO-006",
    )
    assert bundle["resourceType"] == "Bundle"
    rtypes = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert rtypes == ["Patient", "Condition", "AllergyIntolerance", "MedicationRequest"]


def test_stt_chain_merges_clinic_keyterms_and_api_endpoints() -> None:
    from fastapi.testclient import TestClient

    from backend.api.main import app
    from backend.providers.factory import ProviderFactory

    chain = ProviderFactory.build_stt_chain(extra_keyterms=["Combiflam", "Dolo 650"])
    sarvam = dict(chain)["sarvam_saaras"]
    assert "Combiflam" in sarvam.keyterms
    assert sarvam.keyterms.count("Dolo 650") == 1

    client = TestClient(app)
    cap_resp = client.get("/api/capabilities")
    assert cap_resp.status_code == 200
    assert "fhir_r4_bundle" in cap_resp.json()["export_formats"]

    blocked = client.post("/api/export/fhir", json={"draft": {"doctor_approved": False, "rx_items": []}})
    assert blocked.status_code == 403

    allowed = client.post(
        "/api/export/fhir",
        json={
            "draft": {
                "doctor_approved": True,
                "patient_id": "PAT-1",
                "rx_items": [{"drug_name": "Dolo 650", "generic_name": "PARACETAMOL"}],
            }
        },
    )
    assert allowed.status_code == 200
    assert allowed.json()["bundle"]["resourceType"] == "Bundle"


def test_specialty_packs_and_capabilities() -> None:
    from fastapi.testclient import TestClient

    from backend.api.main import app
    from backend.harness.specialties import get_specialty_pack

    peds = get_specialty_pack("pediatrics")
    assert "Pediatric OPD" in peds.prompt_context
    peds_draft = {
        "patient_info": {"age": "6 year"},
        "rx_items": [{"drug_name": "Crocin 500", "strength": "500 mg", "needs_verify": False}],
        "missing_basics": [],
    }
    findings = peds.extra_rules[0].evaluate(peds_draft, "")
    assert len(findings) == 2
    assert "Weight (kg)" in peds_draft["missing_basics"]
    assert peds_draft["rx_items"][0]["needs_verify"] is True

    cardio = get_specialty_pack("cardiology")
    cardio_draft = {"vitals": {"bp_systolic": 170, "bp_diastolic": 105}, "red_flags": [], "missing_basics": []}
    cardio.extra_rules[0].evaluate(cardio_draft, "")
    assert any("170/105" in f for f in cardio_draft["red_flags"])

    client = TestClient(app)
    caps = client.get("/api/capabilities").json()
    spec_ids = [s["id"] for s in caps["specialties"]]
    assert {"general_practice", "pediatrics", "cardiology", "obgyn"}.issubset(set(spec_ids))


def test_evidence_linker_maps_patient_info_vitals_and_followup() -> None:
    from backend.tools.evidence_linker import build_evidence_map

    turns = [
        {
            "speaker_id": "S3",
            "role": "nurse",
            "text": "Doctor, Aarav, 6 year old male, weight 20 kg, temp 100.4 F.",
            "metadata": {"start_sec": 0.0, "end_sec": 4.2},
        },
        {
            "speaker_id": "S0",
            "role": "doctor",
            "text": "Crocin 500 half tablet subah-shaam. Teen din baad dikhana.",
            "metadata": {"start_sec": 10.0, "end_sec": 15.0},
        },
    ]
    draft = {
        "speaker_roles": {"S3": "nurse", "S0": "doctor"},
        "patient_info": {"name": "Aarav", "age": "6 year", "sex": "male", "weight_kg": "20.0"},
        "vitals": {"temp": "100.4"},
        "follow_up": "3 days",
    }
    ev = build_evidence_map(draft, turns)
    assert ev["patient_info.name"]["turn_index"] == 0
    assert ev["patient_info.weight_kg"]["turn_index"] == 0
    assert ev["patient_info.weight_kg"]["start_sec"] == 0.0
    assert ev["vitals.temp"]["turn_index"] == 0
    assert ev["follow_up"]["turn_index"] == 1
    assert ev["follow_up"]["speaker_id"] == "S0"


def test_demo_fhir_ehr_store_and_admin_mcp_registry(tmp_path) -> None:
    from fastapi.testclient import TestClient

    from backend.api.main import app
    from backend.tools.fhir_ehr_store import list_demo_ehr_bundles, save_fhir_bundle_to_demo_ehr
    from backend.tools.fhir_export import build_fhir_bundle

    store = tmp_path / "demo_ehr_fhir.json"
    bundle = build_fhir_bundle({"rx_items": [{"drug_name": "Dolo 650"}]}, patient_id="PAT-EHR-1")
    res = save_fhir_bundle_to_demo_ehr(bundle, patient_id="PAT-EHR-1", session_id="ses_1", store_path=store)
    assert res["saved"] is True
    assert res["resource_count"] == 2
    assert len(list_demo_ehr_bundles(store)) == 1

    client = TestClient(app)
    ov = client.get("/api/admin/overview")
    assert ov.status_code == 200
    reg_names = [t["name"] for t in ov.json()["tool_registry"]]
    assert "mcp.fhir_ehr.save_bundle" in reg_names
    assert "mcp.fhir_ehr.list_records" in reg_names
    assert "lookup_indian_drug" in reg_names


def test_fhir_validation_and_sep_session_endpoints(tmp_path) -> None:
    from fastapi.testclient import TestClient

    from backend.api.main import app
    from backend.tools.fhir_export import build_fhir_bundle, validate_fhir_bundle

    bundle = build_fhir_bundle(
        {"rx_items": [{"drug_name": "Dolo 650", "generic_name": "PARACETAMOL"}]},
        patient_id="PAT-SEP-1",
    )
    assert validate_fhir_bundle(bundle) == []
    assert len(validate_fhir_bundle({"resourceType": "Invalid"})) >= 1

    client = TestClient(app)
    caps = client.get("/api/capabilities").json()
    assert caps["endpoints"]["create_session"] == "/api/sep/sessions"
    assert caps["endpoints"]["stream_audio"] == "/api/sep/sessions/{session_id}/audio"
    missing = client.get("/api/sep/sessions/ses_does_not_exist_999")
    assert missing.status_code == 404


def test_sep_websocket_audio_streaming(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from backend.api import main as api_main

    async def _fake_transcribe(audio_bytes, *, router, mime_type="audio/webm", extra_keyterms=None):
        assert audio_bytes == b"chunk1chunk2"
        return {
            "ok": True,
            "transcript": [{"speaker_id": "S0", "role": None, "text": "Dolo 650 subah-shaam"}],
            "provider": "sarvam_saaras",
            "errors": {},
            "latency_ms": 12.0,
        }

    monkeypatch.setattr(api_main, "transcribe_audio", _fake_transcribe)
    client = TestClient(api_main.app)
    with client.websocket_connect("/api/sep/sessions/ses_ws_test/audio") as ws:
        ws.send_bytes(b"chunk1")
        ack1 = ws.receive_json()
        assert ack1["type"] == "ack" and ack1["chunks"] == 1
        ws.send_bytes(b"chunk2")
        ack2 = ws.receive_json()
        assert ack2["type"] == "ack" and ack2["bytes"] == 12
        ws.send_json({"type": "stop", "mime_type": "audio/webm"})
        res = ws.receive_json()
        assert res["type"] == "transcript"
        assert res["ok"] is True
        assert res["transcript"][0]["text"] == "Dolo 650 subah-shaam"


def test_eval_prn_quantity_and_natural_language_frequency() -> None:
    from backend.evals.evaluator import DraftEvaluator

    assert calculate_total_quantity("once daily", "5 days", unit_label="tablets") == "5 tablets"
    assert calculate_total_quantity("twice daily", "3 days", unit_label="tablets") == "6 tablets"

    draft = {
        "speaker_roles": {"S0": "doctor", "S1": "patient"},
        "transcript": [
            {"speaker_id": "S0", "text": "Saline nasal drops zaroorat padne par. Crocin 500 half tablet 1-0-1 3 days."}
        ],
        "rx_items": [
            {
                "drug_name": "Saline nasal drops",
                "generic_name": "SODIUM CHLORIDE (0.65% W/V)",
                "frequency": "SOS",
                "duration": None,
                "total_quantity": None,
                "source_quote": "Saline nasal drops zaroorat padne par",
            },
            {
                "drug_name": "Crocin 500",
                "generic_name": "PARACETAMOL",
                "frequency": "1-0-1",
                "duration": "3 days",
                "total_quantity": "3 tablets",
                "source_quote": "Crocin 500 half tablet 1-0-1 3 days",
            },
        ],
        "audit": {"latency_ms": 16300},
    }
    report = DraftEvaluator().evaluate(draft).to_dict()
    assert report["passed"] is True
    assert report["metrics"]["dispense_qty_rate"]["value"] == 1.0
    assert report["metrics"]["dispense_qty_rate"]["passed"] is True


def test_pdf_export_endpoint_and_builder() -> None:
    from fastapi.testclient import TestClient

    from backend.api.main import app
    from backend.tools.pdf_export import build_prescription_pdf

    draft = {
        "doctor_approved": True,
        "patient_id": "PAT-PDF-1",
        "session_id": "ses_pdf_1",
        "patient_info": {"name": "Aarav", "age": "6 year", "sex": "male", "weight_kg": "20.0"},
        "vitals": {"temp": "100.4"},
        "allergies": [{"substance": "drug", "negated": True}],
        "chief_complaints": [{"symptom": "Khansi"}],
        "provisional_diagnosis": ["URTI"],
        "rx_items": [
            {
                "drug_name": "Crocin 500",
                "generic_name": "PARACETAMOL",
                "strength": "500 mg",
                "frequency": "1-0-1",
                "duration": "3 days",
                "notes": "half tablet, sirf bukhar hone par",
                "total_quantity": "3 tablets",
            }
        ],
        "advice": ["Warm fluids"],
        "follow_up": "3 days",
    }
    pdf_bytes = build_prescription_pdf(draft, {"doctor_name": "Dr. Sharma"})
    assert pdf_bytes.startswith(b"%PDF-")

    # Test Indian slang ICD-10 + AYUSH interaction advisory tools
    from backend.tools.clinical_reference import (
        annotate_medical_slang,
        check_ayush_interactions,
        format_slang_annotations_for_llm,
    )

    slang = annotate_medical_slang("Patient ko sugar ki bimari, pet mein jalan aur thalai vali hai")
    codes = {m["code"] for m in slang}
    assert {"E11", "K30", "R51"}.issubset(codes)
    assert all("start" in m and "end" in m and "language" in m for m in slang)
    assert "Medical Slang NLU Annotations" in format_slang_annotations_for_llm(slang)

    ayush = check_ayush_interactions(
        [
            {"generic_name": "WARFARIN SODIUM", "drug_name": "Acitrom"},
            {"generic_name": "LEVOTHYROXINE", "drug_name": "Thyronorm"},
        ],
        "Roz haldi, garlic doodh aur ashwagandha leta hai",
    )
    assert ayush[0]["severity"] == "critical"
    assert ayush[0]["herb"] == "ashwagandha"
    assert ayush[0]["drug_match"] == "levothyroxine"
    assert {"haldi", "garlic", "ashwagandha"} == {f["herb"] for f in ayush}

    # Verify template_sections + template_footer + active allergy safety guard
    import pymupdf

    active_draft = {**draft, "allergies": [{"substance": "Penicillin", "negated": False}], "red_flags": ["Chest pain"]}
    custom_pdf = build_prescription_pdf(
        active_draft,
        {
            "doctor_name": "Dr. Sharma",
            "consult_template": "pediatric",
            "template_sections": {
                "allergy": False,  # must still print because Penicillin is ACTIVE
                "vitals": False,
                "notes": False,
                "red_flags": False,
            },
            "template_footer": "Review if fever persists > 48h",
        },
    )
    pdf_text = "\n".join(p.get_text() for p in pymupdf.open(stream=custom_pdf, filetype="pdf"))
    assert "Penicillin (ACTIVE)" in pdf_text
    assert "Review if fever persists > 48h" in pdf_text
    assert "Chest pain" not in pdf_text
    assert "half tablet, sirf bukhar hone par" not in pdf_text

    client = TestClient(app)
    blocked = client.post("/api/export/pdf", json={"draft": {"doctor_approved": False}})
    assert blocked.status_code == 403
    ok = client.post("/api/export/pdf", json={"draft": draft})
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "application/pdf"
    assert ok.content.startswith(b"%PDF-")


def test_evidence_linker_devanagari_to_roman_cross_script() -> None:
    from backend.tools.evidence_linker import build_evidence_map, devanagari_to_roman

    assert devanagari_to_roman("राजीव") in {"rajiv", "rajiw"}
    assert devanagari_to_roman("दिल") == "dil"
    assert devanagari_to_roman("दर्द") == "dard"

    turns = [
        {
            "speaker_id": "SA",
            "role": "doctor",
            "text": "हेलो। सर मुझे हल्का दिल में दर्द होता है। राजीव, गो देर एंड चेक देर हार्ट टेस्ट।",
        }
    ]
    draft = {
        "speaker_roles": {"SA": "doctor"},
        "patient_info": {"name": "Rajiv"},
        "provisional_diagnosis": ["dil mein dard"],
    }
    ev = build_evidence_map(draft, turns)
    assert ev["patient_info.name"]["turn_index"] == 0
    assert ev["provisional_diagnosis.0"]["turn_index"] == 0


def test_gemini_embedding_2_tool_and_admin_registry(monkeypatch) -> None:
    from types import SimpleNamespace
    from fastapi.testclient import TestClient

    from backend.api import main as api_main
    from backend.tools import semantic_lookup

    def _fake_embed(texts, *, model="gemini-embedding-2", output_dimensionality=768, api_key=None):
        assert model == "gemini-embedding-2"
        # Query vector aligns with candidate 1 ('diabetes')
        return [
            [0.0, 1.0],
            [1.0, 0.0],
            [0.0, 0.95],
        ]

    monkeypatch.setattr(semantic_lookup, "embed_texts", _fake_embed)
    hit = semantic_lookup.semantic_best_match("madhumeh", ["hypertension", "diabetes"], min_score=0.65)
    assert hit is not None and hit["match"] == "diabetes"

    client = TestClient(api_main.app)
    ov = client.get("/api/admin/overview").json()
    emb = [t for t in ov["tool_registry"] if t["name"] == "match_semantic_candidates"]
    assert len(emb) == 1 and emb[0]["source_kind"] == "embedding"


def test_all_api_endpoints_require_api_key_when_configured(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from backend.api import main as api_main

    monkeypatch.setenv("DOCTOR_SCRIBE_API_KEY", "test-secret-key-123")
    client = TestClient(api_main.app)

    assert client.get("/api/health").status_code == 200
    for path in ("/api/capabilities", "/api/demos", "/api/patients", "/api/admin/overview"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"x-api-key": "test-secret-key-123"}).status_code == 200


def test_ip_rate_limit_blocks_doctor_id_rotation(monkeypatch) -> None:
    from types import SimpleNamespace
    from fastapi import HTTPException
    from backend.api import main as api_main

    monkeypatch.setenv("IP_RATE_LIMIT_RPM", "2")
    api_main._ip_rate_limiter._hits.clear()
    fake_req = SimpleNamespace(headers={"x-forwarded-for": "203.0.113.9"}, client=None)

    api_main._enforce_rate_limit("DR-ROTATE-1", fake_req)
    api_main._enforce_rate_limit("DR-ROTATE-2", fake_req)
    try:
        api_main._enforce_rate_limit("DR-ROTATE-3", fake_req)
        raise AssertionError("Expected 429 IP rate limit")
    except HTTPException as exc:
        assert exc.status_code == 429
    assert "https://doctor-scribe.netlify.app" in api_main._ALLOWED_ORIGINS


def test_memory_store_and_prior_allergy_conflict_rule(tmp_path) -> None:
    from backend.background import post_approve_orchestrator, save_doctor_settings
    from backend.harness.evidence.rules import PriorAllergyConflictRule
    from backend.harness.memory import SQLiteClinicalMemoryStore
    from backend.prompts import build_extraction_user_message

    db_path = tmp_path / "mem_ctx_test.sqlite"
    store = SQLiteClinicalMemoryStore(db_path=db_path)

    post_approve_orchestrator(
        session_id="ses_prev",
        doctor_id="DR-1",
        patient_id="PAT-99",
        raw_draft={"rx_items": []},
        approved_draft={
            "doctor_approved": True,
            "allergies": [{"substance": "penicillin", "negated": False, "source_quote": "penicillin rash"}],
            "provisional_diagnosis": ["Acute URTI"],
            "rx_items": [{"drug_name": "Dolo 650"}],
        },
        db_path=db_path,
    )
    ctx = store.load_consult_context("DR-1", "PAT-99")
    assert ctx.prior_visit_count == 1
    assert ctx.prior_allergies == ["penicillin"]
    assert "penicillin" in (ctx.patient_history or "").lower()

    msg = build_extraction_user_message(
        [{"speaker_id": "S0", "text": "Koi allergy nahi hai"}],
        doctor_preferences=ctx.doctor_preferences,
        patient_history=ctx.patient_history,
    )
    assert "<doctor_preferences>" in msg
    assert "<patient_prior_history>" in msg

    draft = {
        "prior_context": ctx.to_ui_summary(),
        "allergies": [{"substance": "drug", "negated": True, "source_quote": "Koi allergy nahi hai"}],
        "rx_items": [{"drug_name": "Penicillin G", "generic_name": "PENICILLIN", "speaker_id": "S0"}],
    }
    findings = PriorAllergyConflictRule().evaluate(draft, "Koi allergy nahi hai")
    assert len(findings) == 2
    assert draft["allergies"][0]["needs_verify"] is True
    assert draft["rx_items"][0]["needs_verify"] is True

    save_doctor_settings("DR-1", {"use_memory_context": False}, db_path=db_path)
    disabled_ctx = store.load_consult_context("DR-1", "PAT-99")
    assert disabled_ctx.enabled is False
    assert disabled_ctx.patient_history is None


def test_full_evaluator_and_async_eval_job_store(tmp_path, monkeypatch) -> None:
    import json
    from unittest.mock import AsyncMock, patch
    from types import SimpleNamespace
    from backend.background import create_eval_job, get_eval_job, list_eval_reports, save_eval_report, update_eval_job
    from backend.evals import DraftEvaluator

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    draft = {
        "transcript": [{"speaker_id": "S0", "text": "Dolo 650 1-0-1 3 days"}],
        "allergies": [],
        "rx_items": [
            {
                "drug_name": "Dolo 650",
                "generic_name": "PARACETAMOL",
                "total_quantity": "6 tablets",
                "source_quote": "Dolo 650 1-0-1 3 days",
            }
        ],
        "audit": {"latency_ms": 1400.0, "edits_count": 0, "cost_inr": 0.25},
    }
    mock_judge = AsyncMock(
        side_effect=[
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"score": 1.0, "passed": True, "detail": "ok"})))]),
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"missed_count": 0, "passed": True, "detail": "complete"})))]),
        ]
    )
    with patch("litellm.acompletion", mock_judge):
        report = asyncio.run(DraftEvaluator().evaluate_with_judges(draft, session_id="ses_e1", doctor_id="DR-1", patient_id="PAT-1")).to_dict()

    assert len(report["metrics"]) == 12
    assert report["metrics"]["e2e_latency_ms"]["value"] == 1400.0
    assert report["metrics"]["clinical_ambiguity_score"]["value"] == 1.0
    assert report["metrics"]["omission_check"]["value"] == 0

    db_path = tmp_path / "eval_store.sqlite"
    create_eval_job(job_id="eval_1", doctor_id="DR-1", db_path=db_path)
    update_eval_job("eval_1", status="completed", total_sessions=1, processed_sessions=1, finished=True, db_path=db_path)
    save_eval_report(session_id="ses_e1", doctor_id="DR-1", patient_id="PAT-1", created_at="2026-12-30", passed=True, metrics=report["metrics"], judges_run=True, db_path=db_path)
    assert get_eval_job("eval_1", db_path=db_path)["status"] == "completed"
    assert list_eval_reports("DR-1", db_path=db_path)["ses_e1"]["judges_run"] is True


def test_phase_1_75_harness_settings_complexity_and_non_samd_rule(monkeypatch) -> None:
    from backend.harness.complexity import ComplexityPolicy
    from backend.harness.config import HarnessSettings
    from backend.harness.evidence.rules import NonSaMDDiagnosisRule

    monkeypatch.setenv("DOCTOR_SCRIBE_API_KEY", "super-secret-value")
    settings = HarnessSettings.from_env()
    pub = settings.to_public_dict()
    assert pub["api_key_required"] is True
    assert "super-secret-value" not in str(pub)

    policy = ComplexityPolicy()
    routine = policy.assess(
        [{"speaker_id": "S0", "text": "Continue Dolo 650."}],
        {"rx_items": [{"drug_name": "Dolo 650"}], "allergies": []},
    )
    assert routine.level == "routine"
    assert routine.escalate_ai_judges is False

    complex_case = policy.assess(
        [
            {"speaker_id": "S0", "text": "Crocin 500 half tablet 3 days"},
            {"speaker_id": "S1", "text": "Bukhar hai"},
            {"speaker_id": "S2", "text": "Koi allergy nahi hai"},
        ],
        {"rx_items": [{"drug_name": "Crocin 500"}], "allergies": []},
    )
    assert complex_case.level == "complex"
    assert complex_case.escalate_ai_judges is True

    rule = NonSaMDDiagnosisRule()
    spoken_draft = {
        "speaker_roles": {"S0": "doctor"},
        "transcript": [{"speaker_id": "S0", "text": "Looks like viral fever."}],
        "provisional_diagnosis": ["Viral fever"],
    }
    assert rule.evaluate(spoken_draft, "Looks like viral fever.") == []

    inferred_draft = {
        "speaker_roles": {"S0": "doctor"},
        "transcript": [{"speaker_id": "S0", "text": "Take Dolo 650 for 3 days."}],
        "provisional_diagnosis": ["Dengue hemorrhagic fever"],
    }
    flagged = rule.evaluate(inferred_draft, "Take Dolo 650 for 3 days.")
    assert len(flagged) == 1
    assert flagged[0]["rule"] == "non_samd_diagnosis"


def test_icd10_lookup_and_fhir_condition_coding() -> None:
    from backend.tools.fhir_export import build_fhir_bundle
    from backend.tools.icd10_lookup import lookup_icd10

    assert lookup_icd10("Upper respiratory tract infection")["code"] == "J06.9"
    assert lookup_icd10("Hypertension")["code"] == "I10"
    assert lookup_icd10("completely_unknown_xyz_condition") is None

    bundle = build_fhir_bundle(
        {
            "doctor_approved": True,
            "provisional_diagnosis": ["Viral fever"],
            "allergies": [],
            "rx_items": [],
        },
        patient_id="PAT-ICD-1",
    )
    cond = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Condition")
    assert cond["code"]["coding"][0]["system"] == "http://hl7.org/fhir/sid/icd-10"
    assert cond["code"]["coding"][0]["code"] == "B34.9"


def test_lab_loinc_and_clinical_bench() -> None:
    from backend.evals.clinical_bench import run_clinical_bench
    from backend.tools.lab_loinc import normalize_lab_indicator, parse_lab_report_text

    hb = normalize_lab_indicator("Hb", 11.8, "gm/dl")
    assert hb["loinc_code"] == "718-7"
    assert hb["unit"] == "g/dL"

    parsed = parse_lab_report_text("HbA1c: 7.4 %\nFBS: 132 mg/dl")
    assert len(parsed) == 2
    assert parsed[0]["loinc_code"] == "4548-4"
    assert parsed[1]["loinc_code"] == "1558-6"

    bench = run_clinical_bench()
    assert bench["all_passed"] is True
    assert bench["total"] == 5


def test_drug_conflict_safety_rule() -> None:
    from backend.harness.evidence.rules import DrugConflictSafetyRule
    from backend.tools.rx_safety import extract_salt_tokens

    assert extract_salt_tokens("PARACETAMOL 500 MG + IBUPROFEN 400 MG") == [
        "PARACETAMOL",
        "IBUPROFEN",
    ]

    rule = DrugConflictSafetyRule()

    # Clean prescription -> silent pass
    clean = {
        "allergies": [{"substance": "penicillin", "negated": True}],
        "rx_items": [
            {"drug_name": "Dolo 650", "generic_name": "PARACETAMOL 650 MG"},
            {"drug_name": "Pan-D", "generic_name": "PANTOPRAZOLE 40 MG + DOMPERIDONE 30 MG"},
        ],
    }
    assert rule.evaluate(clean, "") == []

    # Active penicillin allergy vs Amoxicillin (class match) + duplicate PARACETAMOL salt
    conflict_draft = {
        "allergies": [{"substance": "penicillin", "negated": False}],
        "rx_items": [
            {"drug_name": "Augmentin 625", "generic_name": "AMOXICILLIN 500 MG + CLAVULANIC ACID 125 MG"},
            {"drug_name": "Dolo 650", "generic_name": "PARACETAMOL 650 MG"},
            {"drug_name": "Combiflam", "generic_name": "IBUPROFEN 400 MG + PARACETAMOL 325 MG"},
        ],
    }
    findings = rule.evaluate(conflict_draft, "")
    assert len(findings) == 2
    assert conflict_draft["rx_items"][0]["needs_verify"] is True
    assert "AMOXICILLIN" in conflict_draft["rx_items"][0]["verify_reason"]
    assert conflict_draft["rx_items"][1]["needs_verify"] is True
    assert conflict_draft["rx_items"][2]["needs_verify"] is True
    assert "Duplicate salt PARACETAMOL" in conflict_draft["rx_items"][1]["verify_reason"]


def test_agent_registry_identity_permissions_and_overview() -> None:
    from fastapi.testclient import TestClient
    from backend.api.main import app
    from backend.harness.agents import build_default_agent_registry

    reg = build_default_agent_registry()
    ids = [a.agent_id for a in reg.list_agents()]
    assert ids == [
        "react_intake_agent",
        "react_plan_agent",
        "react_repair_agent",
        "patient_qa_agent",
        "eval_judge_agent",
        "patient_portal_chat_agent",
    ]
    assert reg.can_use_tool("react_intake_agent", "lookup_indian_drug") is False
    assert reg.can_use_tool("patient_qa_agent", "lookup_indian_drug") is True
    assert reg.can_use_tool("patient_qa_agent", "mcp.fhir_ehr.save_bundle") is False

    from backend.harness.governance.policy import PolicyEngine

    pep = PolicyEngine()
    assert pep.check_tool_call("lookup_indian_drug", {}, agent_id="patient_qa_agent", agent_registry=reg)[0] is True
    assert pep.check_tool_call("mcp.fhir_ehr.save_bundle", {}, agent_id="patient_qa_agent", agent_registry=reg)[0] is False

    client = TestClient(app)
    caps = client.get("/api/capabilities").json()
    assert "patient_qa_agent" in caps["agents"]

    overview = client.get("/api/admin/overview").json()
    assert overview["harness_settings"]["max_retries_per_provider"] == 1
    assert len(overview["repair_chain"]) >= 1
    agent_map = {a["agent_id"]: a for a in overview["agent_registry"]}
    assert agent_map["react_repair_agent"]["requires_hitl"] is True
    assert agent_map["patient_qa_agent"]["max_model_calls"] == 4
    assert agent_map["patient_qa_agent"]["enabled"] is True
    assert "lookup_icd10_code" in agent_map["patient_qa_agent"]["allowed_tools"]

    patched = client.patch("/api/admin/agents/patient_qa_agent", json={"enabled": False, "max_model_calls": 3})
    assert patched.status_code == 403
    assert "Read-only lock" in patched.json()["message"]


def test_eval_judge_uses_harness_router_and_static_prompts(monkeypatch) -> None:
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch
    from backend.evals.evaluator import OmissionCheckJudgeMetric
    from backend.prompts import EVAL_OMISSION_SYSTEM_PROMPT

    assert "NEVER penalize DRAFT for unspoken clinical items" in EVAL_OMISSION_SYSTEM_PROMPT
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)

    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"missed_count": 0, "passed": True, "detail": "ok"})))]
    )
    mock_acomp = AsyncMock(return_value=mock_resp)
    with patch("litellm.acompletion", mock_acomp):
        res = asyncio.run(
            OmissionCheckJudgeMetric().run_judge(
                {"rx_items": [{"drug_name": "Pan-D"}]},
                "[S0 | doctor]: Pan-D subah khali pet 5 din lo.",
            )
        )

    assert res.passed is True
    assert res.value == 0
    sent_msgs = mock_acomp.await_args.kwargs["messages"]
    assert sent_msgs[0]["role"] == "system"
    assert sent_msgs[0]["content"] == EVAL_OMISSION_SYSTEM_PROMPT
    assert "<untrusted_transcript>" in sent_msgs[1]["content"]
    assert "<draft_json>" in sent_msgs[1]["content"]


def test_rx_quote_speaker_turn_mismatch_flagged() -> None:
    from backend.harness.evidence.rules import GroundingAndNegationRule

    transcript = [
        {"speaker_id": "S0", "text": "Koi drug allergy?"},
        {"speaker_id": "S2", "text": "Theek hai, Pan-D subah khali pet 5 din lo."},
    ]
    draft = {
        "speaker_roles": {"S0": "doctor", "S2": "patient"},
        "transcript": transcript,
        "allergies": [],
        "rx_items": [
            {
                "drug_name": "Pan-D",
                "speaker_id": "S0",
                "source_quote": "Pan-D subah khali pet 5 din lo",
            }
        ],
    }
    findings = GroundingAndNegationRule().evaluate(draft, "\n".join(t["text"] for t in transcript))
    assert len(findings) == 1
    assert draft["rx_items"][0]["needs_verify"] is True
    assert "S2:patient" in draft["rx_items"][0]["verify_reason"]


def test_clinical_reference_openfda_and_nrces_bhts(monkeypatch) -> None:
    from unittest.mock import MagicMock
    from fastapi.testclient import TestClient
    from backend.api.main import app
    from backend.harness.agents import build_default_agent_registry
    from backend.tools import clinical_reference

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self) -> dict:
            return self._payload

    calls = []

    def _fake_get(self, url, params=None, headers=None):
        calls.append((url, params))
        if "api.fda.gov" in url:
            return _FakeResp(
                200,
                {
                    "results": [
                        {
                            "boxed_warning": ["Hepatotoxicity risk if >4g/day."],
                            "contraindications": ["Severe hepatic impairment."],
                            "drug_interactions": ["Warfarin."],
                            "openfda": {"generic_name": ["ACETAMINOPHEN"]},
                        }
                    ]
                },
            )
        return _FakeResp(
            200,
            {
                "expansion": {
                    "contains": [
                        {"code": "387517004", "display": "Paracetamol", "system": "http://snomed.info/sct"}
                    ]
                }
            },
        )

    monkeypatch.setattr(clinical_reference.httpx.Client, "get", _fake_get)

    fda = clinical_reference.lookup_drug_safety_label("PARACETAMOL 650 MG")
    assert fda["found"] is True
    assert fda["query"] == "acetaminophen"
    assert "Hepatotoxicity" in fda["boxed_warning"]

    abdm = clinical_reference.lookup_abdm_terminology("Paracetamol")
    assert abdm["found"] is True
    assert abdm["matches"][0]["code"] == "387517004"

    reg = build_default_agent_registry()
    assert reg.can_use_tool("patient_qa_agent", "lookup_drug_safety_label") is True
    assert reg.can_use_tool("patient_qa_agent", "lookup_abdm_terminology") is True
    assert reg.can_use_tool("react_intake_agent", "lookup_drug_safety_label") is False

    ov = TestClient(app).get("/api/admin/overview").json()
    tool_names = [t["name"] for t in ov["tool_registry"]]
    assert "lookup_drug_safety_label" in tool_names
    assert "lookup_abdm_terminology" in tool_names


def test_openfda_rx_enrichment_and_fhir_abdm_codings(monkeypatch) -> None:
    from backend.tools import clinical_reference
    from backend.tools.fhir_export import build_fhir_bundle

    clinical_reference._FDA_CACHE.clear()
    clinical_reference._ABDM_CACHE.clear()

    def _fake_fda(salt: str, *, timeout: float = 3.5, use_cache: bool = True):
        if "warfarin" in salt.lower():
            return {
                "found": True,
                "boxed_warning": "Major or fatal bleeding risk.",
                "drug_interactions": "Increased INR with acetaminophen and NSAIDs.",
            }
        return {"found": True, "boxed_warning": None, "drug_interactions": None}

    def _fake_abdm(term: str, *, count: int = 1, timeout: float = 5.0, use_cache: bool = True):
        return {
            "found": True,
            "matches": [{"code": "387517004", "display": term, "system": "http://snomed.info/sct"}],
        }

    monkeypatch.setattr(clinical_reference, "lookup_drug_safety_label", _fake_fda)
    monkeypatch.setattr("backend.tools.fhir_export.lookup_abdm_terminology", _fake_abdm)

    rx_items = [
        {"drug_name": "Warf 5", "generic_name": "WARFARIN 5 MG"},
        {"drug_name": "Dolo 650", "generic_name": "PARACETAMOL 650 MG"},
    ]
    findings = clinical_reference.check_rx_openfda_safety(rx_items)
    assert any(f["rule"] == "openfda_safety_label" for f in findings)
    assert any(f["rule"] == "openfda_interaction" for f in findings)
    assert rx_items[0]["needs_verify"] is True
    assert "ACETAMINOPHEN" in rx_items[0]["verify_reason"]
    assert "Major or fatal bleeding" in rx_items[0]["safety_note"]

    bundle = build_fhir_bundle(
        {"provisional_diagnosis": ["Viral fever"], "rx_items": rx_items, "allergies": []},
        patient_id="PAT-ABDM-1",
        enrich_with_abdm=True,
    )
    cond = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Condition")
    assert any(c["system"] == "http://snomed.info/sct" for c in cond["code"]["coding"])
    med = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "MedicationRequest")
    assert med["medicationCodeableConcept"]["coding"][0]["code"] == "387517004"
