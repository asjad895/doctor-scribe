# Doctor Scribe — Progress & Changelog

## 2026-12-29

### Specs & Architecture
- [AGENTS.md](../AGENTS.md) — Lean pilot checklist (<60 lines), 5 non-negotiables, LiteLLM-first + Strategy/Factory, 3-layer failure ratchet, secrets/auth security rules.
- [SPEC.md](SPEC.md) — FastAPI endpoints (incl. `/api/patients`, `/api/settings`, `/api/admin/evals`), `EncounterDraft` JSON contract (`speaker_roles` for >2 speakers), fallback chains, memory tiers.
- [ARCHITECTURE.md](ARCHITECTURE.md) — LangGraph workflow (`SqliteSaver` + `doctor_review` HITL interrupt), dual-path live captions + final diarized STT, background `post_approve_orchestrator`, 5 production patterns audit, §10 Design Decisions/Tradeoffs/Assumptions.
- [TOOL_REGISTRY_ARCH.md](TOOL_REGISTRY_ARCH.md) — `ToolRegistry`, `MCPToolAdapter`, drug catalog search pipeline, domain rules vs. cached prompts, MCP prompt-injection & progressive disclosure rules.
- [EVALUATION_ARCH.md](EVALUATION_ARCH.md) — Reusable OOP eval architecture, 10 deterministic + 2 optional LLM-as-Judge metrics, on-demand & daily scheduled (Prefect/DBOS) flow.
- [STT_BENCHMARK.md](STT_BENCHMARK.md) — Full 6-case multi-language/multi-speaker/noisy STT benchmark, `saaras:v3` vs `saaras:v4 + keyterms` results, provider metadata matrix, bugs caught, and final STT chain decision.
- [PRD_ Indian OPD Doctor Scribe .md](../Research/PRD_%20Indian%20OPD%20Doctor%20Scribe%20.md) — Added §16 Implemented Extras Beyond v1 Draft.

### Build (All P0 & P1 Complete)
- **Harness (`backend/harness/`):** `contracts.py`, `router.py`, `governance/policy.py`, `governance/budget.py`, `governance/rate_limit.py` (default `2 req/min`), `tools/registry.py`, `tools/mcp_adapter.py`, `evidence/ledger.py` (stateless), `observability.py` (`traces.jsonl` + secret/audio redaction).
- **Prompts (`backend/prompts/`):** `extraction.py` (`EXTRACTION_SYSTEM_PROMPT` static for prefix caching, Indian OPD Hinglish mappings, `<untrusted_transcript>` boundary, `build_extraction_user_message()`).
- **Tools (`backend/tools/`):** `rule65_math.py`, `quote_verify.py`, `drug_lookup.py` (standalone, never import `harness`).
- **Catalog Data (`backend/data/`):** Downloaded MIT-licensed `indian_medicine_data.csv` (31.8 MB), auto-loaded on startup.
- **Providers (`backend/providers/`):** `llm_litellm.py` (Pydantic structured output + JSON fallback, auto Langfuse hook), `stt_adapters.py` (`SarvamSaarasSTT`, `GroqWhisperSTT`, `AssemblyAISTT`), `factory.py`.
- **Schemas & Pipeline (`backend/`):** `schemas.py` (incl. `PatientInfoSchema`), `demos.py`, `background.py` (SQLite `WAL` mode, non-blocking edit diff), `pipeline.py`, `api/main.py` (`DOCTOR_SCRIBE_API_KEY` auth hook, sync SQLite routes on threadpool).
- **Evals (`backend/evals/`):** `evaluator.py` — 10 deterministic metrics + 2 optional LLM-as-Judge metrics (`ClinicalAmbiguityJudgeMetric`, `OmissionCheckJudgeMetric`), carrying `session_id`, `doctor_id`, `patient_id`.
- **Frontend (`frontend/` — React + Vite):** Live `MediaRecorder` Opus 24 kbps upload → `/api/transcribe` → `/api/extract`, split-pane review (zero tech jargon), `patient_info`, click-to-highlight `source_quote`, inline Rx edit + live Rule 65 qty, 1-click Approve gate, Print A4 Rx, WhatsApp export, Patients panel, Settings tab, Admin Evals tab.
- **Config:** `.env.example` (no real keys printed or committed).

### Verification
- `python -m py_compile` passed on all Python backend modules.
- `python -m pytest doctor_scribe/backend/tests/test_core.py -v` — **8/8 passed in 0.84s** (zero LLM calls).

