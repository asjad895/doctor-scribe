"""Small, fast unit tests for LLM & STT providers (mocked, zero API cost)."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.providers.factory import ProviderFactory
from backend.providers.gemini_native import GeminiNativeExtractor
from backend.providers.llm_litellm import LiteLLMExtractor, LiteLLMTriage
from backend.providers.stt_adapters import (
    GeminiTranscribeSTT,
    GroqWhisperSTT,
    SarvamSaarasSTT,
)


def _mock_llm_response(payload: dict) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
    )


def test_factory_chains_configured() -> None:
    stt_names = [n for n, _ in ProviderFactory.build_stt_chain()]
    llm_names = [n for n, _ in ProviderFactory.build_llm_chain()]
    assert stt_names == ["sarvam_saaras", "gemini_transcribe_1", "assemblyai"]
    assert "groq_whisper_turbo" not in stt_names
    assert [n for n, _ in ProviderFactory.build_stt_chain(include_groq=True)][-1] == "groq_whisper_turbo"
    assert llm_names[0] == "gemini_3_1_flash_lite"
    assert "gemini_3_5_flash_lite" in llm_names
    assert "gemini_3_5_flash_lite_native" in llm_names
    assert "sarvam_105b" in llm_names
    repair_names = [n for n, _ in ProviderFactory.build_repair_chain()]
    assert repair_names[0] == "gemini_3_1_flash_lite"
    assert "gemini_3_5_flash_lite_native" in repair_names
    assert "sarvam_105b" in repair_names


def test_litellm_extractor_json_object_validation() -> None:
    valid_payload = {
        "patient_info": {"name": "Ramesh", "age": 42, "sex": "M", "weight_kg": 70},
        "speaker_roles": {"S0": "doctor"},
        "chief_complaints": ["fever"],
        "rx_items": [{"drug_name": "Dolo 650", "frequency": "1-0-1", "duration": "3 days", "speaker_id": "S0"}],
    }
    mock_acompletion = AsyncMock(return_value=_mock_llm_response(valid_payload))
    extractor = LiteLLMExtractor(name="test_llm", model="gemini/gemini-3.5-flash-lite")

    with patch("litellm.acompletion", mock_acompletion):
        result = asyncio.run(
            extractor.extract([{"speaker_id": "S0", "text": "Dolo 650 1-0-1 3 days"}])
        )

    assert mock_acompletion.await_count == 1
    assert "temperature" not in mock_acompletion.await_args.kwargs
    assert result["doctor_approved"] is False
    assert result["patient_info"]["age"] == "42"
    assert result["chief_complaints"][0]["symptom"] == "fever"
    assert result["rx_items"][0]["drug_name"] == "Dolo 650"


def test_gemini_native_extractor_schema_and_privacy(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    payload = {
        "speaker_roles": {"S0": "doctor", "S1": "patient"},
        "rx_items": [{"drug_name": "Pan-D", "frequency": "1-0-0", "duration": "5 days", "speaker_id": "S0"}],
    }
    fake_create = AsyncMock(return_value=SimpleNamespace(output_text=json.dumps(payload)))
    fake_client = SimpleNamespace(aio=SimpleNamespace(interactions=SimpleNamespace(create=fake_create)))

    with patch("google.genai.Client", return_value=fake_client):
        result = asyncio.run(
            GeminiNativeExtractor().extract([{"speaker_id": "S0", "text": "Pan-D subah 5 din"}])
        )
        repaired = asyncio.run(
            GeminiNativeExtractor().repair(
                [{"speaker_id": "S0", "text": "Pan-D subah 5 din"}],
                result,
                [{"rule": "grounding_and_negation", "reason": "missing source_quote"}],
            )
        )
        # Domain-scoped schema_cls override works natively too
        from backend.schemas import ClinicalPlanSchema

        plan_only = asyncio.run(
            GeminiNativeExtractor().extract(
                [{"speaker_id": "S0", "text": "Pan-D subah 5 din"}],
                schema_cls=ClinicalPlanSchema,
            )
        )

    assert fake_create.await_count == 3
    call_kwargs = fake_create.await_args_list[0].kwargs
    assert call_kwargs["store"] is False
    assert "temperature" not in call_kwargs
    assert call_kwargs["response_format"]["type"] == "text"
    assert call_kwargs["response_format"]["mime_type"] == "application/json"
    assert "properties" in call_kwargs["response_format"]["schema"]
    assert result["doctor_approved"] is False
    assert result["rx_items"][0]["drug_name"] == "Pan-D"
    assert repaired["speaker_roles"]["S1"] == "patient"
    assert "rx_items" in plan_only
    assert "vitals" not in plan_only


def test_litellm_triage_short_transcript() -> None:
    triage = LiteLLMTriage()
    is_clinical, reason = asyncio.run(triage.is_clinical([{"speaker_id": "S0", "text": "hello"}]))
    assert is_clinical is False
    assert "short" in reason.lower()


def test_sarvam_stt_codemix_and_metadata(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    captured = {}

    def _resp(data: dict) -> SimpleNamespace:
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: data)

    class _FakeClient:
        def __init__(self, *args, **kwargs): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False

        async def post(self, url, *args, **kwargs):
            if url.endswith("/job/v1"):
                captured["job_parameters"] = kwargs["json"]["job_parameters"]
                return _resp({"job_id": "job_1", "storage_container_type": "AWS"})
            if url.endswith("/upload-files"):
                return _resp({"upload_urls": {"consult.wav": {"file_url": "https://upload.example/1"}}})
            if url.endswith("/start"):
                return _resp({"job_state": "Pending"})
            if url.endswith("/download-files"):
                return _resp({"download_urls": {"0.json": {"file_url": "https://download.example/0.json"}}})
            raise AssertionError(f"Unexpected POST {url}")

        async def put(self, url, *args, **kwargs):
            captured["put_headers"] = kwargs.get("headers", {})
            return _resp({})

        async def get(self, url, *args, **kwargs):
            if url.endswith("/status"):
                return _resp(
                    {
                        "job_state": "Completed",
                        "job_details": [{"outputs": [{"file_name": "0.json"}]}],
                    }
                )
            return _resp(
                {
                    "request_id": "req_123",
                    "language_code": "hi-IN",
                    "language_probability": 1.0,
                    "audio_hash": "abc",
                    "audio_mime": "audio/wav",
                    "diarized_transcript": {
                        "entries": [
                            {"speaker_id": "0", "transcript": "Koi allergy hai?", "start_time_seconds": 0.1, "end_time_seconds": 2.0},
                            {"speaker_id": "1", "transcript": "Nahi doctor", "start_time_seconds": 2.4, "end_time_seconds": 3.5},
                        ]
                    },
                }
            )

    with patch("httpx.AsyncClient", _FakeClient):
        turns = asyncio.run(SarvamSaarasSTT().transcribe(b"fake-audio", mime_type="audio/wav", max_speakers=3))

    assert captured["job_parameters"]["model"] == "saaras:v4"
    assert captured["job_parameters"]["mode"] == "codemix"
    assert captured["job_parameters"]["with_diarization"] is True
    assert captured["job_parameters"]["num_speakers"] == 3
    assert "Pan-D" in captured["job_parameters"]["keyterms"]
    assert "x-ms-blob-type" not in captured["put_headers"]
    assert [t["speaker_id"] for t in turns] == ["S0", "S1"]
    assert turns[0]["metadata"]["language_code"] == "hi-IN"
    assert turns[0]["metadata"]["job_id"] == "job_1"
    assert turns[1]["metadata"]["end_sec"] == 3.5


def test_gemini_transcribe_parsing() -> None:
    payload = {
        "id": "v1_test",
        "usage": {"total_tokens": 309},
        "steps": [
            {
                "content": [
                    {
                        "text": "Give Dolo 650",
                        "annotations": [
                            {
                                "start_index": 0,
                                "end_index": 13,
                                "text": "Give Dolo 650",
                                "speaker": "spk:1",
                                "language_code": "en",
                            }
                        ],
                    }
                ]
            }
        ],
    }
    turns = GeminiTranscribeSTT._parse_response(payload, model="gemini-3.5-transcribe")
    assert turns[0]["speaker_id"] == "S1"
    assert turns[0]["text"] == "Give Dolo 650"
    assert turns[0]["metadata"]["language_code"] == "en"
    assert turns[0]["metadata"]["interaction_id"] == "v1_test"
    assert turns[0]["metadata"]["model"] == "gemini-3.5-transcribe"
    assert GeminiTranscribeSTT().model == "gemini-3.5-transcribe"


def test_groq_stt_verbose_json_parsing(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    mock_resp = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {
            "language": "hindi",
            "duration": 4.5,
            "segments": [
                {"start": 0.0, "end": 4.5, "text": "Bukhar do din se hai", "avg_logprob": -0.15, "no_speech_prob": 0.01}
            ],
        },
    )

    class _FakeClient:
        def __init__(self, *args, **kwargs): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def post(self, *args, **kwargs): return mock_resp

    with patch("httpx.AsyncClient", _FakeClient):
        turns = asyncio.run(GroqWhisperSTT().transcribe(b"fake-audio"))

    assert turns[0]["text"] == "Bukhar do din se hai"
    assert turns[0]["metadata"]["avg_logprob"] == -0.15
    assert turns[0]["metadata"]["duration_sec"] == 4.5
