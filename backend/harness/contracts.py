"""Shared OOP / SOLID contracts (Protocols) for the Doctor Scribe harness.

All providers, tools, memory backends, and safety rules depend on these
abstractions (Dependency Inversion Principle) so components can be swapped or
extended without modifying the LangGraph pipeline (Open/Closed Principle).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable


def _opaque_id(value: str) -> str:
    """One-way truncated SHA-256 hash so external traces never leak raw patient IDs."""
    raw = (value or "").strip()
    if not raw:
        return ""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class IdentityContext:
    """Immutable caller & agent identity envelope passed from API -> Harness -> LangGraph."""

    role: str  # "doctor" | "patient_portal" | "admin"
    actor_id: str
    doctor_id: str
    patient_id: str = ""
    session_id: str = ""
    agent_id: str = ""

    def to_trace_metadata(self) -> Dict[str, str]:
        """Privacy-safe metadata for LangGraph / Langfuse traces (hashes patient & actor IDs)."""
        return {
            "role": self.role,
            "actor_hash": _opaque_id(self.actor_id),
            "doctor_id": self.doctor_id,
            "patient_hash": _opaque_id(self.patient_id),
            "session_id": self.session_id,
            "agent_id": self.agent_id,
        }


@runtime_checkable
class STTProvider(Protocol):
    """Speech-to-text strategy returning verbatim mixed-script turns."""

    name: str
    supports_diarization: bool

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/webm",
        min_speakers: int = 2,
        max_speakers: int = 4,
    ) -> List[Dict[str, Any]]: ...


@runtime_checkable
class LLMExtractor(Protocol):
    """Structured clinical extraction strategy (LiteLLM-first or custom)."""

    name: str

    async def extract(
        self,
        transcript: List[Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]: ...


@runtime_checkable
class TriageProvider(Protocol):
    """Optional lightweight pre-check separating clinical speech from chatter."""

    name: str

    async def is_clinical(self, transcript: List[Dict[str, Any]]) -> Tuple[bool, str]: ...


@runtime_checkable
class MemoryStore(Protocol):
    """Swappable cross-session memory backend (InMemory in v1, Postgres/Redis in Phase 2)."""

    async def get(self, namespace: str, key: str) -> Optional[Dict[str, Any]]: ...
    async def put(self, namespace: str, key: str, value: Dict[str, Any]) -> None: ...
    async def delete(self, namespace: str, key: str) -> None: ...


@runtime_checkable
class PolicyEnforcer(Protocol):
    """Policy Enforcement Point (PEP) for exports, memory writes, and tool calls."""

    def check_export_allowed(self, draft: Dict[str, Any], export_kind: str) -> Tuple[bool, str]: ...
    def check_memory_write(self, tier: str, payload: Dict[str, Any]) -> Tuple[bool, str]: ...
    def check_tool_call(self, tool_name: str, params: Dict[str, Any]) -> Tuple[bool, str]: ...


@runtime_checkable
class EvidenceRule(Protocol):
    """Deterministic clinical safety rule (silent pass, verbose fail)."""

    name: str

    def evaluate(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]: ...
