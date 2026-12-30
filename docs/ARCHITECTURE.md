# Doctor Scribe — Agent Architecture & Flow Design

![Doctor Scribe — Reusable Agentic Harness Architecture](assets/agentic_harness_arch.jpg)

![Doctor Scribe — Agentic Harness Sequence Diagram](assets/agentic_harness_sequence.jpg)

## 1. End-to-End LangGraph Workflow (Recoverable + HITL)

Every patient visit runs under a unique `thread_id` (`session_id`). LangGraph checkpoints state after **every node** so timeouts, retries, or refreshes never lose the transcript.

```mermaid
flowchart TD
    A["Input: Mic Opus 24kbps / Paste / Demo"] --> B["Node: transcribe<br/>(Sarvam Saaras v4 Batch + keyterms / Gemini Transcribe 1 / AssemblyAI)"]
    B --> C{"Node: triage<br/>(Optional: Gemini Decision 2)"}
    C -- "Noise / chatter" --> X["Stop: Insufficient clinical content"]
    C -- "Clinical / skipped" --> D1["Node: extract_intake (Parallel)<br/>(Patient Info, Roles, Symptoms, Vitals, Allergies, Dx)"]
    C -- "Clinical / skipped" --> D2["Node: extract_plan (Parallel)<br/>(Rx Items, Advice, Follow-up, Red Flags)"]
    D1 --> E["Node: merge_draft<br/>(Combine Domains into EncounterDraft)"]
    D2 --> E
    E -- "Both fail" --> F2["Preserve transcript + Manual Retry"]
    E --> G["Node: validate<br/>(Deterministic EvidenceLedger + Speaker Role Gate)"]
    G -- "Hard finding & repair_count == 0" --> R["Node: repair (1x Targeted Fix)"]
    R -- "Applied" --> G
    R -- "Failed (keep original)" --> J
    G -- "Clean / Advisory only / repair_count >= 1" --> J["Node: doctor_review<br/>(HITL interrupt — edit & verify <=3 clicks)"]
    J -- "doctor_approved == false" --> K["PolicyEngine: Block Export"]
    J -- "doctor_approved == true" --> L["Node: export<br/>(Print A4 Rx / WhatsApp / Optional TTS)"]
    L --> M["Background: post_approve_orchestrator<br/>(Diff edits + update BaseStore, non-blocking)"]
```

## 2. Layered Module Architecture (JobPilot Boundary + SOLID)

```mermaid
flowchart LR
    API["backend/api/<br/>(Thin FastAPI Routes)"] --> GRAPH["backend/graph.py + backend/nodes/<br/>(LangGraph StateGraph + Modular Nodes)"]
    GRAPH --> HARNESS["backend/harness/<br/>(Contracts, Router, Registry, Policy, Budget, Evidence)"]
    HARNESS --> PROV["backend/providers/<br/>(Native Gemini + LiteLLM + STT Adapters)<br/>NEVER imports harness"]
    HARNESS --> TOOLS["backend/tools/<br/>(Drug CSV, Rule 65, Quote/Negation)<br/>NEVER imports harness"]
    HARNESS --> STORE["LangGraph AsyncSqliteSaver<br/>+ BaseStore (local SQLite v1)"]
```

- **Strict DIP / OCP:** `graph.py`, `nodes/`, and `harness/` depend only on `Protocol` interfaces in `backend/harness/contracts.py`.
- **Adding a model:** Add Strategy class in `providers/` (prefer LiteLLM), register in Factory, append to chain.
- **Adding a tool / MCP server:** Drop raw logic in `tools/` (or connect via `MCPToolAdapter`), register a `ToolSpec` in `ToolRegistry`.

## 3. Provider Strategy, Factory & LiteLLM-First Policy

