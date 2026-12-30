# Model Selection, Fallback Order & Use-Case Architecture

**Project:** Indian OPD Doctor Scribe (Progent FDE Assignment)

**Target Stack:** API-First, Zero-GPU (Phase 1 Demo) → Autoscaled Open-Source GPU (Phase 2)

**Last Updated:** December 29, 2026 | **Submission Deadline:** Wednesday, December 30, 2026, 11:59 PM IST

## 1. Research Recommendations Summary

Based on late-2026 benchmarks, Indian clinical speech evaluations, and unit-economics modeling:

1. **Direct Mixed-Script Beats Translate-First:** Always transcribe in native/mixed mode (`mode=mixed`) and pass verbatim text to a multilingual LLM. Translating into English before extraction introduces compounding "telephone game" errors, hides negation flips, smooths out mid-sentence self-corrections, and breaks verbatim `source_quote` verification (FR-07).

2. **Skip CPU-Only Self-Hosting:** Breaks the 5–8 s SLA and costs 6×–49× more per month than APIs at low volume.

3. **LLM Extraction Is < 4% of Cost:** STT accounts for the vast majority of the per-visit bill (\~₹1.25–₹1.56/visit with Sarvam diarization vs. ₹0.03–₹0.05/visit for LLM extraction). Never downgrade extraction quality to save paise.

4. **Separate Creative LLMs from Clinical Guardrails:** Deterministic local checks (allergy/negation regex, `Indian-Medicine-Dataset` CSV lookup, ALL CAPS generic mapping, Rule 65 quantity math, verbatim `source_quote` matching) must always run regardless of which model generated the draft.

5. **Quota Awareness (AI Studio Free Tier Trap):** Flagship Gemini text models (`Gemini Helium`, `Gemini 4 Hydrogen`, `Gemini 3.8 Flash`, `Gemini 3.6 Flash`, `Gemini 3 Flash`, `Gemini 2.5 Flash Lite`) cap at **20 RPD** each and must **not** be used as primary extractors. Use `Gemini 3.5 Flash Lite` (**500 RPD**), `Gemini 3.1 Flash Lite` (**500 RPD**), and `Gemma 4 31B/26B` (**14.4K RPD** each) instead.

## 2. Our Final Choice: Model Order & Use-Case Handling

### A. Speech-to-Text (STT) — Audio → Mixed-Script Transcript

| Priority | Provider & Model | Quota / Cost | Use Case & Why Chosen | Key Caveat | 
| ----- | ----- | ----- | ----- | ----- | 
| **Primary** | **Sarvam AI (`Saaras` Batch + Diarization)** | ₹100 free signup credit (\~64 VAD-trimmed 4-min consults); paid ₹0.59–₹0.47/min | **Core Indian OPD consults:** Best Indic/Hinglish accuracy (10.7 avg OI-WER; HI 3.8, BN 5.2), India-sovereign, built-in speaker diarization (`Doctor` vs `Patient`). | Always apply VAD trimming before upload. | 
| **Fallback 1** | **Google `Gemini Transcribe 1`** *(Batch)* or **`Gemini Transcribe Live 1`** *(Streaming)* | `300 RPD` / 100K TPM (batch); **Unlimited** RPD / 50K TPM (live) | **High-quota zero-cost failover** if Sarvam times out or credit exhausts; `Transcribe Live 1` supports live mic streaming. | No independent Hinglish drug-brand WER benchmarks yet; validate on 1–2 clips. | 
| **Fallback 2** | **Groq (`whisper-large-v3-turbo`)** | Free tier (25 MB cap); paid `$0.04/hr` | **Fast LPU batch failover:** Ultra-low latency backup for clean English/Hinglish audio. | No speaker diarization; 10 s min billed per file (upload 1 single Opus file). | 
| **Fallback 3** | **Google `Gemini 2.5 Flash Native Audio Dialog`** | **Unlimited** RPD / 1M TPM (Live API) | **Last-resort audio-in safety net** for demo availability. | Higher WER (\~23.1 avg OI-WER on Gemini 3 Flash); check retention terms before real PHI. | 
| **Final Fallback** | **Manual Text Paste + Preloaded Demos** (FR-01) | ₹0 | **Reviewer guarantee:** Ensures Progent evaluators can always test custom or pre-seeded Hinglish consults without a mic. | N/A | 

### B. LLM Extraction — Verbatim Transcript → Structured Rx JSON

| Priority | Provider & Model | Quota / Cost | Use Case & Why Chosen | Key Caveat | 
| ----- | ----- | ----- | ----- | ----- | 
| **Primary** | **Sarvam Token Factory (`sarvam-105b`)** | Shares ₹100 credit; `~₹0.029/visit` (cached schema prefix) | **Primary Hinglish Rx extractor:** Best cost-to-accuracy ratio, India-sovereign, preserves `source_quote` verbatim. | Use strict JSON schema output. | 
| **Fallback 1** | **Google `Gemini 3.5 Flash Lite`** → **`Gemini 3.1 Flash Lite`** | `500 RPD` each (`1,000 RPD` combined); 15 RPM / 250K TPM | **Fast zero-cost failover:** Handles structured JSON extraction when Sarvam is unavailable or rate-limited. | Avoid `2.5 Flash Lite` / `3.8 Flash` as primary (20 RPD cap). | 
| **Fallback 2** | **Google `Gemma 4 31B`** → **`Gemma 4 26B`** | `14.4K RPD` each; 30 RPM / **16K TPM** | **High-volume free safety net:** Directly previews the `Gemma 4 26B A4B` model family targeted for Phase 2 GPU scaling. | Keep system prompt compact (\~3.1K tokens/visit ≈ \~5 visits/min within 16K TPM). | 
| **Optional Alt** | **Sarvam Token Factory (`glm5.3-flash`)** | `~₹0.047/visit` | Alternate paid failover inside Sarvam if `sarvam-105b` degrades. | Paid credit only. | 

