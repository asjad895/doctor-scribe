"""Local demo FHIR R4 EHR JSON store for MCP `fhir_ehr` server."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

_DEFAULT_EHR_PATH = Path(__file__).resolve().parent.parent / "data" / "demo_ehr_fhir.json"


def list_demo_ehr_bundles(store_path: Path = _DEFAULT_EHR_PATH) -> List[Dict[str, Any]]:
    if not store_path.exists():
        return []
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_fhir_bundle_to_demo_ehr(
    bundle: Dict[str, Any],
    *,
    patient_id: str,
    session_id: str = "",
    store_path: Path = _DEFAULT_EHR_PATH,
) -> Dict[str, Any]:
    """Persist an approved FHIR R4 Bundle to the local demo EHR JSON file."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    records = list_demo_ehr_bundles(store_path)
    bundle_id = str(bundle.get("id") or f"bundle-{len(records) + 1}")
    record = {
        "bundle_id": bundle_id,
        "patient_id": patient_id,
        "session_id": session_id,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "resource_count": len(bundle.get("entry") or []),
        "bundle": bundle,
    }
    records.append(record)
    store_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "saved": True,
        "bundle_id": bundle_id,
        "patient_id": patient_id,
        "resource_count": record["resource_count"],
        "store_path": str(store_path.name),
        "total_ehr_records": len(records),
    }
