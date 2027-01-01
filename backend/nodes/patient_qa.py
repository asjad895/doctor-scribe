"""Bounded multi-step Patient Q&A ReAct agent with read-only tools & Mirobody-style governance.

Implements:
- Read-only tools bound to the patient's approved visits + IndianDrugCatalog
- Tool-fault containment (exceptions become structured tool output, never crash)
- Model-call budget (final allowed call disables tools and forces a grounded answer)
- Standard response blocks: foldable `reasoning` trace + `markdown` answer
"""
from __future__ import annotations

import json
import os
from typing import Annotated, Any, Dict, List, Optional, Sequence, Tuple

from pydantic import Field, PrivateAttr

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool, tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain.agents import create_agent

from backend.harness.agents import build_default_agent_registry
from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.router import ProviderRouter
from backend.prompts import PATIENT_QA_SYSTEM_PROMPT, build_patient_qa_user_message
from backend.providers.factory import ProviderFactory
from backend.tools.clinical_reference import lookup_abdm_terminology as _ref_abdm_lookup
from backend.tools.clinical_reference import lookup_drug_safety_label as _ref_fda_lookup
from backend.tools.drug_lookup import IndianDrugCatalog
from backend.tools.icd10_lookup import lookup_icd10
from backend.tools.patient_tools import extract_vitals_and_allergies, search_visits_records