| Role | Provider Order | Integration Pattern | Notes |
| :--- | :--- | :--- | :--- |
| **STT (Final)** | `sarvam_saaras` (`v4` Batch + `keyterms`) → `gemini_transcribe_1` → `assemblyai` (`groq` off) | Custom adapters (Sarvam diarization, auto 2–4+ speakers) via Factory | `mode=codemix` verbatim only; never translate-first |
| **Live Captions** | `gemini_transcribe_live_1` | WebSocket streaming while listening (muted UI captions only) | Optional; falls back cleanly to batch STT on stop |
| **Triage (opt.)** | `gemini_decision_2` | LiteLLM / REST Strategy (`use_triage=False` default) | Separates clinical speech from chatter; skipped on error |
| **LLM Extract (Parallel Domains)** | `gemini_3_1_flash_lite` (~0.9s) → `sarvam_105b` (~1.1s) → `gemini_3_5_flash_lite` → `gemini_3_5_flash_lite_native` → `gemma_4_31b` → `gemma_4_26b` (`gemma-4-26b-a4b-it`) | LiteLLM-first + Native Pydantic fallback via Factory | Two parallel full-transcript nodes (`extract_intake` + `extract_plan`) → `merge_draft` → `validate` → conditional 1× `repair` |
| **Drug Lookup** | `Indian-Medicine-Dataset` CSV (RapidFuzz ≥85%) → optional `gemini_embedding_2` | Native tool + optional embedding Strategy | Unmatched brands flagged `[VERIFY]` |
| **TTS (opt.)** | `sarvam_bulbul_v4_flash` | Custom adapter (post-approval only) | Capped at ≤400 chars |

- **Blocked Primary Models (20 RPD free-tier trap):** `gemini-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3-flash`, `gemini-2.5-flash-lite`.
- **Blocked Commercial Licenses:** `pyannote 3.1+`, `Meta MMS-TTS`, `XTTS-v2`.

## 4. Multi-Speaker Attribution (>2 Speakers)
Indian OPDs routinely involve **3+ speakers** (`Doctor`, `Patient`, `Attendant`/`Parent`, `Nurse`):
1. Diarization uses flexible speaker count (`min_speakers=2, max_speakers=4`), never hardcoded to 2.
2. LLM assigns `speaker_roles` from **content** (who prescribes/asks clinical history vs. who reports symptoms).
3. **Only `doctor` turns** may populate `rx_items` or `provisional_diagnosis`. Past drugs mentioned by patient/attendant stay in history/context.
4. Any overlapping/ambiguous attribution sets `needs_verify: true` with an explicit `verify_reason`.

## 5. 3-Tier Memory Architecture (Reusing JobPilot Pattern)

Matches `jobpilot/intelligence/memory/long_term_memory.py` using LangGraph's native **`BaseStore`**:

| Tier | Namespace / Key | Stored Data | v1 Demo | Phase 2 |
| :--- | :--- | :--- | :--- | :--- |
| **1. Session** | LangGraph `thread_id` | Transcript, `speaker_roles`, draft Rx, edits, approval, audit | **`SqliteSaver`** (local, gitignored) | Postgres/Redis + 24h raw audio purge |
| **2. Doctor** | `("memories", doctor_id, "preferences")` | Letterhead, NMC reg, preferred brands/generics, dosing format, learned edits (`edit_feedback`), WhatsApp language | SQLite (`doctor_settings` + `edit_feedback` → `<doctor_preferences>` on every extract) | `PostgresStore` + clinic formulary lexicon |
| **3. Patient** | `("memories", patient_id, "approved_facts")` | **Approved** structured facts only (never raw audio/drafts) | Local SQLite (`doctor_approved == true` only) | `PostgresStore` + DPDP consent |

> **Tradeoff (v1 vs. Phase 2):** Skip external procedural/vector memory in v1 to avoid embedding overhead and keep clinical rules 100% deterministic. Add it in Phase 2 as a `MemoryStore` adapter once multi-week doctor edit feedback exists.

## 6. Six Deterministic Safety Checks (`safety_gate`, Silent Pass / Verbose Fail)
1. Fuzzy brand resolution (`Indian-Medicine-Dataset` CSV, RapidFuzz ≥85%)
2. `ALL CAPS` generic salt replacement (`FR-08`, IMC 2002 Clause 1.5)
3. Strength & unit isolation from master record
4. `Rule 65(10)(c)` total dispensing quantity math (`FR-09`, incl. half-tablet/fraction multipliers & unit inference for tablets/capsules/bottles/tubes)
5. Verbatim `source_quote` substring match (`ungrounded` → `[VERIFY]`); UI matches by speaker + timestamp + quote
6. Negation & allergy sweep regex (`no`, `denies`, `not`, `never`, `without`, `nahi`, `mat dena`)