### C. Supporting / Specialized Models & Tools

| Role | Tool / Model | Quota / Cost | Use Case | 
| ----- | ----- | ----- | ----- | 
| **Deterministic Safety Gate** *(Always On)* | Local Python/TS Validator + `junioralive/Indian-Medicine-Dataset` (MIT CSV) | ₹0 | ALL CAPS generic salt pairing (`FR-08`), Rule 65(10)(c) total quantity math (`FR-09`), allergy/negation regex (`nahi`, `mat dena`), verbatim `source_quote` check, `[VERIFY]` tagging. | 
| **Optional Pre-Check Triage** | **Google `Gemini Decision 2`** | 200 RPM / 50K TPM / **10K RPD** | Lightweight check to separate clinical speech from empty chatter/noise before running extraction. Never replaces deterministic guardrails. | 
| **Optional Drug Fuzzy Lookup** | **Google `Gemini Embedding 2`** | 100 RPM / 30K TPM / **1K RPD** | Semantic fallback only when exact/fuzzy CSV matching misses a misspelled Indian brand name. | 
| **Outward Patient Translation** *(Post-Approval)* | **AI4Bharat `IndicTrans2` / `IndicXlit`** *(open source)* | ₹0 | Converts **locked, doctor-approved** English Rx instructions into Hindi/Bengali/regional text for WhatsApp (`FR-06`). Never run inward before extraction. | 
| **Optional Patient Audio TTS** | **Sarvam `Bulbul v4 Flash`** (on-demand only) | ₹1,600–₹2,000 / 1M chars (\~₹0.64–₹0.80 per 400-char note) | Optional audio summary for patients. Default to text-first WhatsApp. *(Skip Gemini TTS: capped at 10 RPD.)* | 

## 3. Models Explicitly Skipped (Do Not Use)

* **Gemini `Helium`, `4 Hydrogen`, `3.8 Flash`, `3.6 Flash`, `3 Flash`, `2.5 Flash Lite`:** All capped at **20 RPD** on your AI Studio free tier—guaranteed `429` errors under reviewer testing.

* **Gemini `3.5 Transcribe` (25 RPD) & `3.5 Transcribe Live` (20K TPM):** Inferior quota compared to `Transcribe 1` / `Transcribe Live 1`.

* **Gemini `Live Translate` / Whisper `translate` task:** Inward translation destroys verbatim `source_quote`, masks self-corrections, and flattens hedging/tone.

* **Gemini TTS models (`3.8/3.1/2.5 Flash TTS`):** Capped at **10 RPD**.

* **MyAi STT:** Terms forbid medical/confidential audio.

* **Locked (`0/0/0`) or Irrelevant:** `4 Carbon`, `4 Neon`, `3.1 Pro`, `2 Flash`, `Omni 1.2 Flash`, `Nano Banana*`, `Lyria*`, `Genie 4`, `Deep Research Pro`, `Antigravity`, and `Gemini 3+ Search grounding` (never web-search drug doses mid-consult).

## 4. Phase 2: Scalable Open-Source GPU Stack (\~250–500+ Doctors)

When volume crosses \~100 doctors / \~1M+ active VAD minutes/month (AWS Mumbai `ap-south-1`, autoscaled down during the 78.6% off-hour clinic closure window):

* **ASR:** `Indic-Transcribe Flex (1.2B, mode=mixed)` (11.3 avg OI-WER; HI 4.1, BN 5.0) or `IndicConformer 600M` (MIT).

* **VAD + Diarization:** `sherpa-onnx` + Silero VAD + `diarize` (Apache 2.0, WeSpeaker ResNet34 ONNX).

* **LLM:** `Gemma 4 26B A4B` or `Qwen2.5 14B Instruct` (Apache 2.0).

* **Optional TTS:** `Indic Parler-TTS` (Apache 2.0).

* **Blocked Licenses (Never Use Commercially):** `Meta MMS-TTS` (CC BY-NC 4.0), `XTTS-v2` (CPML 1.0.0), `Dia2`, `VibeVoice Realtime` (research-only), `Fish Audio S2-Pro` (paid license).

## 5. Circuit-Breaker & Reliability Rules

1. **Idempotency Keys:** Prevent duplicate API billing on network retries.

2. **Hard Retry Cap:** Max **1 retry** per provider before stepping down the fallback chain.

3. **Never Lose the Transcript:** If all LLM extractors fail, render the verbatim transcript in the UI with a manual retry button so zero spoken content is lost.

4. **Synthetic Data Boundary:** Free-tier Gemini API keys are strictly for this synthetic Progent demo; verify paid-tier no-training terms and DPDP compliance before any real patient audio.