### Latest Polish (Same Session)
- Added `DEFAULT_DOCTOR_SETTINGS` in `backend/background.py` for instant doctor onboarding.
- Added `GET /api/memory`, `DELETE /api/memory/{id}`, and `GET /api/admin/overview` (zero secrets exposed) in `backend/api/main.py` and wired into React **Settings** & **Admin** tabs.
- Guarded Langfuse callback with `importlib.util.find_spec("langfuse")` in `backend/providers/llm_litellm.py` and added `langfuse>=2.50.0` to `requirements.txt`.
- Moved Vite dev server to port `5173` (`vite.config.js`) to avoid clashing with local Langfuse on `3000`.
- Polished `frontend/src/styles.css` (sticky frosted topbar, segmented tabs, layered shadows, sticky approval bar).
- Strengthened `.env` rule in `AGENTS.md` (never read/print/log `.env` unless explicitly asked).

### Refactor (Same Session — Removed `pipeline.py` Wrapper)
- Moved `DrugAndRule65Rule` & `GroundingAndNegationRule` → `backend/harness/evidence/rules.py` (exported from `backend/harness/evidence/__init__.py`).
- Added `backend/nodes/transcribe.py` (`make_transcribe_node`, `route_after_transcribe`, `transcribe_audio`) wired directly into `StateGraph` (`START -> transcribe -> triage -> extract -> doctor_review -> export -> END`); clears `audio_bytes` immediately after STT so raw audio is never checkpointed.
- Fixed real async bug caught by tests: switched `backend/graph.py` from sync `SqliteSaver` to `AsyncSqliteSaver` (`open_scribe_graph()` async context manager) wired via FastAPI `lifespan` (`app.state.graph`); added `aiosqlite>=0.20.0` to `requirements.txt`.
- Added `backend/tests/test_nodes_and_graph.py` (4 node/graph HITL tests) and expanded `backend/tests/test_core.py` (Hindi durations, typed `int` `VitalsSchema`, `DraftEvaluator` identity keys).
- Wired LangGraph-level Langfuse observability via `build_langgraph_config()` in `backend/graph.py` (passes `langfuse_session_id`, `langfuse_user_id`, `patient_id`, and guarded `langfuse.langchain.CallbackHandler`); added `langchain>=0.3.0` to `requirements.txt`.
- Fixed STT adapters after live testing & doc verification: Sarvam `mode="codemix"` + `with_timestamps=true`, added `GeminiTranscribeSTT` (`gemini-transcribe-1` via `v1beta/interactions` with `diarization_mode="speaker"`), disabled restricted Groq by default in `ProviderFactory.build_stt_chain()` (upgraded Groq to `verbose_json`), preserved full metadata (`language_code`, `confidence`, `start`/`end`, `usage`) on all turns, and bounded AssemblyAI polling deadline.
- Completed 6-case live STT benchmark (`backend/evals/stt_benchmark.py` -> `results/stt_benchmark_report.json`): English 1/2 spk, Hindi 2 spk, Hinglish 3/4 spk, Hinglish 3 spk noisy.
- Upgraded `SarvamSaarasSTT` to **`saaras:v4` Batch API + `keyterms`** (`POST /speech-to-text/job/v1`, `with_diarization=True`, `mode="codemix"`, AWS/Azure container-aware upload). **Live-verified on `hinglish_3spk_clean.wav`:** `3/3` speakers + exact Latin **`Pan-D`** & **`Dolo 650`** (`language_probability: 0.998`) on AWS Mumbai `ap-south-1`.
- Active STT chain: **`sarvam_saaras` (`v4` Batch) -> `gemini_transcribe_1` -> `assemblyai`** (Groq off); added **Devanagari negation markers** (`नहीं`, `नही`, `मत देना`, `बिना`) to `backend/tools/quote_verify.py` (+ regression tests).
- Live E2E workflow API test passed (`/health` -> `/transcribe` `Saaras v4` 6.18 s -> `/extract` `sarvam-105b` 1.25 s + safety gate -> `403` blocked export -> `/approve` HITL resume -> `200` WhatsApp -> `/admin/evals` `PASS`). Fixed missing `load_dotenv(...)` in `main.py`, defaulted `use_triage=False` (cuts `/api/extract` from ~21.5 s to ~1.3 s), and added `'subah'/'सुबह'=1-0-0` in `prompts/extraction.py`.
- Rebuilt `frontend/` (`App.jsx` + `styles.css`, `vite build` passed in 789 ms) into **left sidebar** (`+ New Consult`, Recent Sessions, `Patients`, `Settings`, `Admin`) + **center canvas** + **bottom docked composer with `+` Add Context popover** (audio upload, image/lab report Phase 2 slot, demo cases, patient ID pill, Mic, Draft Rx).
- Upgraded `backend/demos.py` from 4 → **6 realistic cases** (enriched with `patient_info`, typed vitals, Devanagari negation `कोई एलर्जी नहीं है`, `advice_only_no_rx`, and `pediatric_4spk_family` with 4 speakers + `weight_kg`).
- Live LLM extraction benchmark on `pediatric_4spk_family`: `api.sarvam.ai/v1` supports only `sarvam-105b` / `sarvam-105b-conversations`; `gemini-3.5-flash-lite` (`json_object` + `litellm.drop_params=True`) beat `sarvam-105b` on `S3: nurse`, negated allergy, and pediatric high-dose warning. Switched `LiteLLMExtractor` to `json_object` + post-parse `EncounterDraftSchema.model_validate()`, added `str` coercion validators in `schemas.py`, and promoted `gemini_3_5_flash_lite -> sarvam_105b -> gemini_3_1_flash_lite`.
- Live provider health probe caught `gemini_3_5_flash_lite` `503 ServiceUnavailableError` (`12.55s`) and `gemma-4-26b-it` `404`; promoted **`gemini_3_1_flash_lite` (`0.94s`) -> `sarvam_105b` (`1.06s`) -> `gemini_3_5_flash_lite` -> `gemini_3_5_flash_lite_native`** in `factory.py`, and fixed `gemma-4-26b-a4b-it`.
- Split extraction into full trace-visible LangGraph nodes: `transcribe -> triage -> [extract_intake || extract_plan] -> merge_draft -> validate -> [repair (max 1x on hard findings) -> validate] -> doctor_review -> export` (`backend/nodes/{extract,validate,repair}.py`, `ClinicalIntakeSchema` & `ClinicalPlanSchema` in `backend/schemas.py`, `INTAKE_SYSTEM_PROMPT` / `PLAN_SYSTEM_PROMPT` / `REPAIR_SYSTEM_PROMPT` in `backend/prompts/extraction.py`). Advisory drug-catalog misses skip repair; hard findings (grounding, negation flip, speaker mismatch, missing speaker roles) trigger 1 targeted repair pass and always re-validate. Updated `ARCHITECTURE.md` to match.
- Upgraded `DraftEvaluator` (`backend/evals/evaluator.py`) to run all **10 deterministic + 2 async LLM-as-Judge** metrics (`gemini-3.1-flash-lite`, `litellm.drop_params=True`), added non-blocking `POST /api/admin/evals/run` (`202 Accepted` + `BackgroundTasks` + SQLite `eval_jobs`/`eval_reports`) and `GET /api/admin/evals/jobs/{job_id}`, and exposed all 12 metrics + `!` business-meaning registry + right-side drawer in the Admin UI.
- Added Product landing page (`App.jsx` + `styles.css` unified Clinical Sapphire theme, hero mockup, 5-stage harness loop, FAQ), `OPD Rx View` | `SOAP Note` toggle, and removed beginner WhatsApp UI.
- Upgraded **Ask About This Patient** (`backend/nodes/patient_qa.py`, `backend/tools/patient_tools.py`, `patient_qa_history` in `background.py`/`memory.py`, `GET/POST/DELETE /api/patients/{id}/ask`, `RichAgentContent.jsx`) into a bounded multi-step `create_react_agent` with read-only tools, tool-fault containment, `ModelCallBudget`, foldable `reasoning` blocks, and persisted conversation history; updated `README.md` and `Research/open_source.md` (Mirobody).
- Updated `ARCHITECTURE.md` §11 with the phased harness roadmap: **Phase 1.75** (Non-SaMD `EvidenceRule`, `MDAgents`-style `ComplexityPolicy`, `HarnessSettings`) and **Phase 2** (ICD-10/ABDM coding `ToolSpec`, HealthChain FHIR MCP, Mirobody LOINC/UCUM lab OCR & `MedHall-Bench`/`ESL-Bench` evals).
- Implemented **Phase 1.75** in the harness layer: `HarnessSettings` (`backend/harness/config.py`, zero secret exposure), `ComplexityPolicy` (`backend/harness/complexity.py`, wired into `validate_node` `audit["complexity"]`), and `NonSaMDDiagnosisRule` (`backend/harness/evidence/rules.py`, wired into `build_default_ledger()`).
- Implemented **Phase 2A (ICD-10 Coding + FHIR Enrichment):** `lookup_icd10()` (`backend/tools/icd10_lookup.py`), `Condition.code.coding` (`http://hl7.org/fhir/sid/icd-10`) in `fhir_export.py`, and registered `icd10_lookup` in `ToolRegistry` (`main.py`).
- Implemented **Phase 2B & 2C (Lab OCR LOINC/UCUM + MedHall/ESL Bench):** `backend/tools/lab_loinc.py`, `POST /api/labs/extract` + `lab_loinc_normalize` in `ToolRegistry` + `+ Add Context -> Image / Lab report` wiring (`App.jsx`), and `backend/evals/clinical_bench.py` (`MedHall` & `ESL-Bench` regression suite).
- Updated `AGENTS.md` and `tests/test_core.py`.

