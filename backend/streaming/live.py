"""Live bidirectional PCM16 streaming proxy (browser WS <-> realtime STT provider WS)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, List, Optional, Sequence

from backend.streaming.auth import WsTicketStore, authorize_websocket
from backend.streaming.realtime import (
    AssemblyAIRealtimeAdapter,
    GeminiLiveTranscribeAdapter,
    RealtimeSTTAdapter,
    SarvamRealtimeAdapter,
)
from backend.streaming.session import StreamConfig


def build_default_realtime_chain(
    *,
    extra_keyterms: Optional[List[str]] = None,
) -> List[RealtimeSTTAdapter]:
    """Ordered realtime PCM16 STT fallback chain."""
    return [
        SarvamRealtimeAdapter(keyterms=extra_keyterms),
        GeminiLiveTranscribeAdapter(),
        AssemblyAIRealtimeAdapter(),
    ]


async def _connect_first_available(
    adapters: Sequence[RealtimeSTTAdapter],
    log: logging.Logger,
) -> Optional[RealtimeSTTAdapter]:
    for adapter in adapters:
        try:
            await adapter.connect()
            return adapter
        except Exception as exc:
            log.warning("Realtime STT provider %s failed to connect: %s", adapter.name, exc)
            try:
                await adapter.close()
            except Exception:
                pass
    return None


async def handle_sep_live_stream(
    websocket: Any,
    *,
    session_id: str,
    expected_api_key: Optional[str],
    ticket_store: WsTicketStore,
    adapters: Sequence[RealtimeSTTAdapter],
    config: Optional[StreamConfig] = None,
    logger: Optional[logging.Logger] = None,
    disconnect_exc: type[BaseException] = Exception,
) -> None:
    """Proxy 16 kHz mono PCM16 chunks from browser WS to the first available realtime STT provider."""
    cfg = config or StreamConfig()
    log = logger or logging.getLogger("doctor_scribe.streaming.live")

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
    adapter = await _connect_first_available(adapters, log)
    if adapter is None:
        await websocket.send_json(
            {"type": "error", "detail": "No realtime STT provider is currently available."}
        )
        await websocket.close(code=1011)
        return

    await websocket.send_json(
        {"type": "ready", "session_id": session_id, "provider": adapter.name}
    )

    total_bytes = 0
    stop_event = asyncio.Event()

    async def _client_to_upstream() -> None:
        nonlocal total_bytes
        while not stop_event.is_set():
            try:
                msg = await asyncio.wait_for(
                    websocket.receive(),
                    timeout=cfg.idle_timeout_seconds,
                )
            except asyncio.TimeoutError:
                await websocket.send_json(
                    {"type": "error", "detail": "Live stream timed out due to inactivity."}
                )
                stop_event.set()
                return

            if msg.get("type") == "websocket.disconnect":
                stop_event.set()
                return

            if msg.get("bytes") is not None:
                chunk = msg["bytes"]
                if not chunk:
                    continue
                if total_bytes + len(chunk) > cfg.max_bytes:
                    await websocket.send_json(
                        {"type": "error", "detail": "Audio stream exceeds 25 MB limit."}
                    )
                    stop_event.set()
                    await websocket.close(code=1009)
                    return
                total_bytes += len(chunk)
                await adapter.send_pcm(chunk)
                continue

            if msg.get("text") is not None:
                try:
                    payload = json.loads(msg["text"] or "{}")
                except json.JSONDecodeError:
                    await websocket.send_json(
                        {"type": "error", "detail": "Invalid JSON control frame."}
                    )
                    continue
                if isinstance(payload, dict) and payload.get("type") == "stop":
                    await adapter.flush()
                    # Brief grace window so upstream can emit trailing final event
                    await asyncio.sleep(0.15)
                    stop_event.set()
                    return

    async def _upstream_to_client() -> None:
        while not stop_event.is_set():
            event = await adapter.recv_event()
            if event is None:
                stop_event.set()
                return
            await websocket.send_json(
                {
                    "type": event.kind,
                    "session_id": session_id,
                    "provider": event.provider,
                    "text": event.text,
                    "speaker_id": event.speaker_id,
                }
            )

    upstream_task = asyncio.create_task(_upstream_to_client())
    client_task = asyncio.create_task(_client_to_upstream())
    try:
        done, pending = await asyncio.wait(
            {upstream_task, client_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc and not isinstance(exc, (disconnect_exc, asyncio.CancelledError)):
                log.warning("Live stream error (session=%s): %s", session_id, exc)
    except disconnect_exc:
        pass
    finally:
        stop_event.set()
        for task in (upstream_task, client_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(upstream_task, client_task, return_exceptions=True)
        try:
            await adapter.close()
        except Exception:
            pass
        try:
            await websocket.close()
        except Exception:
            pass
