"""Agent identity & capability registry for the Doctor Scribe harness."""
from backend.harness.agents.registry import (
    AgentRegistry,
    AgentSpec,
    build_default_agent_registry,
)

__all__ = ["AgentRegistry", "AgentSpec", "build_default_agent_registry"]
