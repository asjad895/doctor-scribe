"""Harness-governed Patient Portal Follow-Up Q&A Agent (`patient_portal_chat_agent`).

Runs strictly through:
- `AgentRegistry` (`patient_portal_chat_agent` identity, `allowed_tools`, `max_model_calls`, `max_wall_time_sec`)
- `PolicyEngine` (`check_tool_call(..., agent_id="patient_portal_chat_agent")`)
- `ToolRegistry.execute(...)` (timeouts, circuit breakers, fault containment)
- `create_agent` + `_BudgetedProviderRouterChatModel` (reused from `patient_qa.py`)

Never diagnoses new conditions, changes doses, or reads unapproved drafts / internal audit notes.
"""
from __future__ import annotations

import json
import logging
from typing import Annotated, Any, Dict, List, Optional

from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool
from pydantic import Field

from backend.graph import build_langgraph_config
from backend.harness.agents import AgentRegistry, build_default_agent_registry
from backend.harness.contracts import IdentityContext
from backend.harness.governance.budget import EncounterBudgetPolicy, EncounterBudgetTracker
from backend.harness.governance.policy import PolicyEngine
from backend.harness.memory_manager import AgentMemoryManager, MemoryPolicy
from backend.harness.router import ProviderRouter
from backend.harness.tools.registry import ToolRegistry
from backend.nodes.patient_qa import PatientQAChatModel
from backend.providers.factory import ProviderFactory
from backend.tools.patient_portal import build_grade6_patient_summary, build_patient_chat_fallback

AGENT_ID = "patient_portal_chat_agent"
_logger = logging.getLogger("doctor_scribe.patient_portal_qa")


def _build_portal_tools(
    *,
    tool_registry: ToolRegistry,
    policy_engine: PolicyEngine,
    agent_registry: AgentRegistry,
    allowed_tools: tuple[str, ...],
    tools_used: List[str],
) -> List[BaseTool]:
    """Bind LangChain @tool wrappers gated by AgentRegistry + PolicyEngine + ToolRegistry."""
    tools: List[BaseTool] = []

    if "lookup_indian_drug" in allowed_tools:
        @tool("lookup_indian_drug")
        async def lookup_indian_drug(
            brand_name: Annotated[
                str,
                Field(description="Indian medicine brand or generic name from the approved prescription (e.g. 'Dolo 650', 'Pan-D')."),
            ],
        ) -> str:
            """Look up an Indian medicine's generic salt and strength from the verified catalog."""
            res = await tool_registry.execute(
                "lookup_indian_drug",
                {"brand_name": brand_name},
                policy_engine=policy_engine,
                agent_id=AGENT_ID,
                agent_registry=agent_registry,
            )
            tools_used.append("lookup_indian_drug")
            return json.dumps(res.data if res.ok else {"error": res.error}, ensure_ascii=False)

        tools.append(lookup_indian_drug)

    if "lookup_drug_safety_label" in allowed_tools:
        @tool("lookup_drug_safety_label")
        async def lookup_drug_safety_label(
            generic_salt: Annotated[
                str,
                Field(description="Generic salt name to look up general safety warnings (e.g. 'paracetamol', 'metformin')."),
            ],
        ) -> str:
            """Look up general official safety warnings and contraindications for a medicine's generic salt."""
            res = await tool_registry.execute(
                "lookup_drug_safety_label",
                {"generic_salt": generic_salt},
                policy_engine=policy_engine,
                agent_id=AGENT_ID,
                agent_registry=agent_registry,
            )
            tools_used.append("lookup_drug_safety_label")
            return json.dumps(res.data if res.ok else {"error": res.error}, ensure_ascii=False)

        tools.append(lookup_drug_safety_label)

    return tools


