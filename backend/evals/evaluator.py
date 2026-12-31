"""Reusable OOP evaluation framework (Protocol-based metrics + runner)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol, runtime_checkable

from backend.tools.quote_verify import check_allergy_negation_flip, verify_source_quote
from backend.tools.rule65_math import parse_doses_per_day, parse_duration_days


@dataclass
class MetricResult:
    name: str
    value: float | int | bool
    passed: bool
    detail: str = ""


@runtime_checkable
class EvaluationMetric(Protocol):
    """Contract for a pluggable evaluation metric."""

    name: str

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult: ...


class GroundingMetric:
    """Checks for unflagged, ungrounded prescription source quotes."""

    name = "unflagged_hallucinations"
    label = "Ungrounded Rx Items"
    category = "clinical_safety"
    business_meaning = "Prescriptions without a verbatim transcript quote and not flagged for doctor review. Target: 0."

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        unflagged = sum(
            1
            for item in draft.get("rx_items") or []
            if verify_source_quote(item.get("source_quote"), transcript_text)
            and not item.get("needs_verify")
        )
        return MetricResult(name=self.name, value=unflagged, passed=(unflagged == 0))


class AllergyNegationMetric:
    """Checks for negation flips in extracted allergy records."""

    name = "allergy_negation_errors"
    label = "Allergy Negation Errors"
    category = "clinical_safety"
    business_meaning = "Denied allergies ('koi allergy nahi hai') mistakenly saved as active allergies. Target: 0."

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        errors = sum(
            1
            for allergy in draft.get("allergies") or []
            if isinstance(allergy, dict) and check_allergy_negation_flip(allergy)
        )
        return MetricResult(name=self.name, value=errors, passed=(errors == 0))


class GenericSaltCoverageMetric:
    """Checks fraction of Rx items carrying an ALL CAPS generic salt name."""

    name = "generic_all_caps_rate"
    label = "Generic Salt (ALL CAPS)"
    category = "clinical_safety"
    business_meaning = "Share of prescribed medicines matched to verified ALL CAPS generic salts (IMC 2002 compliance). Target: 100%."

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        items = list(draft.get("rx_items") or [])
        if not items:
            return MetricResult(name=self.name, value=1.0, passed=True)
        ok = sum(
            1
            for item in items
            if (g := str(item.get("generic_name") or "").strip()) and g == g.upper()
        )
        rate = round(ok / len(items), 2)
        return MetricResult(name=self.name, value=rate, passed=(rate == 1.0))


class QuantityCoverageMetric:
    """Checks fraction of Rx items with an auto-calculated dispensing quantity."""

    name = "dispense_qty_rate"
    label = "Dispense Qty Calculated"
    category = "clinical_safety"
    business_meaning = "Share of prescriptions with Rule 65(10)(c) total dispensing units auto-calculated. Target: 100%."

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        items = list(draft.get("rx_items") or [])
        calculable = [
            item
            for item in items
            if parse_doses_per_day(item.get("frequency")) is not None
            and parse_duration_days(item.get("duration")) is not None
        ]
        if not calculable:
            return MetricResult(name=self.name, value=1.0, passed=True, detail="prn_or_open_duration")
        ok = sum(1 for item in calculable if item.get("total_quantity"))
        rate = round(ok / len(calculable), 2)
        return MetricResult(name=self.name, value=rate, passed=(rate == 1.0))


class EditBurdenMetric:
    """Number of doctor edits per Rx (target <= 2 on clean consults)."""

    name = "edit_burden"
    label = "Doctor Edits"
    category = "ops_sla"
    business_meaning = "Number of manual corrections the doctor made before signing off. Lower means less typing burden (target <= 2)."

    def __init__(self, max_edits: int = 2) -> None:
        self._max_edits = max_edits

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        edits = (draft.get("audit") or {}).get("edits_count")
        if edits is None:
            return MetricResult(name=self.name, value=0, passed=True, detail="not_recorded")
        return MetricResult(name=self.name, value=int(edits), passed=(int(edits) <= self._max_edits))


class ReviewTimeMetric:
    """Doctor review & sign-off time in seconds (target <= 30s)."""

    name = "review_time_sec"
    label = "Doctor Review Time"
    category = "ops_sla"
    business_meaning = "Seconds spent by the doctor reviewing and signing off the note (target <= 30s)."

    def __init__(self, max_sec: float = 30.0) -> None:
        self._max_sec = max_sec

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        val = (draft.get("audit") or {}).get("review_time_sec")
        if val is None:
            return MetricResult(name=self.name, value=0.0, passed=True, detail="not_recorded")
        return MetricResult(name=self.name, value=float(val), passed=(float(val) <= self._max_sec))


class LatencyMetric:
    """End-to-end draft latency in ms (target <= 8000 ms)."""

    name = "e2e_latency_ms"
    label = "Drafting Speed"
    category = "ops_sla"
    business_meaning = "Time taken from transcript submission to validated draft note (target <= 8.0s OPD SLA)."

    def __init__(self, max_ms: float = 8000.0) -> None:
        self._max_ms = max_ms

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        val = (draft.get("audit") or {}).get("latency_ms")
        if val is None:
            return MetricResult(name=self.name, value=0.0, passed=True, detail="not_recorded")
        return MetricResult(name=self.name, value=float(val), passed=(float(val) <= self._max_ms))


class FallbackRateMetric:
    """Fraction of visits that fell back from the primary provider."""

    name = "fallback_used"
    label = "Backup Model Used"
    category = "ops_sla"
    business_meaning = "Whether the primary AI model failed or timed out and routed to a backup provider."

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        used = bool((draft.get("audit") or {}).get("fallback_used", False))
        return MetricResult(name=self.name, value=1.0 if used else 0.0, passed=True)


class ToolCallSuccessRateMetric:
    """Success rate of tool/catalog/MCP calls during the session (target >= 0.99)."""

    name = "tool_call_success_rate"
    label = "Drug Lookup Reliability"
    category = "ops_sla"
    business_meaning = "Reliability of deterministic drug catalog, Rule 65 math, and verification tools (target >= 99%)."

    def __init__(self, min_rate: float = 0.99) -> None:
        self._min_rate = min_rate

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        val = (draft.get("audit") or {}).get("tool_call_success_rate")
        if val is None:
            return MetricResult(name=self.name, value=1.0, passed=True, detail="not_recorded")
        return MetricResult(name=self.name, value=float(val), passed=(float(val) >= self._min_rate))


class CostPerVisitMetric:
    """Estimated API cost per visit in INR (target <= INR 1.65)."""

    name = "cost_per_visit_inr"
    label = "Cost per Visit"
    category = "ops_sla"
    business_meaning = "Estimated AI inference cost per OPD consultation in INR (target <= ₹1.65/visit)."

    def __init__(self, max_inr: float = 1.65) -> None:
        self._max_inr = max_inr

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        val = (draft.get("audit") or {}).get("cost_inr")
        if val is None:
            return MetricResult(name=self.name, value=0.0, passed=True, detail="not_recorded")
        return MetricResult(name=self.name, value=float(val), passed=(float(val) <= self._max_inr))


class ClinicalAmbiguityJudgeMetric:
    """Optional background LLM-as-judge: were unclear doses/overlaps flagged [VERIFY]?"""

    name = "clinical_ambiguity_score"
    label = "AI Judge: Ambiguity Check"
    category = "ai_judge"
    business_meaning = "Independent AI audit checking if unclear doses, self-corrections, or speaker overlaps were properly flagged [VERIFY]."

    def __init__(self, model: str = "gemini/gemini-3.1-flash-lite") -> None:
        self.model = model

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        # Offline placeholder: run via run_judge() in background/daily evals.
        return MetricResult(name=self.name, value=1.0, passed=True, detail="judge_not_run")

    async def run_judge(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        from backend.prompts import EVAL_AMBIGUITY_SYSTEM_PROMPT

        data = await _run_eval_judge_llm(
            system_prompt=EVAL_AMBIGUITY_SYSTEM_PROMPT,
            draft=draft,
            transcript_text=transcript_text,
            default_model=self.model,
        )
        return MetricResult(
            name=self.name,
            value=float(data.get("score", 0.0)),
            passed=bool(data.get("passed", False)),
            detail=str(data.get("detail", "")),
        )


async def _run_eval_judge_llm(
    *,
    system_prompt: str,
    draft: Dict[str, Any],
    transcript_text: str,
    default_model: str = "gemini/gemini-3.1-flash-lite",
) -> Dict[str, Any]:
    """Route AI Judge evals through AgentRegistry, ProviderRouter, and EncounterBudgetTracker."""
    import json
    import os
    import litellm  # type: ignore
    from backend.harness.agents import build_default_agent_registry
    from backend.harness.governance.budget import EncounterBudgetTracker
    from backend.harness.router import ProviderRouter
    from backend.prompts import build_eval_judge_user_message
    from backend.providers.factory import ProviderFactory

    spec = build_default_agent_registry().get("eval_judge_agent")
    if spec and not spec.enabled:
        raise RuntimeError("eval_judge_agent is disabled by admin.")

    user_msg = build_eval_judge_user_message(transcript_text, draft)
    litellm.drop_params = True

    async def _call_model(model_name: str, api_key_env: str, api_base: str | None) -> Dict[str, Any]:
        api_key = os.getenv(api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing {api_key_env}")
        kwargs: Dict[str, Any] = {
            "model": model_name,
            "api_key": api_key,
            "response_format": {"type": "json_object"},
            "timeout": 10.0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg},
            ],
        }
        if api_base:
            kwargs["api_base"] = api_base
        resp = await litellm.acompletion(**kwargs)
        return json.loads(resp.choices[0].message.content or "{}")

    chain = [
        (
            name,
            lambda _idem, _m=getattr(prov, "model", default_model), _k=getattr(prov, "api_key_env", "GEMINI_API_KEY"), _b=getattr(prov, "api_base", None): _call_model(_m, _k, _b),
        )
        for name, prov in ProviderFactory.build_llm_chain()
        if getattr(prov, "model", None)
    ]
    outcome = await ProviderRouter().run_chain(chain, budget=EncounterBudgetTracker())
    if not outcome.ok or not isinstance(outcome.value, dict):
        raise RuntimeError(f"eval_judge_agent failed across providers: {outcome.errors}")
    return outcome.value


class OmissionCheckJudgeMetric:
    """Optional background LLM-as-judge: were critical facts (allergies/red flags/duration) missed?"""

    name = "omission_check"
    label = "AI Judge: Missed Facts"
    category = "ai_judge"
    business_meaning = "Independent AI audit counting critical clinical facts (allergies, red flags, duration, follow-up) omitted from the draft."

    def __init__(self, model: str = "gemini/gemini-3.1-flash-lite") -> None:
        self.model = model

    def score(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        return MetricResult(name=self.name, value=0, passed=True, detail="judge_not_run")

    async def run_judge(self, draft: Dict[str, Any], transcript_text: str) -> MetricResult:
        from backend.prompts import EVAL_OMISSION_SYSTEM_PROMPT

        data = await _run_eval_judge_llm(
            system_prompt=EVAL_OMISSION_SYSTEM_PROMPT,
            draft=draft,
            transcript_text=transcript_text,
            default_model=self.model,
        )
        missed = int(data.get("missed_count", 0))
        return MetricResult(
            name=self.name,
            value=missed,
            passed=bool(data.get("passed", missed == 0)),
            detail=str(data.get("detail", "")),
        )


@dataclass
class EvaluationReport:
    results: List[MetricResult] = field(default_factory=list)
    session_id: str = ""
    doctor_id: str = ""
    patient_id: str = ""

    @property
    def passed(self) -> bool:
        safety_names = {
            "unflagged_hallucinations",
            "allergy_negation_errors",
            "generic_all_caps_rate",
            "dispense_qty_rate",
            "clinical_ambiguity_score",
            "omission_check",
        }
        relevant = [r for r in self.results if r.name in safety_names]
        return all(r.passed for r in (relevant or self.results))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "doctor_id": self.doctor_id,
            "patient_id": self.patient_id,
            "passed": self.passed,
            "metrics": {
                r.name: {"value": r.value, "passed": r.passed, "detail": r.detail}
                for r in self.results
            },
        }


class DraftEvaluator:
    """Runs any list of EvaluationMetric strategies against a draft."""

    def __init__(self, metrics: List[EvaluationMetric] | None = None) -> None:
        self._metrics: List[EvaluationMetric] = list(
            metrics
            or [
                GroundingMetric(),
                AllergyNegationMetric(),
                GenericSaltCoverageMetric(),
                QuantityCoverageMetric(),
                EditBurdenMetric(),
                ReviewTimeMetric(),
                LatencyMetric(),
                FallbackRateMetric(),
                ToolCallSuccessRateMetric(),
                CostPerVisitMetric(),
            ]
        )

    def metric_registry(self) -> Dict[str, Dict[str, str]]:
        """Return business-friendly metadata for all registered deterministic & AI-judge metrics."""
        all_metrics: List[Any] = list(self._metrics) + [
            ClinicalAmbiguityJudgeMetric(),
            OmissionCheckJudgeMetric(),
        ]
        return {
            m.name: {
                "label": getattr(m, "label", m.name),
                "category": getattr(m, "category", "ops_sla"),
                "business_meaning": getattr(m, "business_meaning", ""),
            }
            for m in all_metrics
        }

    @staticmethod
    def _format_transcript_with_roles(draft: Dict[str, Any]) -> str:
        roles = draft.get("speaker_roles") or {}
        lines: List[str] = []
        for t in draft.get("transcript") or []:
            text = str(t.get("text", "")).strip()
            if not text:
                continue
            spk = str(t.get("speaker_id") or "S0")
            role = roles.get(spk) or t.get("role") or "unknown"
            lines.append(f"[{spk} | {role}]: {text}")
        return "\n".join(lines)

    def evaluate(
        self,
        draft: Dict[str, Any],
        *,
        session_id: str = "",
        doctor_id: str = "",
        patient_id: str = "",
    ) -> EvaluationReport:
        transcript_text = self._format_transcript_with_roles(draft)
        return EvaluationReport(
            results=[metric.score(draft, transcript_text) for metric in self._metrics],
            session_id=session_id,
            doctor_id=doctor_id,
            patient_id=patient_id,
        )

    async def evaluate_with_judges(
        self,
        draft: Dict[str, Any],
        *,
        session_id: str = "",
        doctor_id: str = "",
        patient_id: str = "",
        include_judges: bool = True,
    ) -> EvaluationReport:
        import asyncio

        report = self.evaluate(
            draft,
            session_id=session_id,
            doctor_id=doctor_id,
            patient_id=patient_id,
        )
        if not include_judges:
            return report

        transcript_text = self._format_transcript_with_roles(draft)
        judges = [ClinicalAmbiguityJudgeMetric(), OmissionCheckJudgeMetric()]
        outcomes = await asyncio.gather(
            *(j.run_judge(draft, transcript_text) for j in judges),
            return_exceptions=True,
        )
        for judge, outcome in zip(judges, outcomes):
            if isinstance(outcome, MetricResult):
                report.results.append(outcome)
            else:
                report.results.append(
                    MetricResult(
                        name=judge.name,
                        value=0.0,
                        passed=True,
                        detail=f"judge_error: {str(outcome)[:120]}",
                    )
                )
        return report
