# **PRD: Indian OPD Doctor Scribe**

Progent Forward Deployed Engineer (FDE) Assignment \| Version 1.0 (Draft for Review) \| Deadline: Wednesday, December 30, 2026, 11:59 PM IST

# **1\. Executive Summary & Context**

* **Problem Statement:** "In a busy Indian OPD, a doctor may get only a few minutes with each patient, and a good part of that goes into writing. Build a doctor scribe that a doctor would want to keep using after the first day."  
* **Alignment with Progent:** Progent builds the AI workforce for healthcare operations based on three tenets: "works like your best staff member", "your hospital stays in control", and "AI isn't good enough to deliver outcomes \[alone\]". Rather than building a generic conversational chatbot or an unconstrained Whisper-to-GPT summarizer, this product is an ambient, workflow-embedded, human-in-the-loop clinical copilot optimized for extreme turnaround speed, clinical safety, and doctor agency.  
* **Assignment Deliverables:**  
  * Hosted live web link kept active and accessible for a minimum of 1 week.  
  * Comprehensive documentation of design decisions and assumptions.  
  * Strict synthetic test environment with zero real patient data or Protected Health Information (PHI/PII).

# **2\. Target User & Problem Breakdown**

* **Primary Persona:** High-volume General Physician (GP) / Internal Medicine specialist operating in an urban or semi-urban Indian Outpatient Department (OPD).  
* **Operating Reality:**  
  * **Volume & Velocity:** 40–80 patients per consultation shift; 3–5 minutes allocated per patient encounter.  
  * **Linguistic Complexity:** Heavy code-switching (Hinglish/regional vernacular mixed with standard English medical terminology) and ubiquitous use of localized pharmaceutical brand names (e.g., *Dolo 650*, *Augmentin 625*, *Pan-D*).  
  * **Distrust of Black-Box AI:** Clinical adoption drops to zero if the tool outputs dense narrative prose, misinterprets dosage instructions, or introduces UI friction. Doctors return to pen and pad if fixes require more than a few clicks.  
* **Core Job to Be Done:** Passively capture consultation audio, rapidly structure the data into an Indian OPD-native clinical note and prescription table within seconds, surface high-contrast visual guardrails for ambiguities, and facilitate doctor sign-off in under 15 seconds.

# **3\. Core User Journey ("Keep Using After Day 1" Loop)**

## **Step 1: Zero-Friction Capture**

* **Live Audio Capture:** Single-tap browser-based microphone recording with instant stop/restart.  
* **Preloaded Demo Mode:** Instant switching across 3–4 realistic simulated Hinglish OPD transcripts (e.g., Acute URTI/Viral Fever, Acute Gastritis, Type 2 Diabetes & HTN Follow-up, Ambiguous Case with Allergy Mention) to enable instant evaluation without microphone access.  
* **Direct Input:** Fallback text area permitting custom transcript pasting and manual scenario evaluation.

## **Step 2: Ambient Structuring (No Chatbot Pattern)**

Converts unstructured ambient dialog directly into standard Indian OPD sections:

* **Chief Complaints (CC):** Tabulated symptoms alongside specific durations.  
* **Vitals & History:** Extracted vitals with immediate visual badges flagging omitted standard baseline parameters (BP, Pulse, Temp, SpO2).  
* **Allergies & Contraindications:** High-visibility banner pinned directly above the medication regimen.  
* **Provisional Diagnosis:** Clear clinical assessment entries.  
* **Prescription (Rx) Table:** Standardized schema containing Drug Name (Brand/Generic), Strength, Frequency (Indian shorthand: 1-0-1, 1-0-0, BD, OD, TDS, SOS), Administration Timing (Before/After food), Duration, and Special Notes.  
* **Advice & Follow-Up:** Diet/lifestyle guidelines and scheduled re-visit intervals.

## **Step 3: Human-in-the-Loop Control ("Hospital Stays in Control")**

