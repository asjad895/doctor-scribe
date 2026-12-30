# Doctor Scribe — Evaluation & Observability Architecture

## 1. Reusable OOP Design (`backend/evals/evaluator.py`)
- **`EvaluationMetric` Protocol** — Single contract (`name`, `score(draft, transcript_text) -> MetricResult`).
- **`DraftEvaluator`** — Runs any list of pluggable metrics and returns an `EvaluationReport` (`passed` + per-metric dict).
- **Zero-LLM by default:** Deterministic checks run fast and free on every demo, PR, and approved visit.

## 2. Metrics & Business Meaning

### Clinical Safety & Compliance Metrics
| Metric | Target | Business / Clinical Meaning |
| :--- | :--- | :--- |
| `unflagged_hallucinations` | `0` | Medicines with no matching transcript quote and no `VERIFY` flag. Must be `0` for patient safety. |
| `allergy_negation_errors` | `0` | Catches flips like *"koi allergy nahi hai"* parsed as an active allergy. |
| `generic_all_caps_rate` | `1.0` (100%) | IMC 2002 Clause 1.5 compliance (`ALL CAPS` generic salt paired with brand). |
| `dispense_qty_rate` | `1.0` (100%) | Rule 65(10)(c) compliance (`frequency × duration` total units auto-calculated). |

### Speed, UX & Operational Metrics
| Metric | Target | Business / Operational Meaning |
| :--- | :--- | :--- |
| `edit_burden` | `≤ 2` edits / Rx | Measures doctor effort on clean consults (too high → abandonment). |
| `review_time_sec` | `≤ 30 s` | Clinic throughput in a 3–5 min OPD visit. |
| `e2e_latency_ms` | `≤ 8,000 ms` | Perceived speed from audio/text stop to draft Rx. |
| `fallback_used` | `< 5%` | Provider reliability (how often primary STT/LLM stepped down). |
| `tool_call_success_rate` | `≥ 0.99` | Health of drug catalog, optional embeddings & MCP integrations. |
| `cost_per_visit_inr` | `≤ ₹1.65` | Unit economics predictability at 10 → 500 doctors. |

## 3. Observability (`backend/harness/observability.py`)
- `TraceSpan` and `record_trace()` append structured JSONL events to `traces.jsonl` (`ts`, `session_id`, `stage`, `ok`, `latency_ms`, `provider`, `metadata`).
- Automatically redacts `api_key`, `authorization`, `raw_audio`, `audio_bytes`, `secret`, and `token`.
- Ready to forward to open-source **Langfuse** or **Arize Phoenix** later without changing pipeline code.

## 4. Execution & Scheduling (On-Demand + Daily)

```mermaid
flowchart LR
    TRIG["Trigger: On-Demand (CLI / API)<br/>or Daily Schedule (Prefect / DBOS)"] --> LOAD["Load Golden Cases +<br/>Last 24h traces.jsonl / approved_visits"]
    LOAD --> EVAL["DraftEvaluator.evaluate()<br/>(All 10 EvaluationMetric classes)"]
    EVAL --> REPORT["Save EvaluationReport<br/>(JSON / Dashboard)"]
    REPORT --> ALERT{"Any safety metric failed<br/>or latency > 8s?"}
    ALERT -- "Yes" --> ACT["Alert + 3-Layer Failure Ratchet"]
    ALERT -- "No" --> OK["Pass"]
```

- **On-Demand (v1):** Run `DraftEvaluator` manually after any prompt, model fallback, or catalog change.
- **Daily Scheduled (Phase 2 — Prefect / DBOS + `groundeval`):** Wrap `DraftEvaluator` in a lightweight Prefect flow or DBOS durable cron job running nightly over the last 24 hours of traces and approved visits, aligned with `HealthChain` / `groundeval` grounding and negation-fidelity benchmarks (zero impact on live consult latency).