## 7. Decoupled Runtime Anatomy (Anthropic Pattern, Right-Sized)
| Component | Role in `doctor_scribe` | Implementation |
| :--- | :--- | :--- |
| **Brain** | Reasoning / structured extraction | LiteLLM-first LLM chain (ReAct not needed for v1; single structured call + optional triage) |
| **Session (Event Log)** | Immutable per-visit state & recovery | LangGraph **`SqliteSaver`** keyed by `session_id` (no custom event log) |
| **Memory Bank** | Learns from doctor edits & past approved visits | LangGraph **`BaseStore`** (`("memories", doctor_id, ...)` & Phase 2 `patient_id`) |
| **Gateway & Identity** | Scopes memory, policy & budgets per `doctor_id` / `patient_id` | FastAPI auth/context middleware + `PolicyEngine` |
| **Hands (Containers)** | Isolated sandbox / heavy async workers | **Not needed in v1** (no code exec; local deterministic tools only) |

## 8. Edit-Feedback Learning Loop (Background, Non-Blocking)
When the doctor approves a draft (`POST /api/approve`), the response returns immediately for Print/WhatsApp export. In the **background**, a lightweight `post_approve_orchestrator` diffs `raw_draft` vs. `approved_draft` and classifies each edit (deterministic diff first; optional LLM only for ambiguous edits):

| Edit Category | Example | Where It Goes (Scoped by Identity) |
| :--- | :--- | :--- |
| **`spelling_brand`** | `"Dolo 600"` → `"Dolo 650"` | Saved to `("memories", doctor_id, "brand_corrections")` + candidate for deterministic CSV alias / golden test |
| **`factual_error`** | Negation flip, wrong dose, missed allergy | Logged for the **3-layer failure ratchet** (prompt rule + deterministic validator + eval test). **Never** silently hidden in memory. |
| **`preference_style`** | `"BD"` → `"1-0-1"`, English → Hinglish WhatsApp | Saved to `("memories", doctor_id, "preferences")` and injected on that doctor's next `session_id`. |

## 9. Five Production Patterns Audit (`long-running-agents.html`)
| Pattern | Status in v1 | How / Why |
| :--- | :--- | :--- |
| **1. Checkpoint-and-resume** | **Yes** | `SqliteSaver` after every LangGraph node under `session_id`; retry `extract` without re-billing STT. |
| **2. Delegated approval** | **Yes** | LangGraph `interrupt` at `doctor_review`; zero compute while waiting; `PolicyEngine` blocks export until `doctor_approved == true`. |
| **3. Memory-layered context** | **Yes** | Session log (`SqliteSaver`) + curated Memory Bank (`BaseStore`) + Edit-Feedback diff scoped by `doctor_id` (patient PHI blocked in v1). |
| **4. Ambient processing** | **Phase 2** | Only needed for clinic-scale event streams & scheduled 24 h DPDP audio purge jobs. |
| **5. Fleet orchestration** | **Phase 2** | Only needed for multi-department hospital agent fleets; single OPD graph stays simpler in v1. |

## 10. Design Decisions, Tradeoffs & Assumptions
| Decision | Why Chosen | Tradeoff / Alternative |
| :--- | :--- | :--- |
| **Cascaded STT + LLM** (no S2S, no translate-first) | Preserves verbatim `source_quote`, negation cues, and self-corrections; ~6–9× cheaper than S2S. | Slightly higher complexity than a single audio-in prompt. |
| **Static `system` prompt / dynamic `user` message** | Maximizes prefix caching (~97.5% input discount on Sarvam Token Factory). | Specialty/doctor prefs must be appended *after* static prefix or inside `user`. |
| **Deterministic safety gate outside LLM** | Clinical rules (`ALL CAPS`, Rule 65 math, quote match, negation regex, >2 speaker guard) never drift. | Requires maintaining rules + CSV catalog alongside prompts. |
| **Dual-path STT** (live captions + final diarized batch) | `Gemini Transcribe Live 1` gives calm live captions; `Sarvam Saaras` gives accurate multi-speaker final Rx. | Two STT paths to configure; batch fallback still works standalone. |
| **`SqliteSaver` in v1** | Zero external DB setup; survives server restarts and HITL pause/resume. | Single-node only; swap to `PostgresSaver` / `RedisSaver` in Phase 2. |
| **No procedural vector memory in v1** | Avoids heavy embedding startup and keeps clinical rules 100% deterministic. | Add as a `MemoryStore` adapter in Phase 2 once multi-week edit feedback exists. |
| **Non-blocking `post_approve_orchestrator`** | Print/WhatsApp export stays instant after sign-off. | Memory updates happen asynchronously right after approval. |
| **Specialty Packs** (config + `EvidenceRule` + `EvaluationMetric`) | Same core backend serves GP, Pediatrics, Cardiology, OB/GYN, etc. | Specialty rules are authored/validated per clinical domain. |

