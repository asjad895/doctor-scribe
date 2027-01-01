# Doctor Scribe — AGENTS.md

Pilot checklist for building the Indian OPD Doctor Scribe. Keep under ~60 lines.

## 5 Non-Negotiables (Addy Osmani Agent Skills)
1. **Surface assumptions before building.** Never hide silent assumptions.
2. **Stop and ask when requirements conflict.** Never guess.
3. **Push back when warranted.** The agent is not a yes-machine.
4. **Prefer the boring, obvious solution.** Cleverness is expensive.
5. **Touch only what you are asked to touch.** Do not modify unrelated files.

## Architecture & Boundaries (JobPilot Harness Pattern + OOP/LLD)
- **LiteLLM first:** Use **LiteLLM** for all supported LLM/STT providers; write a custom adapter **only** when LiteLLM lacks a provider/feature (e.g., Sarvam diarization). Wire providers via **Strategy + Factory** behind `contracts.py` Protocols.
- `backend/providers/` — Raw STT/LLM/TTS/Triage clients. **Must never import** `backend.harness.*`.
- `backend/tools/` — Raw deterministic utilities (drug CSV lookup, Rule 65 math, quote/negation checks, `evidence_linker.py`, `fhir_export.py`, `fhir_ehr_store.py`, `clinical_reference.py` for openFDA + NRCeS BHTS behind opt-in env flags). **Must never import** `backend.harness.*`.
- `backend/harness/` — Contracts (`Protocol`), fallback `router.py`, `agents/registry.py` (`AgentRegistry`/`AgentSpec`), `tools/registry.py` (`ToolRegistry`/`ToolSpec`), `MCPToolAdapter`, `specialties.py` (`SpecialtyPack`), `governance/` (`policy.py`, `budget.py`), `evidence/ledger.py`.
- `backend/nodes/` — Modular LangGraph nodes (`transcribe.py`, `triage.py`, `extract.py`, `validate.py`, `repair.py`, `review.py`).
- `backend/graph.py` — Assembles modular nodes into the recoverable **LangGraph** `StateGraph` (`session_id`) with **`SqliteSaver`** checkpointer in v1 (swappable to Postgres/Redis in Phase 2) and HITL `interrupt` before sign-off/export.
- `backend/api/` — Thin FastAPI routes only (no business logic).

## Hard Clinical, Quota & Security Rules
- **Cascaded pipeline only:** Never use end-to-end S2S or translate-first before extraction (`mode=mixed` verbatim transcript always).
- **Privacy & Approval Gate:** Never store raw audio in cross-session memory; enforce `doctor_approved == true` before any export or patient-record save.
- **PEP & Registry Discipline:** Route exports, memory writes, and `ToolRegistry.execute(..., policy_engine=...)` through `PolicyEngine`. Register every agent in `AgentRegistry` (`allowed_tools`, `requires_hitl`, `max_model_calls`) and every tool in `ToolRegistry` using `verb_noun` `snake_case`, dedicated Pydantic `params_model` with `Field(description=...)`, and no duplicate capabilities.
- **UI & Frontend Standard:** Use **Tailwind CSS v4 + shadcn/ui JSX primitives** (`frontend/src/components/ui/`) + `lucide-react`, code-split heavy views with `React.lazy`, and follow installed UI skills (`react-best-practices`, `web-design-guidelines`, `ui-ux-pro-max`, `impeccable`, `modern-web-guidance`).
- **Secrets & Auth:** Never read, print, or log `.env` keys/values unless explicitly asked by the user. Read config via backend `Settings` only—never expose secrets in API responses or UI. Enable auth before deploy to prevent unauthorized agent/API use.
- **Multi-speaker safety (>2):** Do not hardcode 2 speakers. Pass `role_hint` as advisory only + preserve timestamps; only `doctor` turns may populate `rx_items` or `provisional_diagnosis`; unclear attribution → `[VERIFY]`.
- **Per-doctor memory & caching:** Always inject `doctor_settings` + `edit_feedback` via `<doctor_preferences>` in the user message (`build_extraction_user_message`), never in the static system prompt.
- **Deterministic safety gate is ALWAYS ON** regardless of which fallback model ran (ALL CAPS generic salt, Rule 65 qty w/ fractions & units, verbatim `source_quote`, Hinglish negation regex).
- **Phase 2 Interop & FHIR:** Target **Scribe Exchange Protocol** (`scribe-emr-protocol`) and **HealthChain** (`FHIRToolkit` + `validate_resource`) via `MCPToolAdapter` / approved export—never hand-roll raw FHIR.
- **Blocked Gemini 20-RPD models (never use as primary):** `Helium`, `4 Hydrogen`, `3.8 Flash`, `3.6 Flash`, `3 Flash`, `2.5 Flash Lite`.
- **Blocked licenses (never use commercially):** `pyannote 3.1+`, `Meta MMS-TTS`, `XTTS-v2`.
- **Reliability:** Max **1 retry** per provider, idempotency key, circuit breaker, **never lose the raw transcript** if all LLMs fail.
- **Silent pass, verbose fail:** Clean fields emit no noise; flagged fields carry an explicit `verify_reason`.

## 3-Layer Failure Ratchet
Every real bug becomes: (1) one line in this file or prompt rule, (2) a deterministic validator/hook, (3) a unit/eval test. Delete rules when models outgrow them.

## Verification
- Syntax: `python -m py_compile <changed_files>`
- Tests: `pytest <relevant_tests> -q`
