"""Deterministic evidence-span linker mapping draft clinical fields to transcript turns.

Zero-LLM, reusable across any hospital/specialty. Never imports backend.harness.*.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "1": ("ek", "one"),
    "2": ("do", "two"),
    "3": ("teen", "tin", "three"),
    "4": ("chaar", "char", "four"),
    "5": ("paanch", "panch", "five"),
    "6": ("chhe", "che", "six"),
    "7": ("saat", "sat", "seven"),
    "8": ("aath", "ath", "eight"),
    "9": ("nau", "nine"),
    "10": ("das", "ten"),
    "day": ("days", "din"),
    "days": ("day", "din"),
    "week": ("weeks", "wk", "hafta", "hafte"),
    "month": ("months", "mo", "mahina", "mahine"),
    "male": ("m", "boy", "ladka", "purush", "man"),
    "female": ("f", "girl", "ladki", "mahila", "woman"),
    "year": ("years", "yr", "yrs", "saal"),
    "years": ("year", "yr", "yrs", "saal"),
    "weight": ("wt", "wajan", "kg"),
    "temp": ("temperature", "bukhar", "fever", "f"),
}


_DEV_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
_DEV_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
}
_DEV_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
    "ं": "n", "ँ": "n", "ः": "h", "्": "",
}


def devanagari_to_roman(word: str) -> str:
    """Transliterate a Devanagari word into phonetic Roman for cross-script matching."""
    chars = list(word or "")
    out: List[str] = []
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch == "़":
            i += 1
            continue
        pair = ch + "़" if (i + 1 < len(chars) and chars[i + 1] == "़") else ch
        if pair != ch:
            i += 1
        if pair in _DEV_CONSONANTS:
            out.append(_DEV_CONSONANTS[pair])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if not nxt or (nxt not in _DEV_MATRAS and nxt != "्"):
                if i < len(chars) - 1:
                    out.append("a")
        elif pair in _DEV_VOWELS:
            out.append(_DEV_VOWELS[pair])
        elif pair in _DEV_MATRAS:
            out.append(_DEV_MATRAS[pair])
        elif ch.isalnum() and ch.isascii():
            out.append(ch.lower())
        i += 1
    res = "".join(out)
    return re.sub(r"aa+", "a", re.sub(r"ee+", "i", re.sub(r"oo+", "u", res)))


def _phonetic_norm(s: str) -> str:
    s = s.lower().replace("ph", "f").replace("v", "w").replace("ee", "i").replace("oo", "u").replace("aa", "a")
    return re.sub(r"(.)\1+", r"\1", s)


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s./]", " ", text.lower()).strip()


def _expand_tokens(value: str) -> List[str]:
    raw_tokens = re.findall(r"[\w./]+", value.lower())
    out: List[str] = []
    for tok in raw_tokens:
        # Normalize '20.0' -> '20'
        if re.fullmatch(r"\d+\.0+", tok):
            tok = tok.split(".", 1)[0]
        if len(tok) < 1:
            continue
        out.append(tok)
        for syn in _SYNONYMS.get(tok, ()):
            out.append(syn)
    return list(dict.fromkeys(out))


def find_evidence_for_value(
    turns: List[Dict[str, Any]],
    value: Optional[str],
    *,
    preferred_speaker_id: Optional[str] = None,
    speaker_roles: Optional[Dict[str, str]] = None,
    preferred_roles: Tuple[str, ...] = (),
) -> Optional[Dict[str, Any]]:
    """Find best matching transcript turn & span for any extracted value."""
    val = str(value or "").strip()
    if not val or not turns:
        return None

    val_lower = val.lower()
    tokens = _expand_tokens(val)
    best_score = 0
    best_entry: Optional[Dict[str, Any]] = None

    for idx, turn in enumerate(turns):
        text = str(turn.get("text") or "").strip()
        if not text:
            continue
        text_lower = text.lower()
        text_words = set(re.findall(r"[\w./\u0900-\u097F]+", text_lower))
        # Also normalize '20.0' -> '20' and add phonetic Roman for Devanagari tokens
        extra_words = {w.split(".", 1)[0] for w in list(text_words) if re.fullmatch(r"\d+\.0+", w)}
        roman_words = {_phonetic_norm(devanagari_to_roman(w)) for w in text_words if re.search(r"[\u0900-\u097F]", w)}
        text_words |= extra_words | {_phonetic_norm(w) for w in text_words} | roman_words

        score = 0
        matched_text = ""

        if val_lower in text_lower:
            score += 120
            pos = text_lower.index(val_lower)
            matched_text = text[pos : pos + len(val)]
        elif tokens:
            hits = [
                t
                for t in tokens
                if t in text_words or _phonetic_norm(t) in text_words or (len(t) >= 3 and t in text_lower)
            ]
            if hits:
                # Require at least one numeric token (or its Hinglish/English synonym) to match if query has numbers
                raw_nums = [t for t in re.findall(r"[\w./]+", val_lower) if any(c.isdigit() for c in t)]
                raw_nums = [t.split(".", 1)[0] if re.fullmatch(r"\d+\.0+", t) else t for t in raw_nums]
                if raw_nums and not any(
                    any(cand in hits for cand in (n, *_SYNONYMS.get(n, ())))
                    for n in raw_nums
                ):
                    continue
                ratio = len(hits) / max(1, len(set(re.findall(r"[\w./]+", val_lower))))
                score += int(min(80, max(25, ratio * 60)))
                matched_text = hits[0]

        if score <= 0:
            continue

        spk = str(turn.get("speaker_id") or "")
        if preferred_speaker_id and spk == preferred_speaker_id:
            score += 30
        role = (speaker_roles or {}).get(spk) or turn.get("role") or ""
        if preferred_roles and str(role).lower() in preferred_roles:
            score += 15

        meta = turn.get("metadata") or {}
        if score > best_score:
            best_score = score
            best_entry = {
                "turn_index": idx,
                "speaker_id": spk or None,
                "start_sec": meta.get("start_sec") if isinstance(meta, dict) else turn.get("start_sec"),
                "end_sec": meta.get("end_sec") if isinstance(meta, dict) else turn.get("end_sec"),
                "matched_text": matched_text,
            }

    return best_entry


def build_evidence_map(draft: Dict[str, Any], turns: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Build a field -> evidence span map for all scalar/list clinical fields."""
    if not turns:
        return {}
    roles = draft.get("speaker_roles") or {}
    ev_map: Dict[str, Dict[str, Any]] = {}

    p_info = draft.get("patient_info") or {}
    for key in ("name", "age", "sex", "weight_kg"):
        val = p_info.get(key)
        if val:
            hit = find_evidence_for_value(turns, str(val), speaker_roles=roles, preferred_roles=("nurse", "attendant", "patient"))
            if hit:
                ev_map[f"patient_info.{key}"] = hit

    vitals = draft.get("vitals") or {}
    bp_val = (
        f"{vitals['bp_systolic']}/{vitals['bp_diastolic']}"
        if vitals.get("bp_systolic") and vitals.get("bp_diastolic")
        else vitals.get("bp")
    )
    for key, val in (
        ("bp", bp_val),
        ("pulse", vitals.get("pulse")),
        ("temp", vitals.get("temp")),
        ("spo2", vitals.get("spo2")),
    ):
        if val:
            hit = find_evidence_for_value(turns, str(val), speaker_roles=roles, preferred_roles=("nurse", "doctor"))
            if hit:
                ev_map[f"vitals.{key}"] = hit

    if draft.get("follow_up"):
        hit = find_evidence_for_value(turns, str(draft["follow_up"]), speaker_roles=roles, preferred_roles=("doctor",))
        if hit:
            ev_map["follow_up"] = hit

    for idx, dx in enumerate(draft.get("provisional_diagnosis") or []):
        hit = find_evidence_for_value(turns, str(dx), speaker_roles=roles, preferred_roles=("doctor",))
        if hit:
            ev_map[f"provisional_diagnosis.{idx}"] = hit

    return ev_map