### Optional Phase 2
- Swap SQLite → `PostgresSaver` / `PostgresStore` + Redis rate limiter for multi-node scale.
- Schedule daily evals via Prefect / DBOS and add `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` to `.env`.
- Implement 24 h raw audio auto-purge & multilingual DPDP consent notice for real clinical rollout.

## 2026-12-30

### Rx, Grounding, Memory & Phase 1.5 Updates
- **Open-Source Research (`Research/open_source.md`):** Documented **Lipi** (`eka-care/lipi`, `Parrotlet`, `Echo SDK`, `MedScribeAlliance/scribe-emr-protocol`) and **HealthChain** (`healthchainai/HealthChain`, `FHIRToolkit`, `validate_resource`, `groundeval`), and updated `ARCHITECTURE.md`, `TOOL_REGISTRY_ARCH.md`, `EVALUATION_ARCH.md`, and `AGENTS.md` phase-wise.
- **Deterministic Rule 65 & Per-Medicine Notes:** Added fractional dose multipliers (`1/2-0-1/2`, `half`, `aadha`, `आधी`, `2 tablets`) and unit inference (`bottle`, `tube`, `unit`, `capsules`, `tablets`) in `backend/tools/rule65_math.py` + `backend/harness/evidence/rules.py`; added editable per-medicine **Notes** column in `frontend/src/App.jsx` and included notes in WhatsApp export.
- **Transcript Timestamps, Advisory `role_hint` & Source Highlighting:** Updated `format_transcript` (`backend/prompts/extraction.py`) and `GeminiTranscribeSTT` (`backend/providers/stt_adapters.py`) to preserve `start_sec`/`end_sec` and pass `role_hint` as advisory only; upgraded UI transcript pane to display `MM:SS` timestamps and highlight/auto-scroll matching turns via speaker + timestamp + quote.
- **Per-Doctor Preferences & Memory Injection:** Added `format_doctor_preferences()` and `get_doctor_keyterms()` (`backend/background.py`) wired into `backend/nodes/extract.py` (`<doctor_preferences>`), respecting `use_memory_context`, `consult_template`, and `clinic_formulary`.
- **Phase 1.5 Clinic Resilience & Interop:**
  - Enabled `echoCancellation`, `noiseSuppression`, `autoGainControl` on `getUserMedia` + `fetchWithRetry` for `/api/transcribe` and `/api/extract` in `frontend/src/App.jsx`.
  - Added **Consultation Template** & **Clinic Formulary / Common Brands** in Settings UI + `DEFAULT_DOCTOR_SETTINGS`.
  - Added `GET /api/capabilities` (Scribe Exchange Protocol discovery) and `POST /api/export/fhir` (`backend/tools/fhir_export.py` gated by `PolicyEngine` approval) + **FHIR Bundle** export button in the UI.
