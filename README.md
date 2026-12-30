<div align="center">

# Doctor Scribe

**Ambient Indian OPD clinical scribe, safety gate &amp; evaluation harness.**

Capture code-mixed **English, Hindi, and Hinglish** consultations across 2–4+ speakers, extract structured notes in parallel with LangGraph, enforce deterministic clinical safety (**ALL CAPS generic salts**, **Rule 65(10)(c)** math, verbatim **evidence linking**, **prior-allergy conflict** checks), and export **Print A4 Rx**, **PDF**, and **FHIR R4 Bundles** via **MCP** only after physician sign-off.

![Python](https://img.shields.io/badge/python-3.11%2B-3775A9)
![Backend](https://img.shields.io/badge/backend-FastAPI%20%2B%20LangGraph-0f766e)
![Frontend](https://img.shields.io/badge/frontend-React%20%2B%20Vite-155eef)
![Tests](https://img.shields.io/badge/pytest-43%20passed-047857)

**[▶ Demo Recordings](#demo-recordings) · [Quickstart](#quickstart) · [Architecture](#architecture--harness-layer) · [Patient Q&amp;A](#patient-history--multi-step-qa) · [Evaluations](#non-blocking-async-evaluations)**

</div>

---

## Demo Recordings

- **End-to-End UI &amp; FHIR MCP Walkthrough:** [assets/demo_e2e.mp4](assets/demo_e2e.mp4)  
  *Settings Studio, Specialty Safety Packs, speaker/timestamp/token evidence highlighting, Rule 65 Qty + Notes, Approve &amp; Sign Off, and `mcp.fhir_ehr.save_bundle`.*
- **Live WebSocket Audio Streaming + Sarvam Saaras v4 + LangGraph E2E:** [assets/demo_stream_e2e.mp4](assets/demo_stream_e2e.mp4)  
  *`WS /api/sep/sessions/{id}/audio` → real `Sarvam Saaras v4` Hinglish diarization + `MM:SS` timestamps → parallel LangGraph extraction + evidence linking.*

---

## Architecture &amp; Harness Layer

![Doctor Scribe — Reusable Agentic Harness Architecture](assets/agentic_harness_arch.jpg)

```mermaid
flowchart TD
    UI["React + Vite UI<br/>(Product Page / WS Stream / HITL Review / SOAP &amp; OPD Rx)"] --> API["FastAPI Thin Routes<br/>(REST + Scribe Exchange Protocol + WS Stream)"]
    API --> GRAPH["LangGraph StateGraph + AsyncSqliteSaver<br/>(transcribe → triage → extract_intake ∥ extract_plan → merge → validate → 1x repair → doctor_review)"]
    GRAPH --> HARNESS["Reusable Harness (backend/harness/)<br/>Contracts · ProviderRouter · PolicyEngine · Budget · EvidenceLedger · SpecialtyPacks · MemoryStore · ToolRegistry · MCPToolAdapter"]
    HARNESS --> PROV["Providers (backend/providers/)<br/>Sarvam Saaras v4 · Gemini Transcribe 1 · LiteLLM / Native Gemini · (Never imports harness)"]
    HARNESS --> TOOLS["Deterministic Tools (backend/tools/)<br/>IndianDrugCatalog · Rule65Math · QuoteVerify · EvidenceLinker · PatientTools · FHIRExport"]
```

### Core Capabilities

- **Multi-Speaker Hinglish STT &amp; Real-Time Streaming**
  - `POST /api/transcribe` (`SarvamSaarasSTT` `saaras:v4` Batch + `keyterms` → `GeminiTranscribeSTT` → `AssemblyAISTT`).
  - `WS /api/sep/sessions/{session_id}/audio` for 1-second chunk streaming with automatic batch fallback.
- **Parallel Domain Extraction &amp; 1× Targeted Repair**
  - `extract_intake` and `extract_plan` run concurrently on the full transcript using static cached system prompts and dynamic `<specialty_context>`, `<doctor_preferences>`, and `<patient_prior_history>` in the user message.
  - `validate` runs `EvidenceLedger` + active `SpecialtyPack` rules (`General Practice`, `Pediatrics`, `Cardiology`, `OB/GYN`) and routes hard grounding/speaker/negation failures through at most 1 `repair` pass.
- **Deterministic Clinical Safety &amp; Evidence Linking**
  - **IMC 2002 Clause 1.5:** Overwrites brand generics with `ALL CAPS` salts from `indian_medicine_data.csv` (RapidFuzz ≥85%).
  - **Rule 65(10)(c) Math:** Dispensing totals supporting fractions (`half`, `1/2`, `aadha`, `आधी`) and units (`tablets`, `capsules`, `bottle`, `tube`, `unit`).
  - **Evidence Highlighting &amp; SOAP View:** `evidence_map` links every clinical field to transcript speaker + `MM:SS` timestamp + `<mark>` highlight; one-click **OPD Rx View | SOAP Note** toggle.

### Clinical Evidence, Patient History &amp; Multi-Intent Ask

- Centered **Evidence \| Scribe \| Dictate** workspace composer with 5 quick-intent chips (**Look up**, **Research**, **Treat**, **Explain**, **Compare**).
- `POST /api/ask` and `POST /api/patients/{patient_id}/ask` run a bounded multi-step `create_react_agent` (`max_model_calls=4`) with 4 read-only tools (`search_patient_visits`, `get_patient_allergies_and_vitals`, `lookup_indian_drug`, `lookup_icd10_code`), tool-fault containment, and persisted Q&amp;A history (`patient_qa_history`).
- UI renders rich Markdown, media/file blocks, and foldable `reasoning` traces (`RichAgentContent.jsx`), plus Light/Dark theme support.

### Non-Blocking Async Evaluations

- `POST /api/admin/evals/run` (`202 Accepted`) scores **10 deterministic safety/ops metrics + 2 async AI Judges** (`ClinicalAmbiguityJudgeMetric`, `OmissionCheckJudgeMetric`) in the background (`eval_jobs` / `eval_reports`).
- Admin UI reads `metric_registry()` (`!` business-meaning chips) and opens a vertical right-side breakdown drawer per session.

---

## Quickstart

### 1. Backend (FastAPI + LangGraph)
```powershell
cd doctor_scribe
cp .env.example .env   # Add SARVAM_API_KEY and GEMINI_API_KEY
pip install -r backend/requirements.txt
uvicorn backend.api.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)
```powershell
cd doctor_scribe/frontend
npm install
npm run dev   # http://localhost:5173
```

### 3. Verification
```powershell
# Backend unit, graph, provider & API/WebSocket tests (43 passed)
cd doctor_scribe
python -m pytest -q

# Frontend production build
cd doctor_scribe/frontend
npm run build
```

---

## Documentation Index

| Document | Purpose |
| :--- | :--- |
| [Live Architecture Site](https://asjad895.github.io/doctor-scribe/) | Interactive GitHub Pages site with Excalidraw &amp; Mermaid diagrams |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | LangGraph workflow, 3-tier memory, safety checks, Phase 1/1.5/2 roadmap |
| [AGENTS.md](AGENTS.md) | Pilot checklist, architecture boundaries, clinical/security rules, 3-layer failure ratchet |
| [docs/SPEC.md](docs/SPEC.md) | API endpoints, `EncounterDraft` schema, fallback chains, memory tiers |
| [docs/TOOL_REGISTRY_ARCH.md](docs/TOOL_REGISTRY_ARCH.md) | `ToolRegistry`, `CircuitBreaker`, `MCPToolAdapter`, drug catalog search |
| [docs/EVALUATION_ARCH.md](docs/EVALUATION_ARCH.md) | `DraftEvaluator` (10 deterministic + 2 AI Judge metrics), observability &amp; scheduling |
| [docs/STT_BENCHMARK.md](docs/STT_BENCHMARK.md) | 6-case Indian multi-speaker/noisy STT benchmark &amp; `saaras:v4` results |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Chronological changelog &amp; verified milestones |
| [Research/open_source.md](Research/open_source.md) | Reference research on **Lipi**, **HealthChain**, &amp; **Mirobody** |
