"""Read-only clinical reference lookups via openFDA Drug Labels and NRCeS BHTS (ABDM).

Never imports backend.harness.*. Bounded timeouts and concise output for LLM context.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import httpx

_OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"
_NRCES_BHTS_BASE = "https://www.nrces.in/bhts/api/v1/ts/fhir"

_FDA_CACHE: Dict[str, Dict[str, Any]] = {}
_ABDM_CACHE: Dict[str, Dict[str, Any]] = {}

# Indian generic names that use a different INN/USAN name on US FDA labels.
_INN_TO_USAN: Dict[str, str] = {
    "paracetamol": "acetaminophen",
    "salbutamol": "albuterol",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "frusemide": "furosemide",
    "lignocaine": "lidocaine",
    "pethidine": "meperidine",
}


def _clean_salt_query(generic_salt: str) -> str:
    """Strip strength numbers/units (e.g. 'PARACETAMOL 650 MG' -> 'paracetamol')."""
    base = re.split(r"\s+\d+|\s*\+", (generic_salt or "").strip(), maxsplit=1)[0].strip().lower()
    return _INN_TO_USAN.get(base, base)


def _snippet(items: Any, max_chars: int = 420) -> Optional[str]:
    if not items:
        return None
    text = " ".join(str(x).strip() for x in items if str(x).strip()) if isinstance(items, list) else str(items).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    return text[:max_chars] + ("..." if len(text) > max_chars else "")


def lookup_drug_safety_label(
    generic_salt: str,
    *,
    timeout: float = 5.0,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Query openFDA Drug Label API by generic salt for boxed warnings, contraindications & interactions."""
    query = _clean_salt_query(generic_salt)
    if not query:
        return {"found": False, "query": generic_salt, "error": "Empty generic salt"}
    if use_cache and query in _FDA_CACHE:
        return dict(_FDA_CACHE[query])

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(
                _OPENFDA_LABEL_URL,
                params={"search": f'openfda.generic_name:"{query}"', "limit": 1},
            )
            if resp.status_code == 404:
                result = {"found": False, "query": query, "source": "openfda"}
                if use_cache:
                    _FDA_CACHE[query] = dict(result)
                return result
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        return {"found": False, "query": query, "source": "openfda", "error": str(exc)}

    results = payload.get("results") or []
    if not results:
        result = {"found": False, "query": query, "source": "openfda"}
        if use_cache:
            _FDA_CACHE[query] = dict(result)
        return result

    row = results[0]
    openfda = row.get("openfda") or {}
    result = {
        "found": True,
        "source": "openfda",
        "query": query,
        "generic_name": (openfda.get("generic_name") or [query])[0],
        "boxed_warning": _snippet(row.get("boxed_warning")),
        "contraindications": _snippet(row.get("contraindications")),
        "drug_interactions": _snippet(row.get("drug_interactions")),
        "warnings": _snippet(row.get("warnings_and_cautions") or row.get("warnings")),
    }
    if use_cache:
        _FDA_CACHE[query] = dict(result)
    return result


def check_rx_openfda_safety(
    rx_items: List[Dict[str, Any]],
    *,
    timeout: float = 3.5,
) -> List[Dict[str, Any]]:
    """Enrich Rx items with advisory openFDA boxed warnings & pairwise drug-drug interactions.

    Never mutates drug names/doses and never raises on network errors.
    """
    if not rx_items:
        return []

    findings: List[Dict[str, Any]] = []
    salts: List[str] = []
    labels: Dict[str, Dict[str, Any]] = {}

    for item in rx_items:
        salt = _clean_salt_query(str(item.get("generic_name") or item.get("drug_name") or ""))
        salts.append(salt)
        if salt and salt not in labels:
            labels[salt] = lookup_drug_safety_label(salt, timeout=timeout)

    for idx, item in enumerate(rx_items):
        salt = salts[idx]
        if not salt:
            continue
        label = labels.get(salt) or {}
        if not label.get("found"):
            continue

        if label.get("boxed_warning"):
            note = f"openFDA Boxed Warning ({salt.upper()}): {label['boxed_warning']}"
            item["safety_note"] = note
            findings.append(
                {
                    "rule": "openfda_safety_label",
                    "field": "rx_items",
                    "severity": "advisory",
                    "reason": note,
                }
            )

        interactions_text = str(label.get("drug_interactions") or "").lower()
        if interactions_text:
            for other_idx, other_salt in enumerate(salts):
                if other_idx == idx or not other_salt or other_salt == salt:
                    continue
                if re.search(rf"\b{re.escape(other_salt)}\b", interactions_text):
                    msg = (
                        f"openFDA interaction note: {salt.upper()} label mentions "
                        f"{other_salt.upper()} — verify before signing."
                    )
                    existing = item.get("verify_reason")
                    item["verify_reason"] = f"{existing}; {msg}" if existing else msg
                    item["needs_verify"] = True
                    findings.append(
                        {
                            "rule": "openfda_interaction",
                            "field": "rx_items",
                            "severity": "advisory",
                            "reason": msg,
                        }
                    )

    return findings