* **Uncertainty Flagging:** Inferred or low-confidence medications, doses, and intervals are rendered with amber highlights and tagged `[VERIFY]` rather than silently hallucinated.  
* **Side-by-Side Source Grounding:** Split-pane interface retaining the raw transcript directly adjacent to the parsed note for 1-second cross-referencing.  
* **One-Tap Inline Edits:** Direct inline editing across all prescription fields (e.g., toggle 500mg to 650mg, toggle timing chips, insert/delete medication lines).  
* **Explicit Doctor Sign-Off:** Gated finalization workflow requiring clear doctor approval prior to downstream export or generation of print views.

## **Step 4: Indian OPD-Native Output**

* **Print-Ready Rx:** Clean, high-density layout formatted for standard A4 clinic letterheads.  
* **Patient Handout:** Instant plain-text WhatsApp summary generated in simple English or Hinglish for immediate copy-pasting to patient channels.

# **4\. Functional Requirements (P0 vs P1)**

| ID | Feature | Priority | Description | Acceptance Criteria |
| :---- | :---- | :---- | :---- | :---- |
| **FR-01** | Audio Capture & Demo Presets | P0 | Live microphone recording, custom text paste, and 3–4 pre-seeded Hinglish clinical cases. | Complete structured note generates in under 10 seconds without mandatory hardware setup. |
| **FR-02** | Hinglish & Indian Drug Extraction | P0 | Domain-specific entity extraction parsing mixed Hindi-English speech and local brand shorthand. | Accurately populates drug names, strengths, Indian dosing notation (1-0-1, OD, BD), and meal timing. |
| **FR-03** | Structured OPD Note & Rx Table | P0 | Scannable, modular presentation separating CC, Vitals, Allergies, Diagnosis, Rx, and Advice. | Zero unstructured narrative walls; renders fully formatted, scannable data tables. |
| **FR-04** | Guardrails & Uncertainty Flagging | P0 | Deterministic checks tagging low-confidence entities, unstated doses, or conflicting information. | Ambiguous entries render with amber borders and explicit `[VERIFY]` tags; hallucinations blocked. |
| **FR-05** | Inline Edit & Approval Flow | P0 | Low-friction in-place edits on all table cells, quick timing toggles, and locked approval action. | Doctor can review, adjust anomalies, and approve final prescription in \<= 3 clicks. |
| **FR-06** | Print-Ready Rx & WhatsApp Export | P1 | Formatted clinical print view alongside clean, copy-friendly messaging summaries. | Single-click export producing standard clinical print styling and mobile-optimized text blocks. |
| **FR-07** | Side-by-Side Transcript Verification | P1 | Dual-pane comparative UI positioning audio transcripts alongside parsed output. | Doctor can verify source dialog extracts without navigating away from the review view. |
| **FR-08** | Generic Name in ALL CAPS | P1 | Auto-display the generic salt name in CAPITAL letters next to any spoken Indian brand name (e.g., PARACETAMOL 650 mg (Dolo 650)), aligned with [IMC 2002 Clause 1.5 (amended 2016\)](https://medabha.com/blog/prescription-format-india) | Brand names in Rx table are always paired with the generic name in ALL CAPS (flagged \[VERIFY\] if uncertain). |
| **FR-09** | Auto-Calculated Total Quantity | P1 | Automatically compute total units to be dispensed from frequency and duration (e.g., 1-0-1 x 3 days \= 6 tablets) per [Drugs and Cosmetics Rules, 1945 Rule 65(10)(c)](https://medabha.com/blog/prescription-format-india) | Total quantity auto-populates and updates live when frequency or duration is edited. |

# **5\. Safety Guardrails (Non-Negotiables)**

* **Zero Hallucination Tolerance:** The engine must never extrapolate or silently guess drug strengths, frequencies, or compound names. Unclear inputs must default to `[VERIFY]`.  
* **Allergy Primacy:** Any mentioned allergic reactions or contraindications must surface immediately in an elevated warning panel directly above the Rx interface.  
* **No Autonomous Action:** The system strictly acts as a draft copilot. No final prescriptions or clinical exports can occur without explicit physician approval.  
* **Synthetic Boundary:** Zero transmission or persistence of Protected Health Information (PHI). All testing and demo pipelines operate strictly on mock clinical data.

# **6\. Out of Scope (Deliberate Cuts for v1)**

* Bidirectional integration with complex Hospital Information Systems (HIS), Electronic Medical Records (EMR), or Ayushman Bharat Digital Mission (ABDM) protocols.  
* Multi-tenant institutional administration, RBAC permissions, and production physician credential authentication.  
* Long-term persistent database storage for raw encounter audio or consultation histories.  
* Deep specialty-specific templates outside General Practice and Internal Medicine.

# **7\. Evaluation Alignment (Progent Review Criteria)**

* **Research:** Grounded entirely in the edge cases of Indian healthcare delivery: 3-minute consultations, vernacular mixing, domestic brand catalogs, and standard Indian dosing syntax (1-0-1).  
* **Approach:** Intentionally scoped around solving Day-1 abandonment by optimizing review velocity and minimizing cognitive load.  
* **Depth:** Eschews generic conversational LLM wrappers in favor of deterministic UI validation, confidence highlighting, and clinical safety gates.  
* **Product:** Bulletproof, zero-barrier execution designed for external evaluators to run synthetic custom clinical inputs without setup latency.

# **8\. Key Assumptions**

* The end-user is an Indian General Physician managing 40–80 OPD patients daily on a standard desktop browser or tablet device.  
* Audio interactions consist primarily of English and Hinglish (Hindi-English colloquial code-switching).  
* Prescription syntax complies with standard Indian clinical conventions (1-0-1, 1-0-0, 0-0-1, SOS, AC/PC).  
* The software serves exclusively as a clinical transcription and formatting aid, assuming full diagnostic accountability remains with the reviewing clinician.

# **9\. Proposed Architecture & Tech Stack**

* **Frontend:** Next.js (React) providing a high-density, low-latency clinical dashboard with zero login friction for reviewers.  
* **Backend Processing:** Next.js API Routes / FastAPI handling speech-to-text processing pipelines and structured JSON schema extraction.  
* **Validation Layer:** Strict schema parsing with deterministic programmatic rules to enforce dosage verification and dynamic `[VERIFY]` tagging.  
* **Hosting & Delivery:** Cloud-deployed web application (Vercel / Render) provisioned for continuous 24/7 access throughout the evaluation period.

# **10\. Open Questions to Lock Before Building**

* Confirm priority order for audio entry: Should preloaded demo scenarios take visual precedence over direct mic inputs on initial viewport load?  
* Should the WhatsApp text exporter support localized vernacular outputs (e.g., Romanized Hinglish instructions) in addition to clean English summaries?  
* Validate optimal stack trade-off: Monolithic Next.js application for deployment simplicity versus an isolated FastAPI microservice for dedicated Python NLP tooling.

# **11\. Success Metrics & Benchmarks (Research-Backed)**

| Metric | How It's Measured | Industry Baseline (2025–2026) | PRD Target (v1 Demo) |
| :---- | :---- | :---- | :---- |
| **Major Hallucination Rate** | Unstated drug, dose, or diagnosis with no transcript support (per note) | \~1.5% of sentences (44% major) in [Asgari et al.](https://beevr.ai/blog/ambient-ai-scribe-evaluation); 5–15% on unadapted Indian tools | 0 unflagged in Rx table (any uncertainty \-\> `[VERIFY]`) |
| **Major Omission Rate** | Clinically critical transcript facts missing from draft (allergies, red flags, drug duration) | \~3.5% of transcript sentences ([Asgari et al.](https://beevr.ai/blog/ambient-ai-scribe-evaluation)) | \< 2% on test suite; 0% missed allergies |
| **Attribution / Negation Error Rate** | Negation flips ("no allergy" vs. "allergic") or wrong speaker assignment | Highlighted as common in [UCLA NEJM AI trial](https://pubmed.ncbi.nlm.nih.gov/41497288/) | 0% on negated symptoms/allergies in golden set |
| **Hinglish ASR / Extraction WER** | Word Error Rate on code-switched Hindi-English \+ Indian drug brands | 15–25% on general-purpose tools ([Healthixio 2026](https://healthixio.com/blog/view/ai-medical-scribe-india-hospitals-hinglish/)) | \<= 12–15% on custom Indian drug/shorthand dictionary |
| **Doctor Review & Edit Time** | Seconds from draft display \-\> signed/approved Rx (including edits) | 30–45s target vs. 3.5–5 min manual (OmniWorks 2026\) | \<= 15–30 seconds per routine GP visit |
| **Edit Burden** | Number of cells/fields modified per note before approval | Lower \= better (0 edits can indicate rubber-stamping) | \<= 2 edits per Rx on clean simulated consults |

## **Research Sources Cited**

* [**Asgari et al., npj Digital Medicine (May 2025\)**](https://beevr.ai/blog/ambient-ai-scribe-evaluation)**:** Clinical safety & hallucination/omission taxonomy for LLM-generated notes.  
* [**Lukac et al., NEJM AI (Nov 2025\)**](https://pubmed.ncbi.nlm.nih.gov/41497288/)**:** 3-arm randomized trial of 238 outpatient physicians comparing ambient AI scribes (DAX Copilot vs. Nabla vs. usual care).  
* **JAMA Multisite Ambulatory Cohort (2026):** 8,581 clinicians across 5 US health systems measuring real EHR documentation time savings.  
* [**Healthixio (Sep 2026\)**](https://healthixio.com/blog/view/ai-medical-scribe-india-hospitals-hinglish/)**:** AI Medical Scribes in India (2026) — Hinglish 15–25% WER and 5–15% clinical fact error findings.  
* [**BeevR (Nov 2026\)**](https://beevr.ai/blog/ambient-ai-scribe-evaluation)**:** Ambient AI Scribe Evaluation — evaluation methodology separating major/minor omissions, hallucinations, attribution errors, and edit burden.

# **12\. Edge Cases & Failure States**

* **Microphone Permission Denied / Hardware Unavailable:** Immediately surface a clear banner and auto-focus the preloaded Demo Mode and custom transcript paste input so evaluation is never blocked.  
* **Silent, Garbled, or Very Short Audio:** Display an explicit warning ("Audio unclear or insufficient clinical content detected") and do not fabricate a prescription or diagnosis.  
* **LLM / Extraction API Timeout or Malformed JSON:** Retry once automatically with strict schema validation; on failure, preserve the raw transcript in the UI with a manual retry button so zero spoken content is lost.  
* **No-Medication / Advice-Only Consultations:** Leave the Rx table cleanly empty ("No medications prescribed in this consult") rather than inventing a placeholder drug row.  
* **Mid-Sentence Self-Corrections:** When a doctor corrects a dosage or drug mid-sentence (e.g., "give 500mg—actually make it 650mg"), extract the final corrected value (650mg) and flag it `[VERIFY]` with a tooltip noting the correction.

# **13\. Data Schema (JSON Contract)**

```json
{
  "chief_complaints": [{"symptom": "string", "duration": "string | null"}],
  "vitals": {"bp": "string | null", "pulse": "string | null", "temp": "string | null", "spo2": "string | null"},
  "allergies": [{"substance": "string", "severity": "string | null", "source_quote": "string"}],
  "provisional_diagnosis": ["string"],
  "rx_items": [
    {
      "drug_name": "string",
      "generic_name": "string | null",
      "strength": "string | null",
      "frequency": "1-0-1 | 1-0-0 | 0-0-1 | BD | OD | TDS | SOS | null",
      "timing": "before_food | after_food | any | null",
      "duration": "string | null",
      "total_quantity": "string | null",
      "notes": "string | null",
      "needs_verify": true,
      "verify_reason": "string | null",
      "source_quote": "string"
    }
  ],
  "advice": ["string"],
  "follow_up": "string | null",
  "red_flags": ["string"],
  "missing_basics": ["string"],
  "doctor_approved": false
}
```

# **14\. Non-Functional Requirements (NFRs)**

* **Latency:** End-to-end draft generation (transcript/audio \-\> editable structured Rx table) in \<= 5–8 seconds.  
* **Responsiveness & Layout:** Works smoothly on desktop (1280px+) and clinic tablets (768px+); high-contrast typography and amber `[VERIFY]` badges readable under bright clinic lighting.  
* **Browser Compatibility:** Latest Chrome, Edge, and Safari (with Web Audio / MediaRecorder API graceful fallback).  
* **Privacy & Zero Persistence:** Zero server-side storage of audio, transcripts, or patient identifiers; session state stays strictly in-memory for the demo.  
* **Reliability & Availability:** Hosted live link maintained online with zero login wall for at least 7 days post-submission.

# **15\. Indian Prescription Compliance Checklist (Print-Ready Rx)**

* **Doctor / Clinic Header:** Full name, recognized qualifications only, designation, clinic address/contact, and State Medical Council / NMC registration number.  
* **Date:** Date of consultation.  
* **Patient Details:** Full name, age (years if \>= 5, months if \< 5), sex, address (for Schedule H/H1/X), and weight (especially pediatrics).  
* **Clinical Summary:** Relevant history/findings, vitals, and diagnosis or provisional diagnosis.  
* **Medicines (Rx Table):** Generic name in ALL CAPS (brand optional alongside), form, strength, dose, frequency, route, meal timing, duration, total quantity to dispense (Rule 65(10)(c)), and explicit repeat instructions if needed (Rule 65(11)).  
* **Closing:** Patient instructions/advice in a readable language, follow-up date, and doctor signature with name below.  
* **Regulatory Sources Referenced:** [IMC (Professional Conduct, Etiquette and Ethics) Regulations 2002 (Clause 1.5, amended 2016\)](https://medabha.com/blog/prescription-format-india); [Drugs and Cosmetics Rules 1945 (Rule 65(10) & 65(11))](https://medabha.com/blog/prescription-format-india); [MoHFW Telemedicine Practice Guidelines (March 2020\)](https://esanjeevani.mohfw.gov.in/assets/guidelines/Telemedicine_Practice_Guidelines.pdf); NHSRC / MoHFW Prescription Audit Guidelines (2021).

# **16\. Implemented Extras Beyond v1 Draft**

* **Multi-Speaker Attribution (>2 Speakers):** Flexible 2–4+ speaker diarization with content-based `speaker_roles` mapping (`doctor`, `patient`, `attendant`, `unknown`). Only doctor-attributed turns may populate `rx_items` or `provisional_diagnosis`.
* **Auto-Extracted Patient Intake (`patient_info`):** Captures `name`, `age`, `sex`, and `weight_kg` from the consult alongside clinical notes.
* **Centralized Patients Panel (`GET /api/patients`, `GET /api/patients/{patient_id}`):** Doctor-facing list of patients with approved visit timelines stored locally in SQLite (`WAL` mode).
* **Doctor Profile & Admin Settings (`GET/PUT /api/settings`):** Letterhead details (name, qualifications, NMC reg no., clinic address), default dosing format (`1-0-1` vs. `BD/OD`), WhatsApp language, and configurable rate limit (`rate_limit_rpm`, default `2 req/min`).
* **Reusable Evaluation & Admin Evals Tab (`GET /api/admin/evals`):** 10 deterministic metrics + 2 optional background LLM-as-Judge metrics (`clinical_ambiguity_score`, `omission_check`), tagged with `session_id`, `doctor_id`, and `patient_id` identity keys and filterable by date.
* **Non-Blocking Post-Approval Edit Diff:** `post_approve_orchestrator` runs in the background after sign-off to classify doctor edits (`spelling_brand`, `factual_error`, `preference_style`) without delaying Print/WhatsApp export.
* **Observability & Hardening:** Structured JSONL traces (`traces.jsonl` with secret/audio redaction), automatic LiteLLM → Langfuse hook, `DOCTOR_SCRIBE_API_KEY` auth hook, `<untrusted_transcript>` prompt-injection isolation, static prefix caching, and Pydantic structured output with automatic JSON fallback.
* **Full Indian Drug Catalog:** MIT-licensed `indian_medicine_data.csv` (31.8 MB) auto-loaded on startup with RapidFuzz / `difflib` ≥85% matching.