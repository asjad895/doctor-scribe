# Open-Source Agentic Scribe Research: Lipi (Eka Care)

**Title:** Lipi: The Open-Source Agentic Scribe  
**Organization:** Eka Care  
**Announcement Date:** November 11, 2026  
**Previous Name:** Vaarta  
**License:** Apache License 2.0 (`eka-care/lipi`)

---

## 1. Key URLs & Repositories

| Component | Purpose | URL / Handle |
| :--- | :--- | :--- |
| **Lipi (Core Repo)** | Open-source agentic scribe & harness | https://github.com/eka-care/lipi |
| **Vaarta Desktop** | Desktop client wrapper (precursor/companion to Lipi) | https://github.com/eka-care/vaarta-desktop |
| **Echo SDK** | LLM-agnostic open-source AI agent toolkit | https://github.com/eka-care/echo-sdk |
| **Scribe Exchange Protocol** | Open, vendor-neutral scribe-to-app/EMR standard (`scribe-emr-protocol`) | https://github.com/MedScribeAlliance/scribe-emr-protocol |
| **Parrotlet Models** | Open-weights Indian speech (ASR), vision & embedding models | https://huggingface.co/ekacare |
| **Eka Care (Org / Blog)** | Official organization & announcements | https://www.eka.care |
| **Related Clinical Scribe Repos** | Android SDK & CARE EMR FHIR integration | https://github.com/eka-care/Eka-Scribe-Android · https://github.com/eka-care/care_scribe |

### Notable Parrotlet Models on Hugging Face (`ekacare`)
- **`ekacare/parrotlet-a-2.5-pro`** / **`ekacare/parrotlet-a-en-5b`** — Automatic Speech Recognition (ASR) tuned for Indian English, 12+ Indian languages, code-mixed speech, and medical terminology.
- **`ekacare/parrotlet-v-2.5-pro`** / **`ekacare/parrotlet-v-lite-4b`** — Multimodal vision-language models for medical document intelligence.
- **`ekacare/parrotlet-e`** — Feature extraction / embedding model (~0.6B) for semantic mapping (e.g., SNOMED IDs).

---

## 2. Important Points & Background

- **Originates from Clinical Reality:** Built from Eka Care's production experience with **EkaScribe** (used by thousands of doctors across India). The core insight: a useful scribe is not just ASR—it must capture speech accurately in **noisy real-world rooms** and convert it into **actionable structured notes**.
- **Beyond Healthcare:** Generalized from clinical consultations to any domain:
  - Government & public-health meetings (already powering **NHA VTT** and **Vaarta** / `vaarta.bharatai.gov.in`)
  - Review meetings, field visits, classrooms, and boardrooms
- **Open All the Way Down:** Both the **scribe application** and the **agentic harness** are open source, built from three standalone, reusable open building blocks (**Parrotlet**, **Echo SDK**, **Scribe Exchange Protocol**).
- **Data Sovereignty:** Designed for institutions, governments, and individuals to **self-host** on their own infrastructure so audio recordings and notes never leave private servers.

---

## 3. Core Features

1. **Clear Audio in Busy Rooms:** Built-in audio capture and noise enhancement pipelines make recordings from crowded halls and everyday microphones clean enough for accurate transcription.
2. **Built for How India Speaks:** Handles **Indian English**, **12+ Indian languages** (Hindi and major North & South Indian languages), and natural **code-mixed** conversations (e.g., Hinglish).
3. **Low-Bandwidth & Constrained-Device Resilience:** Engineered for jittery networks, low bandwidth, and modest laptops running multiple apps simultaneously—does not assume ideal studio or fiber conditions.
4. **Template-Driven Structured Notes:** Flexible templates transform raw conversations into meeting minutes, action items, clinical/SOAP notes, or any custom schema a team defines.
5. **Knowledge Base Grounding:** Teams can connect their own knowledge base so generated notes use accurate domain names, terminology, acronyms, and references.
6. **Self-Hosted & Enterprise Auth (OIDC):** Full self-hosting support with standardized **OpenID Connect (OIDC)** sign-in for secure workspace access.

---

## 4. UX & Workflow Highlights

- **Ambient, Zero-Friction Capture:** Sits unobtrusively in the meeting/room, captures audio reliably even over flaky connections, and handles multi-speaker noisy environments.
- **Template-First Output UX:** Users select or define output templates (minutes, action items, custom structured formats) rather than receiving a wall of raw transcript text.
- **Context-Aware Accuracy:** Connecting an organization's knowledge base ensures proper nouns, domain jargon, and internal references are resolved cleanly without manual post-editing.
- **Interoperable Client Experience:** Because Lipi is the reference implementation of the **Scribe Exchange Protocol**, client UIs/EMRs/apps built against the protocol can discover supported models, templates, and languages dynamically at runtime without vendor lock-in.
- **Enterprise-Ready Onboarding:** OIDC login + self-hosted deployment fits institutional IT/security requirements out of the box.

