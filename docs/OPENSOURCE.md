# Open-Source Indian OPD & ABDM Clinical Scribe Landscape

Reference catalog of open-source medical scribes, voice-to-FHIR pipelines, and NHA/ABDM initiatives relevant to **Doctor Scribe** — compiled to evaluate which patterns and features are worth adopting next.

---

## 1. Indian OPD & Hinglish Ambient Scribes

### `anshikasharmaa1517/MedScribe` *(Updated Sep 2026)*
- Ambient AI scribe built specifically for Indian outpatient clinics.
- **Key workflow:** Doctor talks to the patient in **Hindi, English, or Hinglish**; MedScribe transcribes live and drafts structured clinical notes.

### `garvit-010/MediAssist_AI_Powered_Scribe` *(MIT License)*
- Full-stack clinical scribe converting raw symptoms (including a Whisper voice-to-text module) into **dual synchronized views**:
  - **Doctor View:** Structured clinical **SOAP notes** in English.
  - **Patient View:** Plain-language summary in **Hindi or English**.
- **Stack:** Python (Flask) + PostgreSQL (Neon DB) + SQLAlchemy + local **Llama 3 via Ollama** + Docker. Enforces deterministic JSON outputs and RBAC.

---

## 2. Regional-Language Voice-to-FHIR & Claim/Triage Pipelines

### `divyamohan1993/vaidya-niti` *(Sovereign AI Clinical Scribe & Pre-Adjudication Engine)*
- Built for India's linguistic and regulatory landscape, supporting all **22 scheduled Indian languages** via **Sarvam AI** (primary) and **Bhashini** (secondary), with optional Vertex AI / Gemini fallback.
- **Standout endpoints:**
  - `/v1/transcribe-visit`: Voice-to-**FHIR R4** EMR extraction (medications, symptoms, vitals, diagnosis).
  - `/v1/medical-slang-annotate`: Maps regional colloquialisms (e.g., *"sugar ki bimari and BP ka problem"*) to **ICD-10 codes**.
  - `/v1/ayush-interaction-check`: Safety check for combining **AYUSH** remedies with allopathic drugs.
  - Pre-adjudication claim rejection predictor against standard treatment protocols (STGs).

### `ShivamMaurya14/Med-Sarthi` *(Indi-lingual Voice Triage & Doctor Dashboard)*
- Native Indic pipeline: **Sarvam AI (`saarika:v2` STT → `bulbul:v2` TTS) + Gemini** inside FastAPI.
- Language-first (not translate-to-English), supporting Hindi, English, Tamil, and more, with safety guardrails that never prescribe medicine and escalate urgent cases to a Doctor Dashboard.

---

## 3. Indian-Language Report Simplification & ABDM Ecosystem

### `nakshatra-garg/medlingo` *(Updated Dec 2026)*
- FastAPI + React OCR/NLP tool that parses complex lab reports, prescriptions, and discharge summaries into **Grade-6 reading-level explanations** in Indian languages (including Hindi and Tamil) with cultural adaptation.

### ABDM Open-Source Ecosystem (`https://github.com/topics/abdm`) *(Active Dec 2026)*
- Open-source, AI-native hospital operating systems (registration, OPD, wards, pharmacy, lab, billing on one ABDM-aligned record).

### Official NHA / ABDM Mandate *(Reference)*
- The National Health Authority (NHA) published an official **Expression of Interest (EoI)** specifically for *Open-Source Ambient AI-enabled Voice-to-Text (VTT) Solutions* under ABDM.
- **Key architectural requirements:** live/dictation/upload capture, clean human-readable + **ABDM FHIR artifact** outputs, audit trails, and containerized deployment on MeitY-empanelled clouds.

---

## 4. Comparison vs. Doctor Scribe (Current State)

