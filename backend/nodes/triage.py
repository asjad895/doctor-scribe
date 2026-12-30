"""Triage node & conditional routing."""
from __future__ import annotations

from typing import Any, Dict, List, Union

from langgraph.graph import END

from backend.providers.factory import ProviderFactory


async def triage_node(state: Dict[str, Any]) -> Dict[str, Any]:
    if not state.get("use_triage", True):
        return {"is_clinical": True}
    triage = ProviderFactory.build_triage()
    is_clinical, note = await triage.is_clinical(state.get("transcript") or [])
    if not is_clinical:
        return {"is_clinical": False, "error": note}
    return {"is_clinical": True}


def route_after_triage(state: Dict[str, Any]) -> Union[List[str], str]:
    # Fan out to parallel domain-split extractors on the full transcript.
    return ["extract_intake", "extract_plan"] if state.get("is_clinical", True) else END
