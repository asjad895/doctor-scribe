"""Unit tests for the decoupled `backend.streaming` audio subsystem."""
from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List

import pytest

from backend.streaming import (
    AssemblyAIRealtimeAdapter,
    AudioSpoolBuffer,
    GeminiLiveTranscribeAdapter,
    SarvamRealtimeAdapter,
    StreamConfig,
    StreamLimitExceededError,
    StreamTranscriptEvent,
    WsTicketStore,
    authorize_websocket,
    handle_sep_audio_stream,
    handle_sep_live_stream,
)


class _FakeWebSocket:
    def __init__(
        self,
        messages: List[Dict[str, Any]],
        *,
        headers: Dict[str, str] | None = None,
        query_params: Dict[str, str] | None = None,
        hang_after_messages: bool = False,
    ) -> None:
        self._messages = list(messages)
        self.headers = headers or {}
        self.query_params = query_params or {}
        self._hang = hang_after_messages
        self.accepted = False
        self.closed_code: int | None = None
        self.sent: List[Dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def receive(self) -> Dict[str, Any]:
        if self._messages:
            return self._messages.pop(0)
        if self._hang:
            await asyncio.sleep(5.0)
        return {"type": "websocket.disconnect"}

    async def send_json(self, data: Dict[str, Any]) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code


def test_ws_ticket_single_use_and_session_binding() -> None:
    store = WsTicketStore(ttl_seconds=60.0)
    ticket = store.issue("ses_1")
    assert store.active_count() == 1
    assert not store.consume("ses_other", ticket)  # wrong session consumes & rejects
    assert store.active_count() == 0

    t2 = store.issue("ses_2")
    assert store.consume("ses_2", t2) is True
    assert store.consume("ses_2", t2) is False  # replay rejected


def test_authorize_websocket_modes() -> None:
    store = WsTicketStore(ttl_seconds=60.0)
    # Open local dev mode
    assert authorize_websocket(
        session_id="ses_1",
        expected_api_key=None,
        ticket_store=store,
        headers={},
        query_params={},
    )
    # Ticket mode
    ticket = store.issue("ses_1")
    assert authorize_websocket(
        session_id="ses_1",
        expected_api_key="secret",
        ticket_store=store,
        headers={},
        query_params={"ws_ticket": ticket},
    )
    # Header mode
    assert authorize_websocket(
        session_id="ses_1",
        expected_api_key="secret",
        ticket_store=store,
        headers={"authorization": "Bearer secret"},
        query_params={},
    )
    # Rejected
    assert not authorize_websocket(
        session_id="ses_1",
        expected_api_key="secret",
        ticket_store=store,
        headers={},
        query_params={"api_key": "wrong"},
    )


def test_audio_spool_buffer_limit_and_spooling() -> None:
    with AudioSpoolBuffer(max_bytes=1024, memory_threshold_bytes=16) as buf:
        buf.append(b"a" * 32)
        buf.append(b"b" * 32)
        assert buf.chunk_count == 2
        assert buf.total_bytes == 64
        assert buf.read_all() == (b"a" * 32) + (b"b" * 32)
        with pytest.raises(StreamLimitExceededError):
            buf.append(b"c" * 2000)


def test_sep_stream_happy_path_and_bad_frames() -> None:
    store = WsTicketStore(ttl_seconds=60.0)
    ticket = store.issue("ses_ok")
    ws = _FakeWebSocket(
        [
            {"text": "{not-valid-json"},
            {"text": json.dumps(["not", "a", "dict"])},
            {"text": json.dumps({"mime_type": "audio/wav"})},
            {"bytes": b"1234"},
            {"bytes": b"5678"},
            {"text": json.dumps({"type": "stop"})},
        ],
        query_params={"ws_ticket": ticket},
    )
    captured: Dict[str, Any] = {}

    async def _fake_transcribe(audio_bytes: bytes, mime_type: str) -> Dict[str, Any]:
        captured["bytes"] = audio_bytes
        captured["mime"] = mime_type
        return {"ok": True, "transcript": [{"speaker_id": "S0", "text": "Hello"}]}

    asyncio.run(
        handle_sep_audio_stream(
            ws,
            session_id="ses_ok",
            expected_api_key="secret",
            ticket_store=store,
            transcribe_fn=_fake_transcribe,
        )
    )
    assert ws.accepted is True
    assert ws.closed_code == 1000
    assert captured == {"bytes": b"12345678", "mime": "audio/wav"}
    assert [m["type"] for m in ws.sent] == ["error", "error", "ack", "ack", "transcript"]


def test_sep_stream_idle_timeout_and_size_limit() -> None:
    store = WsTicketStore(ttl_seconds=60.0)
    ws_timeout = _FakeWebSocket([], hang_after_messages=True)

    async def _noop(audio_bytes: bytes, mime_type: str) -> Dict[str, Any]:
        return {"ok": True, "transcript": []}

    asyncio.run(
        handle_sep_audio_stream(
            ws_timeout,
            session_id="ses_t",
            expected_api_key=None,
            ticket_store=store,
            transcribe_fn=_noop,
            config=StreamConfig(idle_timeout_seconds=0.05),
        )
    )
    assert ws_timeout.closed_code == 1001
    assert ws_timeout.sent[-1]["type"] == "error"

    ws_big = _FakeWebSocket([{"bytes": b"x" * 100}])
    asyncio.run(
        handle_sep_audio_stream(
            ws_big,
            session_id="ses_b",
            expected_api_key=None,
            ticket_store=store,
            transcribe_fn=_noop,
            config=StreamConfig(max_bytes=50),
        )
    )
    assert ws_big.closed_code == 1009
    assert ws_big.sent[-1]["type"] == "error"


class _FakeClientWs:
    def __init__(self, incoming: List[str] | None = None) -> None:
        self.sent: List[Any] = []
        self._incoming = list(incoming or [])
        self.closed = False

    async def send(self, data: Any) -> None:
        self.sent.append(data)

    async def recv(self) -> str:
        return self._incoming.pop(0)

    async def close(self) -> None:
        self.closed = True


def test_realtime_adapters_protocol_frames(monkeypatch) -> None:
    monkeypatch.setenv("SARVAM_API_KEY", "srv-key")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    monkeypatch.setenv("ASSEMBLYAI_API_KEY", "aai-key")

    captured: Dict[str, Any] = {}

    async def _run() -> None:
        # 1. Sarvam Realtime WS
        srv_ws = _FakeClientWs([json.dumps({"event": "transcript.partial", "transcript": "Pet me"})])

        async def _srv_conn(url: str, additional_headers: Dict[str, str]):
            captured["srv_url"] = url
            captured["srv_headers"] = additional_headers
            return srv_ws

        srv = SarvamRealtimeAdapter(keyterms=["Pan-D"], connector=_srv_conn)
        await srv.connect()
        await srv.send_pcm(b"\x00\x01" * 10)
        await srv.flush()
        ev = await srv.recv_event()
        await srv.close()
        assert "speech-to-text-realtime/ws" in captured["srv_url"]
        assert "language_code=auto" in captured["srv_url"]
        assert "encoding=linear16" in captured["srv_url"]
        assert captured["srv_headers"] == {"Api-Subscription-Key": "srv-key"}
        assert isinstance(srv_ws.sent[0], bytes)
        assert json.loads(srv_ws.sent[1]) == {"event": "flush"}
        assert ev and ev.kind == "partial" and ev.text == "Pet me"

        # 2. Gemini Live Transcribe WS
        gem_ws = _FakeClientWs(
            [json.dumps({"serverContent": {"inputTranscription": {"text": "Give Dolo 650"}}})]
        )

        async def _gem_conn(url: str):
            captured["gem_url"] = url
            return gem_ws

        gem = GeminiLiveTranscribeAdapter(connector=_gem_conn)
        await gem.connect()
        await gem.send_pcm(b"\x02\x03" * 8)
        await gem.flush()
        ev_g = await gem.recv_event()
        await gem.close()
        assert "BidiGenerateContent" in captured["gem_url"]
        setup = json.loads(gem_ws.sent[0])
        assert setup["setup"]["model"] == "models/gemini-3.5-transcribe-live"
        pcm_msg = json.loads(gem_ws.sent[1])
        assert pcm_msg["realtimeInput"]["audio"]["mimeType"] == "audio/pcm;rate=16000"
        assert json.loads(gem_ws.sent[2]) == {"realtimeInput": {"audioStreamEnd": True}}
        assert ev_g and ev_g.kind == "final" and ev_g.text == "Give Dolo 650"

        # 3. AssemblyAI Streaming v3 WS
        aai_ws = _FakeClientWs([json.dumps({"type": "Turn", "transcript": "Hello doctor", "end_of_turn": True})])

        async def _aai_conn(url: str, additional_headers: Dict[str, str]):
            captured["aai_url"] = url
            captured["aai_headers"] = additional_headers
            return aai_ws

        aai = AssemblyAIRealtimeAdapter(connector=_aai_conn)
        await aai.connect()
        await aai.send_pcm(b"\x04\x05" * 8)
        await aai.flush()
        ev_a = await aai.recv_event()
        await aai.close()
        assert "streaming.assemblyai.com/v3/ws" in captured["aai_url"]
        assert captured["aai_headers"] == {"Authorization": "aai-key"}  # no Bearer prefix
        assert isinstance(aai_ws.sent[0], bytes)
        assert json.loads(aai_ws.sent[1]) == {"type": "Terminate"}
        assert ev_a and ev_a.kind == "final" and ev_a.text == "Hello doctor"

    asyncio.run(_run())


class _FakeRealtimeAdapter:
    def __init__(self, name: str, *, fail_connect: bool = False, events: List[StreamTranscriptEvent] | None = None):
        self.name = name
        self._fail_connect = fail_connect
        self._events = list(events or [])
        self.pcm_received: List[bytes] = []
        self.flushed = False
        self.closed = False

    async def connect(self) -> None:
        if self._fail_connect:
            raise RuntimeError(f"{self.name} down")

    async def send_pcm(self, pcm16_bytes: bytes) -> None:
        self.pcm_received.append(pcm16_bytes)

    async def flush(self) -> None:
        self.flushed = True

    async def recv_event(self):
        if self._events:
            return self._events.pop(0)
        await asyncio.sleep(5.0)
        return None

    async def close(self) -> None:
        self.closed = True


def test_handle_sep_live_stream_fallback_and_forwarding() -> None:
    store = WsTicketStore(ttl_seconds=60.0)
    ticket = store.issue("ses_live")
    ws = _FakeWebSocket(
        [
            {"bytes": b"\x00\x01" * 16},
            {"text": json.dumps({"type": "stop"})},
        ],
        query_params={"ws_ticket": ticket},
    )
    bad = _FakeRealtimeAdapter("primary_down", fail_connect=True)
    good = _FakeRealtimeAdapter(
        "backup_live",
        events=[
            StreamTranscriptEvent(kind="partial", text="Bukhar", provider="backup_live"),
            StreamTranscriptEvent(kind="final", text="Bukhar do din se hai", provider="backup_live"),
        ],
    )

    asyncio.run(
        handle_sep_live_stream(
            ws,
            session_id="ses_live",
            expected_api_key="secret",
            ticket_store=store,
            adapters=[bad, good],
        )
    )

    assert ws.accepted is True
    assert bad.closed is True
    assert good.closed is True
    assert good.flushed is True
    assert good.pcm_received == [b"\x00\x01" * 16]
    msg_types = [m["type"] for m in ws.sent]
    assert msg_types[0] == "ready"
    assert ws.sent[0]["provider"] == "backup_live"
    assert "partial" in msg_types and "final" in msg_types