async def run_patient_portal_qa_agent(
    *,
    question: str,
    approved_draft: Dict[str, Any],
    doctor_name: str,
    clinic_name: str,
    lang: str = "hinglish",
    history: Optional[List[Dict[str, str]]] = None,
    router: Optional[ProviderRouter] = None,
    tool_registry: Optional[ToolRegistry] = None,
    policy_engine: Optional[PolicyEngine] = None,
    agent_registry: Optional[AgentRegistry] = None,
    identity: Optional[IdentityContext] = None,
) -> Dict[str, Any]:
    """Execute the governed `patient_portal_chat_agent` against one approved visit."""
    agent_reg = agent_registry or build_default_agent_registry()
    spec = agent_reg.get(AGENT_ID)
    allowed_tools = spec.allowed_tools if spec else ("lookup_indian_drug", "lookup_drug_safety_label")
    max_calls = spec.max_model_calls if spec else 2
    max_wall_time = spec.max_wall_time_sec if spec else 15.0

    summary = build_grade6_patient_summary(approved_draft, lang=lang)
    tools_used: List[str] = []

    if router is None or tool_registry is None or policy_engine is None:
        return {
            "answer": build_patient_chat_fallback(question, approved_draft, lang=lang, doctor_name=doctor_name),
            "agent_id": AGENT_ID,
            "tools_used": tools_used,
            "provider": "deterministic_fallback",
        }

    # Build a temporary view of the registry that always lets the doctor-opted-in portal agent run
    tools = _build_portal_tools(
        tool_registry=tool_registry,
        policy_engine=policy_engine,
        agent_registry=agent_reg,
        allowed_tools=allowed_tools,
        tools_used=tools_used,
    )

    sys_prompt = (
        f"You are {doctor_name}'s read-only clinic follow-up assistant at {clinic_name}.\n"
        "Rules:\n"
        "1. Answer in simple Grade-6 language (match user's language: English, Hinglish, or Hindi).\n"
        "2. Handle typos naturally (e.g. 'medineces' = medicines, 'who are u' = introduce yourself briefly).\n"
        "3. ONLY explain facts from <approved_prescription> and your read-only medicine lookup tools.\n"
        "4. NEVER diagnose new conditions, change doses, stop/start medicines, or recommend new drugs.\n"
        "5. Keep answers short (2–4 sentences or bullet points) and remind the patient to contact the clinic for any changes."
    )
    approved_ctx = json.dumps(
        {
            "medicines": summary["medicines"],
            "advice": summary["advice"],
            "follow_up": summary["follow_up"],
            "red_flags": summary["red_flags"],
        },
        ensure_ascii=False,
    )
    user_msg = f"<approved_prescription>\n{approved_ctx}\n</approved_prescription>\n\nPatient question: {question}"

    try:
        llm = PatientQAChatModel(
            router=router,
            budget=EncounterBudgetTracker(EncounterBudgetPolicy(max_wall_time_sec=max_wall_time)),
            providers=ProviderFactory.build_llm_chain(),
            max_model_calls=max_calls,
        )
        agent = create_agent(llm, tools=tools, system_prompt=sys_prompt)  # compiles to LangGraph StateGraph
        lg_config = (
            build_langgraph_config(
                session_id=identity.session_id,
                doctor_id=identity.doctor_id,
                patient_id=identity.patient_id,
            )
            if identity is not None
            else {}
        )
        if identity is not None:
            lg_config.setdefault("metadata", {}).update(identity.to_trace_metadata())
        memory_scopes = spec.memory_scopes if spec else ("approved_visit_only", "session_turns")
        mem_mgr = AgentMemoryManager(MemoryPolicy(scopes=memory_scopes, max_turns=6, read_only=True))
        lg_messages: List[tuple[str, str]] = mem_mgr.window_turns(history)
        lg_messages.append(("user", user_msg))
        result = await agent.ainvoke({"messages": lg_messages}, config=lg_config or None)
        messages = result.get("messages") or []
        final_text = ""
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and isinstance(msg.content, str) and msg.content.strip():
                final_text = msg.content.strip()
                break
        if final_text:
            return {
                "answer": final_text,
                "agent_id": AGENT_ID,
                "tools_used": tools_used,
                "identity": identity.to_trace_metadata() if identity else None,
                "provider": "harness_agent",
            }
    except Exception as exc:
        _logger.warning("patient_portal_chat_agent failed; using deterministic fallback: %s", exc)

    return {
        "answer": build_patient_chat_fallback(question, approved_draft, lang=lang, doctor_name=doctor_name),
        "agent_id": AGENT_ID,
        "tools_used": tools_used,
        "identity": identity.to_trace_metadata() if identity else None,
        "provider": "deterministic_fallback",
    }