def lookup_abdm_terminology(
    term: str,
    *,
    count: int = 5,
    timeout: float = 5.0,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Query NRCeS BHTS (ABDM Snowstorm FHIR R4) ValueSet/$expand for Indian SNOMED CT / clinical concepts."""
    cleaned = (term or "").strip()
    if not cleaned:
        return {"found": False, "query": term, "source": "nrces_bhts", "matches": []}
    cache_key = f"{cleaned.lower()}:{max(1, min(15, int(count)))}"
    if use_cache and cache_key in _ABDM_CACHE:
        return dict(_ABDM_CACHE[cache_key])

    url = f"{_NRCES_BHTS_BASE}/ValueSet/$expand"
    params = {
        "url": "http://snomed.info/sct?fhir_vs",
        "filter": cleaned,
        "count": max(1, min(15, int(count))),
    }
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, params=params, headers={"Accept": "application/fhir+json"})
            resp.raise_for_status()
            payload = resp.json()
    except Exception as exc:
        return {"found": False, "query": cleaned, "source": "nrces_bhts", "matches": [], "error": str(exc)}

    contains: List[Dict[str, Any]] = ((payload.get("expansion") or {}).get("contains")) or []
    matches = [
        {
            "code": str(item.get("code") or ""),
            "display": str(item.get("display") or ""),
            "system": str(item.get("system") or "http://snomed.info/sct"),
        }
        for item in contains
        if item.get("code") or item.get("display")
    ]
    result = {
        "found": bool(matches),
        "source": "nrces_bhts",
        "query": cleaned,
        "matches": matches,
    }
    if use_cache:
        _ABDM_CACHE[cache_key] = dict(result)
    return result


# Multi-language Indian colloquial medical slang -> ICD-10 lexicon
# Adapted & cleaned from vaidya-niti (Hindi, Hinglish, Tamil, Telugu, Bengali, Marathi, Gujarati)
_INDIAN_SLANG_PATTERNS: List[tuple[re.Pattern[str], str, str, str, str]] = [
    (re.compile(p, re.IGNORECASE), code, display, lang, region)
    for p, code, display, lang, region in [
        # Hindi (Pan-India)
        (r"sugar\s*(?:ka|ki)?\s*(?:problem|bimari|rog)", "E11", "Type 2 diabetes mellitus", "hi", "Pan-India"),
        (r"sugar\s*(?:badh|high|zyada)", "E11.65", "Hyperglycemia in Type 2 DM", "hi", "Pan-India"),
        (r"sugar\s*(?:kam|low|gir)", "E16.2", "Hypoglycemia", "hi", "Pan-India"),
        (r"bp\s+(?:\w+\s+){0,2}(?:badh|high|zyada|upar)", "I10", "Essential hypertension", "hi", "Pan-India"),
        (r"bp\s*(?:kam|low|neeche|gir)", "I95.9", "Hypotension", "hi", "Pan-India"),
        (r"ghabrahat", "R00.2", "Palpitations", "hi", "North India"),
        (r"peshab\s*(?:mein|me)?\s*jalan", "N39.0", "Urinary tract infection", "hi", "North India"),
        (r"kamar\s+(?:mein|me)\s+(?:\w+\s+){0,2}(?:dard|dukh)", "M54.5", "Low back pain", "hi", "Pan-India"),
        (r"pet\s*(?:mein|me)?\s*(?:gas|vayu|jalan)", "K30", "Functional dyspepsia / gastritis", "hi", "Pan-India"),
        (r"saans\s*(?:phoolna|phulna|chadna)", "R06.0", "Dyspnea", "hi", "Pan-India"),
        (r"chh?ati\s*(?:mein|me)?\s*(?:jalan|dard)", "K21.0", "GERD", "hi", "Pan-India"),
        (r"naak\s*(?:se|mein)?\s*(?:khoon|blood)", "R04.0", "Epistaxis", "hi", "Pan-India"),
        (r"pairon?\s*(?:mein|me)?\s*(?:sujan|soojan)", "R60.0", "Pedal edema", "hi", "Pan-India"),
        (r"(?:sir|sar|mathe)\s*(?:mein|me)?\s*(?:dard|dukh)", "R51", "Headache", "hi", "Pan-India"),
        (r"bukhar|bukhaar|tez\s*bukhar", "R50.9", "Fever, unspecified", "hi", "Pan-India"),
        (r"khansi|khaansi", "R05", "Cough", "hi", "Pan-India"),
        (r"ulti|vomiting\s*ho\s*rahi", "R11.1", "Vomiting", "hi", "Pan-India"),
        (r"dast|loose\s*motion|pet\s*kharab", "K59.1", "Diarrhea", "hi", "Pan-India"),
        (r"neend\s*nahi\s*aati", "G47.0", "Insomnia", "hi", "Pan-India"),
        (r"bawaseer|bawasir|piles", "K64.9", "Hemorrhoids", "hi", "Pan-India"),
        (r"peelia|piliya", "R17", "Jaundice", "hi", "Pan-India"),
        (r"dhamni|heart\s*(?:ka|ki)\s*(?:problem|bimari)", "I25.9", "Chronic ischemic heart disease", "hi", "Pan-India"),
        (r"gathiya|jodo?n?\s*(?:mein|me)?\s*dard", "M13.9", "Arthritis", "hi", "Pan-India"),
        (r"(?:aankh|ankh)\s*(?:mein|me)?\s*(?:dhundla|kam\s*dikh)", "H54.7", "Visual disturbance", "hi", "Pan-India"),
        (r"thyroid\s*(?:ka|ki)?\s*(?:problem|bimari)", "E03.9", "Hypothyroidism", "hi", "Pan-India"),
        (r"patthri|pathri|kidney\s*stone", "N20.0", "Renal calculus", "hi", "Pan-India"),
        (r"dama|asthma|dum\s*(?:phool|ghut)", "J45.9", "Asthma", "hi", "Pan-India"),
        (r"chamdi\s*(?:ka|ki)?\s*(?:rog|problem)|daad|kharish", "L30.9", "Dermatitis", "hi", "Pan-India"),
        (r"motapa|mota\s*ho\s*gaya", "E66.9", "Obesity", "hi", "Pan-India"),
        # Tamil
        (r"sugar\s*irukku", "E11", "Type 2 diabetes mellitus", "ta", "Tamil Nadu"),
        (r"thalai\s*vali", "R51", "Headache", "ta", "Tamil Nadu"),
        (r"vayiru\s*vali", "R10.4", "Abdominal pain", "ta", "Tamil Nadu"),
        (r"kaichal|sali", "R50.9", "Fever, unspecified", "ta", "Tamil Nadu"),
        (r"irumal", "R05", "Cough", "ta", "Tamil Nadu"),
        (r"moochu\s*thinaral", "R06.0", "Dyspnea", "ta", "Tamil Nadu"),
        (r"raththa\s*azhuththam\s*athigam", "I10", "Essential hypertension", "ta", "Tamil Nadu"),
        (r"mutthi\s*vali", "M54.2", "Cervicalgia", "ta", "Tamil Nadu"),
        # Telugu
        (r"sugar\s*undi", "E11", "Type 2 diabetes mellitus", "te", "Andhra Pradesh"),
        (r"tala\s*noppi", "R51", "Headache", "te", "Andhra Pradesh"),
        (r"kadduppu\s*noppi", "R10.4", "Abdominal pain", "te", "Andhra Pradesh"),
        (r"jwaram", "R50.9", "Fever, unspecified", "te", "Andhra Pradesh"),
        (r"daggu", "R05", "Cough", "te", "Andhra Pradesh"),
        (r"raktapotu\s*ekkuva", "I10", "Essential hypertension", "te", "Andhra Pradesh"),
        # Bengali
        (r"sugar\s*ache|madhumeh", "E11", "Type 2 diabetes mellitus", "bn", "West Bengal"),
        (r"matha\s*(?:byatha|betha|dhukhche)", "R51", "Headache", "bn", "West Bengal"),
        (r"buke\s*byatha", "R07.9", "Chest pain", "bn", "West Bengal"),
        (r"pet(?:er)?\s*(?:byatha|shomoshya)", "R10.4", "Abdominal pain", "bn", "West Bengal"),
        (r"\bjor\b|\bjwar\b", "R50.9", "Fever, unspecified", "bn", "West Bengal"),
        (r"\bkashi\b", "R05", "Cough", "bn", "West Bengal"),
        (r"uchcho\s*rokto\s*chap", "I10", "Essential hypertension", "bn", "West Bengal"),
        # Marathi
        (r"sakhar\s*(?:cha|chi)?\s*(?:problem|ajar)", "E11", "Type 2 diabetes mellitus", "mr", "Maharashtra"),
        (r"pot(?:a)?\s*(?:dukhte|dukh)", "R10.4", "Abdominal pain", "mr", "Maharashtra"),
        (r"\btaap\b", "R50.9", "Fever, unspecified", "mr", "Maharashtra"),
        (r"khoklaa?", "R05", "Cough", "mr", "Maharashtra"),
        (r"uchcha\s*raktadaab", "I10", "Essential hypertension", "mr", "Maharashtra"),
        # Gujarati
        (r"sakkar\s*(?:nu|ni)?\s*(?:problem|rog)", "E11", "Type 2 diabetes mellitus", "gu", "Gujarat"),
        (r"mathh?a\s*(?:no|nu)?\s*(?:dukh|dard)", "R51", "Headache", "gu", "Gujarat"),
        (r"\btaav\b", "R50.9", "Fever, unspecified", "gu", "Gujarat"),
        (r"bp\s*vadhi\s*gayo", "I10", "Essential hypertension", "gu", "Gujarat"),
        # Hinglish (urban India)
        (r"acidity\s*(?:ho\s*rahi|hai|problem)", "K21.0", "GERD", "hi", "Urban India"),
        (r"weakness\s*(?:lag\s*rahi|hai|feel)", "R53.1", "Weakness", "hi", "Urban India"),
        (r"body\s*pain|badan\s*(?:mein|me)?\s*dard", "M79.3", "Myalgia", "hi", "Urban India"),
        (r"vertigo|chakkar\s*(?:aa\s*rahe|aata)?", "R42", "Dizziness and giddiness", "hi", "Urban India"),
        (r"anxiety\s*(?:ho\s*rahi|hai|feel)", "F41.9", "Anxiety disorder", "hi", "Urban India"),
        (r"depression\s*(?:hai|feel|lag\s*raha)", "F32.9", "Depressive episode", "hi", "Urban India"),
    ]
]


def annotate_medical_slang(text: str) -> List[Dict[str, Any]]:
    """Map Indian regional colloquial medical phrases to ICD-10 codes with span & language metadata."""
    raw = (text or "").strip()
    if not raw:
        return []
    matches: List[Dict[str, Any]] = []
    seen_ranges: List[tuple[int, int]] = []
    for pattern, code, display, lang, region in _INDIAN_SLANG_PATTERNS:
        for m in pattern.finditer(raw):
            span = (m.start(), m.end())
            if any(s <= span[0] < e or s < span[1] <= e for s, e in seen_ranges):
                continue
            seen_ranges.append(span)
            matches.append(
                {
                    "phrase": m.group(),
                    "code": code,
                    "display": display,
                    "language": lang,
                    "region": region,
                    "start": span[0],
                    "end": span[1],
                    "system": "http://hl7.org/fhir/sid/icd-10",
                    "source": "indian_slang_lexicon",
                }
            )
    matches.sort(key=lambda item: item["start"])
    return matches


def format_slang_annotations_for_llm(annotations: List[Dict[str, Any]]) -> str:
    """Format slang annotations as compact pre-identified ICD-10 context for extraction prompts."""
    if not annotations:
        return ""
    lines = ["Medical Slang NLU Annotations (pre-identified):"]
    for ann in annotations:
        lines.append(
            f'  - "{ann["phrase"]}" -> {ann["code"]} ({ann["display"]}) [{ann["language"]}/{ann["region"]}]'
        )
    return "\n".join(lines)


# Curated AYUSH (Ayurveda, Unani, Siddha, Homeopathy) + allopathic drug class interaction KB
# Adapted & cleaned from vaidya-niti (AFI / WHO monographs; advisory verification prompts only)
_ALLOPATHIC_CLASSES: Dict[str, tuple[str, ...]] = {
    "ssris": ("fluoxetine", "sertraline", "paroxetine", "escitalopram", "citalopram", "fluvoxamine"),
    "antihypertensives": ("amlodipine", "enalapril", "losartan", "telmisartan", "ramipril", "atenolol", "metoprolol", "lisinopril", "nifedipine"),
    "blood_thinners": ("warfarin", "heparin", "enoxaparin", "clopidogrel", "rivaroxaban", "apixaban", "dabigatran", "aspirin"),
    "diabetes_meds": ("metformin", "glimepiride", "gliclazide", "sitagliptin", "vildagliptin", "pioglitazone", "insulin", "empagliflozin", "dapagliflozin"),
    "statins": ("atorvastatin", "rosuvastatin", "simvastatin", "pravastatin"),
    "cns_depressants": ("alprazolam", "diazepam", "lorazepam", "clonazepam", "zolpidem", "tramadol", "codeine", "morphine"),
    "immunosuppressants": ("cyclosporine", "tacrolimus", "azathioprine", "mycophenolate", "prednisolone"),
    "diuretics": ("furosemide", "hydrochlorothiazide", "spironolactone", "torsemide", "indapamide"),
    "iron_supplements": ("ferrous sulfate", "ferrous fumarate", "iron sucrose", "carbonyl iron"),
}

_SEVERITY_RANK = {"critical": 0, "moderate": 1, "informational": 2, "advisory": 2}

_AYUSH_INTERACTIONS: List[tuple[tuple[str, ...], str, tuple[str, ...], str, str, str]] = [
    # --- CRITICAL ---
    (("ashwagandha",), "Ayurveda", ("levothyroxine", "thyroxine"), "critical",
     "Stimulates thyroid hormone via HPT axis modulation; combined with Levothyroxine risks thyrotoxicosis.",
     "Monitor TSH within 2 weeks; consider discontinuing Ashwagandha or adjusting dose."),
    (("guggulu", "guggul"), "Ayurveda", _ALLOPATHIC_CLASSES["blood_thinners"], "critical",
     "Enhances anticoagulant effects by inhibiting platelet aggregation (bleeding risk).",
     "Avoid with Warfarin/anticoagulants; if necessary, increase INR monitoring."),
    (("brahmi",), "Ayurveda", _ALLOPATHIC_CLASSES["ssris"], "critical",
     "Modulates serotonin pathways (5-HT); raises serotonin syndrome risk with SSRIs.",
     "Avoid co-administration; monitor for agitation, hyperthermia, tachycardia."),
    (("arjuna", "arjuna bark"), "Ayurveda", _ALLOPATHIC_CLASSES["antihypertensives"], "critical",
     "Additive hypotensive effect may cause severe hypotension, syncope, or falls.",
     "Monitor BP closely and warn about postural hypotension."),
    (("kuchla",), "Ayurveda", _ALLOPATHIC_CLASSES["cns_depressants"], "critical",
     "Contains strychnine/brucine; unpredictable CNS effects with sedatives or opioids.",
     "Contraindicated without strict Ayurvedic supervision."),
    # --- MODERATE ---
    (("triphala",), "Ayurveda", _ALLOPATHIC_CLASSES["diabetes_meds"], "moderate",
     "Hypoglycemic activity may cause additive blood glucose lowering.",
     "Monitor blood glucose more frequently and educate on hypoglycemia symptoms."),
    (("ashwagandha",), "Ayurveda", _ALLOPATHIC_CLASSES["immunosuppressants"], "moderate",
     "Immunostimulatory effects may counteract immunosuppressive therapy.",
     "Avoid in transplant patients and those on immunosuppressants."),
    (("shankhpushpi",), "Ayurveda", ("phenytoin",), "moderate",
     "May reduce serum Phenytoin levels, risking seizure breakthrough.",
     "Avoid in epilepsy patients on Phenytoin; monitor serum levels."),
    (("haritaki",), "Ayurveda", ("digoxin",), "moderate",
     "Laxative effect can cause hypokalemia, increasing Digoxin toxicity risk.",
     "Monitor serum potassium; avoid chronic concurrent use."),
    (("guduchi", "giloy"), "Ayurveda", _ALLOPATHIC_CLASSES["diabetes_meds"], "moderate",
     "Additive blood-glucose lowering with oral hypoglycemics or insulin.",
     "Monitor blood glucose closely and adjust therapy if needed."),
    (("garcinia", "garcinia cambogia"), "Ayurveda", _ALLOPATHIC_CLASSES["statins"], "moderate",
     "Combined hepatotoxicity risk with statin therapy.",
     "Monitor LFTs if combining; consider avoiding concurrent use."),
    (("shilajit",), "Ayurveda", _ALLOPATHIC_CLASSES["iron_supplements"], "moderate",
     "Fulvic acid significantly enhances iron absorption (iron overload risk).",
     "Monitor serum ferritin if combining."),
    (("turmeric", "haldi", "curcumin", "garlic", "lahsun", "ginger", "adrak", "ginkgo"), "Ayurveda",
     _ALLOPATHIC_CLASSES["blood_thinners"], "moderate",
     "Additive antiplatelet/bleeding risk with blood thinners (dietary amounts usually low risk).",
     "Verify supplement dosage (>500 mg) and monitor for bruising/bleeding."),
    (("karela", "bitter gourd", "methi", "fenugreek", "jamun", "gudmar"), "Ayurveda",
     _ALLOPATHIC_CLASSES["diabetes_meds"], "moderate",
     "Additive blood-glucose lowering (hypoglycemia risk).",
     "Advise closer blood sugar monitoring."),
    (("mulethi", "licorice", "yashtimadhu"), "Ayurveda", _ALLOPATHIC_CLASSES["antihypertensives"], "moderate",
     "Licorice can raise blood pressure and lower potassium.",
     "Verify intake in patients on antihypertensives."),
    (("asgandh",), "Unani", _ALLOPATHIC_CLASSES["cns_depressants"], "moderate",
     "GABAergic activity may enhance sedation with benzodiazepines or sleep aids.",
     "Counsel on drowsiness; avoid driving/operating machinery."),
    (("parpam", "bhasma"), "Siddha", ("chelation", "dimercaprol", "succimer", "penicillamine"), "moderate",
     "Some traditional Bhasma/Parpam preparations contain processed heavy metals (e.g., mercury, arsenic).",
     "Disclose preparation to treating physician and check heavy metal levels."),
    # --- INFORMATIONAL ---
    (("tulsi",), "Ayurveda", ("aspirin",), "informational",
     "Mild anti-platelet activity alongside low-dose Aspirin.",
     "Generally safe; note if patient reports easy bruising."),
    (("shatavari",), "Ayurveda", _ALLOPATHIC_CLASSES["diuretics"], "informational",
     "Mild diuretic effect may enhance fluid loss.",
     "Monitor hydration and electrolytes."),
    (("amla",), "Ayurveda", _ALLOPATHIC_CLASSES["diabetes_meds"], "informational",
     "Mild hypoglycemic property.",
     "Generally safe; monitor glucose initially."),
    (("nux vomica",), "Homeopathy", ("dicyclomine", "drotaverine", "hyoscine", "mebeverine"), "informational",
     "Pharmacological interaction unlikely at 30C+ potency; document for complete record.",
     "No dose adjustment needed."),
]


def check_ayush_interactions(
    rx_items: List[Dict[str, Any]],
    transcript_text: str = "",
) -> List[Dict[str, Any]]:
    """Advisory safety check for AYUSH/herbal remedies vs. allopathic Rx, sorted critical-first."""
    text = (transcript_text or "").strip().lower()
    if not text or not rx_items:
        return []
    salts = [
        f"{item.get('generic_name') or ''} {item.get('drug_name') or ''}".lower()
        for item in rx_items
        if isinstance(item, dict)
    ]
    findings: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for herbs, system, drugs, severity, mechanism, recommendation in _AYUSH_INTERACTIONS:
        matched_herbs = [h for h in herbs if re.search(rf"\b{re.escape(h)}\b", text)]
        if not matched_herbs:
            continue
        for matched_herb in matched_herbs:
            for salt_text in salts:
                matched_drug = next((d for d in drugs if re.search(rf"\b{re.escape(d)}\b", salt_text)), None)
                if not matched_drug:
                    continue
                key = (matched_herb, matched_drug)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    {
                        "rule": "ayush_interaction_advisory",
                        "herb": matched_herb,
                        "ayush_system": system,
                        "drug_match": matched_drug,
                        "severity": severity,
                        "mechanism": mechanism,
                        "recommendation": recommendation,
                        "reason": f"AYUSH advisory ({system}: {matched_herb} + {matched_drug}): {mechanism} {recommendation}",
                    }
                )
    findings.sort(key=lambda f: _SEVERITY_RANK.get(f["severity"], 99))
    return findings
