"""Doctor Scribe streaming audio subsystem.

Clear, decoupled architecture for SEP WebSocket audio streaming:
- `auth`: Short-lived, single-use session-bound WebSocket tickets.
- `buffer`: Memory-bounded spooled audio buffer (RAM -> temp file).
- `session`: Protocol loop, idle timeouts, control-frame validation, and transcription dispatch.

Kept free of FastAPI route definitions and `backend.harness.*` imports so it can be
tested and evolved independently (e.g., adding PCM16 realtime provider proxies).
"""
from __future__ import annotations

from backend.streaming.auth import WsTicketStore, authorize_websocket
from backend.streaming.buffer import AudioSpoolBuffer, StreamLimitExceededError
from backend.streaming.live import build_default_realtime_chain, handle_sep_live_stream
from backend.streaming.realtime import (
    AssemblyAIRealtimeAdapter,
    GeminiLiveTranscribeAdapter,
    RealtimeSTTAdapter,
    SarvamRealtimeAdapter,
    StreamTranscriptEvent,
)
from backend.streaming.session import StreamConfig, handle_sep_audio_stream

__all__ = [
    "AssemblyAIRealtimeAdapter",
    "AudioSpoolBuffer",
    "GeminiLiveTranscribeAdapter",
    "RealtimeSTTAdapter",
    "SarvamRealtimeAdapter",
    "StreamConfig",
    "StreamLimitExceededError",
    "StreamTranscriptEvent",
    "WsTicketStore",
    "authorize_websocket",
    "build_default_realtime_chain",
    "handle_sep_audio_stream",
    "handle_sep_live_stream",
]
