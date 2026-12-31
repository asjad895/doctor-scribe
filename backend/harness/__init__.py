"""Public façade for the Doctor Scribe harness layer."""
from backend.harness.agents import AgentRegistry, AgentSpec, build_default_agent_registry
from backend.harness.contracts import (
    EvidenceRule,
    LLMExtractor,
    MemoryStore,
    PolicyEnforcer,
    STTProvider,
    TriageProvider,
)
from backend.harness.evidence.ledger import EvidenceLedger
from backend.harness.governance.budget import EncounterBudgetPolicy, EncounterBudgetTracker
from backend.harness.governance.policy import BLOCKED_PRIMARY_MODELS, PolicyDecision, PolicyEngine
from backend.harness.router import ProviderRouter, RouteOutcome
from backend.harness.tools.mcp_adapter import MCPServerConfig, register_mcp_tools
from backend.harness.tools.registry import CircuitBreaker, ToolExecutionResult, ToolRegistry, ToolSpec

__all__ = [
    "AgentRegistry",
    "AgentSpec",
    "BLOCKED_PRIMARY_MODELS",
    "CircuitBreaker",
    "EncounterBudgetPolicy",
    "EncounterBudgetTracker",
    "EvidenceLedger",
    "EvidenceRule",
    "LLMExtractor",
    "MCPServerConfig",
    "MemoryStore",
    "PolicyDecision",
    "PolicyEnforcer",
    "PolicyEngine",
    "ProviderRouter",
    "RouteOutcome",
    "STTProvider",
    "ToolExecutionResult",
    "ToolRegistry",
    "ToolSpec",
    "TriageProvider",
    "build_default_agent_registry",
    "register_mcp_tools",
]