- **Specialty Packs, Settings Studio & Scalable Evidence Linker:**
  - Added pluggable `SpecialtyPack` registry (`backend/harness/specialties.py`: `general_practice`, `pediatrics`, `cardiology`, `obgyn`) wired into `extract.py`, `validate.py`, `/api/capabilities`, and Settings UI.
  - Redesigned Settings into a tabbed **Settings Studio** (`Profile & Clinic`, `Specialty & Editable Templates`, `Dosing, Formulary & Memory`) with a **right-side slide-over Template Preview drawer** and **Clinical Teal & Slate** button theme (`frontend/src/styles.css`).
  - Added deterministic `backend/tools/evidence_linker.py` (`evidence_map`) + `frontend/src/evidenceSearch.js` so **Patient Info**, **Vitals**, **Provisional Diagnosis**, and **Follow-up** all highlight in the transcript on click.
  - Added lightweight **Scribe Exchange Protocol** endpoints (`POST /api/sep/sessions`, `GET /api/sep/sessions/{session_id}`, `WS /api/sep/sessions/{session_id}/audio` real-time audio chunk streaming + frontend `MediaRecorder` WS streaming with batch fallback) and `validate_fhir_bundle()`.
  - Added **Demo FHIR EHR MCP** (`backend/tools/fhir_ehr_store.py`, `mcp.fhir_ehr.save_bundle` / `mcp.fhir_ehr.list_records` via `MCPToolAdapter`) + **Admin → Harness Tool & MCP Registry** table.
  - Created production [README.md](../README.md) with architecture diagram, quickstart, doc index, and saved E2E video ([assets/demo_e2e.mp4](../assets/demo_e2e.mp4)).
