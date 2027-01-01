"""Memory-bounded audio spool buffer for WebSocket streams."""
from __future__ import annotations

import tempfile
from types import TracebackType
from typing import Optional, Type


class StreamLimitExceededError(ValueError):
    """Raised when incoming stream bytes exceed the configured maximum."""


class AudioSpoolBuffer:
    """Buffers audio chunks in RAM up to `memory_threshold_bytes`, then spills to a temp file."""

    def __init__(
        self,
        *,
        max_bytes: int = 25 * 1024 * 1024,
        memory_threshold_bytes: int = 512 * 1024,
        mime_type: str = "audio/webm",
    ) -> None:
        self.max_bytes = int(max_bytes)
        self.memory_threshold_bytes = int(memory_threshold_bytes)
        self.mime_type = mime_type
        self.chunk_count = 0
        self.total_bytes = 0
        self._spool = tempfile.SpooledTemporaryFile(max_size=self.memory_threshold_bytes)
        self._closed = False

    def append(self, data: bytes) -> None:
        """Append a non-empty binary audio chunk, enforcing `max_bytes`."""
        if not data:
            return
        if self.total_bytes + len(data) > self.max_bytes:
            raise StreamLimitExceededError(
                f"Audio stream exceeds {self.max_bytes // (1024 * 1024)} MB limit."
            )
        self._spool.write(data)
        self.chunk_count += 1
        self.total_bytes += len(data)

    def read_all(self) -> bytes:
        """Return all buffered bytes from offset 0."""
        self._spool.seek(0)
        return self._spool.read()

    def close(self) -> None:
        """Close and delete the underlying spooled temp file if not already closed."""
        if not self._closed:
            self._spool.close()
            self._closed = True

    def __enter__(self) -> "AudioSpoolBuffer":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()
