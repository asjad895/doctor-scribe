"""Pure LiteLLM provider adapters (LLM gateway only — no agent or graph node logic).

Never imports backend.harness.*.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple, Type

from pydantic import BaseModel

from backend.prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    REPAIR_SYSTEM_PROMPT,
    TRIAGE_SYSTEM_PROMPT,
    build_extraction_user_message,
    build_repair_user_message,
    format_transcript,
    wrap_untrusted_transcript,
)
from backend.schemas import EncounterDraftSchema


class LiteLLMExtractor:
    """Structured JSON extractor backed by LiteLLM (supports Gemini, Gemma, OpenAI-compat, etc.)."""

    def __init__(
        self,
        *,
        name: str,
        model: str,
        api_key_env: Optional[str] = None,
        api_base: Optional[str] = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.name = name
        self.model = model
        self.api_key_env = api_key_env
        self.api_base = api_base
        self.timeout_seconds = timeout_seconds

    async def _complete_json(
        self,
        *,
        system_prompt: str,
        user_message: str,
        schema_cls: Type[BaseModel] = EncounterDraftSchema,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        import litellm  # type: ignore

        litellm.drop_params = True

        if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
            import importlib.util

            if importlib.util.find_spec("langfuse") is not None:
                if "langfuse" not in getattr(litellm, "success_callback", []):
                    litellm.success_callback = list(getattr(litellm, "success_callback", [])) + ["langfuse"]
                if "langfuse" not in getattr(litellm, "failure_callback", []):
                    litellm.failure_callback = list(getattr(litellm, "failure_callback", [])) + ["langfuse"]

        api_key = os.getenv(self.api_key_env) if self.api_key_env else None
        if self.api_key_env and not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "response_format": {"type": "json_object"},
            "timeout": self.timeout_seconds,
        }
        if api_key:
            kwargs["api_key"] = api_key
        if self.api_base:
            kwargs["api_base"] = self.api_base
        if idempotency_key:
            kwargs["extra_headers"] = {"Idempotency-Key": idempotency_key}

        # Live benchmarks showed json_object + post-validation with Pydantic schemas
        # is fast and accurate across LiteLLM providers (Sarvam 105B, Gemini, Gemma).
        resp = await litellm.acompletion(**kwargs)

        raw = resp.choices[0].message.content or "{}"
        parsed = json.loads(raw)
        data = schema_cls.model_validate(parsed).model_dump()
        if schema_cls is EncounterDraftSchema:
            data["doctor_approved"] = False
        return data

    async def complete_text(
        self,
        *,
        system_prompt: str,
        user_message: str,
        idempotency_key: Optional[str] = None,
    ) -> str:
        """Markdown/text completion via LiteLLM (for grounded Patient Q&A)."""
        import litellm  # type: ignore

        litellm.drop_params = True
        api_key = os.getenv(self.api_key_env) if self.api_key_env else None
        if self.api_key_env and not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "timeout": self.timeout_seconds,
        }
        if api_key:
            kwargs["api_key"] = api_key
        if self.api_base:
            kwargs["api_base"] = self.api_base
        if idempotency_key:
            kwargs["extra_headers"] = {"Idempotency-Key": idempotency_key}
        resp = await litellm.acompletion(**kwargs)
        return (resp.choices[0].message.content or "").strip()

    async def extract(
        self,
        transcript: List[Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
        schema_cls: Type[BaseModel] = EncounterDraftSchema,
        system_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self._complete_json(
            system_prompt=system_prompt or EXTRACTION_SYSTEM_PROMPT,
            user_message=build_extraction_user_message(transcript),
            schema_cls=schema_cls,
            idempotency_key=idempotency_key,
        )

    async def repair(
        self,
        transcript: List[Dict[str, Any]],
        previous_draft: Dict[str, Any],
        findings: List[Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self._complete_json(
            system_prompt=REPAIR_SYSTEM_PROMPT,
            user_message=build_repair_user_message(transcript, previous_draft, findings),
            idempotency_key=idempotency_key,
        )


class LiteLLMTriage:
    """Optional lightweight clinical-vs-chatter pre-check (e.g. Gemini Decision 2)."""

    def __init__(
        self,
        *,
        name: str = "gemini_decision_2",
        model: str = "gemini/gemini-decision-2",
        api_key_env: str = "GEMINI_API_KEY",
        timeout_seconds: float = 3.0,
    ) -> None:
        self.name = name
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    async def is_clinical(self, transcript: List[Dict[str, Any]]) -> Tuple[bool, str]:
        text = format_transcript(transcript)
        if len(text.split()) < 3:
            return False, "Transcript too short for clinical extraction"

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            return True, "triage_skipped_no_key"

        try:
            import litellm  # type: ignore

            if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
                if "langfuse" not in getattr(litellm, "success_callback", []):
                    litellm.success_callback = list(getattr(litellm, "success_callback", [])) + ["langfuse"]
                if "langfuse" not in getattr(litellm, "failure_callback", []):
                    litellm.failure_callback = list(getattr(litellm, "failure_callback", [])) + ["langfuse"]

            resp = await litellm.acompletion(
                model=self.model,
                api_key=api_key,
                timeout=self.timeout_seconds,
                messages=[
                    {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                    {"role": "user", "content": wrap_untrusted_transcript(transcript)},
                ],
            )
            verdict = (resp.choices[0].message.content or "").strip().upper()
            if verdict.startswith("NOISE"):
                return False, "No clinical content detected"
            return True, "clinical"
        except Exception:
            # Optional triage must never block a real consult.
            return True, "triage_skipped_error"
