"""Scribe Exchange Protocol (SEP) WebSocket audio streaming session handler."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
from typing import Any, Awaitable, Callable, Dict, Optional

from backend.streaming.auth import WsTicketStore, authorize_websocket
from backend.streaming.buffer import AudioSpoolBuffer, StreamLimitExceededError

TranscribeFn = Callable[[bytes, str], Awaitable[Dict[str, Any]]]


@dataclass(frozen=True)
class StreamConfig:
    """Central configuration for SEP WebSocket audio streaming."""

    max_bytes: int = 25 * 1024 * 1024
    spool_memory_threshold_bytes: int = 512 * 1024
    idle_timeout_seconds: float = 120.0
    ticket_ttl_seconds: float = 60.0
    default_mime_type: str = "audio/webm"


async def handle_sep_audio_stream(
    websocket: Any,
    *,
    session_id: str,
    expected_api_key: Optional[str],
    ticket_store: WsTicketStore,
    transcribe_fn: TranscribeFn,
    config: Optional[StreamConfig] = None,
    logger: Optional[logging.Logger] = None,
    disconnect_exc: type[BaseException] = Exception,
) -> None:
    """Run one hardened SEP audio streaming session over a WebSocket-like object.

    Protocol frames:
    - Client -> Server (binary): raw audio chunk; server replies with `{"type": "ack", ...}`
    - Client -> Server (text JSON):
        - optional `{"mime_type": "audio/webm"}`
        - `{"type": "stop"}` triggers transcription and closes cleanly
    - Server -> Client (text JSON): `ack`, `transcript`, or `error`
    """
    cfg = config or StreamConfig()
    log = logger or logging.getLogger("doctor_scribe.streaming")

    if not authorize_websocket(
        session_id=session_id,
        expected_api_key=expected_api_key,
        ticket_store=ticket_store,
        headers=websocket.headers,
        query_params=websocket.query_params,
    ):
        await websocket.close(code=1008)
        return

    await websocket.accept()

    try:
        with AudioSpoolBuffer(
            max_bytes=cfg.max_bytes,
            memory_threshold_bytes=cfg.spool_memory_threshold_bytes,
            mime_type=cfg.default_mime_type,
        ) as buf:
            while True:
                try:
                    msg = await asyncio.wait_for(
                        websocket.receive(),
                        timeout=cfg.idle_timeout_seconds,
                    )
                except asyncio.TimeoutError:
                    await websocket.send_json(
                        {"type": "error", "detail": "Audio stream timed out due to inactivity."}
                    )
                    await websocket.close(code=1001)
                    return

                if msg.get("type") == "websocket.disconnect":
                    return

                if msg.get("bytes") is not None:
                    try:
                        buf.append(msg["bytes"])
                    except StreamLimitExceededError as exc:
                        await websocket.send_json({"type": "error", "detail": str(exc)})
                        await websocket.close(code=1009)
                        return
                    if msg["bytes"]:
                        await websocket.send_json(
                            {
                                "type": "ack",
                                "session_id": session_id,
                                "chunks": buf.chunk_count,
                                "bytes": buf.total_bytes,
                            }
                        )
                    continue

                if msg.get("text") is not None:
                    try:
                        payload = json.loads(msg["text"] or "{}")
                    except json.JSONDecodeError:
                        await websocket.send_json(
                            {"type": "error", "detail": "Invalid JSON control frame."}
                        )
                        continue
                    if not isinstance(payload, dict):
                        await websocket.send_json(
                            {"type": "error", "detail": "Control frame must be a JSON object."}
                        )
                        continue
                    if payload.get("mime_type"):
                        buf.mime_type = str(payload["mime_type"])
                    if payload.get("type") == "stop":
                        audio_bytes = buf.read_all()
                        if not audio_bytes:
                            await websocket.send_json(
                                {"type": "error", "detail": "No audio chunks received."}
                            )
                        else:
                            result = await transcribe_fn(audio_bytes, buf.mime_type)
                            if not result.get("ok") or not (result.get("transcript") or []):
                                log.warning(
                                    "WS STT failed or empty (session=%s, mime=%s, bytes=%d, errors=%s)",
                                    session_id,
                                    buf.mime_type,
                                    len(audio_bytes),
                                    result.get("errors"),
                                )
                            await websocket.send_json(
                                {"type": "transcript", "session_id": session_id, **result}
                            )
                        await websocket.close()
                        return
    except disconnect_exc:
        return