def _to_openai_messages(messages: Sequence[BaseMessage]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for msg in messages:
        role = "user"
        if msg.type == "system":
            role = "system"
        elif msg.type == "ai":
            role = "assistant"
        elif msg.type == "tool":
            role = "tool"

        entry: Dict[str, Any] = {
            "role": role,
            "content": msg.content if isinstance(msg.content, str) else json.dumps(msg.content),
        }
        if isinstance(msg, AIMessage) and msg.tool_calls:
            entry["tool_calls"] = [
                {
                    "id": tc.get("id") or f"call_{i}",
                    "type": "function",
                    "function": {
                        "name": tc["name"],
                        "arguments": json.dumps(tc.get("args") or {}),
                    },
                }
                for i, tc in enumerate(msg.tool_calls)
            ]
        if isinstance(msg, ToolMessage):
            entry["tool_call_id"] = msg.tool_call_id
        out.append(entry)
    return out


class PatientQAChatModel(BaseChatModel):
    """Tool-capable BaseChatModel backed by ProviderRouter with a hard model-call budget."""

    _router: ProviderRouter = PrivateAttr()
    _budget: EncounterBudgetTracker = PrivateAttr()
    _providers: List[Tuple[str, Any]] = PrivateAttr()
    _bound_tools: List[Dict[str, Any]] = PrivateAttr(default_factory=list)
    _max_model_calls: int = PrivateAttr(default=4)
    _model_calls: int = PrivateAttr(default=0)
    _last_provider: Optional[str] = PrivateAttr(default=None)

    def __init__(
        self,
        *,
        router: ProviderRouter,
        budget: EncounterBudgetTracker,
        providers: List[Tuple[str, Any]],
        bound_tools: Optional[List[Dict[str, Any]]] = None,
        max_model_calls: int = 4,
    ) -> None:
        super().__init__()
        self._router = router
        self._budget = budget
        self._providers = providers
        self._bound_tools = list(bound_tools or [])
        self._max_model_calls = max_model_calls

    @property
    def _llm_type(self) -> str:
        return "doctor_scribe_patient_qa"

    @property
    def last_provider(self) -> Optional[str]:
        return self._last_provider

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "PatientQAChatModel":
        return PatientQAChatModel(
            router=self._router,
            budget=self._budget,
            providers=self._providers,
            bound_tools=[convert_to_openai_tool(t) for t in tools],
            max_model_calls=self._max_model_calls,
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError("Use async ainvoke via LangGraph.")

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm  # type: ignore

        litellm.drop_params = True
        self._model_calls += 1
        force_final = self._model_calls >= self._max_model_calls
        oai_messages = _to_openai_messages(messages)
        if force_final:
            oai_messages.append(
                {
                    "role": "system",
                    "content": "Final turn: tool calls are disabled. Answer concisely using the evidence already gathered.",
                }
            )

        async def _call_prov(prov: Any, idem: str) -> AIMessage:
            model_name = getattr(prov, "model", None)
            api_key_env = getattr(prov, "api_key_env", None)
            api_base = getattr(prov, "api_base", None)
            if not model_name:
                raise RuntimeError("Provider lacks model for tool chat")
            api_key = os.getenv(api_key_env) if api_key_env else None
            if api_key_env and not api_key:
                raise RuntimeError(f"Missing API key env var: {api_key_env}")

            req: Dict[str, Any] = {
                "model": model_name,
                "messages": oai_messages,
                "timeout": getattr(prov, "timeout_seconds", 10.0),
                "extra_headers": {"Idempotency-Key": idem},
            }
            if api_key:
                req["api_key"] = api_key
            if api_base:
                req["api_base"] = api_base
            if self._bound_tools and not force_final:
                req["tools"] = self._bound_tools
                req["tool_choice"] = "auto"

            resp = await litellm.acompletion(**req)
            msg = resp.choices[0].message
            raw_calls = getattr(msg, "tool_calls", None) or []
            parsed_calls = []
            for idx, tc in enumerate(raw_calls):
                fn = getattr(tc, "function", None) or tc.get("function", {})
                name = getattr(fn, "name", None) or fn.get("name", "")
                raw_args = getattr(fn, "arguments", None) or fn.get("arguments", "{}")
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
                except Exception:
                    args = {}
                parsed_calls.append(
                    {
                        "id": getattr(tc, "id", None) or tc.get("id") or f"call_{idx}",
                        "name": name,
                        "args": args,
                        "type": "tool_call",
                    }
                )
            content = (getattr(msg, "content", None) or "").strip()
            return AIMessage(content=content, tool_calls=parsed_calls if not force_final else [])

        chain = [(n, lambda idem, _p=p: _call_prov(_p, idem)) for n, p in self._providers if getattr(p, "model", None)]
        outcome = await self._router.run_chain(chain, budget=self._budget, max_retries_per_provider=0)
        if not outcome.ok or outcome.value is None:
            raise RuntimeError(f"Patient Q&A providers failed: {outcome.errors}")
        self._last_provider = outcome.provider_name
        return ChatResult(generations=[ChatGeneration(message=outcome.value)])


def build_patient_qa_tools(
    visits: List[Dict[str, Any]],
    catalog: Optional[IndianDrugCatalog] = None,
) -> List[BaseTool]:
    """Create read-only tools bound to this patient's approved visits."""
    cat = catalog or IndianDrugCatalog()

    @tool
    def search_patient_visits(
        query: Annotated[
            str,
            Field(description="Symptom, diagnosis, drug brand/generic, or YYYY-MM-DD date. Pass '' to list recent visits."),
        ] = "",
    ) -> str:
        """Search this patient's approved OPD visits (read-only).

        Use when the doctor asks about past consultations, prior prescriptions, or visit dates.
        Returns a JSON list of matching visit summaries (session_id, date, diagnosis, rx_items, vitals).
        """
        try:
            hits = search_visits_records(visits, query=query, limit=10)
            return json.dumps(hits, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"search_patient_visits failed: {exc}"})

    @tool
    def get_patient_allergies_and_vitals() -> str:
        """Fetch longitudinal vitals timeline and confirmed/negated allergies across all approved visits.

        Use before answering questions about allergy safety, BP/pulse/SpO2 trends, or baseline vitals.
        Returns JSON with `active_allergies`, `negated_allergies`, and `vitals_timeline`.
        """
        try:
            return json.dumps(extract_vitals_and_allergies(visits), ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"get_patient_allergies_and_vitals failed: {exc}"})

    @tool
    def lookup_indian_drug(
        brand_name: Annotated[
            str,
            Field(description="Indian medicine brand or generic query, e.g. 'Dolo 650', 'Augmentin 625', or 'Pan-D'."),
        ],
    ) -> str:
        """Look up an Indian medicine brand in the verified drug catalog.

        Use to verify exact ALL CAPS generic salt composition, strength, and pack form before answering dosing/interaction questions.
        Returns JSON with `drug_name`, `generic_name` (ALL CAPS), and `strength`, or `{"found": false}`.
        """
        try:
            hit = cat.lookup(brand_name)
            return json.dumps(hit or {"found": False, "brand_name": brand_name}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"lookup_indian_drug failed: {exc}"})

    @tool
    def lookup_icd10_code(
        diagnosis_text: Annotated[
            str,
            Field(description="Clinical condition or symptom phrase in English/Hinglish, e.g. 'viral fever' or 'hypertension'."),
        ],
    ) -> str:
        """Look up matching ICD-10 diagnosis codes for a clinical condition or symptom.

        Use when the doctor asks for ICD-10 coding or standard classification of a diagnosis.
        Returns JSON with `code`, `display`, and `system` (`http://hl7.org/fhir/sid/icd-10`), or `{"found": false}`.
        """
        try:
            hits = lookup_icd10(diagnosis_text)
            return json.dumps(hits or {"found": False, "query": diagnosis_text}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"lookup_icd10_code failed: {exc}"})

    @tool
    def lookup_drug_safety_label(
        generic_salt: Annotated[
            str,
            Field(description="Generic salt name (e.g. 'PARACETAMOL', 'PANTOPRAZOLE', 'AMOXICILLIN'). Resolve Indian brands first via lookup_indian_drug."),
        ],
    ) -> str:
        """Look up openFDA drug label safety warnings, contraindications, and drug interactions by generic salt.

        Use for research, treatment safety, or interaction questions after resolving the generic salt.
        Returns JSON with `boxed_warning`, `contraindications`, `drug_interactions`, and `warnings`.
        """
        try:
            return json.dumps(_ref_fda_lookup(generic_salt), ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"lookup_drug_safety_label failed: {exc}"})

    @tool
    def lookup_abdm_terminology(
        term: Annotated[
            str,
            Field(description="Clinical condition, symptom, or generic drug term to look up in India's NRCeS BHTS (ABDM SNOMED CT)."),
        ],
    ) -> str:
        """Look up standardized SNOMED CT clinical or drug concepts via India's NRCeS BHTS FHIR terminology service.

        Use when the doctor asks for ABDM/SNOMED CT standard terminology or Indian EHR coding.
        Returns JSON with `matches` containing `code`, `display`, and `system`.
        """
        try:
            return json.dumps(_ref_abdm_lookup(term), ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"error": f"lookup_abdm_terminology failed: {exc}"})

    return [
        search_patient_visits,
        get_patient_allergies_and_vitals,
        lookup_indian_drug,
        lookup_icd10_code,
        lookup_drug_safety_label,
        lookup_abdm_terminology,
    ]