- **Product Home Visual Media, Video Walkthrough & Motion (`frontend/`):**
  - Staged generated editorial illustrations (`frontend/public/images/opd-consultation.jpg`, `safety-fhir-flow.jpg`) and real E2E demo videos (`frontend/public/videos/demo_e2e.mp4`, `demo_stream_e2e.mp4`).
  - Added the 2-card **Visual Media Showcase**, 2-tab **See Doctor Scribe in Action** `<video>` player (`Full Consult Flow` | `Live Audio Streaming`), updated `#features` cards (OPD Rx & SOAP Note Views, Lab Report OCR LOINC/UCUM, Multi-Step Patient Q&A, ICD-10 & FHIR R4 Export), and subtle CSS animations (`heroFloat`, `waveBarPulse`, `recPulse`, card hover-lift, with `prefers-reduced-motion` support).
- **Workspace, Chat, Settings & Admin UX Polish (`frontend/`):**
  - **Consult Composer & Sidebar:** Auto-growing transcript textarea (up to `140px`), busy-state guards (`Drafting…`), `+ Add Context` auto-dismiss on selection/`Escape`, updated `LOINC OCR` tag, and sidebar session filter (`sidebar-search`).
  - **Patients Q&A Chat Window:** Added `Clear Chat` (`DELETE /api/patients/{id}/ask`), starter prompt chips, auto-scroll to newest turn, taller `340px` chat viewport, and live `"Reviewing patient visits…"` thinking indicator.
  - **Settings & Admin:** Added bottom `Save Settings` bar in Settings Studio, 4-card KPI summary strip (`Total Sessions`, `Safety Pass Rate`, `Registered Tools & MCP`, `Rate Limit`), Session Logs search + `All / Approved / Draft/Failed` filter, clickable row hover, and `Escape` dismissal for the Eval drawer.
  - **Navbar & Footer UX:** Added clickable brand link (`#top`), `Demo Video` nav anchor (`#demo-video`), `scroll-margin-top: 76px` for sticky navbar offset, responsive mobile navbar collapse, and a 3-column Product Home footer (Brand + Non-SaMD/FHIR/Rule 65 badges, Product links, Workspace links).
  - **Product Logo, Dedicated Nav/Footer Colors & Light/Dark Theme Switch:** Generated and staged `frontend/public/images/doctor-scribe-logo.jpg` (wired into page favicon in `index.html`, navbar, footer, and workspace sidebar), added `--nav-bg`/`--footer-bg` theme-specific colors, and implemented persistent `light` / `dark` theme switching (`[data-theme="dark"]` + `localStorage`).
  - **Centered Hero Chat UX & Multi-Intent Ask Flow:** Upgraded `PatientQAAgent` (`backend/nodes/patient_qa.py`, `backend/prompts/extraction.py`, `backend/api/main.py`) with `lookup_icd10_code`, `intent` routing (`lookup`, `research`, `treat`, `explain`, `compare`), `POST /api/ask`, and empty-visit general Evidence support; added centered `.hero-chat-stage` pill composer + 5 intent chips + `Evidence | Scribe | Dictate` mode switcher in `frontend/`.

## 2026-12-31

### Responsive UI, Dark Mode & Clinical Safety Updates
- **Widescreen & Mobile Responsive UI (`frontend/src/styles.css`, `frontend/src/App.jsx`):**
  - Expanded fluid containers (`min(1380px, 94vw)` → `1560px` at `1720px+` on landing page; `min(1480px, 100%)` → `1680px` in workspace), added ambient radial backdrop glow, fluid `clamp()` hero typography, and defined missing `.hero-ctas` flex layout.
  - Added mobile workspace topbar + slide-over `.sidebar` drawer (`< 900px`), mobile landing nav menu (`< 820px`), single-row scrollable `.segmented-tabs` / `.settings-subtabs`, and `.slide-card` mobile width cap.
  - Fixed dark-mode contrast on `.showcase-card`, `.vital-tile.missing`, `.rx-table` hover, `.listening-card`, `.allergy-banner`, `.turn-time`, `.pill-warn`, `.pill-ok`, `.skeleton-line`, `.quote-mark`, `.status-msg`, and `.composer-dock` gradient fade.
  - Added `.eval-drawer-backdrop` click-outside dismissal, global `Escape` key handler, `tabular-nums` alignment on tables/KPIs, full-width mobile `.admin-search-input`, thin scrollbars, smooth anchor scrolling (respecting `prefers-reduced-motion`), and `:focus-visible` outlines.
  - Kept active `patientId` when selecting demo cases from the active composer's `+ Add Context → Demo case` menu (with `for {patientId}` hint) instead of silently switching patients.
