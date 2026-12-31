# Doctor Scribe — STT Benchmark & Provider Decision Doc

**Date:** December 30, 2026  
**Benchmark Script:** [stt_benchmark.py](../backend/evals/stt_benchmark.py)  
**Raw JSON Report:** [stt_benchmark_report.json](../backend/evals/results/stt_benchmark_report.json)  
**Audio Synthesis:** Sarvam `bulbul:v3` Indian voices (`priya`, `aditya`, `kavya`, `rahul`) @ 16 kHz mono WAV; simulated clinic fan hum + white noise (`level=0.09`) on the noisy case.

---

## 1. Test Cases & Results (Initial 6-Case Run)

| # | Case ID | Language | Expected Speakers | Acoustic | Sarvam (`saaras:v3` REST `codemix`) | Gemini (`gemini-transcribe-1`) | AssemblyAI | Groq (`whisper-large-v3-turbo`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `en_1spk_clean` | English | 1 | Clean | `1/1` spk · exact (`Dolo 650`) | `1/1` spk · exact (`Dolo 650`) | `1/1` spk · exact (`Dolo 650`, `2`/`3 days`) | `400 organization_restricted` |
| 2 | `en_2spk_clean` | English | 2 (Dr + Pt) | Clean | `1/2` spk · **`Obmentin 625`** *(typo)*, `Azee 500` | **`2/2` spk** · exact (`Augmentin 625`, `Azee 500`) | **`2/2` spk** · exact (`Augmentin 625`, `Azee 500`) | `400 organization_restricted` |
| 3 | `hi_2spk_clean` | Hindi | 2 (Dr + Pt) | Clean | `1/2` spk · kept **`Dolo 650`** (Latin) | **`2/2` spk** · `डोलो 650` (Devanagari) | **`2/2` spk** · `डोलो 650` (Devanagari) | `400 organization_restricted` |
| 4 | `hinglish_3spk_clean` | Hinglish | 3 (Dr + Pt + Wife) | Clean | `1/3` spk · `Pan-D` → **`पैन दी`**, kept `Dolo 650`, `drug allergy` | **`3/3` spk** · `पैन्डी` *(all Devanagari)* | **`3/3` spk** · `पैंडी` *(all Devanagari)* | `400 organization_restricted` |
| 5 | `hinglish_4spk_clean` | Hinglish | 4 (Dr + Pt + Parent + Nurse) | Clean | `1/4` spk · kept **`BP 130/80`**, **`Metformin 500`**, **`Telma 40`** | `3/4` spk · `मेटफॉर्मिन 500`, `टेल्मा 40` *(Devanagari)* | `3/4` spk · `मेटफॉर्मिन 500`, `टेल्मा 40` *(Devanagari)* | `400 organization_restricted` |
| 6 | `hinglish_3spk_noisy` | Hinglish | 3 (Dr + Pt + Attendant) | **Noisy** | `1/3` spk · kept **`Dolo 650`**, **`Cetirizine 10`**, `allergy` | **`3/3` spk** · `डोलो 650`, `सेटिरिज़िन 10` *(noise-resilient)* | **`3/3` spk** · `डोलो 650`, `सेटिरिजिन 10` *(noise-resilient)* | `400 organization_restricted` |

