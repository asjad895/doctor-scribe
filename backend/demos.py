"""7 realistic Indian OPD demo transcripts showcasing every clinical capability & edge case.

Covers: 2-4 speakers, Hindi/Devanagari + Hinglish + English, negated & active allergies,
self-corrections, past-drug filtering, patient intake extraction, advice-only visits,
and colloquial slang + AYUSH herb-drug interaction checks.
"""
from __future__ import annotations

from typing import Any, Dict, List

DEMO_CASES: List[Dict[str, Any]] = [
    {
        "id": "viral_fever_3spk",
        "title": "Acute Viral Fever (3 Speakers + Negated Allergy)",
        "patient_id": "PAT-DEMO-001",
        "patient_label": "Ramesh Kumar, 42M",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Namaste Ramesh ji, age 42 hai na? Kya problem hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Bukhar do din se hai, body pain bhi hai. Subah temp 101 F tha."},
            {"speaker_id": "S0", "role": "doctor", "text": "Koi drug allergy hai kya?"},
            {"speaker_id": "S2", "role": "attendant", "text": "Nahi doctor, कोई एलर्जी नहीं है. Kal raat Dolo 650 diya tha."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Theek hai, Dolo 650 subah-shaam khaane ke baad teen din lo. Rest aur plenty of fluids. Agar teen din baad bukhar rahe toh wapas aana.",
            },
        ],
    },
    {
        "id": "acute_gastritis",
        "title": "Acute Gastritis (Self-Correction)",
        "patient_id": "PAT-DEMO-002",
        "patient_label": "Sunita Devi, 35F",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Sunita ji, 35 female — bataiye kya takleef hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Pet mein jalan aur acidity teen din se hai, khaane ke baad badh jaati hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Pan-D subah khali pet teen din—nahi paanch din le lo. Spicy aur oily food avoid karna.",
            },
        ],
    },
    {
        "id": "t2dm_htn_followup",
        "title": "Type 2 Diabetes & HTN (Vitals + Chronic)",
        "patient_id": "PAT-DEMO-003",
        "patient_label": "Arvind Verma, 58M",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Arvind ji, 58 male. BP 130/80 hai, pulse 76, SpO2 98. Sugar report kaise hain?"},
            {"speaker_id": "S1", "role": "patient", "text": "Fasting 118 aaya tha doctor, koi chakkar nahi hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Metformin 500 subah-shaam khaane ke baad aur Telma 40 subah ek baar 30 din continue karo. Ek mahine baad follow-up.",
            },
        ],
    },
    {
        "id": "allergy_case",
        "title": "URTI with Penicillin Allergy",
        "patient_id": "PAT-DEMO-004",
        "patient_label": "Priya Nair, 28F",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Priya ji, 28 female. Gale mein dard aur khansi kab se hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Chaar din se hai. Mujhe penicillin se rash aur allergy hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Noted, Augmentin 625 avoid karenge. Azee 500 roz ek baar khaane ke baad teen din aur Cetirizine 10 raat ko paanch din lo.",
            },
        ],
    },
    {
        "id": "advice_only_no_rx",
        "title": "Advice-Only Visit (No Medication)",
        "patient_id": "PAT-DEMO-005",
        "patient_label": "Karan Mehta, 31M",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Karan ji, 31 male. BP 118/76 hai, pulse 72. Kya dikkat hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Halki thakaan aur neend kam aa rahi hai ek hafte se. Koi bukhar ya dard nahi hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Abhi koi dawai ki zaroorat nahi hai. Roz 7 se 8 ghante neend lo, paani zyada piyo, aur shaam ko caffeine band karo. Do hafte baad agar theek na ho toh CBC aur Vitamin D karwana.",
            },
        ],
    },
    {
        "id": "pediatric_4spk_family",
        "title": "Pediatric Consult (4 Speakers + Weight)",
        "patient_id": "PAT-DEMO-006",
        "patient_label": "Aarav Singh, 6M",
        "transcript": [
            {"speaker_id": "S3", "role": "nurse", "text": "Doctor, Aarav, 6 year old male, weight 20 kg, temp 100.4 F."},
            {"speaker_id": "S0", "role": "doctor", "text": "Kya problem hai beta?"},
            {"speaker_id": "S1", "role": "patient", "text": "Naak band hai aur khansi hai."},
            {"speaker_id": "S2", "role": "attendant", "text": "Doctor, koi drug allergy nahi hai. Raat ko sone mein dikkat hoti hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Saline nasal drops zaroorat padne par aur warm fluids dena. Crocin 500 half tablet subah-shaam sirf bukhar hone par teen din. Agar saans tez chale toh turant aana.",
            },
        ],
    },
    {
        "id": "chronic_ayush_slang",
        "title": "Chronic Follow-up (Slang + AYUSH Advisory)",
        "patient_id": "PAT-DEMO-007",
        "patient_label": "Meena Gupta, 54F",
        "transcript": [
            {"speaker_id": "S0", "role": "doctor", "text": "Namaste Meena ji, 54 female. BP 138/86, pulse 80, SpO2 98. Aaj kya dikkat hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Doctor, mujhe sugar ki bimari aur pet mein jalan hai. Ghar pe roz subah karela juice aur raat ko ashwagandha leti hoon."},
            {"speaker_id": "S0", "role": "doctor", "text": "Koi drug allergy hai?"},
            {"speaker_id": "S1", "role": "patient", "text": "Nahi doctor, koi allergy nahi hai."},
            {
                "speaker_id": "S0",
                "role": "doctor",
                "text": "Theek hai, Thyronorm 50 subah khali pet 30 din aur Metformin 500 subah-shaam khaane ke baad 30 din continue karo. Pan-D subah khali pet 7 din lo. Ashwagandha aur karela ke saath sugar aur TSH monitor karenge. Agar chakkar ya tez dhadkan ho toh turant aana.",
            },
        ],
    },
]
