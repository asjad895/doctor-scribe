"""Native Google GenAI Interactions API extractor with Pydantic JSON Schema enforcement.

Uses `client.aio.interactions.create` (no deprecated sampling params, `store=False`
for clinical privacy) so Gemini enforces `EncounterDraftSchema` natively instead
of relying on LiteLLM's OpenAI-compat translation.

Never imports backend.harness.*.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel

from backend.prompts import (
    EXTRACTION_SYSTEM_PROMPT,
    REPAIR_SYSTEM_PROMPT,
    build_extraction_user_message,
    build_repair_user_message,
)
from backend.schemas import EncounterDraftSchema


class GeminiNativeExtractor:
    """Native Gemini Interactions API structured extractor backed by Pydantic."""

    def __init__(
        self,
        *,
        name: str = "gemini_3_5_flash_lite_native",
        model: str = "gemini-3.5-flash-lite",
        api_key_env: str = "GEMINI_API_KEY",
        timeout_seconds: float = 5.0,
    ) -> None:
        self.name = name
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    async def _create_structured(
        self,
        *,
        system_instruction: str,
        user_input: str,
        schema_cls: Type[BaseModel] = EncounterDraftSchema,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        from google import genai  # type: ignore

        client = genai.Client(api_key=api_key)
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "system_instruction": system_instruction,
            "input": user_input,
            "store": False,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            "timeout": self.timeout_seconds,
        }
        if idempotency_key:
            kwargs["extra_headers"] = {"Idempotency-Key": idempotency_key}

        interaction = await asyncio.wait_for(
            client.aio.interactions.create(**kwargs),
            timeout=self.timeout_seconds,
        )
        raw_text = interaction.output_text or "{}"
        data = schema_cls.model_validate_json(raw_text).model_dump()
        if schema_cls is EncounterDraftSchema:
            data["doctor_approved"] = False
        return data

    async def extract(
        self,
        transcript: List[Dict[str, Any]],
        *,
        idempotency_key: Optional[str] = None,
        schema_cls: Type[BaseModel] = EncounterDraftSchema,
        system_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await self._create_structured(
            system_instruction=system_prompt or EXTRACTION_SYSTEM_PROMPT,
            user_input=build_extraction_user_message(transcript),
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
        return await self._create_structured(
            system_instruction=REPAIR_SYSTEM_PROMPT,
            user_input=build_repair_user_message(transcript, previous_draft, findings),
            idempotency_key=idempotency_key,
        )