| Capability | Doctor Scribe (Now) | Best External Reference | Gap / Opportunity |
| :--- | :--- | :--- | :--- |
| Live Hinglish / Indic STT + Fallback | ✅ Sarvam `saaras:v4` + Gemini `3.5-transcribe(-live)` + AssemblyAI v3 (`backend/streaming/`) | `vaidya-niti` | Optional **Bhashini** fallback for sovereign/NHA deployments |
| Generic-first Rule 65 Rx + PDF | ✅ `indian_medicine_data.csv` + `pdf_export.py` (synced w/ templates) | — | Doctor Scribe is ahead here |
| FHIR R4 + ABDM SNOMED CT | ✅ `fhir_export.py` + optional NRCeS BHTS (`clinical_reference.py`) | `vaidya-niti`, NHA EoI | Add container/Dockerfile for MeitY deployment readiness |
| Dual Doctor SOAP + Patient View | ✅ SOAP Note cards + WhatsApp summary | `MediAssist`, `medlingo` | Upgrade patient summary to **Grade-6 reading level** + regional languages (Hindi/Tamil/etc.) |
| Colloquial Slang → ICD-10 | ✅ `annotate_medical_slang` (65+ patterns, 7 Indian langs) | `vaidya-niti` (`/v1/medical-slang-annotate`) | Done (`clinical_reference.py` + `ToolRegistry`) |
| AYUSH + Allopathic Interaction Check | ✅ `check_ayush_interactions` (21 entries, 4 systems, flag-gated) | `vaidya-niti` (`/v1/ayush-interaction-check`) | Done (`ENABLE_AYUSH_CHECKS`) |
| Local / Self-Hosted LLM Option | 🟡 LiteLLM chain (cloud-first) | `MediAssist` (Ollama / Llama 3) | Optional local Ollama provider entry for zero-egress clinics |
| Audit Trail & Evals | ✅ PEP + SQLite audit + 12-metric evaluator + AI Judge | NHA EoI | Doctor Scribe is ahead here |

---

## 5. Roadmap & Follow-Up Enhancements Umbrella

### Clinical Intelligence (Phase 1 — Implemented)
1. **Colloquial Indian Medical Slang → ICD-10** (`annotate_medical_slang` in `backend/tools/clinical_reference.py`) — maps Hindi/Hinglish phrases (e.g., *"sugar ki bimari"* → `E11`, *"bp high"* → `I10`, *"pet mein jalan"* → `K30`) to standardized ICD-10 codes.
2. **AYUSH + Allopathic Interaction Advisory** (`check_ayush_interactions` in `backend/tools/clinical_reference.py`, flag: `ENABLE_AYUSH_CHECKS`) — non-blocking advisory warnings for common herb-drug pairs (e.g., warfarin + haldi/garlic, metformin + karela/methi, levothyroxine + ashwagandha, antihypertensives + mulethi).

### Follow-Up Enhancements *(All Patient-Facing Features)*
All patient-facing capabilities live together under the **Follow-Up Enhancements** umbrella (disabled by default via feature flags):
- **Grade-6 Regional Patient Summary** *(inspired by `MediAssist` + `medlingo`)* — plain-language EN / Hinglish / Hindi / regional summaries generated **only** from `doctor_approved == true` drafts (`patient_summary_agent`).
- **WhatsApp → Signed Magic Link Portal (`/p/:token`)** *(flag: `ENABLE_PATIENT_PORTAL=false`)* — expiring, revocable link showing *This Visit* (visual dosing, red flags, A4 PDF download) + *My Visits* timeline of approved prescriptions.
- **Read-Only "Ask About My Visit" Chat** *(flag: `ENABLE_PATIENT_CHAT=false`)* — strictly scoped to the patient's approved record (`patient_portal_chat_agent`); refuses to diagnose or prescribe and escalates red flags to the clinic.

### Later / Optional Infrastructure
- **Bhashini STT Adapter & Ollama Local LLM** *(from `vaidya-niti` + `MediAssist`)* — sovereign / offline-clinic deployments.
- **Pre-Adjudication Claim / STG Readiness Check** *(from `vaidya-niti`)* — hospital billing phase.

---

## 6. Global Open-Source Scribes, Local-First Pipelines & Eval Benchmarks (2027)