- **Deterministic Drug Conflict Guard (`backend/tools/rx_safety.py`, `backend/harness/evidence/rules.py`, `backend/graph.py`):**
  - Added pure-stdlib `extract_salt_tokens()`, `find_duplicate_salts()`, and `find_allergy_conflicts()` (ordered tuples for deterministic generic-first matching).
  - Wired `DrugConflictSafetyRule` into `build_default_ledger()` and added unit test `test_drug_conflict_safety_rule` in `backend/tests/test_core.py`.
- **Deps & Deprecation Cleanup:**
  - Replaced deprecated `import fitz` with `import pymupdf` in `backend/tools/pdf_export.py`.
  - Added `google-genai>=1.0.0` to `backend/requirements.txt`.
  - Verified: `vite build` clean and **`51/51 pytest`** passed (`test_core.py`, `test_nodes_and_graph.py`, `test_providers.py`).

### Agent Registry, Admin Console, Auth UI & Context-Engineered Tools (Same Day)
- **Auth UI & `.env.example` Sync (`frontend/src/App.jsx`, `.env.example`):**
  - Added `apiFetch()` and `buildWsUrl()` reading `localStorage` (`doctor_scribe_api_key`) with `VITE_DOCTOR_SCRIBE_API_KEY` fallback, injecting `x-api-key` on HTTP requests and `?api_key=` on WebSockets, plus a `401` **API Key Required** modal and an optional key field in Settings Studio.
  - Updated `.env.example` with `DOCTOR_SCRIBE_API_KEY`, `CORS_ORIGINS`, `DOCTOR_SCRIBE_RPM`, `IP_RATE_LIMIT_RPM`, and `SCRAM_MAX_WALL_TIME_SEC`.
- **LangChain `create_agent` Migration (`backend/nodes/{react_runner,patient_qa}.py`, `backend/graph.py`, `backend/requirements.txt`):**
  - Bumped `langchain>=1.0.0` and migrated `langgraph.prebuilt.create_react_agent` → `langchain.agents.create_agent(..., system_prompt=...)`, eliminating all `LangGraphDeprecatedSinceV10` warnings.
- **Agent Identity & Registry (`backend/harness/agents/registry.py`, `backend/api/main.py`):**
  - Added `AgentSpec` and `AgentRegistry` (`build_default_agent_registry()`) registering `react_intake_agent`, `react_plan_agent`, `react_repair_agent`, and `patient_qa_agent` with `output_schema`, `allowed_tools`, `model_chain`, `max_model_calls`, `max_wall_time_sec`, `read_only`, `requires_hitl`, and `enabled`.
  - Enforced `allows_tool()` and `enabled` in `patient_qa.py`, wired `HarnessSettings.max_retries_per_provider` into `ProviderRouter.run_chain()`, and exposed `agent_registry`, `repair_chain`, and `harness_settings` in `GET /api/admin/overview` (and `agents` in `GET /api/capabilities`).
  - Added `PATCH /api/admin/agents/{agent_id}` locked in v1 read-only mode (`403` warning) so runtime registry edits are safely blocked until Admin mutations are intentionally enabled.
- **Admin Console & Harness Inspector (`frontend/src/App.jsx`, `frontend/src/styles.css`):**
  - Reorganized Admin into 3 sub-tabs (`Harness, Agents & Tools`, `Session Logs`, `Safety Evaluations`) with a 3-step orientation guide, 5-card KPI strip, collapsible **Model Routing & Guardrails** summary bar, dynamic `source_kind` tool filters, and a slide-over **Harness Inspector Drawer** showing every agent's governance/tools and every tool's `input_schema`.
