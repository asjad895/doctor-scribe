"""Recoverable LangGraph StateGraph workflow for Doctor Scribe.

Assembles modular nodes from backend/nodes/ and compiles with AsyncSqliteSaver
so `await graph.ainvoke(...)` works non-blockingly under FastAPI and every step:
  transcribe -> triage -> [extract_intake || extract_plan] -> merge_draft
    -> validate -> [repair -> validate] -> doctor_review -> export
is visible as a distinct node in LangGraph / Langfuse traces.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent

from backend.harness.evidence import (
    DrugAndRule65Rule,
    EvidenceLedger,
    GroundingAndNegationRule,
    NonSaMDDiagnosisRule,
    PriorAllergyConflictRule,
    DrugConflictSafetyRule,
)
from backend.harness.router import ProviderRouter
from backend.nodes import (
    doctor_review_node,
    export_node,
    make_extract_intake_node,
    make_extract_plan_node,
    make_repair_node,
    make_transcribe_node,
    make_validate_node,
    merge_draft_node,
    route_after_merge,
    route_after_repair,
    route_after_transcribe,
    route_after_triage,
    route_after_validate,
    triage_node,
)
from backend.prompts import EXTRACTION_SYSTEM_PROMPT
from backend.tools.drug_lookup import IndianDrugCatalog

_CHECKPOINT_DB = Path(__file__).resolve().parent / "langgraph_checkpoints.sqlite"
_DEFAULT_CATALOG_CSV = Path(__file__).resolve().parent / "data" / "indian_medicine_data.csv"


class ScribeState(TypedDict, total=False):
    session_id: str
    doctor_id: str
    patient_id: str
    audio_bytes: Optional[bytes]
    mime_type: Optional[str]
    stt_provider: Optional[str]
    transcript: List[Dict[str, Any]]
    use_triage: bool
    is_clinical: bool
    error: Optional[str]
    doctor_preferences: Optional[str]
    patient_history: Optional[str]
    prior_context: Optional[Dict[str, Any]]
    intake_part: Optional[Dict[str, Any]]
    intake_provider: Optional[str]
    intake_latency_ms: float
    intake_error: Optional[str]
    plan_part: Optional[Dict[str, Any]]
    plan_provider: Optional[str]
    plan_latency_ms: float
    plan_error: Optional[str]
    draft: Optional[Dict[str, Any]]
    findings: List[Dict[str, Any]]
    hard_findings: List[Dict[str, Any]]
    repair_count: int
    repair_applied: bool
    doctor_approved: bool


def build_default_ledger(catalog: Optional[IndianDrugCatalog] = None) -> EvidenceLedger:
    """Create the deterministic clinical safety ledger (loads catalog CSV once)."""
    cat = catalog or IndianDrugCatalog(
        csv_path=_DEFAULT_CATALOG_CSV if _DEFAULT_CATALOG_CSV.exists() else None
    )
    return EvidenceLedger(
        rules=[
            DrugAndRule65Rule(cat),
            GroundingAndNegationRule(),
            PriorAllergyConflictRule(),
            DrugConflictSafetyRule(),
            NonSaMDDiagnosisRule(),
        ]
    )


def build_react_extractor(model: Any, *, tools: Optional[List[Any]] = None):
    """Build a LangGraph ReAct agent (tools defaults to [] until Phase 2 tools are enabled)."""
    return create_react_agent(
        model=model,
        tools=list(tools or []),
        prompt=EXTRACTION_SYSTEM_PROMPT,
    )


def build_scribe_state_graph(
    *,
    router: Optional[ProviderRouter] = None,
    ledger: Optional[EvidenceLedger] = None,
) -> StateGraph:
    """Build the uncompiled StateGraph (caller compiles with an async checkpointer)."""
    active_router = router or ProviderRouter()
    active_ledger = ledger or build_default_ledger()

    builder = StateGraph(ScribeState)
    builder.add_node("transcribe", make_transcribe_node(active_router))
    builder.add_node("triage", triage_node)
    builder.add_node("extract_intake", make_extract_intake_node(active_router))
    builder.add_node("extract_plan", make_extract_plan_node(active_router))
    builder.add_node("merge_draft", merge_draft_node)
    builder.add_node("validate", make_validate_node(active_ledger))
    builder.add_node("repair", make_repair_node(active_router))
    # Phase 2 extension point: register ToolNode(mcp_tools) here for open-ended EMR/lab queries.
    builder.add_node("doctor_review", doctor_review_node)
    builder.add_node("export", export_node)

    builder.add_edge(START, "transcribe")
    builder.add_conditional_edges("transcribe", route_after_transcribe, {"triage": "triage", END: END})
    builder.add_conditional_edges(
        "triage",
        route_after_triage,
        {"extract_intake": "extract_intake", "extract_plan": "extract_plan", END: END},
    )
    builder.add_edge("extract_intake", "merge_draft")
    builder.add_edge("extract_plan", "merge_draft")
    builder.add_conditional_edges("merge_draft", route_after_merge, {"validate": "validate", END: END})
    builder.add_conditional_edges(
        "validate",
        route_after_validate,
        {"repair": "repair", "doctor_review": "doctor_review"},
    )
    builder.add_conditional_edges(
        "repair",
        route_after_repair,
        {"validate": "validate", "doctor_review": "doctor_review"},
    )
    builder.add_edge("doctor_review", "export")
    builder.add_edge("export", END)
    return builder


def build_langgraph_config(
    *,
    session_id: str,
    doctor_id: str = "DR-DEFAULT",
    patient_id: str = "",
) -> Dict[str, Any]:
    """Build LangGraph run config with thread_id and optional Langfuse CallbackHandler."""
    config: Dict[str, Any] = {
        "configurable": {"thread_id": session_id},
        "metadata": {
            "langfuse_session_id": session_id,
            "langfuse_user_id": doctor_id,
            "patient_id": patient_id,
        },
    }
    if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
        try:
            from langfuse.langchain import CallbackHandler  # type: ignore

            config["callbacks"] = [CallbackHandler()]
        except Exception:
            # Never break clinical requests if optional langchain/langfuse handler is unavailable.
            pass
    return config


@asynccontextmanager
async def open_scribe_graph(
    *,
    router: Optional[ProviderRouter] = None,
    ledger: Optional[EvidenceLedger] = None,
    checkpoint_db: Path = _CHECKPOINT_DB,
) -> AsyncIterator[Any]:
    """Open the compiled StateGraph backed by AsyncSqliteSaver (WAL mode)."""
    builder = build_scribe_state_graph(router=router, ledger=ledger)
    async with AsyncSqliteSaver.from_conn_string(str(checkpoint_db)) as checkpointer:
        await checkpointer.conn.execute("PRAGMA journal_mode=WAL;")
        yield builder.compile(checkpointer=checkpointer)
