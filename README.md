<div align="center">

# Doctor Scribe

**Ambient Indian OPD clinical scribe, deterministic safety gate, and evaluation harness.**

Captures code-mixed **Hinglish, Hindi, and English** consultations across **2–4+ speakers**, extracts structured OPD prescriptions and SOAP notes, verifies every line deterministically, and requires **doctor sign-off** before any export.

[![Live App](https://img.shields.io/badge/Live_App-Netlify-0f766e?style=flat-square)](https://doctor-scribe.netlify.app)
[![Architecture](https://img.shields.io/badge/Architecture-GitHub_Pages-0b3eb5?style=flat-square)](https://asjad895.github.io/doctor-scribe/)
[![Stack](https://img.shields.io/badge/Stack-FastAPI_%7C_LangGraph_%7C_React-0f766e?style=flat-square)](#architecture)
[![Domain](https://img.shields.io/badge/Domain-Indian_OPD_%7C_FHIR_R4_%7C_ABDM-1d4ed8?style=flat-square)](#core-capabilities)
[![License: MIT](https://img.shields.io/badge/License-MIT-334155?style=flat-square)](LICENSE)

</div>

---

## Demo Recordings

- **End-to-end consult flow:** [assets/demo_e2e.mp4](assets/demo_e2e.mp4)
- **Live audio streaming:** [assets/demo_stream_e2e.mp4](assets/demo_stream_e2e.mp4)

---

## Architecture

One fixed, reusable **7-layer** clinical harness — dedicated **Identity (PEP/PDP)** and **CoALA Memory** layers — plug in any hospital, specialty pack, LLM/STT vendor, formulary CSV, or FHIR EHR without forking the core graph or safety engine.

![Doctor Scribe — 7-Layer Reusable Agentic Harness Architecture](docs/assets/agentic_harness_arch.jpg)

> Explore the full visual blueprint and sequence diagram on the **[Live Architecture Site](https://asjad895.github.io/doctor-scribe/)**.

---

## Core Capabilities

| Area | What it does |
| :--- | :--- |
| **Multi-Speaker Hinglish STT** | Cascaded speech-to-text (`Sarvam Saaras v4` → `Gemini` → `AssemblyAI`) with speaker diarization, timestamps, and live WebSocket streaming with batch fallback. Raw audio is dropped right after transcription. |
| **Parallel Extraction & Repair** | LangGraph runs intake and treatment-plan extraction in parallel using prefix-cached system prompts and dynamic `<doctor_preferences>`. Hard validation errors trigger at most **1 targeted repair pass**. |
| **Deterministic Safety Gate** | Always runs regardless of fallback LLM: ALL CAPS generic salts (`indian_medicine_data.csv`), Rule 65 quantities (including fractions & units), verbatim `source_quote`, English/Hinglish/Devanagari negation, speaker attribution, duplicate-salt & allergy cross-reactivity (`DrugConflictSafetyRule`), and Non-SaMD diagnosis guard. |
| **Doctor Review & Export** | Split-pane **OPD Rx \| SOAP Note** view with click-to-highlight transcript evidence. Exports (PDF via `pymupdf`, FHIR R4 Bundle, WhatsApp summary, EHR MCP) return `403` until `doctor_approved == true`. |
| **Multi-Intent Clinical Q&A** | Bounded ReAct assistant across patient history, drug catalog, allergies/vitals, ICD-10, **openFDA** drug labels, and **NRCeS BHTS (ABDM SNOMED CT)** with persisted chat history and foldable reasoning traces. |
| **Async Evaluations** | Background eval runner scoring **10 deterministic safety/ops metrics + 2 LLM-as-Judge metrics**, with an Admin KPI dashboard and per-session breakdown drawer. |
| **Specialty Packs & Memory** | Pluggable `General Practice`, `Pediatrics`, `Cardiology`, and `OB/GYN` packs with per-doctor letterhead, formulary, and edit-diff feedback. |

---

## Quickstart

### 1. Backend (FastAPI + LangGraph)

```bash
git clone https://github.com/asjad895/doctor-scribe.git
cd doctor-scribe
cp .env.example .env   # Add your SARVAM_API_KEY and GEMINI_API_KEY

python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.api.main:app --reload --port 8000
```

Run the test suite:

```bash
.venv/bin/python -m pytest -q
```

### 2. Frontend (React + Vite)

```bash
cd frontend
npm ci
npm run dev     # http://localhost:5173
# or: npm run build
```

---

## Documentation

| Document | Purpose |
| :--- | :--- |
| [Live Architecture Site](https://asjad895.github.io/doctor-scribe/) | Visual blueprint, sequence diagram & reuse contract |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | LangGraph workflow, 3-tier memory & roadmap |
| [docs/SPEC.md](docs/SPEC.md) | API endpoints, `EncounterDraft` contract & fallback chains |
| [docs/TOOL_REGISTRY_ARCH.md](docs/TOOL_REGISTRY_ARCH.md) | `ToolRegistry`, `MCPToolAdapter` & catalog search |
| [docs/EVALUATION_ARCH.md](docs/EVALUATION_ARCH.md) | Evaluation architecture & 12-metric scoring |
| [docs/STT_BENCHMARK.md](docs/STT_BENCHMARK.md) | 6-case Hinglish/Hindi/English STT benchmark |
| [docs/PROGRESS.md](docs/PROGRESS.md) | Chronological changelog & milestones |
| [AGENTS.md](AGENTS.md) | Architecture boundaries, clinical & security rules |

---

## License

Released under the [MIT License](LICENSE). See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before opening a pull request or reporting issues.
