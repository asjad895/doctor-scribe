"""Conditional 1-retry targeted LLM repair node (via ReAct agent, tools=[]) + routing."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict

from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.router import ProviderRouter
from backend.nodes.react_runner import invoke_react_json
from backend.prompts import REPAIR_SYSTEM_PROMPT, build_repair_user_message
from backend.providers.factory import ProviderFactory
from backend.schemas import EncounterDraftSchema


def make_repair_node(
    router: ProviderRouter,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    async def repair_node(state: Dict[str, Any]) -> Dict[str, Any]:
        previous_draft = dict(state.get("draft") or {})
        transcript = state.get("transcript") or previous_draft.get("transcript") or []
        hard_findings = list(state.get("hard_findings") or [])
        next_count = int(state.get("repair_count") or 0) + 1

        budget = EncounterBudgetTracker()
        repaired, provider_name, latency_ms = await invoke_react_json(
            router=router,
            budget=budget,
            providers=ProviderFactory.build_repair_chain(),
            mode="repair",
            transcript=transcript,
            schema_cls=EncounterDraftSchema,
            system_prompt=REPAIR_SYSTEM_PROMPT,
            user_message=build_repair_user_message(transcript, previous_draft, hard_findings),
            name="react_repair_agent",
            previous_draft=previous_draft,
            findings=hard_findings,
        )
        if not repaired:
            # Never lose or overwrite the existing draft when repair fails.
            audit = dict(previous_draft.get("audit") or {})
            audit["repair_count"] = next_count
            audit["repaired_by"] = None
            audit["repair_status"] = "failed_kept_original"
            previous_draft["audit"] = audit
            return {
                "draft": previous_draft,
                "repair_count": next_count,
                "repair_applied": False,
            }

        repaired["transcript"] = transcript
        repaired["doctor_approved"] = False
        audit = dict(previous_draft.get("audit") or {})
        audit["repair_count"] = next_count
        audit["repaired_by"] = provider_name
        audit["repair_latency_ms"] = latency_ms
        audit["repair_status"] = "applied"
        repaired["audit"] = audit
        return {
            "draft": repaired,
            "repair_count": next_count,
            "repair_applied": True,
        }

    return repair_node


def route_after_repair(state: Dict[str, Any]) -> str:
    # Always re-run deterministic validation on a newly repaired draft.
    # If repair failed and kept the original validated draft, go straight to doctor_review.
    return "validate" if state.get("repair_applied") else "doctor_review"
