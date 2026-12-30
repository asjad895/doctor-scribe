"""Adapter for plugging external MCP servers (ABDM, HIS/EMR, pharmacy) into ToolRegistry."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List

from pydantic import BaseModel, Field

from backend.harness.tools.registry import ToolRegistry, ToolSpec

MCPCaller = Callable[[str, str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


class MCPToolParams(BaseModel):
    """Permissive envelope validated against the target MCP tool."""

    arguments: Dict[str, Any] = Field(default_factory=dict)


@dataclass
class MCPServerConfig:
    server_id: str
    url: str
    allowed_tools: List[str] = field(default_factory=list)
    timeout_seconds: float = 8.0


def register_mcp_tools(
    registry: ToolRegistry,
    config: MCPServerConfig,
    caller: MCPCaller,
) -> List[str]:
    """Register allowlisted tools from an external MCP server into ToolRegistry."""
    registered: List[str] = []
    for tool in config.allowed_tools:
        name = f"mcp.{config.server_id}.{tool}"

        async def _handler(
            params: Dict[str, Any],
            _sid: str = config.server_id,
            _tool: str = tool,
        ) -> Dict[str, Any]:
            return await caller(_sid, _tool, params.get("arguments", {}))

        registry.register(
            ToolSpec(
                name=name,
                description=f"MCP tool '{tool}' on server '{config.server_id}'",
                params_model=MCPToolParams,
                handler=_handler,
                source_kind="mcp",
                timeout_seconds=config.timeout_seconds,
            )
        )
        registered.append(name)
    return registered
