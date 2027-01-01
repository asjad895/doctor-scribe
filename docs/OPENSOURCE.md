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
| Colloquial Slang → ICD-10 | 🟡 Basic `lookup_icd10_code` + semantic matching | `vaidya-niti` (`/v1/medical-slang-annotate`) | **High ROI:** Dedicated Indian colloquial-to-ICD-10 table/mapping |
| AYUSH + Allopathic Interaction Check | ❌ Not yet | `vaidya-niti` (`/v1/ayush-interaction-check`) | **High ROI:** Advisory safety rule for common herbs (e.g. Ashwagandha, Giloy, Turmeric, Triphala) |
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