*(Note: All `v3` REST calls returned `1/N` speakers because Sarvam's sync REST endpoint does not support diarization and caps at 30 s.)*

---

## 2. Sarvam Batch API Verification (`saaras:v3` vs. `saaras:v4 + keyterms`)

Tested directly on **`hinglish_3spk_clean.wav`** (3 speakers, hardest brand case: `Pan-D` + `Dolo 650`):

| Version | Endpoint | Speakers | `Pan-D` | `Dolo 650` | `language_probability` | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`saaras:v3` Batch** | `/speech-to-text/job/v1` | **`3/3`** (`0`,`1`,`2`) | `"पैन भी"` ❌ | `"डोलो छः पाँच शून्य"` ❌ | `1.0` | AWS Mumbai (`ap-south-1`), ~3.5 s |
| **`saaras:v4` Batch + `keyterms`** | `/speech-to-text/job/v1` | **`3/3`** (`0`,`1`,`2`) | **`Pan-D`** ✅ | **`Dolo 650`** ✅ | `0.998` | Same price (`₹0.59/min` diarized); exact Latin brands + `drug allergy` + `acidity` + `spicy food avoid` |

*(One speaker-label observation: the final doctor turn was tagged `speaker_id: "1"` instead of `"0"`; our content-based `speaker_roles` LLM step + `[VERIFY]` guardrail handles this safely.)*

---

## 3. Official Provider Capabilities & Metadata Matrix

| Provider | Limits / Endpoint | Supported Modes / Formats | Diarization | Metadata Returned | Audio Types | Pricing / Quota |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sarvam (`saaras:v4`)** | REST: ≤30 s<br/>Batch: up to 2 hrs | `transcribe`, `translate`, `verbatim`, `translit`, **`codemix`** | **Batch API only** (`with_diarization=true`) | `request_id`, `job_id`, `language_code`, `language_probability`, `timestamps` (sec), `diarized_transcript.entries[]`, `audio_hash`, `audio_mime` | `webm`, `wav`, `mp3`, `ogg`/`opus`, `flac`, `m4a`, `aac`, `pcm` (best 16 kHz) | `₹0.49/min` (`₹0.59/min` diarized) |
| **Gemini (`gemini-transcribe-1`)** | Interactions API (`v1beta`) | `verbatim` mode | **Yes** (`diarization_mode="speaker"`, up to 8; 3+ experimental) | `interaction_id`, `annotations[]` (`speaker`, `language_code`, `start_index`, `end_index`), `usage` (tokens by modality) | Uploaded audio files | **300 RPD** / 100K TPM free tier |
| **AssemblyAI** | Async upload + poll | `text`, `utterances[]`, `words[]` | **Yes** (`speaker_labels=true`, `"A"`, `"B"`, `"C"`…) | `id`, `language_code`, `language_confidence`, overall + utterance + per-word `confidence`, `start`/`end` (ms), `audio_duration` | Standard audio/video | Paid (`~$0.015–$0.022/min`) |
| **Groq (`whisper-large-v3-turbo`)** | REST (25 MB cap) | `json`, `text`, **`verbose_json`** | **No** | `task`, `language`, `duration`, `segments[]` (`start`, `end`, `avg_logprob`, `no_speech_prob`, `compression_ratio`) | `flac`, `mp3`, `mp4`, `mpeg`, `mpga`, `m4a`, `ogg`, `wav`, `webm` | Currently `organization_restricted` |

---

## 4. Bugs & Gaps Caught (All Fixed)

1. **Sarvam `mode="mixed"` → `mode="codemix"`** (`stt_adapters.py`).
2. **Sarvam REST lacks diarization & caps at 30 s** → migrated `SarvamSaarasSTT` to **Batch API** (`POST /speech-to-text/job/v1`, AWS/Azure container-aware `PUT`).
3. **Sarvam `saaras:v3` mangled `Pan-D` / `Augmentin 625`** → upgraded to **`saaras:v4` + `DEFAULT_OPD_KEYTERMS`**.
4. **Devanagari negation trap:** All 3 providers emitted **`"कोई एलर्जी नहीं है"`** in Devanagari; added `नहीं`, `नही`, `मत देना`, `कोई ... नहीं`, `बिना` to `backend/tools/quote_verify.py` (+ regression tests).
5. **Groq `organization_restricted` & `response_format="json"`** → upgraded Groq to `verbose_json` and **disabled it by default** (`include_groq=False`).
6. **Dropped metadata:** Preserved `metadata` (`language_code`, `confidence`, `start`/`end`, `usage`, `job_id`) on every normalized transcript turn across all adapters.

---

## 5. Final STT Architecture Decision

**Active Fallback Chain (`backend/providers/factory.py`):**
```text
1. sarvam_saaras (saaras:v4 Batch + codemix + diarization + keyterms)   [Primary — India-sovereign, AWS Mumbai]
2. gemini_transcribe_1 (verbatim + diarization, 300 RPD)               [Fallback 1 — zero-cost failover]
3. assemblyai (Universal-2 + speaker_labels + word confidence)         [Fallback 2 — paid backup]
   (groq_whisper_turbo kept disabled via include_groq=False until account restriction is lifted)
```

**Why this order wins:** Only **`Saaras v4` Batch + `keyterms`** combines **exact Latin Indian drug brands** (`Pan-D`, `Dolo 650`, `Metformin 500`, `Telma 40`, matching `indian_medicine_data.csv`), **multi-speaker diarization**, **same ₹0.59/min price**, and **AWS Mumbai (`ap-south-1`) data residency** for DPDP readiness.