- **Context-Engineered Tool Registry (`backend/api/main.py`, `backend/harness/tools/`, `backend/nodes/patient_qa.py`):**
  - Standardized all 11 canonical tools in `ToolRegistry` to `verb_noun` `snake_case` (`lookup_indian_drug`, `lookup_icd10_code`, `calculate_rule65_quantity`, `verify_transcript_quote`, `link_transcript_evidence`, `normalize_lab_loinc`, `match_semantic_candidates`, `search_patient_visits`, `get_patient_allergies_and_vitals`, `mcp.fhir_ehr.save_bundle`, `mcp.fhir_ehr.list_records`), removing overlapping duplicates.
  - Added dedicated Pydantic `params_model` schemas with `Field(description=...)`, `ToolSpec.to_public_dict()` (`input_schema`), rich `MCPServerConfig.tool_descriptions`, and `Annotated[..., Field(description=...)]` + structured docstrings on `@tool` functions in `patient_qa.py`.
- **Verification:** `npm run build` (`vite build`) passed (`844ms`–`1.89s`) and `python -m pytest backend/tests -q` passed **`52/52`**.

## 2027-01-02

### openFDA & NRCeS BHTS (ABDM) Clinical Reference Integration
- **Pure Reference Client (`backend/tools/clinical_reference.py`):**
  - Added `lookup_drug_safety_label(generic_salt)` (openFDA `drug/label.json` with INN→USAN mapping e.g. `paracetamol` → `acetaminophen`, `salbutamol` → `albuterol`) and `lookup_abdm_terminology(term)` (India NRCeS BHTS Snowstorm FHIR R4 `ValueSet/$expand`).
  - Added in-memory `_FDA_CACHE` / `_ABDM_CACHE` and `check_rx_openfda_safety(rx_items)` for advisory boxed warnings & pairwise drug–drug interaction flags (non-blocking, never mutates Rx).
- **Harness, Q&A & Opt-In Rx/FHIR Wiring:**
  - Registered `lookup_drug_safety_label` and `lookup_abdm_terminology` in `ToolRegistry` (`external_api`, `6s` timeout, `CircuitBreaker`) and granted both to `patient_qa_agent` in `AgentRegistry` (`backend/nodes/patient_qa.py`).
  - Added `ENABLE_OPENFDA_ENRICHMENT=false` and `ENABLE_ABDM_ENRICHMENT=false` to `HarnessSettings` (`backend/harness/config.py`) and `.env.example`, wired into `validate_node` (`backend/nodes/validate.py`) and `build_fhir_bundle(..., enrich_with_abdm=...)` (`backend/tools/fhir_export.py`, `backend/api/main.py`).
- **Docs & Badges:** Replaced `README.md` pytest badge with **Stack** (`FastAPI | LangGraph | React`) and **Domain** (`Indian OPD | FHIR R4 | ABDM`) badges; updated `ARCHITECTURE.md` and `AGENTS.md`.
- **Verification:** `python -m pytest backend/tests -q` passed **`56/56`**.

### Streaming Module, PDF/Settings Redesign & Open-Source Clinical Intelligence (Same Session)
- **Dedicated `backend/streaming/` Subsystem:**
  - `auth.py`: `WsTicketStore` (60s single-use, session-bound CSPRNG tickets via `POST /api/sep/ws-token`) + `authorize_websocket()`. No permanent API keys in browser WS URLs.
  - `buffer.py`: `AudioSpoolBuffer` (`SpooledTemporaryFile`, 512 KB RAM threshold, 25 MB hard cap).
  - `session.py`: Hardened SEP batch-over-WS handler (`idle_timeout_seconds=120s`, `JSONDecodeError` guard, clean disconnect handling).
  - `realtime.py`: Doc-verified PCM16 adapters — `SarvamRealtimeAdapter` (`wss://api.sarvam.ai/speech-to-text-realtime/ws`, `saaras:v4`, `language_code=auto`, binary `linear16`), `GeminiLiveTranscribeAdapter` (`models/gemini-3.5-transcribe-live`, `realtimeInput.audio`), and `AssemblyAIRealtimeAdapter` (`wss://streaming.assemblyai.com/v3/ws`, raw `Authorization`).
  - `live.py`: Bidirectional PCM16 WS proxy (`WS /api/sep/sessions/{id}/live`) with ordered fallback chain + `frontend/public/pcm-worklet.js` & `frontend/src/lib/pcmRecorder.js` wired into the Mic button with automatic `/audio` fallback.