### Actively Maintained Full-Stack Open-Source Scribes
- **Phlox (`bloodworks-io/phlox` / `jfgonsalves/scribe`)** — *118 stars, v2.6.0*. React (Chakra UI) + FastAPI + Tauri desktop wrapper, SQLCipher + `sqlite-vec`. Bundled `llama.cpp` (LLM) and `parakeet.cpp` (STT) or any OpenAI-compatible / Ollama / Whisper endpoint; multilingual streaming utterance capture with speaker labels, line-by-line grounding checks, task extraction, and VLM document/form processing.
- **OpenScribe (`sammargolis/OpenScribe` / `Open-scribe/OpenScribe`)** — *MIT*, web + Electron desktop with pre-built installers (`.dmg`, `.exe`, `.AppImage`/`.deb`), first-run local Whisper wizard, and mixed cloud/local or full local-only mode.
- **scribeHC (`trevorpfiz/scribeHC`)** — *MIT*, Expo (React Native) mobile recorder + Next.js dashboard (Novel editor) + FastAPI backend (OpenAI, Drizzle ORM, Clerk, SST Ion).
- **ktbhealth / product (`ktbhealth/product`)** — TypeScript telemedicine/ambient scribe SaaS on Cloudflare Workers, D1, Whisper, Drizzle, Bun, Vite.
- **emrgent-ai (`anle9650/emrgent-ai`)** — Next.js / TypeScript AI scribe + chatbot for **OpenEMR** (transcribe → review chart edits → approve).

### Local-First & Modular Pipelines
- **local-ambient-scribe (`tobikuehl/local-ambient-scribe`)** — Offline `faster-whisper`/`whisper.cpp` + local practitioner voice-print diarization; separates clinical notes (SOAP/BIRP, reverse-chronological LIFO) from non-clinical memory in SQLite with a strict non-SaMD boundary (deterministic lexical keyword highlighting only).
- **clinic-avt (`philip-hargreaves/clinic-avt`)** — C++20 on-device ambient voice technology with diarization, optimized with OpenVINO for Intel AI PCs.
- **buildyourownscribe (`astronexus-llc/buildyourownscribe`)** — Step-by-step Python/MkDocs guide for zero-cloud local-first scribes (Whisper + local LLMs).
- **openehr-ambientscribe (`pcmedsinge/openehr-ambientscribe`)** — TypeScript extractor saving structured clinical fields as versioned **openEHR** compositions in EHRbase.

### Evaluation, Grounding & Omission Benchmarks *(Highest Relevance for Doctor Scribe)*
- **OmissionBench (`composo-ai/omission-bench`)** — Benchmark harness + Hugging Face dataset (`ComposoAI/OmissionBench`) specifically studying **"omission blindness"** in LLM-as-a-judge evaluations of AI clinical notes.
- **scribe-verify (`Stephonomon/scribe-verify`)** — Tests whether a **non-generative verifier** can check an AI scribe draft against a transcript with color-coded click-to-source citations and omission flags.
- **scribe-bench (`napiermd/scribe-bench`)** — Public workbench checking whether AI scribe notes invent care, with aggregate evidence rows and receipts.
- **clinical-scribe-kit (`aniquethaplawala/clinical-scribe-kit`)** — Open TypeScript resources (paired with Sully API): licensed clinical conversation dataset, 19 note templates, and EHR write-back schemas.

### Key Takeaways Worth Borrowing
1. **`OmissionBench` (Eval Quality):** Directly relevant to our `OmissionCheckJudgeMetric` — we should test our judge against known omission-blindness failure cases!
2. **`scribe-verify` / `Phlox` (Grounding):** Line-by-line non-generative verification + click-to-source citations (already close to our `verify_transcript_quote` + `evidence_map`).
3. **`local-ambient-scribe` (Speaker Identity):** Local practitioner **voice-print enrollment** would reliably distinguish the doctor from patients/attendants across every OPD visit without guessing `S0`.
4. **`Phlox` (Desktop / Security):** `SQLCipher` encrypted SQLite + optional Tauri desktop wrapper for clinics needing zero-cloud local-first privacy.