---

## 5. Open Stack Architecture (3-Layer Building Blocks)

| Layer | Component | Role |
| :--- | :--- | :--- |
| **Speech & Language** | **Parrotlet** + Open-Source LLMs | ASR across 12+ Indian languages + code-mixing; open-source LLMs convert transcripts into structured notes. |
| **Agentic Harness** | **Echo SDK** (`eka-care/echo-sdk`) | Open-source, model-agnostic AI agent toolkit powering Lipi's agentic workflow (supports multiple LLM providers & orchestration frameworks). |
| **Interoperability** | **Scribe Exchange Protocol** | Open, vendor-neutral session-based standard for how apps/EMRs talk to any compliant scribe service (discovery, audio streaming, structured output retrieval). |

---

## 6. Relevance to `doctor_scribe`

- **Benchmark / Reference Stack:** Lipi validates several design choices in our Indian OPD Scribe architecture:
  - Handling **code-mixed Indian speech** directly rather than assuming clean English.
  - **Resilience to poor clinic Wi-Fi / low-end hardware** (chunked/resilient capture).
  - **Template-driven structured extraction** + **domain/lexicon grounding** (analogous to our `Indian-Medicine-Dataset` / clinical guardrails).
- **Reusable Open Components:** `Parrotlet` ASR/embedding models, `Echo SDK`, and `Scribe Exchange Protocol` (`scribe-emr-protocol`) are potential open-source building blocks or interoperability targets for Phase 2 self-hosted GPU / EMR integration.

---

## 7. Source Announcement (Verbatim)

> **Lipi: the open-source agentic scribe**  
> *Eka Care — November 11, 2026*
>
> **Introducing Lipi: an open-source scribe for every conversation**  
> Today, we are proud to open-source Lipi, an agentic scribe that listens to a meeting and turns it into clear, structured notes. Lipi (earlier known as Vaarta) works for any meeting, in any domain, and any organisation or individual can run it on their own infrastructure.
>
> Lipi is built entirely on open building blocks: Eka Care's open Parrotlet speech model, the Echo agent SDK, and the newly published Scribe Exchange Protocol. Together, they give individuals, developers and institutions everything they need to bring an AI scribe into their own workflows.
>
> **From the clinic to every meeting room**  
> At Eka Care, we built EkaScribe, an AI scribe that thousands of doctors across India use to turn consultations into clinical notes. Years of listening to doctors and patients, in many languages and accents, taught us one thing: the hard part of a good scribe is capturing what was said accurately, in real rooms, with real noise, and turning it into a useful note that people can act on.
>
> We took that experience and built a scribe that is not tied to healthcare. Government meetings were the first use beyond the clinic. The same harness now extends to any domain, from review meetings and field visits to classrooms and boardrooms.
>
> Lipi already powers multiple deployments for public health and meetings such as NHA VTT and Vaarta.
>
> **What Lipi does**  
> Lipi sits in the meeting, listens, and hands back notes in the format each team needs.
> - **Clear audio, even in busy rooms.** Improved audio capture and enhancement mean recordings from crowded halls and everyday microphones come out clean enough to transcribe well.
> - **Built for how India speaks.** Transcription handles Indian English, Indian languages and the natural mix of the two.
> - **Works where the network doesn't.** Lipi is built for jittery connections, low bandwidth and small laptops running many apps at once. It does not assume ideal conditions.
> - **Notes that fit the work.** Templates turn a conversation into minutes, action items or any structured format a team defines.
> - **Grounded in your context.** Teams can connect their own knowledge base, so notes use the right names, terms and references.
> - **Yours to run.** Lipi can be self-hosted, keeping recordings and notes inside your own infrastructure, with secure sign-in through OIDC.
>
> **Open at every layer**  
> We believe public-good AI should be open all the way down. Lipi itself is open source: the scribe application and the agentic harness that runs it. Underneath, it is built from three open pieces, each usable on its own.
> - **Parrotlet:** Eka Care's open-source speech recognition models, built for Indian speech across 12+ Indian languages like English, Hindi and other major North and South Indian languages, including code-mixed conversations. Open-source language models then turn the transcript into structured notes.
> - **Echo SDK:** Our open-source toolkit for building AI agents. It works with the model of your choice and powers Lipi's agentic workflow.
> - **Scribe Exchange Protocol:** An open, vendor-neutral standard for how apps talk to any scribe service, in any field. Lipi is its reference implementation, so tools built for one compliant scribe work with another.