## 11. Phase-Wise Roadmap (Lipi, HealthChain & Mirobody Alignment)

| Phase | Scope | Harness Layer & Key Additions |
| :--- | :--- | :--- |
| **Phase 1 (Complete — Zero-GPU Core)** | FastAPI + LangGraph (`AsyncSqliteSaver`), Sarvam `Saaras v4` + Gemini/Sarvam LLM fallback, deterministic `EvidenceLedger`, React split-pane HITL | Per-medicine `notes`, deterministic `Rule 65` fractions/units, transcript timestamps, speaker+timestamp quote highlight, `<doctor_preferences>` injection |
| **Phase 1.5 (Complete — Clinic, Q&A & Evals)** | Clinic UX, streaming, specialty packs, multi-step Q&A & async evals | `SpecialtyPack` (`general_practice`, `pediatrics`, `cardiology`, `obgyn`), `evidence_linker`, `SQLiteClinicalMemoryStore` + `PriorAllergyConflictRule`, **OPD Rx \| SOAP Note** toggle, multi-step `PatientQAAgent` (`patient_qa_history` + `ModelCallBudget` + foldable `reasoning`), non-blocking 12-metric async evals (`POST /api/admin/evals/run`), `SEP` WS streaming, `mcp.fhir_ehr.save_bundle` |
| **Phase 1.75 (Complete — Harness Refinements)** | Non-SaMD guardrails, adaptive complexity & central config | 1) **Non-SaMD `EvidenceRule`:** `NonSaMDDiagnosisRule` checks `provisional_diagnosis` against doctor-spoken turns<br/>2) **Drug Conflict Safety Rule:** `DrugConflictSafetyRule` + pure-stdlib `backend/tools/rx_safety.py` flags current-visit allergy cross-reactivity (`penicillin`, `sulfa`, `nsaid`, `cephalosporin`, `macrolide`, `paracetamol` ordered families) and duplicate generic salts across combo/single brands<br/>3) **Adaptive Complexity Router (`MDAgents` pattern):** `ComplexityPolicy` (`backend/harness/complexity.py`) routes `routine` vs `complex` (`3+` speakers / pediatric / active allergy / self-correction) into `audit["complexity"]`<br/>4) **`HarnessSettings` (`backend/harness/config.py`):** typed config for budgets, rate limits & feature flags (zero secrets exposed) |
| **Phase 2 (Implemented — Coding, Labs, Evals & Ask UX)** | ICD-10 coding, LOINC/UCUM lab OCR, clinical bench & multi-intent Ask UX | **`icd10_lookup`** (`ToolRegistry` + FHIR `Condition` coding), **`lab_loinc_normalize`** (`POST /api/labs/extract`), **`clinical_bench.py`** (`MedHall` & `ESL-Bench` regression), **`PatientQAAgent`** (`lookup_icd10_code` + 5 intent hints `lookup`/`research`/`treat`/`explain`/`compare` + `POST /api/ask`), centered **Evidence \| Scribe \| Dictate** hero chat UX, Product Home media & Light/Dark theme. *(Next: Postgres/Redis scale, Prefect/DBOS cron, OIDC, 24 h audio purge)* |
| **Key Assumption** | Clinician remains legally accountable; system is a human-in-the-loop drafting copilot requiring explicit `doctor_approved == true`. | No autonomous prescribing, autonomous diagnosing, or unapproved exports allowed. |
