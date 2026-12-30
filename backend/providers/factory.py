"""Factory building ordered STT, LLM, and Triage Strategy chains.

Never imports backend.harness.*.
"""
from __future__ import annotations

from typing import List, Tuple

from backend.providers.gemini_native import GeminiNativeExtractor
from backend.providers.llm_litellm import LiteLLMExtractor, LiteLLMTriage
from backend.providers.stt_adapters import (
    DEFAULT_OPD_KEYTERMS,
    AssemblyAISTT,
    GeminiTranscribeSTT,
    GroqWhisperSTT,
    SarvamSaarasSTT,
)


class ProviderFactory:
    """Central factory for Doctor Scribe provider chains (LiteLLM-first + custom adapters)."""

    @staticmethod
    def build_stt_chain(
        *,
        include_groq: bool = False,
        extra_keyterms: List[str] | None = None,
    ) -> List[Tuple[str, object]]:
        """Ordered STT fallback chain. Groq is disabled by default (org restricted)."""
        merged_keyterms = list(dict.fromkeys([*DEFAULT_OPD_KEYTERMS, *(extra_keyterms or [])]))
        chain: List[Tuple[str, object]] = [
            ("sarvam_saaras", SarvamSaarasSTT(keyterms=merged_keyterms)),
            ("gemini_transcribe_1", GeminiTranscribeSTT()),
            ("assemblyai", AssemblyAISTT()),
        ]
        if include_groq:
            chain.append(("groq_whisper_turbo", GroqWhisperSTT()))
        return chain

    @staticmethod
    def build_llm_chain() -> List[Tuple[str, object]]:
        return [
            (
                "gemini_3_1_flash_lite",
                LiteLLMExtractor(
                    name="gemini_3_1_flash_lite",
                    model="gemini/gemini-3.1-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "sarvam_105b",
                LiteLLMExtractor(
                    name="sarvam_105b",
                    model="openai/sarvam-105b",
                    api_key_env="SARVAM_API_KEY",
                    api_base="https://api.sarvam.ai/v1",
                ),
            ),
            (
                "gemini_3_5_flash_lite",
                LiteLLMExtractor(
                    name="gemini_3_5_flash_lite",
                    model="gemini/gemini-3.5-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "gemini_3_5_flash_lite_native",
                GeminiNativeExtractor(
                    name="gemini_3_5_flash_lite_native",
                    model="gemini-3.5-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "gemma_4_31b",
                LiteLLMExtractor(
                    name="gemma_4_31b",
                    model="gemini/gemma-4-31b-it",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "gemma_4_26b",
                LiteLLMExtractor(
                    name="gemma_4_26b",
                    model="gemini/gemma-4-26b-a4b-it",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
        ]

    @staticmethod
    def build_repair_chain() -> List[Tuple[str, object]]:
        """Ordered chain for the conditional 1-retry repair node (only hit on hard findings)."""
        return [
            (
                "gemini_3_1_flash_lite",
                LiteLLMExtractor(
                    name="gemini_3_1_flash_lite",
                    model="gemini/gemini-3.1-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "sarvam_105b",
                LiteLLMExtractor(
                    name="sarvam_105b",
                    model="openai/sarvam-105b",
                    api_key_env="SARVAM_API_KEY",
                    api_base="https://api.sarvam.ai/v1",
                ),
            ),
            (
                "gemini_3_5_flash_lite",
                LiteLLMExtractor(
                    name="gemini_3_5_flash_lite",
                    model="gemini/gemini-3.5-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
            (
                "gemini_3_5_flash_lite_native",
                GeminiNativeExtractor(
                    name="gemini_3_5_flash_lite_native",
                    model="gemini-3.5-flash-lite",
                    api_key_env="GEMINI_API_KEY",
                ),
            ),
        ]

    @staticmethod
    def build_triage() -> LiteLLMTriage:
        return LiteLLMTriage()