async def run_patient_qa_agent(
    *,
    patient_id: str,
    question: str,
    visits: List[Dict[str, Any]],
    chat_history: Optional[List[Dict[str, Any]]] = None,
    intent: Optional[str] = None,
    router: Optional[ProviderRouter] = None,
    catalog: Optional[IndianDrugCatalog] = None,
) -> Dict[str, Any]:
    """Run bounded multi-step Patient Q&A and return answer + foldable reasoning blocks."""
    active_router = router or ProviderRouter()
    agent_spec = build_default_agent_registry().get("patient_qa_agent")
    if agent_spec and not agent_spec.enabled:
        raise RuntimeError("patient_qa_agent is disabled by admin.")
    budget = EncounterBudgetTracker()
    all_tools = build_patient_qa_tools(visits, catalog=catalog)
    tools = [t for t in all_tools if agent_spec is None or agent_spec.allows_tool(t.name)]
    max_calls = agent_spec.max_model_calls if agent_spec else 4
    model = PatientQAChatModel(
        router=active_router,
        budget=budget,
        providers=ProviderFactory.build_llm_chain(),
        max_model_calls=max_calls,
    )
    agent = create_agent(
        model=model,
        tools=tools,
        system_prompt=PATIENT_QA_SYSTEM_PROMPT,
        name=agent_spec.agent_id if agent_spec else "patient_qa_agent",
    )
    brief = f"Patient ID: {patient_id} · Approved visits on file: {len(visits)}"
    user_msg = build_patient_qa_user_message(brief, question, chat_history=chat_history, intent=intent)
    result = await agent.ainvoke(
        {"messages": [("user", user_msg)]},
        config={"recursion_limit": 10},
    )

    messages: List[BaseMessage] = list(result.get("messages") or [])
    trace_lines: List[str] = []
    for msg in messages:
        if isinstance(msg, AIMessage) and msg.tool_calls:
            for tc in msg.tool_calls:
                trace_lines.append(f"- **Tool `{tc['name']}`** args: `{json.dumps(tc.get('args') or {})}`")
        elif isinstance(msg, ToolMessage):
            preview = str(msg.content or "")[:180].replace("\n", " ")
            trace_lines.append(f"  - Result: `{preview}`")

    answer = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and str(msg.content or "").strip():
            answer = str(msg.content).strip()
            break
    if not answer:
        answer = "I reviewed the patient's approved visits but could not generate a summary. Please rephrase your question."

    blocks: List[Dict[str, Any]] = []
    if trace_lines:
        blocks.append(
            {
                "type": "reasoning",
                "title": f"Checked {len(visits)} approved visit(s)",
                "reasoning": "\n".join(trace_lines),
            }
        )
    blocks.append({"type": "markdown", "content": answer})

    return {
        "answer": answer,
        "blocks": blocks,
        "provider": model.last_provider,
        "visits_referenced": len(visits),
    }
