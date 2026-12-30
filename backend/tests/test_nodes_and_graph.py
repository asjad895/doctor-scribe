"""Unit tests for LangGraph nodes and full StateGraph pause/resume (zero API cost)."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from langgraph.types import Command

from backend.graph import build_default_ledger, build_langgraph_config, open_scribe_graph
from backend.harness.router import ProviderRouter
from backend.nodes.extract import (
    make_extract_intake_node,
    make_extract_node,
    make_extract_plan_node,
    merge_draft_node,
    route_after_extract,
    route_after_merge,
)
from backend.nodes.repair import make_repair_node, route_after_repair
from backend.nodes.transcribe import make_transcribe_node, route_after_transcribe
from backend.nodes.triage import route_after_triage, triage_node
from backend.nodes.validate import make_validate_node, route_after_validate
from backend.schemas import ClinicalIntakeSchema, ClinicalPlanSchema


def test_transcribe_node_clears_audio_and_handles_failure() -> None:
    fake_stt = SimpleNamespace(
        transcribe=AsyncMock(return_value=[{"speaker_id": "S0", "role": None, "text": "Bukhar hai"}])
    )
    with patch(
        "backend.nodes.transcribe.ProviderFactory.build_stt_chain",
        return_value=[("fake_stt", fake_stt)],
    ):
        node = make_transcribe_node(ProviderRouter())
        out = asyncio.run(node({"audio_bytes": b"webm-bytes", "mime_type": "audio/webm"}))

    assert out["audio_bytes"] is None
    assert out["stt_provider"] == "fake_stt"
    assert out["transcript"][0]["text"] == "Bukhar hai"
    assert route_after_transcribe(out) == "triage"

    # Empty / missing audio routes cleanly to END
    empty_out = asyncio.run(make_transcribe_node(ProviderRouter())({}))
    assert empty_out["audio_bytes"] is None
    assert route_after_transcribe(empty_out) == "__end__"


def test_triage_node_routing() -> None:
    bypass = asyncio.run(triage_node({"use_triage": False, "transcript": []}))
    assert bypass["is_clinical"] is True
    assert route_after_triage(bypass) == ["extract_intake", "extract_plan"]

    fake_noise = SimpleNamespace(is_clinical=AsyncMock(return_value=(False, "No clinical content")))
    with patch("backend.nodes.triage.ProviderFactory.build_triage", return_value=fake_noise):
        noise_out = asyncio.run(triage_node({"use_triage": True, "transcript": [{"speaker_id": "S0", "text": "hi"}]}))
    assert noise_out["is_clinical"] is False
    assert route_after_triage(noise_out) == "__end__"


def test_parallel_domain_extract_and_merge_nodes() -> None:
    transcript = [{"speaker_id": "S0", "text": "Dolo 650 subah-shaam paanch din lo"}]

    async def _domain_extract(_tr, *, idempotency_key=None, schema_cls=None, system_prompt=None):
        if schema_cls is ClinicalIntakeSchema:
            return {"speaker_roles": {"S0": "doctor"}, "allergies": [], "vitals": {"pulse": 78}}
        if schema_cls is ClinicalPlanSchema:
            return {
                "rx_items": [
                    {
                        "drug_name": "Dolo 650",
                        "frequency": "1-0-1",
                        "duration": "paanch din",
                        "speaker_id": "S0",
                        "source_quote": "Dolo 650 subah-shaam paanch din lo",
                    }
                ],
                "advice": ["Rest"],
            }
        raise AssertionError(f"Unexpected schema {schema_cls}")

    fake_llm = SimpleNamespace(extract=AsyncMock(side_effect=_domain_extract))
    router = ProviderRouter()
    with patch("backend.nodes.extract.ProviderFactory.build_llm_chain", return_value=[("fake_llm", fake_llm)]):
        intake_out = asyncio.run(make_extract_intake_node(router)({"transcript": transcript}))
        plan_out = asyncio.run(make_extract_plan_node(router)({"transcript": transcript}))

    merged = asyncio.run(merge_draft_node({"transcript": transcript, **intake_out, **plan_out}))
    assert route_after_merge(merged) == "validate"
    assert merged["draft"]["vitals"]["pulse"] == 78
    assert merged["draft"]["rx_items"][0]["drug_name"] == "Dolo 650"
    assert merged["draft"]["audit"]["intake_provider"] == "fake_llm"
    assert merged["draft"]["audit"]["plan_provider"] == "fake_llm"

    # Both domain branches failing -> draft is None -> routes to END
    both_failed = asyncio.run(
        merge_draft_node({"transcript": transcript, "intake_part": None, "plan_part": None})
    )
    assert both_failed["draft"] is None
    assert route_after_merge(both_failed) == "__end__"


def test_extract_and_validate_nodes_and_failure_routing() -> None:
    fake_llm = SimpleNamespace(
        extract=AsyncMock(
            return_value={
                "speaker_roles": {"S0": "doctor"},
                "rx_items": [
                    {
                        "drug_name": "Dolo 650",
                        "generic_name": "wrong-llm-salt",
                        "frequency": "1-0-1",
                        "duration": "paanch din",
                        "speaker_id": "S0",
                        "source_quote": "Dolo 650 subah-shaam paanch din lo",
                    }
                ],
                "allergies": [],
            }
        )
    )
    transcript = [{"speaker_id": "S0", "text": "Dolo 650 subah-shaam paanch din lo"}]
    ledger = build_default_ledger()

    with patch("backend.nodes.extract.ProviderFactory.build_llm_chain", return_value=[("fake_llm", fake_llm)]):
        ext_out = asyncio.run(make_extract_node(ProviderRouter())({"transcript": transcript}))

    assert route_after_extract(ext_out) == "validate"
    assert ext_out["draft"]["doctor_approved"] is False

    val_out = asyncio.run(
        make_validate_node(ledger)({**ext_out, "transcript": transcript})
    )
    rx = val_out["draft"]["rx_items"][0]
    assert rx["generic_name"] == "PARACETAMOL"
    assert rx["total_quantity"] == "10 tablets"
    assert val_out["hard_findings"] == []
    assert route_after_validate({**ext_out, **val_out}) == "doctor_review"

    # Total LLM failure -> draft is None -> routes to END
    failing_llm = SimpleNamespace(extract=AsyncMock(side_effect=RuntimeError("down")))
    with patch("backend.nodes.extract.ProviderFactory.build_llm_chain", return_value=[("fail_llm", failing_llm)]):
        fail_out = asyncio.run(make_extract_node(ProviderRouter())({"transcript": transcript}))
    assert fail_out["draft"] is None
    assert route_after_extract(fail_out) == "__end__"


def test_validate_routes_hard_findings_to_repair_and_caps_at_one() -> None:
    transcript = [
        {"speaker_id": "S0", "text": "Dolo 650 subah-shaam paanch din lo"},
        {"speaker_id": "S1", "text": "Koi allergy nahi hai"},
    ]
    ledger = build_default_ledger()

    bad_draft = {
        "speaker_roles": {"S0": "doctor"},  # missing S1 -> hard finding
        "allergies": [{"substance": "penicillin", "negated": False, "source_quote": "Koi allergy nahi hai"}],
        "rx_items": [],
        "transcript": transcript,
    }
    first_val = asyncio.run(
        make_validate_node(ledger)({"draft": bad_draft, "transcript": transcript, "repair_count": 0})
    )
    assert len(first_val["hard_findings"]) >= 1
    assert route_after_validate({**first_val, "repair_count": 0}) == "repair"

    # Capped at 1 retry even if hard findings persist
    assert route_after_validate({**first_val, "repair_count": 1}) == "doctor_review"

    # Advisory drug-catalog miss alone must NOT trigger repair
    advisory_draft = {
        "speaker_roles": {"S0": "doctor", "S1": "patient"},
        "allergies": [],
        "rx_items": [
            {
                "drug_name": "CompletelyUnknownBrandXYZ",
                "speaker_id": "S0",
                "source_quote": "Dolo 650 subah-shaam paanch din lo",
            }
        ],
        "transcript": transcript,
    }
    adv_val = asyncio.run(
        make_validate_node(ledger)({"draft": advisory_draft, "transcript": transcript, "repair_count": 0})
    )
    assert adv_val["hard_findings"] == []
    assert any(f["severity"] == "advisory" for f in adv_val["findings"])
    assert route_after_validate({**adv_val, "repair_count": 0}) == "doctor_review"


def test_repair_node_failure_keeps_original_draft() -> None:
    orig_draft = {"speaker_roles": {"S0": "doctor"}, "rx_items": [], "audit": {"llm_provider": "primary"}}
    failing_repair = SimpleNamespace(repair=AsyncMock(side_effect=RuntimeError("boom")))
    with patch("backend.nodes.repair.ProviderFactory.build_repair_chain", return_value=[("fail_rep", failing_repair)]):
        out = asyncio.run(
            make_repair_node(ProviderRouter())(
                {"draft": orig_draft, "transcript": [], "hard_findings": [{"reason": "x"}], "repair_count": 0}
            )
        )
    assert out["repair_count"] == 1
    assert out["repair_applied"] is False
    assert out["draft"]["audit"]["repair_status"] == "failed_kept_original"
    assert route_after_repair(out) == "doctor_review"


def test_graph_runs_repair_loop_and_resumes_hitl(tmp_path: Path) -> None:
    transcript = [
        {"speaker_id": "S0", "text": "Pan-D paanch din lo"},
        {"speaker_id": "S1", "text": "Koi allergy nahi hai"},
    ]

    async def _domain_extract(_tr, *, idempotency_key=None, schema_cls=None, system_prompt=None):
        if schema_cls is ClinicalIntakeSchema:
            return {
                "speaker_roles": {"S0": "doctor"},  # missing S1 triggers repair
                "vitals": {"bp_systolic": 130, "bp_diastolic": 80, "pulse": 76},
                "allergies": [{"substance": "penicillin", "negated": False, "source_quote": "Koi allergy nahi hai"}],
            }
        return {
            "rx_items": [
                {
                    "drug_name": "Pan-D",
                    "frequency": "1-0-0",
                    "duration": "paanch din",
                    "speaker_id": "S0",
                    "source_quote": "Pan-D paanch din lo",
                }
            ],
            "advice": [],
        }

    fixed_second = {
        "speaker_roles": {"S0": "doctor", "S1": "patient"},
        "vitals": {"bp_systolic": 130, "bp_diastolic": 80, "pulse": 76},
        "allergies": [{"substance": "penicillin", "negated": True, "source_quote": "Koi allergy nahi hai"}],
        "rx_items": [
            {
                "drug_name": "Pan-D",
                "frequency": "1-0-0",
                "duration": "paanch din",
                "speaker_id": "S0",
                "source_quote": "Pan-D paanch din lo",
            }
        ],
    }
    fake_llm = SimpleNamespace(extract=AsyncMock(side_effect=_domain_extract))
    fake_repair = SimpleNamespace(repair=AsyncMock(return_value=fixed_second))

    db_path = tmp_path / "test_checkpoints.sqlite"
    config = {"configurable": {"thread_id": "ses_test_001"}}

    async def _run() -> tuple[dict, dict]:
        async with open_scribe_graph(checkpoint_db=db_path) as graph:
            paused_state = await graph.ainvoke(
                {
                    "session_id": "ses_test_001",
                    "doctor_id": "DR-1",
                    "patient_id": "PAT-1",
                    "transcript": transcript,
                    "use_triage": False,
                },
                config=config,
            )
            approved_draft = dict(paused_state["draft"])
            resumed_state = await graph.ainvoke(
                Command(resume={"doctor_approved": True, "approved_draft": approved_draft}),
                config=config,
            )
            return paused_state, resumed_state

    with (
        patch("backend.nodes.extract.ProviderFactory.build_llm_chain", return_value=[("fake_llm", fake_llm)]),
        patch("backend.nodes.repair.ProviderFactory.build_repair_chain", return_value=[("fake_repair", fake_repair)]),
    ):
        paused, resumed = asyncio.run(_run())

    assert fake_repair.repair.await_count == 1
    assert paused["repair_count"] == 1
    assert paused["draft"]["audit"]["repaired_by"] == "fake_repair"
    assert paused["draft"]["speaker_roles"] == {"S0": "doctor", "S1": "patient"}
    assert paused["draft"]["allergies"][0]["negated"] is True
    assert paused["draft"]["doctor_approved"] is False
    assert paused["draft"]["rx_items"][0]["total_quantity"] == "5 tablets"
    assert paused["draft"]["vitals"]["bp_systolic"] == 130
    assert paused["hard_findings"] == []
    assert db_path.exists()
    assert resumed["doctor_approved"] is True
    assert resumed["draft"]["doctor_approved"] is True


def test_build_langgraph_config_metadata_and_safe_fallback(monkeypatch) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    cfg = build_langgraph_config(session_id="ses_42", doctor_id="DR-7", patient_id="PAT-9")
    assert cfg["configurable"]["thread_id"] == "ses_42"
    assert cfg["metadata"]["langfuse_session_id"] == "ses_42"
    assert cfg["metadata"]["langfuse_user_id"] == "DR-7"
    assert cfg["metadata"]["patient_id"] == "PAT-9"
    assert "callbacks" not in cfg


def test_react_runner_uses_create_react_agent_with_empty_tools() -> None:
    from backend.nodes.react_runner import invoke_react_json
    from backend.schemas import ClinicalPlanSchema

    fake_llm = SimpleNamespace(
        extract=AsyncMock(
            return_value={
                "rx_items": [{"drug_name": "Pan-D", "frequency": "1-0-0", "duration": "5 days", "speaker_id": "S0"}],
                "advice": ["Avoid spicy food"],
            }
        )
    )
    from backend.harness.governance.budget import EncounterBudgetTracker
    import backend.nodes.react_runner as rr

    with patch.object(rr, "create_react_agent", wraps=rr.create_react_agent) as spy_react:
        parsed, prov, _ = asyncio.run(
            invoke_react_json(
                router=ProviderRouter(),
                budget=EncounterBudgetTracker(),
                providers=[("fake_llm", fake_llm)],
                mode="extract",
                transcript=[{"speaker_id": "S0", "text": "Pan-D 5 din"}],
                schema_cls=ClinicalPlanSchema,
                system_prompt="Extract plan",
                user_message="Pan-D 5 din",
                name="react_plan_agent",
            )
        )

    assert spy_react.call_count == 1
    assert spy_react.call_args.kwargs["tools"] == []
    assert spy_react.call_args.kwargs["name"] == "react_plan_agent"
    assert prov == "fake_llm"
    assert parsed["rx_items"][0]["drug_name"] == "Pan-D"


def test_patient_qa_tools_persistence_and_multistep_reasoning(tmp_path: Path, monkeypatch) -> None:
    import json
    from backend.background import append_patient_qa_message, clear_patient_qa_messages, list_patient_qa_messages
    from backend.nodes.patient_qa import run_patient_qa_agent
    from backend.tools.patient_tools import extract_vitals_and_allergies, search_visits_records

    visits = [
        {
            "session_id": "ses_1",
            "created_at": "2026-12-20T10:00:00Z",
            "draft": {
                "vitals": {"bp_systolic": 140, "bp_diastolic": 90, "pulse": 82},
                "allergies": [{"substance": "penicillin", "negated": False, "source_quote": "penicillin rash"}],
                "provisional_diagnosis": ["Hypertension"],
                "rx_items": [{"drug_name": "Telma 40", "frequency": "1-0-0", "duration": "30 days"}],
            },
        }
    ]
    assert len(search_visits_records(visits, "Telma")) == 1
    va = extract_vitals_and_allergies(visits)
    assert va["vitals_timeline"][0]["bp_systolic"] == 140
    assert va["allergies"][0]["substance"] == "penicillin"

    db_path = tmp_path / "qa_hist.sqlite"
    append_patient_qa_message(doctor_id="DR-1", patient_id="PAT-1", role="doctor", content="Any allergy?", db_path=db_path)
    append_patient_qa_message(
        doctor_id="DR-1",
        patient_id="PAT-1",
        role="agent",
        content="Active penicillin allergy.",
        blocks=[{"type": "markdown", "content": "Active penicillin allergy."}],
        db_path=db_path,
    )
    msgs = list_patient_qa_messages("DR-1", "PAT-1", db_path=db_path)
    assert len(msgs) == 2
    assert clear_patient_qa_messages("DR-1", "PAT-1", db_path=db_path) == 2

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    tool_turn = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="",
                    tool_calls=[
                        SimpleNamespace(
                            id="call_1",
                            function=SimpleNamespace(name="get_patient_allergies_and_vitals", arguments="{}"),
                        )
                    ],
                )
            )
        ]
    )
    final_turn = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="**Active Allergy:** Penicillin (recorded 2026-12-20).",
                    tool_calls=None,
                )
            )
        ]
    )
    mock_acompletion = AsyncMock(side_effect=[tool_turn, final_turn])
    with patch("litellm.acompletion", mock_acompletion):
        res = asyncio.run(
            run_patient_qa_agent(
                patient_id="PAT-1",
                question="Any allergy history?",
                visits=visits,
                chat_history=msgs,
            )
        )

    assert mock_acompletion.await_count == 2
    assert "Penicillin" in res["answer"]
    assert res["blocks"][0]["type"] == "reasoning"
    assert "get_patient_allergies_and_vitals" in res["blocks"][0]["reasoning"]
    assert res["blocks"][1]["type"] == "markdown"
