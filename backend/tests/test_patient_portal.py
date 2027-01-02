"""Unit tests for Follow-Up Enhancements Phase 2: Patient Portal helpers & API gates."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.tools.patient_portal import (
    build_grade6_patient_summary,
    issue_portal_token,
    verify_portal_token,
)


def test_portal_token_sign_verify_and_tamper() -> None:
    token, exp = issue_portal_token(patient_id="PAT-123", session_id="ses_abc", ttl_seconds=3600)
    assert exp > 0
    assert "PAT-123" not in token
    parsed = verify_portal_token(token)
    assert parsed is not None
    assert parsed["patient_id"] == "PAT-123"
    assert parsed["session_id"] == "ses_abc"

    # Tampered signature rejected
    assert verify_portal_token(token[:-2] + ("AA" if not token.endswith("AA") else "BB")) is None
    assert verify_portal_token("not-a-valid-token") is None

    # Revocation (`jti`) blocks token immediately
    from backend.tools.patient_portal import revoke_portal_token_id
    from backend.harness.contracts import IdentityContext

    assert parsed["jti"]
    revoke_portal_token_id(parsed["jti"])
    assert verify_portal_token(token) is None

    # External trace metadata hashes patient & actor IDs (zero raw patient ID leakage)
    ctx = IdentityContext(
        role="patient_portal",
        actor_id="patient:PAT-123",
        doctor_id="DR-1",
        patient_id="PAT-123",
        session_id="ses_abc",
        agent_id="patient_portal_chat_agent",
    )
    meta = ctx.to_trace_metadata()
    assert "PAT-123" not in str(meta)
    assert len(meta["patient_hash"]) == 12
    assert len(meta["actor_hash"]) == 12


def test_grade6_patient_summary_languages_and_schedule() -> None:
    draft = {
        "patient_info": {"name": "Meena"},
        "rx_items": [
            {
                "drug_name": "Metformin 500",
                "generic_name": "METFORMIN",
                "strength": "500 mg",
                "frequency": "1-0-1",
                "timing": "after_food",
                "duration": "30 days",
                "total_quantity": "60 tablets",
            },
            {
                "drug_name": "Dolo 650",
                "generic_name": "PARACETAMOL",
                "frequency": "SOS",
                "timing": "after_food",
            },
        ],
        "advice": ["Drink plenty of water"],
        "follow_up": "1 month",
        "red_flags": ["Dizziness or palpitations"],
    }
    hi = build_grade6_patient_summary(draft, lang="hi", portal_url="https://example.com/p/abc")
    assert "नमस्ते Meena" in hi["summary_text"]
    assert hi["medicines"][0]["schedule"]["morning"] is True
    assert hi["medicines"][0]["schedule"]["afternoon"] is False
    assert hi["medicines"][0]["schedule"]["night"] is True
    assert hi["medicines"][1]["schedule"]["as_needed"] is True
    assert "https://example.com/p/abc" in hi["summary_text"]

    en = build_grade6_patient_summary(draft, lang="en")
    assert "Morning · Night" in en["summary_text"]
    assert "After food" in en["summary_text"]


def test_patient_portal_api_hitl_gate_and_invalid_token() -> None:
    from backend.api.main import app

    client = TestClient(app)
    blocked = client.post("/api/patient-portal/links", json={"draft": {"doctor_approved": False}})
    assert blocked.status_code == 403

    ok = client.post(
        "/api/patient-portal/links",
        json={
            "draft": {
                "doctor_approved": True,
                "patient_id": "PAT-PORTAL-1",
                "session_id": "ses_portal_1",
                "rx_items": [{"drug_name": "Dolo 650", "frequency": "1-0-1"}],
            },
            "lang": "hinglish",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["portal_path"].startswith("/p/")
    assert "Subah · Raat" in body["whatsapp_message"]

    bad_read = client.get("/api/patient-portal/invalid.token")
    assert bad_read.status_code == 401


def test_patient_portal_red_flag_and_chat_gate() -> None:
    from backend.api.main import app
    from backend.tools.patient_portal import build_patient_chat_fallback, detect_patient_red_flag

    assert detect_patient_red_flag("I have severe chest pain") == "chest pain"
    assert detect_patient_red_flag("saans lene mein takleef hai") == "saans"
    assert detect_patient_red_flag("When to take Dolo 650?") is None

    ans = build_patient_chat_fallback(
        "When should I take Metformin?",
        {
            "rx_items": [
                {
                    "drug_name": "Metformin 500",
                    "generic_name": "METFORMIN",
                    "frequency": "1-0-1",
                    "timing": "after_food",
                    "duration": "30 days",
                }
            ]
        },
        lang="en",
        doctor_name="Dr. Sharma",
    )
    assert "Metformin 500" in ans and "Dr. Sharma" in ans

    client = TestClient(app)
    token, _ = issue_portal_token(patient_id="PAT-CHAT-1", session_id="ses_chat_1")
    blocked = client.post(
        f"/api/patient-portal/{token}/ask?doctor_id=DR-TEST-OFF",
        json={"question": "When to take Dolo?"},
    )
    assert blocked.status_code == 403


def test_agent_memory_manager_and_registry_scopes() -> None:
    from backend.harness.agents import build_default_agent_registry
    from backend.harness.memory_manager import AgentMemoryManager, MemoryPolicy

    mgr = AgentMemoryManager(MemoryPolicy(scopes=("approved_visit_only", "session_turns"), max_turns=2))
    assert mgr.allows_scope("approved_visit_only") is True
    assert mgr.allows_scope("patient_approved_history") is False
    turns = mgr.window_turns(
        [
            {"role": "user", "text": "one"},
            {"role": "assistant", "text": "two"},
            {"role": "system", "text": "should be stripped"},
            {"role": "user", "text": "three"},
        ]
    )
    assert turns == [("user", "three")]

    no_mem = AgentMemoryManager(MemoryPolicy(scopes=()))
    assert no_mem.window_turns([{"role": "user", "text": "hi"}]) == []

    reg = build_default_agent_registry()
    portal_spec = reg.get("patient_portal_chat_agent")
    assert portal_spec is not None
    assert portal_spec.memory_scopes == ("approved_visit_only", "session_turns")
    assert reg.get("eval_judge_agent").memory_scopes == ()
    assert "memory_scopes" in portal_spec.to_public_dict()
