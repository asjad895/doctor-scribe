"""Central Agent Registry defining per-agent identity, permissions, schemas, and budgets."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from backend.harness.config import HarnessSettings


@dataclass
class AgentSpec:
    """Declarative identity, capability, permission, and budget contract for an agent."""

    agent_id: str
    role: str
    description: str
    output_schema: str
    allowed_tools: Tuple[str, ...] = ()
    memory_scopes: Tuple[str, ...] = ()
    model_chain: str = "llm_chain"
    max_model_calls: int = 1
    max_wall_time_sec: float = 25.0
    read_only: bool = True
    requires_hitl: bool = True
    enabled: bool = True
    version: str = "1.0"

    def allows_tool(self, tool_name: str) -> bool:
        """Return True only if the named tool is explicitly permitted for this agent."""
        return tool_name in self.allowed_tools

    def to_public_dict(self) -> Dict[str, Any]:
        """Safe, JSON-serializable agent card for discovery and admin overview."""
        return {
            "agent_id": self.agent_id,
            "role": self.role,
            "description": self.description,
            "output_schema": self.output_schema,
            "allowed_tools": list(self.allowed_tools),
            "memory_scopes": list(self.memory_scopes),
            "model_chain": self.model_chain,
            "max_model_calls": self.max_model_calls,
            "max_wall_time_sec": self.max_wall_time_sec,
            "read_only": self.read_only,
            "requires_hitl": self.requires_hitl,
            "enabled": self.enabled,
            "version": self.version,
        }


class AgentRegistry:
    """Central registry tracking agent identities, allowed tools, and operational budgets."""

    def __init__(self) -> None:
        self._agents: Dict[str, AgentSpec] = {}

    def register(self, spec: AgentSpec) -> None:
        self._agents[spec.agent_id] = spec

    def get(self, agent_id: str) -> Optional[AgentSpec]:
        return self._agents.get(agent_id)

    def list_agents(self) -> List[AgentSpec]:
        return list(self._agents.values())

    def can_use_tool(self, agent_id: str, tool_name: str) -> bool:
        spec = self._agents.get(agent_id)
        return spec.allows_tool(tool_name) if spec else False

    def to_public_list(self) -> List[Dict[str, Any]]:
        return [spec.to_public_dict() for spec in self._agents.values()]

    def update_agent(
        self,
        agent_id: str,
        *,
        enabled: Optional[bool] = None,
        max_model_calls: Optional[int] = None,
    ) -> Optional[AgentSpec]:
        spec = self._agents.get(agent_id)
        if spec is None:
            return None
        if enabled is not None:
            spec.enabled = bool(enabled)
        if max_model_calls is not None:
            spec.max_model_calls = max(1, min(10, int(max_model_calls)))
        return spec


def build_default_agent_registry(settings: Optional[HarnessSettings] = None) -> AgentRegistry:
    """Build the default Doctor Scribe agent registry with least-privilege tool boundaries."""
    cfg = settings or HarnessSettings.from_env()
    reg = AgentRegistry()
    reg.register(
        AgentSpec(
            agent_id="react_intake_agent",
            role="Clinical Intake Extractor",
            description="Extracts speaker roles, patient demographics, vitals, chief complaints, and allergies.",
            output_schema="ClinicalIntakeSchema",
            allowed_tools=(),
            memory_scopes=("doctor_preferences", "patient_approved_history"),
            model_chain="llm_chain",
            max_model_calls=1,
            max_wall_time_sec=cfg.max_wall_time_sec,
            read_only=True,
            requires_hitl=True,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="react_plan_agent",
            role="Clinical Plan Extractor",
            description="Extracts provisional diagnosis, Rx items, advice, follow-up, and red flags.",
            output_schema="ClinicalPlanSchema",
            allowed_tools=(),
            memory_scopes=("doctor_preferences", "patient_approved_history"),
            model_chain="llm_chain",
            max_model_calls=1,
            max_wall_time_sec=cfg.max_wall_time_sec,
            read_only=True,
            requires_hitl=True,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="react_repair_agent",
            role="Validation Repair Agent",
            description="Performs at most 1 targeted repair pass on hard deterministic safety findings.",
            output_schema="EncounterDraftSchema",
            allowed_tools=(),
            memory_scopes=("session_turns",),
            model_chain="repair_chain",
            max_model_calls=1,
            max_wall_time_sec=cfg.max_wall_time_sec,
            read_only=True,
            requires_hitl=True,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="patient_qa_agent",
            role="Patient Q&A Assistant",
            description="Bounded multi-step clinical Q&A over approved visits, drug catalog, and ICD-10.",
            output_schema="RichAgentBlocks",
            allowed_tools=(
                "search_patient_visits",
                "get_patient_allergies_and_vitals",
                "lookup_indian_drug",
                "lookup_icd10_code",
                "lookup_drug_safety_label",
                "lookup_abdm_terminology",
                "annotate_medical_slang",
                "check_ayush_interactions",
            ),
            memory_scopes=("doctor_preferences", "patient_approved_history", "session_turns"),
            model_chain="llm_chain",
            max_model_calls=cfg.patient_qa_max_model_calls,
            max_wall_time_sec=cfg.max_wall_time_sec,
            read_only=True,
            requires_hitl=False,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="eval_judge_agent",
            role="Clinical Eval Judge",
            description="Audits approved drafts against verbatim transcripts for ambiguity flagging and spoken-fact omissions.",
            output_schema="EvalJudgeResult",
            allowed_tools=(),
            model_chain="llm_chain",
            max_model_calls=2,
            max_wall_time_sec=cfg.max_wall_time_sec,
            read_only=True,
            requires_hitl=False,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="patient_portal_chat_agent",
            role="Patient Follow-Up Assistant",
            description="Read-only patient Q&A strictly scoped to approved visits; non-prescribing with emergency escalation.",
            output_schema="PatientChatAnswer",
            allowed_tools=("lookup_indian_drug", "lookup_drug_safety_label"),
            memory_scopes=("approved_visit_only", "session_turns"),
            model_chain="llm_chain",
            max_model_calls=2,
            max_wall_time_sec=15.0,
            read_only=True,
            requires_hitl=False,
            enabled=cfg.enable_patient_chat,
        )
    )
    return reg
