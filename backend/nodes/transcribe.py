"""Transcription LangGraph node & conditional routing."""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional

from langgraph.graph import END

from backend.background import get_doctor_keyterms
from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.router import ProviderRouter
from backend.providers.factory import ProviderFactory


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    router: ProviderRouter,
    mime_type: str = "audio/webm",
    extra_keyterms: Optional[List[str]] = None,
) -> Dict[str, Any]:
    budget = EncounterBudgetTracker()
    stt_chain = [
        (name, lambda _idem, _p=prov: _p.transcribe(audio_bytes, mime_type=mime_type))
        for name, prov in ProviderFactory.build_stt_chain(extra_keyterms=extra_keyterms)
    ]
    outcome = await router.run_chain(stt_chain, budget=budget, max_retries_per_provider=1)
    return {
        "ok": outcome.ok,
        "transcript": outcome.value or [],
        "provider": outcome.provider_name,
        "errors": outcome.errors,
        "latency_ms": round(budget.elapsed_sec * 1000, 1),
    }


def make_transcribe_node(
    router: ProviderRouter,
) -> Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]:
    """Create the LangGraph transcribe node.

    - If `transcript` is already in state (demo/paste), passes through with zero STT cost.
    - If `audio_bytes` is provided, runs the STT fallback chain and clears `audio_bytes`
      so raw audio is never retained in SqliteSaver checkpoints.
    """

    async def transcribe_node(state: Dict[str, Any]) -> Dict[str, Any]:
        existing = state.get("transcript") or []
        if existing:
            return {"transcript": existing, "audio_bytes": None}

        audio_bytes = state.get("audio_bytes")
        if not audio_bytes:
            return {"transcript": [], "audio_bytes": None, "error": "No audio or transcript provided."}

        doctor_id = str(state.get("doctor_id") or "DR-DEFAULT")
        result = await transcribe_audio(
            audio_bytes,
            router=router,
            mime_type=str(state.get("mime_type") or "audio/webm"),
            extra_keyterms=get_doctor_keyterms(doctor_id),
        )
        if not result.get("ok") or not result.get("transcript"):
            return {
                "transcript": [],
                "audio_bytes": None,
                "stt_provider": result.get("provider"),
                "error": "Audio unclear or transcription failed across all STT providers.",
            }
        return {
            "transcript": result["transcript"],
            "audio_bytes": None,
            "stt_provider": result.get("provider"),
            "error": None,
        }

    return transcribe_node


def route_after_transcribe(state: Dict[str, Any]) -> str:
    return "triage" if (state.get("transcript") or []) else END
