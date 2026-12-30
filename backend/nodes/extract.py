"""Parallel schema-domain extraction nodes + merge node + routing to validation."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, Optional, Type

from langgraph.graph import END
from pydantic import BaseModel

from backend.background import format_doctor_preferences, get_doctor_settings
from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.router import ProviderRouter
from backend.harness.specialties import get_specialty_pack
from backend.nodes.react_runner import invoke_react_json
from backend.prompts import INTAKE_SYSTEM_PROMPT, PLAN_SYSTEM_PROMPT, build_extraction_user_message
from backend.providers.factory import ProviderFactory
from backend.schemas import ClinicalIntakeSchema, ClinicalPlanSchema, EncounterDraftSchema


def _make_domain_extract_node(
    router: ProviderRouter,
    *,
    schema_cls: Type[BaseModel],
    system_prompt: str,
    node_name: str,
    part_key: str,
    provider_key: str,
    latency_key: str,
    error_key: str,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    async def _domain_node(state: Dict[str, Any]) -> Dict[str, Any]:
        transcript = state.get("transcript") or []
        doctor_id = str(state.get("doctor_id") or "DR-DEFAULT")
        doctor_prefs = state.get("doctor_preferences") or format_doctor_preferences(doctor_id)
        patient_hist = state.get("patient_history")
        specialty_id = state.get("specialty") or get_doctor_settings(doctor_id).get("specialty")
        specialty_ctx = state.get("specialty_context") or get_specialty_pack(specialty_id).prompt_context or None
        budget = EncounterBudgetTracker()
        parsed, provider_name, latency_ms = await invoke_react_json(
            router=router,
            budget=budget,
            providers=ProviderFactory.build_llm_chain(),
            mode="extract",
            transcript=transcript,
            schema_cls=schema_cls,
            system_prompt=system_prompt,
            user_message=build_extraction_user_message(
                transcript,
                specialty_context=specialty_ctx,
                doctor_preferences=doctor_prefs,
                patient_history=patient_hist,
            ),
            name=node_name,
        )
        if parsed is None:
            return {
                part_key: None,
                provider_key: None,
                latency_key: latency_ms,
                error_key: f"{part_key} failed across all providers.",
            }
        return {
            part_key: dict(parsed),
            provider_key: provider_name,
            latency_key: latency_ms,
            error_key: None,
        }

    return _domain_node


def make_extract_intake_node(
    router: ProviderRouter,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    """Extract Domain A via LangGraph ReAct agent (tools=[])."""
    return _make_domain_extract_node(
        router,
        schema_cls=ClinicalIntakeSchema,
        system_prompt=INTAKE_SYSTEM_PROMPT,
        node_name="react_intake_agent",
        part_key="intake_part",
        provider_key="intake_provider",
        latency_key="intake_latency_ms",
        error_key="intake_error",
    )


def make_extract_plan_node(
    router: ProviderRouter,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    """Extract Domain B via LangGraph ReAct agent (tools=[])."""
    return _make_domain_extract_node(
        router,
        schema_cls=ClinicalPlanSchema,
        system_prompt=PLAN_SYSTEM_PROMPT,
        node_name="react_plan_agent",
        part_key="plan_part",
        provider_key="plan_provider",
        latency_key="plan_latency_ms",
        error_key="plan_error",
    )


async def merge_draft_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Merge parallel intake & plan domain outputs into a single EncounterDraft."""
    transcript = state.get("transcript") or []
    intake: Optional[Dict[str, Any]] = state.get("intake_part")
    plan: Optional[Dict[str, Any]] = state.get("plan_part")

    if intake is None and plan is None:
        return {
            "draft": None,
            "error": "Extraction failed across all providers. Verbatim transcript preserved for retry.",
            "findings": [],
            "hard_findings": [],
            "repair_count": 0,
            "repair_applied": False,
        }

    merged_raw: Dict[str, Any] = {**(intake or {}), **(plan or {})}
    draft = EncounterDraftSchema.model_validate(merged_raw).model_dump()
    draft["transcript"] = transcript
    draft["doctor_approved"] = False
    if state.get("prior_context"):
        draft["prior_context"] = state["prior_context"]

    intake_prov = state.get("intake_provider")
    plan_prov = state.get("plan_provider")
    primary_prov = intake_prov or plan_prov
    if intake_prov and plan_prov and intake_prov != plan_prov:
        primary_prov = f"{intake_prov}+{plan_prov}"

    draft["audit"] = {
        "llm_provider": primary_prov,
        "intake_provider": intake_prov,
        "plan_provider": plan_prov,
        "latency_ms": round(
            max(float(state.get("intake_latency_ms") or 0.0), float(state.get("plan_latency_ms") or 0.0)),
            1,
        ),
        "warnings_count": 0,
        "hard_findings_count": 0,
        "repair_count": 0,
        "repaired_by": None,
    }
    partial_err = state.get("intake_error") or state.get("plan_error")
    return {
        "draft": draft,
        "findings": [],
        "hard_findings": [],
        "repair_count": 0,
        "repair_applied": False,
        "error": partial_err if (intake is None or plan is None) else None,
    }


def route_after_merge(state: Dict[str, Any]) -> str:
    return "validate" if state.get("draft") is not None else END


def make_extract_node(
    router: ProviderRouter,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    """Legacy single-shot extraction helper (kept for compatibility)."""
    async def extract_node(state: Dict[str, Any]) -> Dict[str, Any]:
        transcript = state.get("transcript") or []
        budget = EncounterBudgetTracker()
        llm_chain = [
            (name, lambda idem, _p=prov: _p.extract(transcript, idempotency_key=idem))
            for name, prov in ProviderFactory.build_llm_chain()
        ]
        outcome = await router.run_chain(llm_chain, budget=budget, max_retries_per_provider=0)
        if not outcome.ok:
            return {
                "draft": None,
                "error": "Extraction failed across all providers. Verbatim transcript preserved for retry.",
                "findings": [],
                "hard_findings": [],
                "repair_count": 0,
            }

        draft: Dict[str, Any] = dict(outcome.value or {})
        draft["transcript"] = transcript
        draft["doctor_approved"] = False
        draft["audit"] = {
            "llm_provider": outcome.provider_name,
            "latency_ms": round(budget.elapsed_sec * 1000, 1),
            "warnings_count": 0,
            "hard_findings_count": 0,
            "repair_count": 0,
            "repaired_by": None,
        }
        return {
            "draft": draft,
            "findings": [],
            "hard_findings": [],
            "repair_count": 0,
            "repair_applied": False,
            "error": None,
        }

    return extract_node


def route_after_extract(state: Dict[str, Any]) -> str:
    return "validate" if state.get("draft") is not None else END
