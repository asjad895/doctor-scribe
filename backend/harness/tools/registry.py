"""Unified Tool Registry with Pydantic validation, timeouts & circuit breakers."""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Type

from pydantic import BaseModel

ToolHandler = Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]


@dataclass
class CircuitBreaker:
    """Isolates flaky or rate-limited external tools/services."""

    failure_threshold: int = 3
    cooldown_seconds: float = 60.0
    _failure_count: int = 0
    _opened_at: Optional[float] = None

    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if (time.monotonic() - self._opened_at) >= self.cooldown_seconds:
            self._opened_at = None
            self._failure_count = 0
            return False
        return True

    def record_success(self) -> None:
        self._failure_count = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failure_count += 1
        if self._failure_count >= self.failure_threshold:
            self._opened_at = time.monotonic()


@dataclass
class ToolSpec:
    """Declarative metadata + execution policy for a registered tool."""

    name: str
    description: str
    params_model: Type[BaseModel]
    handler: ToolHandler
    source_kind: str = "native"  # native | mcp | embedding
    timeout_seconds: float = 5.0
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)

    def to_public_dict(self) -> Dict[str, Any]:
        """JSON-serializable tool card including Pydantic input_schema for UI/agents."""
        return {
            "name": self.name,
            "description": self.description,
            "source_kind": self.source_kind,
            "timeout_seconds": self.timeout_seconds,
            "circuit_breaker_open": self.breaker.is_open(),
            "input_schema": self.params_model.model_json_schema(),
        }


@dataclass
class ToolExecutionResult:
    """Structured result emitted by ToolRegistry.execute()."""

    tool_name: str
    ok: bool
    data: Optional[Dict[str, Any]] = None
    latency_ms: float = 0.0
    error: Optional[str] = None


class ToolRegistry:
    """Central registry enforcing schema, policy, timeouts & circuit breakers."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def list_tools(self) -> List[ToolSpec]:
        return list(self._tools.values())

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    async def execute(
        self,
        tool_name: str,
        raw_params: Dict[str, Any],
        *,
        policy_engine: Any = None,
        agent_id: Optional[str] = None,
        agent_registry: Any = None,
    ) -> ToolExecutionResult:
        spec = self._tools.get(tool_name)
        if spec is None:
            return ToolExecutionResult(tool_name=tool_name, ok=False, error=f"Unknown tool: {tool_name}")

        if policy_engine is not None:
            if agent_id and agent_registry is not None:
                allowed, reason = policy_engine.check_tool_call(
                    tool_name,
                    raw_params,
                    agent_id=agent_id,
                    agent_registry=agent_registry,
                )
            else:
                allowed, reason = policy_engine.check_tool_call(tool_name, raw_params)
            if not allowed:
                return ToolExecutionResult(tool_name=tool_name, ok=False, error=reason)

        if spec.breaker.is_open():
            return ToolExecutionResult(tool_name=tool_name, ok=False, error=f"Circuit breaker open: {tool_name}")

        try:
            validated = spec.params_model.model_validate(raw_params).model_dump()
        except Exception as exc:
            return ToolExecutionResult(tool_name=tool_name, ok=False, error=f"Invalid params: {exc}")

        start = time.monotonic()
        try:
            data = await asyncio.wait_for(spec.handler(validated), timeout=spec.timeout_seconds)
            spec.breaker.record_success()
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=True,
                data=data,
                latency_ms=round((time.monotonic() - start) * 1000, 1),
            )
        except Exception as exc:
            spec.breaker.record_failure()
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=False,
                error=str(exc),
                latency_ms=round((time.monotonic() - start) * 1000, 1),
            )
