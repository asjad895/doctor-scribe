"""End-to-end STT benchmark across English, Hindi, Hinglish, 1-4 speakers, clean & noisy.

Never prints .env secret values. Saves clips & JSON results under backend/evals/results/.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import random
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]  # doctor_scribe/
load_dotenv(ROOT / ".env")

OUT_DIR = Path(__file__).resolve().parent / "results"
AUDIO_DIR = OUT_DIR / "audio"

# Authentic Sarvam Bulbul v3 voices mapped by speaker role.
VOICE_MAP = {
    "doctor": ("priya", "en-IN"),
    "patient": ("aditya", "hi-IN"),
    "attendant": ("kavya", "hi-IN"),
    "nurse": ("rahul", "en-IN"),
}

CASES: List[Dict[str, Any]] = [
    {
        "id": "en_1spk_clean",
        "language": "English",
        "expected_speakers": 1,
        "noisy": False,
        "keyterms": ["dolo 650", "fever", "no drug allergy", "3 days"],
        "turns": [
            ("doctor", "en-IN", "Patient has fever for two days and body pain. No drug allergy reported. Give Dolo 650 twice daily after food for 3 days."),
        ],
    },
    {
        "id": "en_2spk_clean",
        "language": "English",
        "expected_speakers": 2,
        "noisy": False,
        "keyterms": ["penicillin", "rash", "azee 500", "3 days"],
        "turns": [
            ("doctor", "en-IN", "How long have you had this throat pain? Any drug allergy?"),
            ("patient", "en-IN", "Four days doctor. I am allergic to penicillin, I get a rash."),
            ("doctor", "en-IN", "Okay, we will avoid Augmentin 625. Take Azee 500 once daily after food for 3 days."),
        ],
    },
    {
        "id": "hi_2spk_clean",
        "language": "Hindi",
        "expected_speakers": 2,
        "noisy": False,
        "keyterms": ["बुखार", "एलर्जी", "नहीं", "650", "तीन"],
        "turns": [
            ("doctor", "hi-IN", "आपको क्या परेशानी है और क्या किसी दवाई से एलर्जी है?"),
            ("patient", "hi-IN", "दो दिन से बुखार और खांसी है डॉक्टर। कोई एलर्जी नहीं है।"),
            ("doctor", "hi-IN", "ठीक है, डोलो 650 सुबह शाम खाने के बाद तीन दिन लीजिए।"),
        ],
    },
    {
        "id": "hinglish_3spk_clean",
        "language": "Hinglish",
        "expected_speakers": 3,
        "noisy": False,
        "keyterms": ["allergy nahi", "pan-d", "khali pet", "paanch"],
        "turns": [
            ("doctor", "hi-IN", "Pet mein jalan kab se hai? Koi drug allergy hai kya?"),
            ("patient", "hi-IN", "Teen din se acidity aur jalan hai doctor."),
            ("attendant", "hi-IN", "Nahi doctor, koi allergy nahi hai. Kal raat Dolo 650 diya tha."),
            ("doctor", "hi-IN", "Theek hai, Pan-D subah khali pet paanch din lo. Spicy food avoid karo."),
        ],
    },
    {
        "id": "hinglish_4spk_clean",
        "language": "Hinglish",
        "expected_speakers": 4,
        "noisy": False,
        "keyterms": ["130", "80", "metformin", "telma", "30"],
        "turns": [
            ("nurse", "en-IN", "Doctor, BP is 130 by 80 and pulse is 76."),
            ("doctor", "hi-IN", "Sugar report kaise hain?"),
            ("patient", "hi-IN", "Fasting 118 aaya tha doctor, koi chakkar nahi hai."),
            ("attendant", "hi-IN", "Inka Metformin 500 khatam hone wala hai."),
            ("doctor", "hi-IN", "Metformin 500 subah shaam khaane ke baad aur Telma 40 subah ek baar 30 din continue karo."),
        ],
    },
    {
        "id": "hinglish_3spk_noisy",
        "language": "Hinglish",
        "expected_speakers": 3,
        "noisy": True,
        "keyterms": ["dolo 650", "cetirizine", "allergy nahi"],
        "turns": [
            ("doctor", "hi-IN", "Bukhar aur khansi kab se hai? Koi allergy hai?"),
            ("patient", "hi-IN", "Do din se bukhar hai, raat ko khansi zyada hoti hai."),
            ("attendant", "hi-IN", "Nahi doctor, koi allergy nahi hai."),
            ("doctor", "hi-IN", "Dolo 650 subah shaam khaane ke baad aur Cetirizine 10 raat ko paanch din lo."),
        ],
    },
]


def _read_pcm(wav_bytes: bytes) -> Tuple[List[int], int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        sw = w.getsampwidth()
        frames = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError(f"Expected 16-bit PCM, got {sw * 8}-bit")
    samples = list(struct.unpack(f"<{len(frames) // 2}h", frames))
    if nch == 2:
        samples = samples[::2]
    return samples, sr


def _write_wav(path: Path, samples: List[int], sr: int) -> None:
    clamped = [max(-32768, min(32767, int(s))) for s in samples]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack(f"<{len(clamped)}h", *clamped))


def _resample_linear(samples: List[int], src_sr: int, dst_sr: int) -> List[int]:
    if src_sr == dst_sr or not samples:
        return samples
    ratio = src_sr / dst_sr
    out_len = int(len(samples) / ratio)
    return [samples[min(len(samples) - 1, int(i * ratio))] for i in range(out_len)]


def _add_clinic_noise(samples: List[int], sr: int, level: float = 0.09) -> List[int]:
    rng = random.Random(42)
    # Mix white noise + low-freq fan hum to simulate a busy Indian OPD room.
    import math

    amp = 32767 * level
    out = []
    for i, s in enumerate(samples):
        hum = 0.35 * math.sin(2.0 * math.pi * 100.0 * i / sr)
        n = rng.uniform(-1.0, 1.0)
        out.append(int(s + amp * (0.7 * n + hum)))
    return out


async def synthesize_turn(client: httpx.AsyncClient, text: str, speaker: str, lang: str) -> Tuple[List[int], int]:
    key = os.getenv("SARVAM_API_KEY")
    r = await client.post(
        "https://api.sarvam.ai/text-to-speech",
        headers={"api-subscription-key": key, "Content-Type": "application/json"},
        json={
            "inputs": [text],
            "target_language_code": lang,
            "speaker": speaker,
            "model": "bulbul:v3",
            "pace": 1.0,
            "speech_sample_rate": 16000,
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Sarvam TTS {r.status_code}: {r.text[:300]}")
    audio_b64 = r.json()["audios"][0]
    return _read_pcm(base64.b64decode(audio_b64))


async def build_case_audio(client: httpx.AsyncClient, case: Dict[str, Any]) -> Path:
    out_path = AUDIO_DIR / f"{case['id']}.wav"
    if out_path.exists():
        return out_path
    target_sr = 16000
    combined: List[int] = []
    pause = [0] * int(target_sr * 0.45)
    for role, lang, text in case["turns"]:
        speaker, _ = VOICE_MAP[role]
        samples, sr = await synthesize_turn(client, text, speaker, lang)
        samples = _resample_linear(samples, sr, target_sr)
        combined.extend(samples)
        combined.extend(pause)
    if case["noisy"]:
        combined = _add_clinic_noise(combined, target_sr, level=0.09)
    _write_wav(out_path, combined, target_sr)
    return out_path


def score_case(turns: List[Dict[str, Any]], keyterms: List[str], expected_speakers: int) -> Dict[str, Any]:
    full_text = " ".join(str(t.get("text", "")) for t in turns).lower()
    hits = [k for k in keyterms if k.lower() in full_text]
    detected_speakers = sorted({str(t.get("speaker_id", "S0")) for t in turns})
    return {
        "detected_speakers": detected_speakers,
        "speaker_count": len(detected_speakers),
        "expected_speakers": expected_speakers,
        "keyterms_hit": hits,
        "keyterm_recall": round(len(hits) / len(keyterms), 2) if keyterms else 1.0,
        "full_text": " ".join(str(t.get("text", "")) for t in turns),
    }


async def run_benchmark() -> None:
    import sys

    sys.path.insert(0, str(ROOT))
    from backend.providers.stt_adapters import AssemblyAISTT, GeminiTranscribeSTT, SarvamSaarasSTT

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    providers = [SarvamSaarasSTT(), GeminiTranscribeSTT(), AssemblyAISTT()]
    results: List[Dict[str, Any]] = []

    async with httpx.AsyncClient() as client:
        for case in CASES:
            print(f"\n=== CASE: {case['id']} ({case['language']}, {case['expected_speakers']} spk, noisy={case['noisy']}) ===")
            wav_path = await build_case_audio(client, case)
            audio_bytes = wav_path.read_bytes()
            case_res: Dict[str, Any] = {
                "id": case["id"],
                "language": case["language"],
                "expected_speakers": case["expected_speakers"],
                "noisy": case["noisy"],
                "wav_bytes": len(audio_bytes),
                "providers": {},
            }
            for prov in providers:
                try:
                    turns = await prov.transcribe(
                        audio_bytes,
                        mime_type="audio/wav",
                        min_speakers=1,
                        max_speakers=max(2, case["expected_speakers"]),
                    )
                    metrics = score_case(turns, case["keyterms"], case["expected_speakers"])
                    case_res["providers"][prov.name] = {
                        "ok": True,
                        **metrics,
                        "sample_meta": turns[0].get("metadata") if turns else None,
                    }
                    print(
                        f"  [{prov.name}] OK | spk={metrics['speaker_count']}/{case['expected_speakers']} "
                        f"| recall={metrics['keyterm_recall']} | text={metrics['full_text'][:120]}"
                    )
                except Exception as exc:
                    case_res["providers"][prov.name] = {"ok": False, "error": str(exc)[:250]}
                    print(f"  [{prov.name}] FAIL | {str(exc)[:180]}")
            results.append(case_res)

    report_path = OUT_DIR / "stt_benchmark_report.json"
    report_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved full report to {report_path}")


if __name__ == "__main__":
    asyncio.run(run_benchmark())