---

# Part II — Open-Source Clinical AI & FHIR SDK: HealthChain

**Repository:** https://github.com/healthchainai/HealthChain  
**PyPI:** `pip install healthchain`  
**License:** Apache License 2.0  
**Companion Repo:** `groundeval` (open-source evaluation harness for healthcare AI agents)

---

## 1. Core Purpose & Capabilities

- **FHIR-Centric Typed Wrappers:** Wraps complex, deeply nested **FHIR (Fast Healthcare Interoperability Resources)** JSON schemas in typed, validated Python models so clinical pipelines don't hand-craft raw FHIR payloads.
- **Real-Time EHR Connectivity:** Connects Python AI pipelines directly to live FHIR APIs (e.g., Epic, Cerner, Medplum), handling authentication, source routing, and common read/write operations.
- **Agent & MCP Tooling (`FHIRToolkit`):** Exposes typed FHIR tools to LLM agents (LangChain and **MCP / Model Context Protocol**), enabling models to safely query, build, inspect, and validate clinical records.
- **Structured Validation (`validate_resource`):** Validates generated FHIR resources before downstream use, flagging missing required codes or schema violations.
- **CDS Hooks & Clinical Pipelines:** Reduces boilerplate for Clinical Decision Support (CDS) hooks and EHR-grounded LLM workflows.

---

## 2. Relevance to `doctor_scribe`

| HealthChain Capability | How It Fits `doctor_scribe` (Phase 2) |
| :--- | :--- |
| **`FHIRToolkit` (LangChain / MCP)** | Can plug directly into our Phase 2 `ToolNode` / `MCPToolAdapter` (`backend/harness/tools/mcp_adapter.py`) to query/write hospital EMRs or ABDM-compliant FHIR bundles. |
| **Typed FHIR + `validate_resource`** | Natural Phase 2 export target after `doctor_approved == true` (converting `EncounterDraft` → validated FHIR `Composition` / `MedicationRequest` / `Condition` resources, complementing `EvidenceLedger`). |
| **`groundeval` companion harness** | Useful reference/benchmark alongside our `DraftEvaluator` (`backend/evals/evaluator.py`) for grounding & clinical safety evaluations. |

---

# Part III — Health Data Engine & Eval Hub: Mirobody (Theta Health)

**Hugging Face:** https://huggingface.co/mirobody  
**Organization:** Theta Health  
**License:** Apache License 2.0

---

## 1. Core Purpose & Capabilities

- **Health Data Standardization Engine:** Aggregates scattered personal health records—lab reports, wearable metrics, genetic files, and medical photos—on local infrastructure, normalizing terminology and units to **LOINC codes** and **UCUM units** for longitudinal trend tracking.
- **Medical AI Evaluation Benchmarks:** Hosts open benchmarks under a unified scoring discipline:
  - **`ESL-Bench`:** Longitudinal reasoning across multi-source synthetic health records.
  - **`MedHall-Bench`:** Field-level hallucination testing in clinical outputs.
  - **`MedHarm-Bench`:** Red-team safety and compliance evaluations for health assistants.
- **MCP Agent Integration:** Exposes Model Context Protocol (MCP) endpoints so AI agents can query standardized local health records safely.

---

## 2. Relevance to `doctor_scribe`

| Mirobody Capability | How It Fits `doctor_scribe` |
| :--- | :--- |
| **`MedHall-Bench` / `MedHarm-Bench`** | Strong external benchmark suite to stress-test our `EvidenceLedger`, `DraftEvaluator`, and `ClinicalAmbiguityJudgeMetric` / `OmissionCheckJudgeMetric` against field-level hallucinations and safety edge cases. |
| **`ESL-Bench` (Longitudinal)** | Useful benchmark for testing our **Patients → Ask About This Patient** multi-visit reasoning (`approved_visits`). |
| **LOINC/UCUM + MCP Ingestion** | Relevant for **Phase 2 Lab Report / Image OCR** (`+ Add Context → Image / Lab report`) to normalize lab values across visits via `MCPToolAdapter`. |
| **Out of Scope** | Does **not** handle Indian Hinglish/Hindi OPD speech, Indian drug brand-to-salt lookup (`indian_medicine_data.csv`), or Rule 65 dispensing math. |