- **STT Batch Fallback Fix:** Stripped `;codecs=opus` (`clean_mime`) in `SarvamSaarasSTT` and `GeminiTranscribeSTT`, surfaced Sarvam error bodies on HTTP >=400, and updated `GeminiTranscribeSTT` default model to **`gemini-3.5-transcribe`**.
- **PDF Export & Settings Template Preview (`pdf_export.py`, `SettingsStudio.jsx`, `App.jsx`, `styles.css`):**
  - Synced `build_prescription_pdf()` with `template_sections`, `template_footer`, Devanagari font fallbacks, `scale_low=0.6`, right-aligned `tabular-nums` `Total Qty`, and **active-allergy safety override** (always prints active allergies even if banner toggle is off).
  - Added live side-by-side A4 Rx Preview in `SettingsStudio.jsx` with letterhead, `Date | Visit | ID`, `℞` anchor, generic-first ordering, and electronic sign-off footer; scoped light-paper CSS variables inside `[data-theme="dark"] .rx-paper-preview`.
- **Open-Source Research & `vaidya-niti`-Aligned Clinical Tools (`docs/OPENSOURCE.md`, `backend/tools/clinical_reference.py`):**
  - Cataloged 6 Indian OPD/ABDM repos + NHA EoI mandate in `docs/OPENSOURCE.md` and organized all patient-facing items under **Follow-Up Enhancements** (`ENABLE_PATIENT_PORTAL=false`, `ENABLE_PATIENT_CHAT=false`).
  - Upgraded `annotate_medical_slang()` + `format_slang_annotations_for_llm()` (**65+ regex patterns across 7 Indian languages** with spans/region metadata) and `check_ayush_interactions()` (**21 entries across Ayurveda/Unani/Siddha/Homeopathy**, drug-class expansion, critical-first sorting).
  - Registered both tools in `ToolRegistry` (`main.py`), allowlisted on `patient_qa_agent` (`AgentRegistry`), and wired `ENABLE_AYUSH_CHECKS` into `validate.py`.
- **CI Fix:** Added `monkeypatch.setenv("GEMINI_API_KEY", "test-key")` in `test_full_evaluator_and_async_eval_job_store` (`backend/tests/test_core.py`).
- **Verification:** `python -m pytest backend/tests -q` passed **`63/63`** and `npm run build` passed (`8.93s`).

### Follow-Up Enhancements Patient Portal, `AgentMemoryManager`, Admin Icons & 7-Layer Blueprint (Same Session)
- **Patient Portal MVP (`backend/tools/patient_portal.py`, `backend/nodes/patient_portal_qa.py`, `frontend/src/components/PatientPortal.jsx`):**
  - Signed HMAC-SHA256 magic links (`/p/<token>`) with unique **`jti` instant revocation** (`POST /api/patient-portal/links/{jti}/revoke`), dedicated `PORTAL_TOKEN_SECRET`, and deterministic **Grade-6 summaries** in `EN` / `Hinglish` / `हिंदी`.
  - Registered **`patient_portal_chat_agent`** (6th agent in `AgentRegistry`, `allowed_tools=("lookup_indian_drug", "lookup_drug_safety_label")`, `memory_scopes=("approved_visit_only", "session_turns")`, controlled per-doctor via **Settings → Follow-Up Enhancements**).
  - Wired **short-term multi-turn chat memory** (`history` last 6 turns) + XSS-safe `FormattedAnswer` markdown renderer (`**bold**`, bullets, lists).
- **Identity & Memory Harness Layers:**
  - Added immutable **`IdentityContext`** (`backend/harness/contracts.py`) with truncated SHA-256 `patient_hash` / `actor_hash` in trace metadata.
  - Added **`AgentMemoryManager`** + **`MemoryPolicy`** (`backend/harness/memory_manager.py`) and declarative `memory_scopes` on all 6 agents in `AgentRegistry`.
- **UI & Showcase Upgrades:**
  - Added semantic icon tiles for all 6 agents & all 15 tools + `memory_scopes` badges/drawer in `AdminConsole.jsx`.
  - Added `#followup` **Follow-Up Enhancements** mobile-mockup section and 3rd matching showcase card (`patient-followup.jpg`) to the Product Homepage (`App.jsx`, `styles.css`).
- **7-Layer Architecture Diagram (`assets/agentic_harness_arch.jpg`, `docs/assets/agentic_harness_arch.jpg`):**
  - Upgraded to publication-grade **v3 7-layer diagram** adding dedicated **Layer 6 (Identity / PEP / PDP)** and **Layer 4 (CoALA Memory)**, `stt_ingest (Live/Batch · no raw audio saved)`, owner-labeled side-agents, and clean cross-layer flow buses.
  - Updated `README.md` and `docs/ARCHITECTURE.md` references.
