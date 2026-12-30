"""LangGraph `create_react_agent` runner with `tools=[]` and deterministic validation outside.

Gives extract_intake, extract_plan, and repair nodes full ReAct agent traces
in LangGraph/Langfuse while keeping ProviderRouter fallbacks, EncounterBudgetTracker,
and deterministic EvidenceLedger validation intact.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Type

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel, PrivateAttr

from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.router import ProviderRouter, RouteOutcome


def _extract_prompts_from_messages(messages: Sequence[BaseMessage]) -> Tuple[str, str]:
    system_parts: List[str] = []
    user_parts: List[str] = []
    for msg in messages:
        content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
        if msg.type == "system":
            system_parts.append(content)
        else:
            user_parts.append(content)
    return "\n\n".join(system_parts), "\n\n".join(user_parts)


async def _invoke_provider_json(
    provider: Any,
    *,
    mode: str,
    transcript: List[Dict[str, Any]],
    system_prompt: str,
    user_message: str,
    schema_cls: Type[BaseModel],
    idempotency_key: str,
    previous_draft: Optional[Dict[str, Any]] = None,
    findings: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Call native/LiteLLM structured backend directly from ReAct messages, or fall back to Protocol mocks."""
    if hasattr(provider, "_create_structured"):
        return await provider._create_structured(
            system_instruction=system_prompt,
            user_input=user_message,
            schema_cls=schema_cls,
            idempotency_key=idempotency_key,
        )
    if hasattr(provider, "_complete_json"):
        return await provider._complete_json(
            system_prompt=system_prompt,
            user_message=user_message,
            schema_cls=schema_cls,
            idempotency_key=idempotency_key,
        )
    if mode == "repair":
        return await provider.repair(
            transcript,
            previous_draft or {},
            findings or [],
            idempotency_key=idempotency_key,
        )
    return await provider.extract(
        transcript,
        idempotency_key=idempotency_key,
        schema_cls=schema_cls,
        system_prompt=system_prompt,
    )


class RouterChatModel(BaseChatModel):
    """LangChain BaseChatModel adapter backed by Doctor Scribe's ProviderRouter."""

    _router: ProviderRouter = PrivateAttr()
    _budget: EncounterBudgetTracker = PrivateAttr()
    _providers: List[Tuple[str, Any]] = PrivateAttr()
    _mode: str = PrivateAttr()
    _transcript: List[Dict[str, Any]] = PrivateAttr()
    _schema_cls: Type[BaseModel] = PrivateAttr()
    _previous_draft: Optional[Dict[str, Any]] = PrivateAttr()
    _findings: Optional[List[Dict[str, Any]]] = PrivateAttr()
    _last_outcome: Optional[RouteOutcome] = PrivateAttr(default=None)

    def __init__(
        self,
        *,
        router: ProviderRouter,
        budget: EncounterBudgetTracker,
        providers: List[Tuple[str, Any]],
        mode: str,
        transcript: List[Dict[str, Any]],
        schema_cls: Type[BaseModel],
        previous_draft: Optional[Dict[str, Any]] = None,
        findings: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        super().__init__()
        self._router = router
        self._budget = budget
        self._providers = providers
        self._mode = mode
        self._transcript = transcript
        self._schema_cls = schema_cls
        self._previous_draft = previous_draft
        self._findings = findings

    @property
    def _llm_type(self) -> str:
        return "doctor_scribe_router"

    @property
    def _identifying_params(self) -> Dict[str, Any]:
        return {"model_name": self._providers[0][0] if self._providers else "doctor_scribe_router"}

    @property
    def last_outcome(self) -> Optional[RouteOutcome]:
        return self._last_outcome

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
        system_prompt, user_message = _extract_prompts_from_messages(messages)
        chain = [
            (
                name,
                lambda idem, _p=prov: _invoke_provider_json(
                    _p,
                    mode=self._mode,
                    transcript=self._transcript,
                    system_prompt=system_prompt,
                    user_message=user_message,
                    schema_cls=self._schema_cls,
                    idempotency_key=idem,
                    previous_draft=self._previous_draft,
                    findings=self._findings,
                ),
            )
            for name, prov in self._providers
        ]
        outcome = await self._router.run_chain(
            chain,
            budget=self._budget,
            max_retries_per_provider=0,
        )
        self._last_outcome = outcome
        if not outcome.ok or outcome.value is None:
            raise RuntimeError(f"All providers failed in {self._mode}: {outcome.errors}")
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=json.dumps(outcome.value)))]
        )


async def invoke_react_json(
    *,
    router: ProviderRouter,
    budget: EncounterBudgetTracker,
    providers: List[Tuple[str, Any]],
    mode: str,
    transcript: List[Dict[str, Any]],
    schema_cls: Type[BaseModel],
    system_prompt: str,
    user_message: str,
    name: str,
    previous_draft: Optional[Dict[str, Any]] = None,
    findings: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], float]:
    """Run LangGraph `create_react_agent(..., tools=[])` and return (parsed_dict, provider, latency_ms)."""
    chat_model = RouterChatModel(
        router=router,
        budget=budget,
        providers=providers,
        mode=mode,
        transcript=transcript,
        schema_cls=schema_cls,
        previous_draft=previous_draft,
        findings=findings,
    )
    agent = create_react_agent(
        model=chat_model,
        tools=[],
        prompt=system_prompt,
        name=name,
    )
    try:
        result = await agent.ainvoke({"messages": [("user", user_message)]})
        final_msg = result["messages"][-1]
        raw = final_msg.content if isinstance(final_msg.content, str) else json.dumps(final_msg.content)
        parsed = schema_cls.model_validate_json(raw).model_dump()
        outcome = chat_model.last_outcome
        provider_name = outcome.provider_name if outcome else None
        return parsed, provider_name, round(budget.elapsed_sec * 1000, 1)
    except Exception:
        return None, None, round(budget.elapsed_sec * 1000, 1)
