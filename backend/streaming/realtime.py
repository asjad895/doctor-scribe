"""True real-time PCM16 streaming STT adapters (Sarvam, Gemini Live, AssemblyAI v3).

All three providers require **16 kHz mono 16-bit signed linear PCM (`linear16` / `pcm_s16le`)**
over WebSocket — compressed `audio/webm;codecs=opus` is NOT supported on realtime WS routes.

Never imports `backend.harness.*` or FastAPI. Uses lazy `websockets` import on `connect()`
so importing this module stays lightweight and unit-testable without network access.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from typing import Any, Callable, Dict, List, Optional, Protocol
from urllib.parse import urlencode


@dataclass(frozen=True)
class StreamTranscriptEvent:
    """Normalized partial/final/error event emitted by any realtime STT adapter."""

    kind: str  # "partial" | "final" | "error"
    text: str
    provider: str
    speaker_id: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None


class RealtimeSTTAdapter(Protocol):
    """Uniform lifecycle protocol for real-time PCM16 streaming STT providers."""

    name: str

    async def connect(self) -> None: ...
    async def send_pcm(self, pcm16_bytes: bytes) -> None: ...
    async def flush(self) -> None: ...
    async def recv_event(self) -> Optional[StreamTranscriptEvent]: ...
    async def close(self) -> None: ...


ConnectorFn = Callable[..., Any]


class SarvamRealtimeAdapter:
    """Sarvam AI Realtime Streaming WS (`wss://api.sarvam.ai/speech-to-text-realtime/ws`)."""

    name = "sarvam_realtime"
    base_url = "wss://api.sarvam.ai/speech-to-text-realtime/ws"

    def __init__(
        self,
        *,
        model: str = "saaras:v4",
        mode: str = "codemix",
        sample_rate: int = 16000,
        encoding: str = "linear16",
        language_code: str = "auto",
        keyterms: Optional[List[str]] = None,
        api_key_env: str = "SARVAM_API_KEY",
        connector: Optional[ConnectorFn] = None,
    ) -> None:
        self.model = model
        self.mode = mode
        self.sample_rate = sample_rate
        self.encoding = encoding
        self.language_code = language_code or "auto"
        self.keyterms = list(keyterms[:50]) if keyterms else []
        self.api_key_env = api_key_env
        self._connector = connector
        self._ws: Any = None

    def build_url(self) -> str:
        params: Dict[str, str] = {
            "language_code": self.language_code,
            "model": self.model,
            "mode": self.mode,
            "sample_rate": str(self.sample_rate),
            "encoding": self.encoding,
        }
        if self.keyterms:
            params["keyterms"] = json.dumps(self.keyterms)
        return f"{self.base_url}?{urlencode(params)}"

    @staticmethod
    def parse_message(raw_msg: str | bytes) -> Optional[StreamTranscriptEvent]:
        if isinstance(raw_msg, bytes):
            raw_msg = raw_msg.decode("utf-8", errors="ignore")
        try:
            payload = json.loads(raw_msg)
        except json.JSONDecodeError:
            return None
        event_type = str(payload.get("event") or payload.get("type") or "")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        text = str(data.get("transcript") or data.get("text") or "").strip()
        if event_type in ("transcript.partial", "partial"):
            return StreamTranscriptEvent(kind="partial", text=text, provider="sarvam_realtime", raw=payload) if text else None
        if event_type in ("transcript.final", "final", "data"):
            return StreamTranscriptEvent(kind="final", text=text, provider="sarvam_realtime", raw=payload) if text else None
        if event_type == "error":
            err = str(data.get("message") or data.get("error") or "Sarvam realtime error")
            return StreamTranscriptEvent(kind="error", text=err, provider="sarvam_realtime", raw=payload)
        return None

    async def connect(self) -> None:
        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")
        headers = {"Api-Subscription-Key": api_key}
        if self._connector is None:
            import websockets

            self._ws = await websockets.connect(self.build_url(), additional_headers=headers)
        else:
            self._ws = await self._connector(self.build_url(), additional_headers=headers)

    async def send_pcm(self, pcm16_bytes: bytes) -> None:
        if not self._ws:
            raise RuntimeError("SarvamRealtimeAdapter not connected")
        if pcm16_bytes:
            await self._ws.send(pcm16_bytes)

    async def flush(self) -> None:
        if self._ws:
            await self._ws.send(json.dumps({"event": "flush"}))

    async def recv_event(self) -> Optional[StreamTranscriptEvent]:
        if not self._ws:
            return None
        while True:
            raw_msg = await self._ws.recv()
            parsed = self.parse_message(raw_msg)
            if parsed is not None:
                return parsed

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
            self._ws = None


class GeminiLiveTranscribeAdapter:
    """Google Gemini 3.5 Transcribe Live over BidiGenerateContent WebSocket."""

    name = "gemini_live_transcribe"
    base_url = (
        "wss://generativelanguage.googleapis.com/ws/"
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    )

    def __init__(
        self,
        *,
        model: str = "gemini-3.5-transcribe-live",
        sample_rate: int = 16000,
        language_codes: Optional[List[str]] = None,
        api_key_env: str = "GEMINI_API_KEY",
        connector: Optional[ConnectorFn] = None,
    ) -> None:
        self.model = model
        self.sample_rate = sample_rate
        self.language_codes = list(language_codes or [])
        self.api_key_env = api_key_env
        self._connector = connector
        self._ws: Any = None

    def build_setup_frame(self) -> Dict[str, Any]:
        return {
            "setup": {
                "model": f"models/{self.model}",
                "generationConfig": {"responseModalities": ["TEXT"]},
                "inputAudioTranscription": {"languageCodes": self.language_codes},
            }
        }

    @staticmethod
    def parse_message(raw_msg: str | bytes) -> Optional[StreamTranscriptEvent]:
        if isinstance(raw_msg, bytes):
            raw_msg = raw_msg.decode("utf-8", errors="ignore")
        try:
            payload = json.loads(raw_msg)
        except json.JSONDecodeError:
            return None
        server_content = payload.get("serverContent") or payload.get("server_content") or {}
        tx = server_content.get("inputTranscription") or server_content.get("input_transcription")
        if isinstance(tx, dict):
            text = str(tx.get("text") or "").strip()
            if text:
                kind = "partial" if tx.get("finished") is False else "final"
                return StreamTranscriptEvent(kind=kind, text=text, provider="gemini_live_transcribe", raw=payload)
        if isinstance(payload.get("error"), dict):
            msg = str(payload["error"].get("message") or "Gemini Live error")
            return StreamTranscriptEvent(kind="error", text=msg, provider="gemini_live_transcribe", raw=payload)
        return None

    async def connect(self) -> None:
        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")
        url = f"{self.base_url}?{urlencode({'key': api_key})}"
        if self._connector is None:
            import websockets

            self._ws = await websockets.connect(url)
        else:
            self._ws = await self._connector(url)
        await self._ws.send(json.dumps(self.build_setup_frame()))

    async def send_pcm(self, pcm16_bytes: bytes) -> None:
        if not self._ws:
            raise RuntimeError("GeminiLiveTranscribeAdapter not connected")
        if pcm16_bytes:
            frame = {
                "realtimeInput": {
                    "audio": {
                        "data": base64.b64encode(pcm16_bytes).decode("ascii"),
                        "mimeType": f"audio/pcm;rate={self.sample_rate}",
                    }
                }
            }
            await self._ws.send(json.dumps(frame))

    async def flush(self) -> None:
        if self._ws:
            await self._ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

    async def recv_event(self) -> Optional[StreamTranscriptEvent]:
        if not self._ws:
            return None
        while True:
            raw_msg = await self._ws.recv()
            parsed = self.parse_message(raw_msg)
            if parsed is not None:
                return parsed

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
            self._ws = None


class AssemblyAIRealtimeAdapter:
    """AssemblyAI Streaming STT v3 (`wss://streaming.assemblyai.com/v3/ws`)."""

    name = "assemblyai_realtime"
    base_url = "wss://streaming.assemblyai.com/v3/ws"

    def __init__(
        self,
        *,
        speech_model: str = "assemblyai-stt-3-7-realtime",
        sample_rate: int = 16000,
        api_key_env: str = "ASSEMBLYAI_API_KEY",
        connector: Optional[ConnectorFn] = None,
    ) -> None:
        self.speech_model = speech_model
        self.sample_rate = sample_rate
        self.api_key_env = api_key_env
        self._connector = connector
        self._ws: Any = None

    def build_url(self) -> str:
        params = {"speech_model": self.speech_model, "sample_rate": str(self.sample_rate)}
        return f"{self.base_url}?{urlencode(params)}"

    @staticmethod
    def parse_message(raw_msg: str | bytes) -> Optional[StreamTranscriptEvent]:
        if isinstance(raw_msg, bytes):
            raw_msg = raw_msg.decode("utf-8", errors="ignore")
        try:
            payload = json.loads(raw_msg)
        except json.JSONDecodeError:
            return None
        msg_type = str(payload.get("type") or "")
        if msg_type == "Turn":
            text = str(payload.get("transcript") or "").strip()
            if not text:
                return None
            kind = "final" if payload.get("end_of_turn") else "partial"
            return StreamTranscriptEvent(kind=kind, text=text, provider="assemblyai_realtime", raw=payload)
        if msg_type == "Error":
            return StreamTranscriptEvent(
                kind="error",
                text=str(payload.get("error") or "AssemblyAI realtime error"),
                provider="assemblyai_realtime",
                raw=payload,
            )
        return None

    async def connect(self) -> None:
        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key env var: {self.api_key_env}")
        # AssemblyAI v3 requires raw API key without "Bearer " prefix
        headers = {"Authorization": api_key}
        if self._connector is None:
            import websockets

            self._ws = await websockets.connect(self.build_url(), additional_headers=headers)
        else:
            self._ws = await self._connector(self.build_url(), additional_headers=headers)

    async def send_pcm(self, pcm16_bytes: bytes) -> None:
        if not self._ws:
            raise RuntimeError("AssemblyAIRealtimeAdapter not connected")
        if pcm16_bytes:
            await self._ws.send(pcm16_bytes)

    async def flush(self) -> None:
        if self._ws:
            await self._ws.send(json.dumps({"type": "Terminate"}))

    async def recv_event(self) -> Optional[StreamTranscriptEvent]:
        if not self._ws:
            return None
        while True:
            raw_msg = await self._ws.recv()
            parsed = self.parse_message(raw_msg)
            if parsed is not None:
                return parsed

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
            self._ws = None
