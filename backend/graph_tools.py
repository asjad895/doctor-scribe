"""LangChain/LangGraph @tool wrappers around standalone deterministic clinical tools.

Used by the ReAct agent loop so the model can reason -> call tool -> observe -> refine.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from langchain_core.tools import tool

from backend.tools.drug_lookup import IndianDrugCatalog
from backend.tools.quote_verify import detect_negation, verify_source_quote
from backend.tools.rule65_math import calculate_total_quantity

_DEFAULT_CSV = Path(__file__).resolve().parent / "data" / "indian_medicine_data.csv"
_CATALOG = IndianDrugCatalog(csv_path=_DEFAULT_CSV if _DEFAULT_CSV.exists() else None)


@tool
def lookup_indian_drug(brand_name: str) -> dict:
    """Look up an Indian medicine brand in the catalog and return its ALL CAPS generic salt & strength."""
    hit = _CATALOG.lookup(brand_name)
    if not hit:
        return {"found": False, "brand_name": brand_name, "note": "Not found; flag needs_verify=true."}
    return {"found": True, "brand_name": brand_name, **hit}


@tool
def calculate_rule65_qty(frequency: str, duration: str, unit_label: str = "tablets") -> dict:
    """Calculate total dispensing quantity per Rule 65(10)(c) from Indian shorthand & English/Hindi duration."""
    qty = calculate_total_quantity(frequency, duration, unit_label=unit_label)
    return {"frequency": frequency, "duration": duration, "total_quantity": qty}


@tool
def check_quote_and_negation(source_quote: str, transcript_text: str) -> dict:
    """Verify a quote appears verbatim in the transcript and check for English/Hinglish negation markers."""
    err = verify_source_quote(source_quote, transcript_text)
    return {
        "verbatim_ok": err is None,
        "error": err,
        "has_negation": detect_negation(source_quote),
    }


CLINICAL_REACT_TOOLS = [lookup_indian_drug, calculate_rule65_qty, check_quote_and_negation]
