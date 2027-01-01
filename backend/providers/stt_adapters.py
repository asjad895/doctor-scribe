"""STT Strategies: Sarvam Saaras (codemix), Gemini Transcribe 1, AssemblyAI, and Groq (off by default).

Never imports backend.harness.*. Each returned turn preserves provider metadata
(timestamps, confidence, language_code) under an optional `metadata` dict.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import time
from typing import Any, Dict, List


DEFAULT_OPD_KEYTERMS: List[str] = [
    "Dolo 650",
    "Pan-D",
    "Augmentin 625",
    "Azee 500",
    "Metformin 500",
    "Telma 40",
    "Cetirizine 10",
    "Montair LC",
    "Crocin 500",
    "Allegra 120",
]


class SarvamSaarasSTT:
    """Sarvam AI Saaras v4 Batch API adapter (mode=codemix, diarization, timestamps & keyterms)."""

    name = "sarvam_saaras"
    supports_diarization = True

    def __init__(
        self,
        *,
        model: str = "saaras:v4",
        mode: str = "codemix",
        keyterms: List[str] | None = None,
        api_key_env: str = "SARVAM_API_KEY",
        timeout_seconds: float = 30.0,
        max_poll_seconds: float = 45.0,
    ) -> None:
        self.model = model
        self.mode = mode
        self.keyterms = list(keyterms) if keyterms is not None else list(DEFAULT_OPD_KEYTERMS)
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds
        self.max_poll_seconds = max_poll_seconds

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/webm",
        min_speakers: int = 2,
        max_speakers: int = 4,
    ) -> List[Dict[str, Any]]:
        import httpx

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        clean_mime = (mime_type or "audio/webm").split(";", 1)[0].strip().lower() or "audio/webm"
        ext = "wav" if "wav" in clean_mime else ("ogg" if "ogg" in clean_mime else "webm")
        fname = f"consult.{ext}"
        headers = {"api-subscription-key": api_key, "Content-Type": "application/json"}
        num_speakers = max(1, min(max_speakers, 4))
        deadline = time.monotonic() + self.max_poll_seconds

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            # 1. Create batch job
            job_params: Dict[str, Any] = {
                "model": self.model,
                "mode": self.mode,
                "with_diarization": True,
                "with_timestamps": True,
                "num_speakers": num_speakers,
            }
            if self.keyterms:
                job_params["keyterms"] = self.keyterms
            job_resp = await client.post(
                "https://api.sarvam.ai/speech-to-text/job/v1",
                headers=headers,
                json={"job_parameters": job_params},
            )
            job_resp.raise_for_status()
            job_body = job_resp.json()
            job_id = job_body["job_id"]
            storage_type = str(job_body.get("storage_container_type") or "")

            # 2. Request pre-signed upload URL
            up_resp = await client.post(
                "https://api.sarvam.ai/speech-to-text/job/v1/upload-files",
                headers=headers,
                json={"job_id": job_id, "files": [fname]},
            )
            up_resp.raise_for_status()
            upload_url = up_resp.json()["upload_urls"][fname]["file_url"]

            # 3. Upload raw audio bytes (Azure requires x-ms-blob-type; AWS S3 does not)
            put_headers = {"Content-Type": clean_mime}
            if storage_type.lower().startswith("azure"):
                put_headers["x-ms-blob-type"] = "BlockBlob"
            put_resp = await client.put(upload_url, headers=put_headers, content=audio_bytes)
            if getattr(put_resp, "status_code", 200) >= 400:
                raise RuntimeError(f"Sarvam PUT {put_resp.status_code}: {getattr(put_resp, 'text', '')[:240]}")
            if not hasattr(put_resp, "status_code"):
                put_resp.raise_for_status()

            # 4. Start processing
            start_resp = await client.post(
                f"https://api.sarvam.ai/speech-to-text/job/v1/{job_id}/start",
                headers=headers,
            )
            if getattr(start_resp, "status_code", 200) >= 400:
                raise RuntimeError(f"Sarvam /start {start_resp.status_code}: {getattr(start_resp, 'text', '')[:240]}")
            if not hasattr(start_resp, "status_code"):
                start_resp.raise_for_status()

            # 5. Poll until Completed / PartiallyCompleted / Failed
            status_body: Dict[str, Any] = {}
            while time.monotonic() < deadline:
                st_resp = await client.get(
                    f"https://api.sarvam.ai/speech-to-text/job/v1/{job_id}/status",
                    headers=headers,
                )
                st_resp.raise_for_status()
                status_body = st_resp.json()
                state = status_body.get("job_state")
                if state in ("Completed", "PartiallyCompleted"):
                    break
                if state == "Failed":
                    raise RuntimeError(status_body.get("error_message") or "Sarvam batch job failed")
                await asyncio.sleep(1.0)
            else:
                raise TimeoutError(f"Sarvam batch job {job_id} timed out")

            # 6. Download output JSON
            out_files = [
                o["file_name"]
                for d in status_body.get("job_details") or []
                for o in d.get("outputs") or []
            ]
            if not out_files:
                return []
            dl_resp = await client.post(
                "https://api.sarvam.ai/speech-to-text/job/v1/download-files",
                headers=headers,
                json={"job_id": job_id, "files": out_files},
            )
            dl_resp.raise_for_status()
            dl_url = dl_resp.json()["download_urls"][out_files[0]]["file_url"]
            res_resp = await client.get(dl_url)
            res_resp.raise_for_status()
            payload = res_resp.json()

        base_meta: Dict[str, Any] = {
            "provider": self.name,
            "model": self.model,
            "job_id": job_id,
            "request_id": payload.get("request_id"),
            "language_code": payload.get("language_code"),
            "language_probability": payload.get("language_probability"),
            "audio_hash": payload.get("audio_hash"),
            "audio_mime": payload.get("audio_mime"),
        }

        diarized = (payload.get("diarized_transcript") or {}).get("entries") or []
        if diarized:
            return [
                {
                    "speaker_id": f"S{entry.get('speaker_id', 0)}",
                    "role": None,
                    "text": str(entry.get("transcript", "")).strip(),
                    "metadata": {
                        **base_meta,
                        "start_sec": entry.get("start_time_seconds"),
                        "end_sec": entry.get("end_time_seconds"),
                    },
                }
                for entry in diarized
                if str(entry.get("transcript", "")).strip()
            ]

        text = str(payload.get("transcript", "")).strip()
        if not text:
            return []
        ts = payload.get("timestamps") or {}
        starts = ts.get("start_time_seconds") or []
        ends = ts.get("end_time_seconds") or []
        return [
            {
                "speaker_id": "S0",
                "role": None,
                "text": text,
                "metadata": {
                    **base_meta,
                    "start_sec": starts[0] if starts else None,
                    "end_sec": ends[-1] if ends else None,
                },
            }
        ]


class GeminiTranscribeSTT:
    """Google Gemini 3.5 Transcribe via Interactions API (verbatim + speaker diarization)."""

    name = "gemini_transcribe_1"
    supports_diarization = True

    def __init__(
        self,
        *,
        model: str = "gemini-3.5-transcribe",
        api_key_env: str = "GEMINI_API_KEY",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def _parse_response(payload: Dict[str, Any], *, model: str) -> List[Dict[str, Any]]:
        turns: List[Dict[str, Any]] = []
        usage = payload.get("usage")
        interaction_id = payload.get("id")
        for step in payload.get("steps") or []:
            for content in step.get("content") or []:
                annotations = content.get("annotations") or []
                if annotations:
                    for ann in annotations:
                        text = str(ann.get("text", "")).strip()
                        if not text:
                            continue
                        raw_spk = str(ann.get("speaker") or "spk:0")
                        spk_num = raw_spk.split(":")[-1] if ":" in raw_spk else raw_spk
                        turns.append(
                            {
                                "speaker_id": f"S{spk_num}",
                                "role": None,
                                "text": text,
                                "metadata": {
                                    "provider": "gemini_transcribe_1",
                                    "model": model,
                                    "interaction_id": interaction_id,
                                    "language_code": ann.get("language_code"),
                                    "start_sec": ann.get("start_sec") if ann.get("start_sec") is not None else ann.get("start_time"),
                                    "end_sec": ann.get("end_sec") if ann.get("end_sec") is not None else ann.get("end_time"),
                                    "start_index": ann.get("start_index"),
                                    "end_index": ann.get("end_index"),
                                    "usage": usage,
                                },
                            }
                        )
                else:
                    text = str(content.get("text", "")).strip()
                    if text:
                        turns.append(
                            {
                                "speaker_id": "S0",
                                "role": None,
                                "text": text,
                                "metadata": {
                                    "provider": "gemini_transcribe_1",
                                    "model": model,
                                    "interaction_id": interaction_id,
                                    "usage": usage,
                                },
                            }
                        )
        return turns

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/webm",
        min_speakers: int = 2,
        max_speakers: int = 4,
    ) -> List[Dict[str, Any]]:
        import httpx
        from google import genai  # type: ignore

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        clean_mime = (mime_type or "audio/webm").split(";", 1)[0].strip().lower() or "audio/webm"
        suffix = ".wav" if "wav" in clean_mime else (".ogg" if "ogg" in clean_mime else ".webm")
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                f.write(audio_bytes)
                tmp_path = f.name

            def _upload():
                client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
                return client.files.upload(file=tmp_path)

            audio_file = await asyncio.to_thread(_upload)
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "model": f"models/{self.model}",
                        "input": [
                            {
                                "type": "audio",
                                "uri": audio_file.uri,
                                "mime_type": audio_file.mime_type or clean_mime,
                            }
                        ],
                        "generation_config": {
                            "transcription_config": {
                                "mode": {
                                    "type": "verbatim",
                                    "diarization_mode": "speaker",
                                }
                            }
                        },
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            return self._parse_response(payload, model=self.model)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


class AssemblyAISTT:
    """Diarized STT fallback (AssemblyAI Universal-2) with full confidence & timestamp metadata."""

    name = "assemblyai"
    supports_diarization = True

    def __init__(
        self,
        *,
        api_key_env: str = "ASSEMBLYAI_API_KEY",
        timeout_seconds: float = 20.0,
        max_poll_seconds: float = 30.0,
    ) -> None:
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds
        self.max_poll_seconds = max_poll_seconds

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/webm",
        min_speakers: int = 2,
        max_speakers: int = 4,
    ) -> List[Dict[str, Any]]:
        import httpx

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        headers = {"authorization": api_key}
        deadline = time.monotonic() + self.max_poll_seconds
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            up = await client.post("https://api.assemblyai.com/v2/upload", headers=headers, content=audio_bytes)
            up.raise_for_status()
            audio_url = up.json()["upload_url"]

            tx = await client.post(
                "https://api.assemblyai.com/v2/transcript",
                headers=headers,
                json={"audio_url": audio_url, "speaker_labels": True, "language_detection": True},
            )
            tx.raise_for_status()
            tx_id = tx.json()["id"]

            while time.monotonic() < deadline:
                poll = await client.get(f"https://api.assemblyai.com/v2/transcript/{tx_id}", headers=headers)
                poll.raise_for_status()
                body = poll.json()
                status = body.get("status")
                if status == "completed":
                    base_meta: Dict[str, Any] = {
                        "provider": self.name,
                        "transcript_id": body.get("id"),
                        "language_code": body.get("language_code"),
                        "language_confidence": body.get("language_confidence"),
                        "overall_confidence": body.get("confidence"),
                        "audio_duration_sec": body.get("audio_duration"),
                    }
                    utterances = body.get("utterances") or []
                    if utterances:
                        return [
                            {
                                "speaker_id": f"S{u.get('speaker', 0)}",
                                "role": None,
                                "text": str(u.get("text", "")).strip(),
                                "metadata": {
                                    **base_meta,
                                    "confidence": u.get("confidence"),
                                    "start_ms": u.get("start"),
                                    "end_ms": u.get("end"),
                                },
                            }
                            for u in utterances
                            if str(u.get("text", "")).strip()
                        ]
                    text = str(body.get("text", "")).strip()
                    return [{"speaker_id": "S0", "role": None, "text": text, "metadata": base_meta}] if text else []
                if status == "error":
                    raise RuntimeError(body.get("error") or "AssemblyAI transcription error")
                await asyncio.sleep(1.0)
        raise TimeoutError("AssemblyAI transcription timed out")


class GroqWhisperSTT:
    """Optional Groq whisper-large-v3-turbo adapter (disabled by default; org restricted)."""

    name = "groq_whisper_turbo"
    supports_diarization = False

    def __init__(self, *, api_key_env: str = "GROQ_API_KEY", timeout_seconds: float = 15.0) -> None:
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        mime_type: str = "audio/webm",
        min_speakers: int = 2,
        max_speakers: int = 4,
    ) -> List[Dict[str, Any]]:
        import httpx

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")

        ext = "wav" if "wav" in mime_type else "webm"
        files = {"file": (f"consult.{ext}", audio_bytes, mime_type)}
        data = {"model": "whisper-large-v3-turbo", "response_format": "verbose_json", "temperature": "0"}
        headers = {"Authorization": f"Bearer {api_key}"}

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            payload = resp.json()

        base_meta: Dict[str, Any] = {
            "provider": self.name,
            "language_code": payload.get("language"),
            "duration_sec": payload.get("duration"),
        }
        segments = payload.get("segments") or []
        if segments:
            return [
                {
                    "speaker_id": "S0",
                    "role": None,
                    "text": str(seg.get("text", "")).strip(),
                    "metadata": {
                        **base_meta,
                        "start_sec": seg.get("start"),
                        "end_sec": seg.get("end"),
                        "avg_logprob": seg.get("avg_logprob"),
                        "no_speech_prob": seg.get("no_speech_prob"),
                    },
                }
                for seg in segments
                if str(seg.get("text", "")).strip()
            ]
        text = str(payload.get("text", "")).strip()
        return [{"speaker_id": "S0", "role": None, "text": text, "metadata": base_meta}] if text else []
