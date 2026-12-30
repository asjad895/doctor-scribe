# **Zero-GPU Architecture and Cost Strategy for the Indian OPD Doctor Scribe**

Do not build this product on an end-to-end **speech-to-speech (S2S)** model. Your PRD specifies a Next.js/FastAPI prototype that did not yet select specific speech or LLM engines, and its requirements tightly constrain the backend: parse mixed Hindi-English consultations and Indian drug shorthand, output a structured prescription table with verbatim `source_quote` grounding, flag uncertain doses \[VERIFY\], display generic salt names in ALL CAPS, auto-calculate Rule 65 dispensing quantities, and return an editable draft within 5–8 seconds. S2S collapses listening and speaking into an opaque audio stream, hurting transcript-level auditability, raising hallucination risk, and pushing a 4-minute interaction on a bundled platform like Sarvam Voice Agents to ₹14.00—roughly 6× to 9× the ₹1.56–₹2.39 per-visit cost of a decoupled STT-plus-LLM scribe pipeline (per [Dograh's Sarvam pricing breakdown](https://www.dograh.com/hub/blogs/sarvam-ai-pricing) and the cost model in Section 6). Build a cascaded pipeline instead: client-side silence trimming and Opus compression, diarized speech-to-text (STT), schema-constrained LLM extraction, a deterministic Indian drug and Rule 65 validator, and optional text-to-speech (TTS) reserved strictly for short, post-approval patient voice notes.

On zero-GPU open source, the empirical trade-off is blunt: genuinely free, commercially licensed open-source speech, diarization, and LLM components do exist, **but on commodity CPU-only cloud servers they cannot simultaneously satisfy your PRD's 5–8 second latency target and 12–15% Hinglish Word Error Rate (WER) target**. Worse, keeping a single always-on AWS Mumbai CPU VM running for a solo doctor costs roughly **₹11,700–₹12,187/month (\$125–\$130)**—about 6× more than Sarvam AI's India-sovereign diarized STT API (₹2,032/month with modeled silence trimming) and **49× more** than Groq's Whisper Large v3 Turbo plus Sarvam LLM stack (₹248/month, without diarization). Self-hosting becomes cheaper than APIs only when you move to **autoscaled GPUs** at hospital-network scale (roughly 500 doctors / \~1 million+ active audio minutes per month, based on [Simplismart's vendor GPU benchmarks](https://simplismart.ai/blog/voice-ai-models-indian-languages)).

Given your December 30, 2026, 11:59 PM IST submission deadline, take a **two-track path**. Ship your hosted prototype with **zero out-of-pocket cost** using **Sarvam AI's ₹100 free signup credit** (\~64 VAD-trimmed, diarized 4-minute test consults pre-GST), automatic fallback to Groq/Gemini free tiers and pre-seeded Hinglish cases, and a **100% free MIT-licensed [Indian-Medicine-Dataset](https://github.com/junioralive/Indian-Medicine-Dataset) CSV** for deterministic ALL CAPS generic lookups and Rule 65 math. For real clinical scale, progress from per-minute APIs (1–100 doctors) to an autoscaled **AWS Mumbai (`ap-south-1`) GPU cluster** running Bodhan AI/AI4Bharat's [**Indic-Transcribe Flex (1.2B)**](https://indicstack.ai/models/bodhan-ai/indic-transcribe-flex) ahead of India's **May 13, 2027** full [DPDP Rules](https://dpdpactindia.in/dpdp-rules/) compliance deadline.

# **1\. Pipeline Architecture: Cascaded vs. Native Audio LLM vs. Speech-to-Speech**

Selecting between STT+LLM, native multimodal audio-in/text-out models, and end-to-end S2S starts with separating the two jobs. During the consultation, an ambient OPD scribe never chats with the doctor or patient; it listens silently, drafts the structured record, and waits for a fast, ≤3-click human sign-off. The **conversational explanation** piece belongs strictly **after** approval—converting the locked doctor\_approved: true JSON note into a readable WhatsApp summary (FR-06) or an optional patient-facing voice note.

| Architecture Paradigm | How It Processes a 4-Min OPD Visit | source\_quote & FR-07 Side-by-Side Audit | Hallucination & \[VERIFY\] Control | Typical Latency & Cost Profile | Verdict for OPD Scribe |
| :---- | :---- | :---- | :---- | :---- | :---- |
| **Cascaded Pipeline** (VAD → STT \+ Diarization → LLM JSON → Deterministic Validator → Optional TTS) | Decouples acoustic transcript from structured clinical extraction and deterministic Rx rules | Native: Verbatim transcript stays anchored beside every extracted Rx cell | Strongest: Programmatic substring checks, allergy regex, and catalog lookup block ungrounded guesses | Seconds on API/GPU; tens of seconds to minutes on CPU. ₹0.19–₹1.56/visit (VAD, no TTS) | **Recommended core architecture** |
| **Native Multimodal Audio LLM** (Audio-in → JSON text-out, e.g., Gemini Flash Audio) | Feeds compressed audio directly to one model that outputs structured Rx JSON | Weak unless dual-pass: Model can paraphrase or fabricate source\_quote without an independent transcript | Moderate: Hard to isolate acoustic mishearing from reasoning errors; Gemini 3 Flash scored 23.1 avg OI-WER vs. 8.7 for dedicated Indic ASR (publisher benchmark) | Single API call; e.g., Gemini 2.5 Flash Native Audio \$0.50/\$2.00 per 1M tokens | Secondary verifier or prototype fallback, not sole primary engine |
| **End-to-End Speech-to-Speech (S2S)** (e.g., OpenAI Realtime / Sarvam Voice Agents) | Bidirectional streaming audio-in and synthesized audio-out for live dialogue | Poor: Designed for turn-taking conversation, not clinical audit logs or Rx tables | Weakest for Rx: Unconstrained generative voice output adds drift and retry exposure | Low turn latency, but ₹14.00 for a 4-min Sarvam Voice Agent call (incl. platform & TTS, 60 s pulses) or \$10–\$32/1M audio input on OpenAI Realtime | Reject for scribe. Consider only for optional post-visit patient Q\&A |

## **Six Pipeline Stages**

| Stage | Implementation & Tooling | Audio / Token Constraints | PRD Alignment | Failure Modes & Mitigations |
| :---- | :---- | :---- | :---- | :---- |
| **1\. Client Capture** | Browser MediaRecorder / Web Audio API | Encode mono Opus at 24 kbps (720 KB for 4 min vs. 7.68 MB raw 16 kHz 16-bit PCM WAV) | FR-01, Chrome/Edge/Safari NFR | Mic denial, clinic fan noise, slow 4G uploads |
| **2\. VAD & Trimming** | Silero VAD (WASM client-side or backend) | Strip modeled \~35% pauses/silence; concatenate speech into one file so batch APIs avoid per-chunk minimums | Latency NFR, cost control | Aggressive thresholds clipping soft symptom words |
| **3\. Diarized STT** | Indic-aware ASR \+ 2-speaker labeling | Request mixed-script output (native words \+ Latin medical terms/numerals) where supported | FR-02, FR-07, KPI ≤12–15% WER | Brand-name mangling, overlapping speakers |
| **4\. Structured Extraction** | Constrained JSON LLM (cached prompt prefix) | Enforce schema syntax, deterministic decoding, explicit null when uncertain | FR-02, FR-03, JSON contract | Negation flips ("no allergy" → allergic), self-corrections |
| **5\. Deterministic Validator** | Python/TS rules \+ MIT drug CSV \+ fuzzy match | Never let the LLM invent generic salts or multiply doses; verify source\_quote verbatim | FR-04, FR-08, FR-09, 0 unflagged hallucinations | Stale drug catalogs, unmapped combination brands |
| **6\. Optional Patient Output** | Locked Rx → WhatsApp text \+ on-demand TTS | Pre-cache stock phrases; cap dynamic TTS notes at 300–400 chars | FR-06 (WhatsApp export) | Verbose TTS bill spikes; advice sent before approval |

# **2\. Zero-GPU Open-Source Audio Stack: ASR, Diarization, Noise, and Tone**

## **2.1 Speech-to-Text (ASR) Engines: Benchmarks vs. CPU Reality**

Two MIT-licensed engines dominate local Whisper inference. On **13 minutes of audio** running Whisper `small` (244M params; 466 MiB GGML, \~852 MB RAM) across 8 threads of an Intel Core i7-12700K, whisper.cpp completed fp32 in **2m 05s** (\~6.2× RT) and **1m 45s** (\~7.4× RT) with Intel OpenVINO; `faster-whisper` (CTranslate2) ran `fp32` in **2m 37s** (\~5.0× RT, 2,257 MB RAM) and 1m 42s (\~7.6× RT) with `int8` quantization. For any windowed or streaming pipeline, **set `condition_on_previous_text=False`** to prevent hallucination drift.

| Model / Framework | License | Parameters & VRAM/RAM Footprint | CPU RTF (x86\_64, 4–8 vCPU) | Indic / Hinglish Capability | Medical Shorthand Handling | Scribe Suitability Verdict |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| **whisper.cpp** (OpenAI Whisper small / medium / large-v3) | MIT | small: 244M (\~0.9 GB RAM)medium: 769M (\~1.5–2.5 GB)large-v3: 1550M (\~3–4 GB) | small: \~0.13–0.16 (6–7.5x RT)medium: \~0.35–0.50 (2–3x RT)large-v3: \~0.70–1.20 (0.8–1.4x RT) | Moderate on Hindi; weak on mixed Hinglish code-switching | Devanagari phonetics mangles English drug brands (e.g., Augmentin) | small is usable on CPU for non-realtime; large-v3 violates the 5–8 s budget on CPU |
| **faster-whisper** (CTranslate2 int8 / fp32) | MIT | small: \~2.2 GB RAM (int8 \~1 GB)large-v3-turbo: 809M (\~2 GB int8) | small int8: \~0.13–0.18 (5.5–7.6x RT)turbo int8: \~0.25–0.40 (2.5–4x RT)large-v3 int8: \~0.60–0.90 | Similar to whisper.cpp; fast batching with CTranslate2 | Requires strict temperature=0 and medical prompt prefix to avoid looping | Best local Whisper runtime for CPU, but still strains latency on large models |
| **IndicWhisper Hindi** (AI4Bharat) | MIT | \~244M–300M (Whisper-based fine-tune) | \~0.15–0.25 on 8-vCPU CPU | High pure Hindi accuracy; lower WER on formal regional speech | Drops Latin script brand names unless forced via post-transliteration | Strong for regional OPDs; requires an external transliterator for Rx brands |
| **IndicConformer 600M** (AI4Bharat NeMo / ONNX) | MIT | 600M (\~1.2 GB in int8 ONNX) | \~0.20–0.40 on 8-vCPU AVX-512 | Trained on thousands of Indian language hours; good phonetics | Output is Devanagari-centric; drug names appear phonetically | Excellent open baseline; requires English entity mapping for Latin script |
| **Indic-Transcribe Core / Flex** (Bodhan AI / AI4Bharat) | Open model weights | 1.2B (\~2.5–3.5 GB int8) | \~0.40–0.80 on 8-vCPU (near real-time on CPU, requires GPU for 5 s SLA) | SOTA Indic benchmark (8.7 OI-WER avg); Flex outputs Latin script/mixed | Natively transcribes mixed Hindi-English clinical and technical terms | **Gold standard open model for Indian clinic speech**; deploy on GPU for production |
| **Moonshine / SenseVoice / Vosk** | Permissive (Apache 2.0) | Moonshine: 27M–100MSenseVoice: SmallVosk: 50M–100M | Very fast: 0.02–0.08 (\<1 s processing on CPU) | SenseVoice has strong Cantonese/Mandarin/English; poor Hinglish code-switching | Severely mangles Indian brand names; hallucination or deletion on accents | Useful for ultra-low-power VAD or simple keywords, but not for full Rx extraction |

### **Voice of India OI-WER Benchmark**

As reported by [Bodhan AI / AI4Bharat](https://huggingface.co/bodhan-ai/indic-transcribe-core):

| Model / Engine | License / Access | Overall Avg OI-WER (%) | Hindi (HI) | Bengali (BN) | Tamil (TA) | Marathi (MR) | Kannada (KN) | Urdu (UR) |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| **Indic-Transcribe-core** | Open (1.2B) | **8.7** | 3.5 | 4.3 | 9.0 | 5.7 | 7.4 | 5.0 |
| **Saaras V3** | Sarvam AI API | **10.7** | 3.8 | 5.2 | 9.1 | 6.5 | 8.8 | 7.5 |
| **Indic-Transcribe-flex** | Open (1.2B, mixed/roman) | **11.3** | 4.1 | 5.0 | 10.8 | 6.6 | 9.7 | 5.6 |
| **IndicConformer** | Open (600M) | **17.8** | 6.5 | 9.5 | 16.2 | 11.6 | 16.3 | 8.0 |
| **Gemini 3 Pro** | Proprietary API | **21.1** | 9.3 | 10.3 | 15.5 | 14.0 | 20.1 | 10.6 |
| **Gemini 3 Flash** | Proprietary API | **23.1** | 7.1 | 11.1 | 17.3 | 14.2 | 18.5 | 11.0 |
| **Gemma E4B** | Open Weights | **36.1** | 9.1 | 19.6 | 37.9 | 24.4 | 31.0 | 14.2 |
| **OmniASR LLM 7B / CTC 7B** | Open / Meta | **44.5 / 62.5** | 9.6 / 20.7 | 20.9 / 43.5 | 40.6 / 58.3 | 24.5 / 33.6 | 35.0 / 50.0 | 14.8 / 89.3 |

## **2.2 Dual-Speaker Diarization, Noise Suppression, and Paralinguistic Tone**

Local speaker diarization on CPU is viable via `[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)`, which integrates Silero VAD and an ONNX-quantized speaker embedding extractor (such as WeSpeaker ResNet34), as well as the Apache 2.0 `diarize` library. Both bypass the restrictive non-commercial pyannote 3.1 gate and can separate doctor and patient speech turns without GPU acceleration. However, neither framework resolves overlapping speech; in busy OPD consultations where patients speak over clinical instructions, acoustic clustering degrades.

Real-time noise suppression can be managed on CPU via RNNoise or DeepFilterNet (Rust/Python ONNX), stripping ceiling fan hum and reception clatter before the ASR stage. Standalone CPU Speech Emotion Recognition (SER) models add unnecessary compute latency for v1; paralinguistic tone cues (such as pain expressions, anxiety, or urgency) should instead be captured lexically and contextually inside the downstream LLM schema extraction.

# **3\. Zero-GPU Open-Source LLM Extraction, Deterministic Rx Safety, and TTS**

## **3.1 Compact CPU LLMs and Structured JSON Extraction**

Running local LLM extraction on commodity CPU instances (e.g., via `llama.cpp` or Ollama) with 4-bit quantized 3B models (`Llama 3.2 3B Instruct`, `Qwen2.5 3B Instruct`) introduces heavy latency penalties. A typical clinical prompt with schema, in-context medical examples, and a 4-minute OPD transcript runs approximately 2,500–3,100 tokens. On a 4-vCPU or 8-vCPU instance, prefill and decoding exceed 15–35 seconds, immediately violating the PRD's 5–8 second draft budget. Furthermore, compact models are prone to negation flips (e.g., parsing "no history of allergy to penicillin" as an active penicillin allergy) when processing noisy conversational transcripts. Schema enforcement via GBNF grammars guarantees valid JSON syntax, but cannot prevent semantic hallucinations without a dedicated deterministic validation layer.

## **3.2 The Deterministic Safety Layer**

To guarantee clinical safety and strict regulatory compliance on a zero-GPU stack, delegate dosage math, brand composition lookups, and legal requirements to a Python/TypeScript validation pipeline backed by open-source medical datasets:

* **`[junioralive/Indian-Medicine-Dataset](https://github.com/junioralive/Indian-Medicine-Dataset)`**: 100% free MIT-licensed CSV/JSON database mapping over 200,000+ Indian commercial brands directly to active chemical compositions (generic salts), standard strengths, manufacturer details, and packaging configurations.  
* **`[prasanna4567/Generic_Medicine](https://github.com/prasanna4567/Generic_Medicine)`**: Open dataset mapping Indian commercial branded formulations to Pradhan Mantri Bhartiya Janaushadhi Pariyojana (PMBJP) generic alternatives.  
* **`[FreedomIntelligence/HiMed](https://github.com/FreedomIntelligence/HiMed)`**: Open medical dataset supporting clinical term cross-validation in Indian linguistic contexts.

### **The Six Deterministic Pipeline Checks**

1. **Fuzzy Brand Resolution**: Match raw transcribed drug tokens against the `Indian-Medicine-Dataset` using RapidFuzz/Levenshtein matching (threshold ≥85%). Unrecognized tokens are flagged with `[VERIFY]` rather than guessed.  
2. **ALL CAPS Generic Formulations (FR-08 & IMC 2002\)**: Strip any LLM-generated salt names and replace them deterministically with the verified generic salt composition string from the database, rendered in complete uppercase (e.g., "Augmentin 625" yields "AMOXICILLIN 500 MG \+ CLAVULANIC ACID 125 MG").  
3. **Strength and Unit Isolation**: Extract numeric dosages and units (mg, ml, mcg, IU) from the brand master record to prevent hallucinated strengths in combination formulations.  
4. **Rule 65(10)(c) Dispensing Quantity Calculation (FR-09)**: Calculate total dispensing quantities via deterministic math: parse frequency ("1-0-1" \= 2/day; "TDS" \= 3/day; "QID" \= 4/day; "SOS" \= 1 base) multiplied by duration in days. Flag fractional strip rules or non-divisible blister counts.  
5. **Verbatim `source_quote` Verification**: Perform an exact substring check confirming that the string provided in the extracted `source_quote` field exists verbatim in the raw transcript. If absent, set `ungrounded: true` and add the `[VERIFY]` marker.  
6. **Negation Sweep**: Run deterministic regex sweeps over symptoms and drug allergies (e.g., matching patterns like `(?:no|denies|not|never|without)\s+(?:history of\s+)?([A-Za-z]+(?:\s+[A-Za-z]+){0,2})\b`) to intercept negation inversion errors before doctor presentation.

For post-approval translation of discharge instructions and patient handouts into regional vernaculars, integrate AI4Bharat's open models: `[IndicXlit](https://models.ai4bharat.org/)` for phonetic transliteration, and IndicTrans2 / \[Indic-Translate\](https\://ai4bharat.iitm.ac.in/blog/bodhan-mt/) for clinical translation into 22 Indian scheduled languages.

## **3.3 Open-Source CPU TTS vs. Paid Indic TTS**

| Engine / Service | License / Tier | Pricing / Cost (INR) | CPU Latency / RTF | Supported Indian Languages | Naturalness & Clinical Suitability |
| :---- | :---- | :---- | :---- | :---- | :---- |
| **Kokoro-82M** | Apache 2.0 | Free / Self-hosted | \~0.15–0.30 RTF on 4-vCPU (Fast) | English & Hindi preview; limited Indic | High English clarity; regional Indian languages lack native prosody |
| **Indic Parler-TTS** | MIT / Open Weights | Free / Self-hosted | \~0.60–1.20 RTF on 8-vCPU | 22 Indian languages (AI4Bharat) | Native accent control; excellent for post-approval regional instructions |
| **IndicF5 / Indic-Speak** | Open Weights | Free / Self-hosted | Heavy on CPU (requires GPU for RT) | Multiple Indic vernaculars | Good expressive tone; too slow on CPU for conversational SLAs |
| **Indic-TTS** | MIT (IIT Madras) | Free / Self-hosted | Fast on CPU (HMM/FastSpeech) | 13+ Indian languages | Slightly robotic/synthesized; functional for short dosage directions |
| **Piper TTS** | MIT | Free / Self-hosted | Ultra-fast (\<0.10 RTF on CPU) | English; limited community Indic | Low memory footprint; suitable for embedded English patient notes |
| **Veena** | Open Weights | Free / Self-hosted | Moderate on CPU | Hindi & English | Good conversational tone; active community development |
| **Meta MMS-TTS** | CC-BY-NC 4.0 | Non-commercial only | Fast on CPU | 1,000+ languages including all Indic | **Blocked by license** for commercial production OPD deployment |
| **XTTS-v2** | Coqui Public Model (NC) | Non-commercial only | \~1.5–3.0 RTF on CPU | Hindi, English, and others | **Blocked by license**; high CPU overhead |
| **Google WaveNet / AWS Polly** | Hosted Commercial | \~\$4.00 per 1M characters (\~₹374) | Low (cloud API roundtrip \~300 ms) | Hindi, Indian English, select Indic | Standard commercial enterprise quality; reliable uptime |
| **Azure Neural TTS** | Hosted Commercial | \~\$14.11 per 1M characters (\~₹1,320) | Low (cloud API roundtrip \~300 ms) | Extensive Indian regional coverage | High naturalness; wide dialectal selection |
| **Sarvam Bulbul v3** | Hosted Commercial | ₹3,000 per 1M characters (PayG) | Low (cloud API roundtrip \~250 ms) | 11+ Indian languages | Highly natural conversational Indian cadence and regional phrasing |
| **Sarvam Bulbul v4 Flash** | Hosted Commercial | ₹1,600–₹2,000 per 1M characters | Sub-200 ms streaming API | 11+ Indian languages | Optimized for low-cost, real-time voice notes and summaries |
| **ElevenLabs Turbo / v4** | Hosted Commercial | \$40.00–\$80.00 per 1M chars (\~₹3,740–₹7,480) | Low streaming latency | Global multilingual with Hindi | Highest synthetic naturalness; economically prohibitive for OPD scribe |

# **4\. Hosted APIs, Sovereign Platforms, and Free Tiers (Late 2026 Landscape)**

| Provider & Model | Pricing Structure | Diarization & Audio Minimums | Hinglish / Indic Support | DPDP Compliance & Sovereignty | PRD Latency Budget Alignment | Scribe Recommendation |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| **Sarvam AI Saaras v3** | Batch: ₹0.375/minDiarization add-on: ₹0.15/min (Total ₹0.525/min) \[per [pricing](https://docs.sarvam.ai/api/getting-started/pricing)\] | Diarization supported natively; 1-second pulse | SOTA Hinglish and mixed-script Indic; lowest OI-WER | Fully Indian sovereign; local Mumbai data centers | Batch API returns in \~2–4 seconds for 4-minute consult | **Primary choice for Indian production & prototype** |
| **Bhashini API** | Free for approved government/social pilots | Research/Govt only; standard batch | Broad Indic coverage; inconsistent Hinglish code-mixing | Sovereign government infrastructure | Variable queue latency (unreliable for commercial 8-second SLA) | Unsuitable for private commercial OPD scribe |
| **Groq Whisper Large v3 / Turbo** | Turbo: \$0.04/hr (\~₹0.062/min)v3: \$0.111/hr (\~₹0.173/min) \[per [pricing](https://www.developersdigest.tech/models/speech/groq)\] | No native diarization; per-second billing; generous free tier | Good on clean English/Hindi; struggles with mixed medical script | US-hosted cloud; cross-border data transfer review required | Ultra-fast LPUs (\<1.5 seconds for 4-minute audio) | **Best secondary zero-cost fallback engine** |
| **Together AI Whisper Large v3** | \~\$0.0024/min (\~₹0.22/min) | No native diarization; raw audio | Standard Whisper Large v3 baseline | US-hosted | Fast cloud GPU inference (\~2–3 s) | Usable fallback; lacks native speaker separation |
| **AssemblyAI Universal-2 / 3.5 Pro** | \~\$0.015–\$0.022/min (\~₹1.40–₹2.06/min) | Native speaker diarization included | Good international multilingual; weaker on colloquial Hinglish | US/EU enterprise hosting | Batch processing: \~8–12 seconds | High cost per visit; inferior Indic code-mixing vs. Sarvam |
| **Deepgram Nova-3 / Flux** | \~\$0.0043–\$0.0052/min (\~₹0.40–₹0.49/min) | Native diarization add-on (\~\$0.0020/min) | Solid English/Hindi; misses local Indian drug compositions | US/Global endpoints | Fast streaming and pre-recorded API | Strong general choice, but requires custom medical vocabulary |
| **OpenAI gpt-4o-transcribe / Realtime** | Whisper API: \$0.006/min (\~₹0.56/min)Realtime: \$10.00–\$32.00 / 1M audio tokens | Realtime handles dialogue; standard API lacks diarization | Strong multilingual comprehension; English script output | US endpoints (Microsoft/OpenAI privacy terms) | Standard API: \~3–5 s; Realtime: Sub-second conversational | Prohibitive costs on Realtime; standard API lacks diarization |
| **Google Gemini API** | 2.5 Flash Native Audio: \$0.50/\$2.00 per 1M tokens; free tier rate-limited | Multimodal audio-in; self-contained turn detection | Moderate Indic OI-WER (23.1% on Flash); high reasoning | Global Google Cloud infrastructure | Sub-4 seconds for direct audio extraction | Excellent backup for prototype structured JSON generation |
| **Mistral Voxtral / Soniox / Orchard** | Commercial tier pricing | Varies by provider | Primarily European/East Asian focus | EU/US hosting | Variable | Excluded due to weak Hinglish medical vocabulary |
| **MyAi** | Proprietary | Restrictive Terms of Service | Untested on Indian clinical shorthand | Commercial proprietary | N/A | **Explicitly forbids medical audio processing** |

## **Hosted LLM Extraction Pricing**

Sarvam Token Factory (INR per 1M tokens, excluding GST, standard prompt caching applied where available):

| Model Name | Input Price (₹/1M tokens) | Cached Input Price (₹/1M tokens) | Output Price (₹/1M tokens) | Est. Cost per OPD Visit (2,500 In / 300 Out) | Scribe Evaluation |
| :---- | :---- | :---- | :---- | :---- | :---- |
| **`sarvam-105b`** | ₹10.00 | ₹0.25 | ₹25.00 | **₹0.029** | Highly accurate clinical reasoning; native Indic; exceptionally low cost |
| **`glm5.3-flash`** | ₹13.50 | ₹2.50 | ₹45.00 | **₹0.047** | Fast extraction; excellent structured JSON compliance |
| **`deepseekv4.1-flash-1017` (std)** | ₹14.00 | ₹0.25 | ₹55.00 | **₹0.050** | High benchmark performance; reliable schema following |
| **`gemma4` (31B)** | ₹35.00 | ₹10.00 | ₹90.00 | **₹0.111** | Open weights baseline running on sovereign cloud |
| **`qwen38-27b`** | ₹18.00 | ₹5.00 | ₹230.00 | **₹0.149** | Exceptional linguistic comprehension; higher output token cost |
| **`glm5.3`** | ₹126.00 | ₹20.00 | ₹390.00 | **₹0.417** | Frontier model; overkill for straightforward schema mapping |

# **5\. Licensing Traps, Privacy, and DPDP Compliance**

Deploying clinical scribes in Indian healthcare facilities requires strict adherence to software licensing boundaries and the statutory mandates of the **Digital Personal Data Protection (DPDP) Act, 2023** and [**DPDP Rules, 2025**](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa).

## **Open-Source License Gate Matrix**

| Model / Library | Primary License | Commercial Scribe Use Allowed? | Critical Restriction or Legal Trap |
| :---- | :---- | :---- | :---- |
| **`whisper.cpp` / `faster-whisper`** | MIT | **Yes** | Fully permissive; unrestricted commercial deployment. |
| **`sherpa-onnx`** | Apache 2.0 | **Yes** | Permissive; requires standard patent/copyright notice retention. |
| **`diarize` (WeSpeaker ONNX)** | Apache 2.0 | **Yes** | Fully permissive standalone dual-speaker diarization on CPU. |
| **`pyannote.audio` 3.1+** | Non-commercial / Gated | **No (Commercial Trap)** | Requires purchase of a commercial Hugging Face license; free tier strictly prohibits commercial production. |
| **`Meta MMS-TTS`** | CC-BY-NC 4.0 | **No (Blocked)** | Non-commercial condition explicitly prevents deployment in fee-charging healthcare apps. |
| **`XTTS-v2`** | Coqui Public Model License | **No (Blocked)** | Strictly non-commercial; commercial licensing unavailable following corporate dissolution. |
| **`IndicConformer` / `IndicWhisper`** | MIT (AI4Bharat) | **Yes** | Permissive academic and commercial use permitted with attribution. |
| **`Indic-Transcribe` (Core/Flex)** | Open Model License | **Yes** | Permissive commercial weights released by Bodhan AI. |
| **`Indian-Medicine-Dataset`** | MIT | **Yes** | Unrestricted integration for drug brand to generic salt mapping. |
| **`Llama 3.2` Series** | Llama 3.2 Community License | **Yes** | Permissive unless monthly active users exceed 700 million; complies with commercial clinical scaling. |

## **DPDP Act and DPDP Rules Statutory Compliance Timeline**

* **November 13, 2025**: Gazette notification of DPDP Rules, 2025; operational establishment of the Data Protection Board of India (DPBI).  
* **November 13, 2026**: Registration and technical inter-operability framework for Consent Managers live.  
* **May 13, 2027**: Full statutory enforcement across all Data Fiduciaries; penalties up to **₹250 crore** per violation.

### **Mandatory Architectural Controls for the Scribe Engine**

* **Rule 3 & Section 5 (Notice & Multilingual Consent)**: Ambient listening must not initialize until the patient provides affirmative consent. Consent notices must be available in English and any of the 22 languages specified in the Eighth Schedule to the Constitution. The UI must present a clear, physical visual indicator (e.g., pulsing recording badge) when audio capture is active.  
* **Section 7(d) (Medical Emergency Exemption)**: Medical records processed for emergency medical response, life-threatening conditions, or epidemic management do not require prior consent notices, but must be logged with emergency audit tags.  
* **Section 9 (Processing Children's Health Data)**: OPD visits involving minors (\<18 years) require verifiable parental consent before audio recording starts. No behavioral tracking, profiling, or targeted advertisements may be attached to pediatric consultation streams.  
* **Rule 7 (Mandatory 72-Hour Data Breach Notification)**: In the event of an audio leakage, transcript exfiltration, or database compromise, the Data Fiduciary must notify the Data Protection Board of India (DPBI) and all impacted patients within 72 hours of awareness.  
* **Rule 8 (Data Minimization and Automated Erasure)**: Retaining raw identifiable audio indefinitely violates DPDP data minimization principles. The pipeline must automatically erase the raw Opus audio stream within 24 hours of successful doctor sign-off (`doctor_approved: true`). Retain only the structured, de-identified clinical JSON record and verified transcript excerpts.  
* **Rule 15 (Cross-Border Data Transfers)**: While the DPDP Act permits cross-border data flows to non-blacklisted jurisdictions, transmitting identifiable patient voice data to third-party US cloud servers (e.g., standard OpenAI or Groq endpoints) without explicit, informed patient consent exposes the clinic to liability. Deploying on sovereign Indian infrastructure (e.g., Sarvam AI endpoints or AWS Mumbai `ap-south-1`) guarantees complete jurisdiction within Indian territory.

# **6\. Unit Economics and Scaling Model (1 vs. 10 vs. 500 Doctors)**

## **Base Operating Assumptions**

* **Exchange Rate**: Modeled at **₹93.52135 per USD** (December 28, 2026 snapshot).  
* **Clinical Volume**: 50 consultations per doctor per day; 26 operating clinic days per month \= **1,300 OPD visits per month per doctor**.  
* **Consultation Audio**: 4.0 minutes raw duration per consultation.  
* **Voice Activity Detection (VAD) Factor**: 0.65 keep ratio (modeled 35% silence/pauses stripped) \= **2.6 active audio minutes per consultation**.  
* **Token Metrics**: LLM clinical schema prompt uses 2,500 input tokens (including system prompt, few-shot examples, and transcript) and produces 300 output tokens.  
* **Total Audio Volumes**:  
  * **1 Doctor**: 1,300 visits/month \| 5,200 raw audio minutes \| 3,380 VAD-trimmed minutes \| 156 active clinic hours  
  * **10 Doctors**: 13,000 visits/month \| 52,000 raw audio minutes \| 33,800 VAD-trimmed minutes \| 1,560 active clinic hours  
  * **500 Doctors**: 650,000 visits/month \| 2,600,000 raw audio minutes \| 1,690,000 VAD-trimmed minutes \| 78,000 active clinic hours

## **Hosted API Pipelines: Per-Visit and Monthly Operating Cost**

| Architecture Configuration | Component Breakdown | Per-Visit Cost (INR) | 1 Doctor / Mo (1,300 visits) | 10 Doctors / Mo (13,000 visits) | 500 Doctors / Mo (650,000 visits) |
| :---- | :---- | :---- | :---- | :---- | :---- |
| **Pipeline 1: Groq Turbo \+ Sarvam 105B (VAD-trimmed)** | STT: 2.6 min @ \$0.04/hr (₹0.162)LLM: 2.5k in / 300 out (₹0.029) | **₹0.191** | **₹248** | **₹2,483** | **₹1,24,150** |
| **Pipeline 2: Groq Turbo \+ Sarvam 105B (Raw Audio)** | STT: 4.0 min @ \$0.04/hr (₹0.249)LLM: 2.5k in / 300 out (₹0.029) | **₹0.278** | **₹361** | **₹3,614** | **₹1,80,700** |
| **Pipeline 3: AssemblyAI \+ Sarvam 105B (VAD-trimmed)** | STT: 2.6 min @ \$0.015/min (₹3.65)LLM: 2.5k in / 300 out (₹0.029) | **₹3.679** | **₹4,783** | **₹47,827** | **₹23,91,350** |
| **Pipeline 4: OpenAI Whisper \+ Sarvam 105B (VAD-trimmed)** | STT: 2.6 min @ \$0.006/min (₹1.46)LLM: 2.5k in / 300 out (₹0.029) | **₹1.489** | **₹1,936** | **₹1,9357** | **₹9,67,850** |
| **Pipeline 5: Sarvam Saaras Diarized \+ Sarvam 105B (VAD)** | STT: 2.6 min @ ₹0.525/min (₹1.365)LLM: 2.5k in / 300 out (₹0.029)GST: 18% (₹0.251) | **₹1.645** | **₹2,139** | **₹21,385** | **₹10,69,250** |
| **Pipeline 6: Sarvam Saaras Diarized \+ Sarvam 105B (Raw)** | STT: 4.0 min @ ₹0.525/min (₹2.100)LLM: 2.5k in / 300 out (₹0.029)GST: 18% (₹0.383) | **₹2.512** | **₹3,266** | **₹32,656** | **₹16,32,800** |
| **Pipeline 7: Sarvam Scribe \+ 400-char Bulbul v4 TTS (VAD)** | STT+LLM: ₹1.645TTS: 400 chars @ ₹1,600/1M (₹0.640)GST: 18% (₹0.115) | **₹2.400** | **₹3,120** | **₹31,200** | **₹15,60,000** |
| **Pipeline 8: Deepgram Nova-3 \+ Sarvam 105B (VAD-trimmed)** | STT: 2.6 min @ \$0.0063/min (₹1.53)LLM: 2.5k in / 300 out (₹0.029) | **₹1.559** | **₹2,027** | **₹20,267** | **₹10,13,350** |

## **Self-Hosted Infrastructure: CPU vs. GPU Cloud Servers (AWS Mumbai `ap-south-1`)**

| Deployment Profile | Compute Specifications | Effective Monthly Hardware Cost | 1 Doctor (Per-Visit) | 10 Doctors (Per-Visit) | 500 Doctors (Per-Visit) | Latency SLA Compliance |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| **Single Always-On CPU Instance** | AWS `c7i.xlarge` (4 vCPU, 8 GB RAM) On-Demand: \~\$0.174/hr | **₹12,187 / month** (\$130.31) | **₹9.37 / visit** (6x API cost) | **₹0.94 / visit** (Severe queuing) | Violates SLA (Requires 50+ VMs) | Fails (15–35 s processing exceeds 5–8 s SLA) |
| **Single Pre-emptible CPU Instance** | AWS `c7i.xlarge` Spot Instance: \~\$0.065/hr | **₹4,555 / month** (\$48.70) | **₹3.50 / visit** (2.2x API) | **₹0.35 / visit** (High queue risk) | Unstable for clinical production | Fails |
| **Production GPU Node (Autoscaled)** | AWS `g6.xlarge` (1x NVIDIA L4 24GB, 4 vCPU, 16 GB RAM): \~\$0.80/hr | **₹56,039 / month** (\$599.21) | Not economical for 1 doctor | **₹4.31 / visit** (Underutilized) | Scale across pool: **₹0.73 / visit** | Passes (\<2.5 s end-to-end turnaround) |
| **Hospital Network GPU Cluster** | 8x AWS `g6.xlarge` instances with Spot/Reserved blend | **₹3,36,234 / month** (\$3,595.27) | N/A | N/A | **₹0.52 / visit** (Cheaper than APIs) | Passes easily under peak concurrency |

## **Five Ranked Cost-Optimization Levers**

1. **Client-Side WASM VAD Trimming (35% Savings)**: Strip unvoiced consultation gaps before sending bytes over the wire. Trimming 1.4 minutes of dead time per consult drops 500-doctor Sarvam STT expenditure from ₹16,32,800 to ₹10,69,250—saving ₹5,63,550 monthly.  
2. **Prompt Prefix Caching (97.5% LLM Input Discount)**: Keep the system prompt, JSON response contract, few-shot examples, and dictionary guidelines static. On Sarvam Token Factory, cached inputs cost ₹0.25/1M vs. ₹10.00/1M standard input tokens.  
3. **Strict TTS Output Capping (300–400 Chars Max)**: Synthesize only essential medication schedules ("Take two tablets after dinner"). Never read out clinical history or diagnostic rationale.  
4. **Deterministic Local Rx Math (Zero LLM Tokens)**: Compute total pill dispensing quantities and map active generic salts via client/backend code and the `Indian-Medicine-Dataset` CSV.  
5. **Hybrid Smart Router**: Direct short, low-noise consultations to Groq Turbo when cross-border terms permit, and reserve diarized sovereign pipelines for complex multi-party consultations.

# **7\. Failure Boundaries and Three Concrete Recommended Stacks**

## **Five Architectural Boundaries Where Zero-GPU CPU Breaks Down**

1. **The Code-Switching ASR Wall**: Whisper `small`/`medium` models running on CPU output mangled phonetic approximations when doctors mix conversational Hindi with English drug names. Models capable of handling Hinglish without distortion (such as `Indic-Transcribe-flex` 1.2B) cannot meet the 5–8 second latency budget on commodity CPUs.  
2. **The Overlapping Dialogue Wall**: Real-world OPD consultations feature frequent simultaneous speech between the physician, patient, and family members. CPU-based ONNX diarization models fail to isolate overlapping acoustic tracks, causing missed medication instructions.  
3. **The CPU LLM Throughput Wall**: Prefilling a 3,100-token clinical prompt into a 3B quantized LLM on a 4-vCPU or 8-vCPU cloud VM requires 15 to 35 seconds, immediately violating the PRD's 5–8 second SLA.  
4. **The Always-On Single-Tenant Cost Inversion**: A cloud CPU VM provisioned 24/7 in AWS Mumbai costs roughly ₹12,187/month (\$130). Running that same solo doctor's audio through hosted APIs costs only ₹248 to ₹2,139/month.  
5. **The Clinical Negation and Shorthand Trap**: Small, CPU-efficient LLMs (\<3B parameters) routinely fail complex negation scenarios (such as "patient is not presenting with chest pain") and confuse shorthand instructions ("1-0-1 SOS") unless governed by rigid external validators.

## **Three Complete Recommended Architecture Stacks**

### **Stack A — Zero-Cost, Zero-GPU Hosted Prototype (Deadline: Dec 30, 2026, 11:59 PM IST)**

```
[Browser Client: MediaRecorder + Web Audio Opus @ 24 kbps]
                           │
                           ▼
          [Client-Side Silero VAD (WASM)] ──(Strikes 35% silence)
                           │
                           ▼
            [FastAPI Backend / Next.js API]
                           │
             ┌─────────────┴─────────────┐
             ▼                           ▼
[Sarvam AI Saaras STT API]     [Groq Whisper Turbo API]
(Primary via ₹100 Free Credit)  (Automatic Fallback / Free Tier)
             │                           │
             └─────────────┬─────────────┘
                           ▼
         [Sarvam Token Factory: sarvam-105b]
     (Schema-constrained JSON, cached prefix)
                           │
                           ▼
       [Deterministic Safety & Rule 65 Engine]
       - RapidFuzz Brand Resolution
       - Indian-Medicine-Dataset (MIT CSV)
       - ALL CAPS Generic Salt Replacer (FR-08)
       - Rule 65(10)(c) Dispense Multiplier (FR-09)
       - Verbatim source_quote Substring Validator
                           │
                           ▼
        [Next.js Doctor Review Dashboard (FR-07)]
                           │
               (Doctor Approved: true)
                           │
             ┌─────────────┴─────────────┐
             ▼                           ▼
  [Patient WhatsApp Text]     [Optional: Sarvam Bulbul v4]
  (Post-approval export)      (Sub-400 char Voice Summary)
```

| Component | Selected Engine / Service | Pricing & Sourcing Model | Latency & SLA Performance |
| :---- | :---- | :---- | :---- |
| **Audio Capture** | MediaRecorder API (24 kbps mono Opus) | 100% Free / Native Web Audio API | Client-side immediate encoding |
| **Voice Activity Detection** | Silero VAD (Browser WASM or FastAPI) | 100% Free / MIT License | \~35% silence stripped; 0 latency impact |
| **Speech-to-Text (ASR)** | **Sarvam AI Saaras** (Primary) with **Groq Whisper Large v3 Turbo** (Fallback) | Funded by Sarvam's ₹100 free developer credit (\~64 consults); Groq free tier fallback | \~1.5–3.0 seconds network roundtrip |
| **Structured LLM** | **`sarvam-105b`** or **Groq / Gemini 2.5 Flash** (Fallback) | Token Factory (\~₹0.029/visit) or Gemini/Groq developer free allowances | \~1.0–2.5 seconds JSON extraction |
| **Deterministic Safety** | Python rules \+ `junioralive/Indian-Medicine-Dataset` CSV | 100% Free / MIT License (Local memory) | \<15 milliseconds lookup and validation |
| **Optional Patient TTS** | Sarvam Bulbul v4 Flash (On-demand only) | Free credit allocation; strictly post-approval | Sub-300 ms streaming response |

### **Stack B — Strongest Truly Free, Open-Source Self-Hosted Baseline (Zero API Fees)**

```
[Local Audio Input (Opus 24 kbps)]
                │
                ▼
  [Backend Silero VAD (ONNX C++)]
                │
                ▼
 [faster-whisper small (int8) / IndicConformer 600M]
     (Running on 8-vCPU AVX-512 Host)
                │
                ▼
   [sherpa-onnx / diarize (ResNet34)]
      (Two-speaker turn segmentation)
                │
                ▼
      [llama.cpp: Qwen2.5 3B Instruct]
  (Q4_K_M Quantized with GBNF JSON Grammar)
                │
                ▼
    [Local Python Deterministic Validator]
   - Indian-Medicine-Dataset MIT Local DB
   - Generic Salt ALL CAPS Converter
   - Rule 65 Quantity Arithmetic Module
                │
                ▼
  [Structured Rx Output for Clinical Sign-off]
                │
        (Post-Sign-off Only)
                │
                ▼
    [Indic Parler-TTS / Piper TTS]
     (Local CPU vernacular synthesis)
```

| Component | Selected Open-Source Component | Licensing Terms | Resource Footprint & Latency (8 vCPU) |
| :---- | :---- | :---- | :---- |
| **VAD & Diarization** | Silero VAD \+ `diarize` (WeSpeaker ResNet34 ONNX) | Apache 2.0 / MIT | \~1.2 GB RAM footprint; processes 4-min consult in \~4–6 s |
| **Local STT (ASR)** | `faster-whisper` (small int8) or `IndicConformer 600M` | MIT License | \~1.5–2.5 GB RAM; RTF \~0.15–0.25 (completes in \~25–40 s on CPU) |
| **Local Extraction LLM** | `llama.cpp` running `Qwen2.5 3B Instruct` (Q4\_K\_M) | Apache 2.0 | \~2.2 GB RAM; token generation \~12–18 tokens/s on AVX-512 |
| **Safety Engine** | Python module \+ `Indian-Medicine-Dataset` | MIT License | \~150 MB RAM; deterministic JSON enrichment in \<20 ms |
| **Local Synthesis** | `Indic Parler-TTS` (AI4Bharat) or `Piper TTS` | MIT / Apache 2.0 | \~1.0 GB RAM; synthesis RTF \~0.60–1.20 on CPU |

### **Stack C — Optimal Paid / Hybrid Production Architecture**

```
[Next.js PWA Client: Opus 24 kbps Stream]
                   │
                   ▼
       [FastAPI Sovereign Gateway]
       (AWS Mumbai ap-south-1 VPC)
                   │
    ┌──────────────┴──────────────┐
    ▼                             ▼
[PHASE 1: 1–100 Doctors]     [PHASE 2: 250–500+ Doctors]
Sarvam Saaras Diarized API    Autoscaled AWS Mumbai GPU Cluster
(₹1.65 / visit with VAD)      (8x g6.xlarge Spot/Reserved Pool)
         │                    Bodhan AI Indic-Transcribe Flex 1.2B
         │                    (₹0.52–₹0.73 / visit total cost)
         └──────────────┬─────────────┘
                        ▼
          [Sarvam 105B Token Factory]
       (Cached prefix, schema JSON output)
                        │
                        ▼
     [Deterministic Safety & Regulatory Engine]
     - Full Indian-Medicine-Dataset Catalog
     - Jan Aushadhi Generic Substitution Engine
     - IMC 2002 ALL CAPS Formulation Transformer
     - Rule 65(10)(c) Auto-dispense Arithmetic
     - Verbatim source_quote Grounding Verifier
     - 24-Hour Raw Audio Purge Routine (DPDP Act)
                        │
                        ▼
      [Doctor Web Dashboard: <=3 Clicks Review]
                        │
             (doctor_approved: true)
                        │
        ┌───────────────┴───────────────┐
        ▼                               ▼
[WhatsApp Business API]    [Sarvam Bulbul v4 Flash TTS]
(Regional translation via  (Concise, on-demand medication
 Indic-Translate / Bhashini) guidance notes in patient's language)
```

| Deployment Tier | Speech & Extraction Engine | Infrastructure & Cost Model | Latency Profile | Compliance & DPDP Status |
| :---- | :---- | :---- | :---- | :---- |
| **Phase 1: Scale 1–100 Doctors** | • Sarvam AI Saaras Diarized STT API• Sarvam Token Factory (`sarvam-105b`)• Deterministic Python Validator | **Per-Visit Variable API Billing**:\~₹1.65 per visit (VAD-trimmed)₹2,139 / doctor / month | \~3.0–5.5 seconds end-to-end turnaround | Sovereign Indian processing; compliant with Nov 2026 Consent Manager rules |
| **Phase 2: Scale 250–500+ Doctors** | • Bodhan AI `Indic-Transcribe-flex` (1.2B)• vLLM serving on NVIDIA L4 GPUs• Token Factory or Local DeepSeek Flash | **Autoscaled Dedicated GPU Pool**:AWS Mumbai (`ap-south-1`) `g6.xlarge`\~₹0.52–₹0.73 per visit | **\<2.5 seconds** end-to-end turnaround | Complete physical data isolation in Mumbai ahead of May 13, 2027 DPDP deadline |

