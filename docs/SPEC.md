# Doctor Scribe — Phase 1 Spec (`/spec`)

## Scope
Recoverable, human-in-the-loop clinical copilot workflow for Indian General Practice OPDs (one patient encounter per LangGraph `thread_id`).
- **Backend:** FastAPI (Python) + **LangGraph** state graph with checkpointer (`AsyncSqliteSaver` for v1; swappable to Redis/Postgres in Phase 2).
- **Resumability & HITL:** Checkpoint after every node (`transcribe → triage → extract → safety_gate → doctor_review [interrupt] → export`) so retries/restarts never lose the transcript.
- **Frontend:** Next.js / React split-pane review UI
- **SLA:** Draft Rx in ≤ 5–8 seconds; doctor review & sign-off in ≤ 3 clicks / 15–30 s.
- **Privacy:** Zero persistent DB storage of audio/transcripts in v1 demo (in-memory checkpointer only).

## API Contract (Thin FastAPI Routes)
| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health & configured provider availability (no secrets exposed) |
| `GET` | `/api/demos` | 4 preloaded synthetic Hinglish OPD transcripts (incl. >2 speakers & allergy negation) |
| `POST` | `/api/transcribe` | Multipart audio (Opus/WebM) → multi-speaker verbatim `mode=mixed` transcript |
| `POST` | `/api/extract` | Verbatim transcript → optional triage → LLM extraction → 6-check safety gate → Draft Rx JSON |
| `POST` | `/api/approve` | Explicit doctor sign-off gate (`doctor_approved = true`) |
| `POST` | `/api/export/whatsapp` | Blocked until `doctor_approved == true`; returns patient-friendly summary |
| `POST` | `/api/export/fhir` | Blocked until `doctor_approved == true`; exports ICD-10 coded FHIR R4 Bundle & saves via EHR MCP |
| `POST` | `/api/labs/extract` | Lab report image/PDF/text → LOINC/UCUM normalized lab readings |
| `GET` | `/api/patients` | Centralized panel: list of `patient_id`s with visit count & last visit date (synthetic in v1) |
| `GET` | `/api/patients/{patient_id}` | All **approved** visit details for a patient (allergies, vitals, diagnoses, Rx history) |
| `GET` / `POST` / `DELETE` | `/api/patients/{patient_id}/ask`, `/api/ask` | Multi-step ReAct Ask agent (`lookup`/`research`/`treat`/`explain`/`compare` intents + tools + persisted chat) |
| `GET` / `PUT` | `/api/settings` | Doctor profile, clinic letterhead, specialty/template defaults, dosing/language, and `rate_limit_rpm` |
| `GET` / `DELETE` | `/api/memory`, `/api/memory/{id}` | View and delete learned edit-feedback items scoped to `doctor_id` |
| `GET` / `POST` | `/api/admin/evals`, `/api/admin/evals/run` | On-demand & non-blocking async 12-metric session evaluations + `session_logs`, optional `?day=YYYY-MM-DD` |
| `GET` | `/api/admin/overview` | Technical provider/tool/MCP/guardrail overview (zero secrets exposed) |

## API Naming & Canonical Error Contract
- **Naming:** Noun-based REST resources (`/api/patients`, `/api/settings`, `/api/memory`, `/api/admin/evals`), action endpoints only for workflow steps (`/api/transcribe`, `/api/extract`, `/api/approve`, `/api/export/whatsapp`).
- **Trace header:** Every response includes `X-Trace-Id` (exposed via CORS alongside `Retry-After`).
- **Canonical error JSON:** `{ "ok": false, "error_code": "HTTP_429 | INTERNAL_ERROR", "message": "...", "trace_id": "trc_..." }`
- **Status codes:** `400` (empty audio), `401` (invalid/missing API key), `403` (export before doctor approval), `429` (rate limit exceeded), `500` (unexpected error, no stack trace leaked).

## JSON Contract (`EncounterDraft`)
Extends PRD §13 with `speaker_roles` for >2 speaker OPDs:
- `speaker_roles`: `dict[str, "doctor" | "patient" | "attendant" | "unknown"]`
- `chief_complaints`: `[{"symptom": str, "duration": str | None}]`
- `vitals`: `{"bp": str | None, "pulse": str | None, "temp": str | None, "spo2": str | None}`
- `allergies`: `[{"substance": str, "severity": str | None, "source_quote": str, "negated": bool}]`
- `provisional_diagnosis`: `list[str]`
- `rx_items`: `[{"drug_name", "generic_name", "strength", "frequency", "timing", "duration", "total_quantity", "notes", "needs_verify", "verify_reason", "source_quote", "speaker_id"}]`
- `advice`: `list[str]`
- `follow_up`: `str | None`
- `red_flags`: `list[str]`
- `missing_basics`: `list[str]`
- `transcript`: `list[{"speaker_id": str, "role": str | None, "text": str}]`
- `doctor_approved`: `bool` (always `false` on draft creation)
- `audit`: `{"stt_provider", "llm_provider", "triage_used", "latency_ms", "warnings"}`

## Fallback Chains
- **STT:** `sarvam_saaras` (diarized, auto/2–4 speakers) → `gemini_transcribe_1` → `groq_whisper_turbo` → `gemini_native_audio` → manual paste
- **Triage (optional):** `gemini_decision_2` (clinical speech vs. chatter; skip on error)
- **LLM:** `sarvam_105b` → `gemini_3_5_flash_lite` → `gemini_3_1_flash_lite` → `gemma_4_31b` → `gemma_4_26b`
- **Drug Lookup:** `Indian-Medicine-Dataset` CSV (exact/fuzzy ≥85%) → optional `gemini_embedding_2` → `[VERIFY]`

## Memory Tiers (DIP via `MemoryStore` + LangGraph Checkpointer)
1. **Tier 1 — Session (`session_id` / `thread_id`):** LangGraph `AsyncSqliteSaver` in v1 (swappable to Postgres/Redis in Phase 2 + 24h raw audio purge).
2. **Tier 2 — Cross-Session Doctor (`doctor_id`):** Non-PHI preferences (letterhead, NMC reg, preferred brands/generics, default WhatsApp language). Optional in-memory in v1.
3. **Tier 3 — Cross-Session Patient (`patient_id`):** Approved structured facts only (allergies, chronic conditions, approved Rx). **Off in v1** (`SYNTHETIC_ONLY=true`).

## Vertical Build Slices (Phase 2)
1. **Slice 1:** `backend/harness/` core (`contracts.py`, `router.py`, `tools/registry.py`, `tools/mcp_adapter.py`, `governance/policy.py`, `governance/budget.py`, `evidence/ledger.py`).
2. **Slice 2:** `backend/tools/` (`drug_lookup.py`, `rule65_math.py`, `quote_verify.py`).
3. **Slice 3:** `backend/providers/` (STT, LLM, optional Triage/Embedding clients).
4. **Slice 4:** `backend/graph.py`, `backend/nodes/*`, `backend/api/main.py`, 6 synthetic demo cases.
5. **Slice 5:** Split-pane frontend UI, Print A4 Rx, WhatsApp export.
