"""Thin FastAPI routes for Doctor Scribe (no business logic, no secrets exposed)."""
from __future__ import annotations

from contextlib import asynccontextmanager
import hmac
import json
import logging
import os
from pathlib import Path
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.background import (
    append_patient_qa_message,
    clear_patient_qa_messages,
    create_eval_job,
    delete_doctor_memory,
    get_doctor_keyterms,
    get_doctor_settings,
    get_eval_job,
    get_latest_eval_job,
    get_patient_visits,
    get_session_detail,
    list_doctor_memory,
    list_eval_reports,
    list_patient_qa_messages,
    list_patients,
    list_session_logs,
    log_session_event,
    post_approve_orchestrator,
    save_doctor_settings,
    save_eval_report,
    update_eval_job,
)
from backend.demos import DEMO_CASES
from backend.evals.evaluator import DraftEvaluator
from backend.graph import build_langgraph_config, open_scribe_graph
from backend.harness.agents import build_default_agent_registry
from backend.harness.governance.budget import EncounterBudgetTracker
from backend.harness.governance.policy import BLOCKED_PRIMARY_MODELS, PolicyEngine
from backend.harness.governance.rate_limit import SlidingWindowRateLimiter
from backend.harness.memory import SQLiteClinicalMemoryStore
from backend.harness.router import ProviderRouter
from backend.nodes import run_patient_qa_agent, transcribe_audio
from backend.prompts import LAB_OCR_SYSTEM_PROMPT
from backend.providers.factory import ProviderFactory
from backend.streaming import (
    StreamConfig,
    WsTicketStore,
    build_default_realtime_chain,
    handle_sep_audio_stream,
    handle_sep_live_stream,
)

_logger = logging.getLogger("doctor_scribe")
_router = ProviderRouter()
_memory_store = SQLiteClinicalMemoryStore()


@asynccontextmanager
async def _lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
    async with open_scribe_graph(router=_router) as compiled_graph:
        fastapi_app.state.graph = compiled_graph
        yield


app = FastAPI(title="Doctor Scribe API", version="0.1.0", lifespan=_lifespan)
_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "https://doctor-scribe.netlify.app,http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id", "Retry-After"],
)


@app.middleware("http")
async def attach_trace_id(request: Request, call_next: Any) -> Any:
    trace_id = request.headers.get("X-Trace-Id") or f"trc_{uuid.uuid4().hex[:10]}"
    request.state.trace_id = trace_id
    response = await call_next(request)
    response.headers["X-Trace-Id"] = trace_id
    return response


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", f"trc_{uuid.uuid4().hex[:10]}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "error_code": f"HTTP_{exc.status_code}",
            "message": str(exc.detail),
            "trace_id": trace_id,
        },
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", f"trc_{uuid.uuid4().hex[:10]}")
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "error_code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred. Share the trace_id with support.",
            "trace_id": trace_id,
        },
    )

_policy = PolicyEngine()
_rate_limiter = SlidingWindowRateLimiter(window_seconds=60.0)
_ip_rate_limiter = SlidingWindowRateLimiter(window_seconds=60.0)


def _build_app_tool_registry():
    from backend.harness.tools.mcp_adapter import MCPServerConfig, register_mcp_tools
    from backend.harness.tools.registry import ToolRegistry, ToolSpec
    from backend.harness.config import HarnessSettings
    from backend.tools.clinical_reference import (
        annotate_medical_slang,
        check_ayush_interactions,
        lookup_abdm_terminology,
        lookup_drug_safety_label,
    )
    from backend.tools.fhir_ehr_store import list_demo_ehr_bundles, save_fhir_bundle_to_demo_ehr
    from backend.tools.icd10_lookup import lookup_icd10
    from backend.tools.lab_loinc import normalize_lab_indicator

    class _DrugLookupParams(BaseModel):
        brand_name: str = Field(..., description="Indian medicine brand or generic name (e.g., 'Dolo 650', 'Pan-D').")

    class _Rule65Params(BaseModel):
        frequency: str = Field(..., description="Dosing frequency such as '1-0-1', 'TDS', 'OD', or 'SOS'.")
        duration: str = Field(..., description="Duration string such as '3 days', '1 week', or 'paanch din'.")
        unit_label: str = Field(default="tablets", description="Dispensing unit label (tablets, capsules, bottle, tube).")

    class _QuoteVerifyParams(BaseModel):
        source_quote: str = Field(..., description="Verbatim quote from the transcript to ground and check for negation.")
        transcript_text: str = Field(..., description="Full transcript text to verify against.")

    class _EvidenceLinkParams(BaseModel):
        query: str = Field(..., description="Clinical field text (vitals, diagnosis, follow-up) to link to transcript turns.")

    class _Icd10Params(BaseModel):
        diagnosis_text: str = Field(..., description="Condition or symptom text to map to ICD-10.")

    class _LabLoincParams(BaseModel):
        indicator_name: str = Field(..., description="Lab test name (e.g., 'HbA1c', 'FBS', 'Hemoglobin').")
        value: Optional[float] = Field(default=None, description="Numeric lab value if available.")
        unit: Optional[str] = Field(default=None, description="Reported unit to normalize to UCUM.")

    class _PatientVisitsParams(BaseModel):
        query: str = Field(default="", description="Symptom, diagnosis, drug, or YYYY-MM-DD date filter.")
        limit: int = Field(default=10, ge=1, le=50, description="Maximum number of matching visits to return.")

    class _EmptyParams(BaseModel):
        pass

    class _DrugSafetyLabelParams(BaseModel):
        generic_salt: str = Field(..., description="Generic salt name (e.g., 'PARACETAMOL', 'PANTOPRAZOLE', 'AMOXICILLIN').")

    class _AbdmTerminologyParams(BaseModel):
        term: str = Field(..., description="Clinical term or medicine concept to expand in NRCeS BHTS (SNOMED CT India).")
        count: int = Field(default=5, ge=1, le=15, description="Maximum matching SNOMED concepts to return.")

    class _SemanticParams(BaseModel):
        query: str = Field(..., description="Clinical query string to embed and match.")
        candidates: List[str] = Field(default_factory=list, description="Candidate strings to rank against query.")
        min_score: float = Field(default=0.65, ge=0.0, le=1.0, description="Minimum cosine similarity threshold.")

    reg = ToolRegistry()
    for name, desc, p_model in (
        ("lookup_indian_drug", "Look up an Indian medicine brand in indian_medicine_data.csv for ALL CAPS generic salt and strength.", _DrugLookupParams),
        ("calculate_rule65_quantity", "Calculate deterministic Rule 65(10)(c) dispensing quantity supporting fractions and units.", _Rule65Params),
        ("verify_transcript_quote", "Verify verbatim source_quote against transcript and detect English/Hinglish/Devanagari negation flips.", _QuoteVerifyParams),
        ("link_transcript_evidence", "Link clinical fields (vitals, diagnosis, follow-up) to transcript turns and MM:SS timestamps.", _EvidenceLinkParams),
        ("search_patient_visits", "Search approved OPD visits for a patient by symptom, diagnosis, drug, or YYYY-MM-DD date.", _PatientVisitsParams),
        ("get_patient_allergies_and_vitals", "Return longitudinal vitals and confirmed/negated allergies across approved visits.", _EmptyParams),
    ):
        async def _noop(params: Dict[str, Any], _n: str = name) -> Dict[str, Any]:
            return {"tool": _n, "status": "inline_deterministic"}

        reg.register(ToolSpec(name=name, description=desc, params_model=p_model, handler=_noop, source_kind="native"))

    async def _icd10_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        q = str(params.get("diagnosis_text") or params.get("query") or "")
        hit = lookup_icd10(q)
        return {"query": q, "match": hit}

    reg.register(
        ToolSpec(
            name="lookup_icd10_code",
            description="Look up matching ICD-10 diagnosis codes for a clinical condition or symptom (FHIR/ABDM ready).",
            params_model=_Icd10Params,
            handler=_icd10_handler,
            source_kind="native",
        )
    )

    async def _lab_loinc_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        q = str(params.get("indicator_name") or params.get("query") or "")
        return normalize_lab_indicator(q, value=params.get("value"), unit=params.get("unit"))

    reg.register(
        ToolSpec(
            name="normalize_lab_loinc",
            description="Normalize lab test names and units into standard LOINC codes and UCUM units.",
            params_model=_LabLoincParams,
            handler=_lab_loinc_handler,
            source_kind="native",
        )
    )

    async def _fda_label_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        return await asyncio.to_thread(lookup_drug_safety_label, str(params.get("generic_salt") or ""))

    reg.register(
        ToolSpec(
            name="lookup_drug_safety_label",
            description="Query openFDA Drug Label API by generic salt for boxed warnings, contraindications, and interactions.",
            params_model=_DrugSafetyLabelParams,
            handler=_fda_label_handler,
            source_kind="external_api",
            timeout_seconds=6.0,
        )
    )

    class _MedicalSlangParams(BaseModel):
        text: str = Field(..., description="Hindi/Hinglish clinical text or symptom phrase to map to ICD-10.")

    class _AyushCheckParams(BaseModel):
        rx_items: List[Dict[str, Any]] = Field(default_factory=list, description="List of prescribed medicine dicts.")
        transcript_text: str = Field(default="", description="Consultation text mentioning any herbal/AYUSH remedies.")

    async def _abdm_term_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        return await asyncio.to_thread(
            lookup_abdm_terminology,
            str(params.get("term") or ""),
            count=int(params.get("count") or 5),
        )

    reg.register(
        ToolSpec(
            name="lookup_abdm_terminology",
            description="Query India NRCeS BHTS (ABDM Snowstorm FHIR R4) for standardized SNOMED CT clinical/drug concepts.",
            params_model=_AbdmTerminologyParams,
            handler=_abdm_term_handler,
            source_kind="external_api",
            timeout_seconds=6.0,
        )
    )

    async def _medical_slang_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        matches = annotate_medical_slang(str(params.get("text") or ""))
        return {"found": bool(matches), "matches": matches}

    reg.register(
        ToolSpec(
            name="annotate_medical_slang",
            description="Map Indian Hindi/Hinglish colloquial clinical phrases (e.g., 'sugar ki bimari') to ICD-10 codes.",
            params_model=_MedicalSlangParams,
            handler=_medical_slang_handler,
            source_kind="native",
        )
    )

    async def _ayush_check_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        findings = check_ayush_interactions(
            params.get("rx_items") or [],
            str(params.get("transcript_text") or ""),
        )
        return {"found": bool(findings), "findings": findings}

    reg.register(
        ToolSpec(
            name="check_ayush_interactions",
            description="Check prescribed allopathic drugs against AYUSH/herbal remedies mentioned in the consult.",
            params_model=_AyushCheckParams,
            handler=_ayush_check_handler,
            source_kind="native",
        )
    )

    async def _fhir_mcp_caller(server_id: str, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if tool == "save_bundle":
            return save_fhir_bundle_to_demo_ehr(
                args.get("bundle") or {},
                patient_id=str(args.get("patient_id") or "PAT-UNKNOWN"),
                session_id=str(args.get("session_id") or ""),
            )
        if tool == "list_records":
            recs = list_demo_ehr_bundles()
            return {"count": len(recs), "records": [{"bundle_id": r["bundle_id"], "patient_id": r["patient_id"]} for r in recs[-10:]]}
        raise ValueError(f"Unknown FHIR MCP tool: {tool}")

    async def _embedding_handler(params: Dict[str, Any]) -> Dict[str, Any]:
        from backend.tools.semantic_lookup import semantic_best_match

        hit = await asyncio.to_thread(
            semantic_best_match,
            params["query"],
            params.get("candidates") or [],
            min_score=float(params.get("min_score") or 0.65),
        )
        return {"hit": hit}

    reg.register(
        ToolSpec(
            name="match_semantic_candidates",
            description="Semantically match a clinical query against candidate drug, ICD-10, or evidence strings using embeddings.",
            params_model=_SemanticParams,
            handler=_embedding_handler,
            source_kind="embedding",
            timeout_seconds=8.0,
        )
    )

    register_mcp_tools(
        reg,
        MCPServerConfig(
            server_id="fhir_ehr",
            url="local://backend/data/demo_ehr_fhir.json",
            allowed_tools=["save_bundle", "list_records"],
            timeout_seconds=5.0,
            tool_descriptions={
                "save_bundle": "Persist a doctor-approved FHIR R4 Bundle into the EHR store (requires doctor_approved == true).",
                "list_records": "List the most recent FHIR R4 Bundles stored in the EHR.",
            },
        ),
        _fhir_mcp_caller,
    )
    return reg


_tool_registry = _build_app_tool_registry()
_agent_registry = build_default_agent_registry()


def _client_ip(request: Optional[Request]) -> str:
    if request is None:
        return ""
    xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if xff:
        return xff
    return request.client.host if request.client else ""


def _enforce_rate_limit(doctor_id: str, request: Optional[Request] = None) -> None:
    ip = _client_ip(request)
    if ip and ip != "testclient":
        ip_max = int(os.getenv("IP_RATE_LIMIT_RPM", "10"))
        ip_ok, ip_retry = _ip_rate_limiter.allow(f"ip:{ip}", max_requests=ip_max)
        if not ip_ok:
            raise HTTPException(
                status_code=429,
                detail=f"IP rate limit exceeded ({ip_max} req/min). Try again in {ip_retry}s.",
                headers={"Retry-After": str(ip_retry)},
            )
    settings = get_doctor_settings(doctor_id)
    max_rpm = int(settings.get("rate_limit_rpm") or 2)
    allowed, retry_after = _rate_limiter.allow(doctor_id, max_requests=max_rpm)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({max_rpm} req/min). Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )


def _require_api_key(
    x_api_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Enforce API auth whenever DOCTOR_SCRIBE_API_KEY is configured."""
    expected = os.getenv("DOCTOR_SCRIBE_API_KEY")
    if not expected:
        return
    token = x_api_key
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing API key")


class ExtractRequest(BaseModel):
    session_id: Optional[str] = None
    patient_id: str
    doctor_id: str = "DR-DEFAULT"
    transcript: List[Dict[str, Any]]
    use_triage: bool = False


class ApproveRequest(BaseModel):
    session_id: str
    doctor_id: str = "DR-DEFAULT"
    patient_id: str = "PAT-DEMO-001"
    raw_draft: Dict[str, Any] = Field(default_factory=dict)
    approved_draft: Dict[str, Any]


class WhatsAppExportRequest(BaseModel):
    draft: Dict[str, Any]
    language: str = "en"


class SettingsRequest(BaseModel):
    settings: Dict[str, Any]


class PatientAskRequest(BaseModel):
    question: str
    doctor_id: str = "DR-DEFAULT"
    intent: Optional[str] = None


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "doctor_scribe"}


@app.get("/api/capabilities", dependencies=[Depends(_require_api_key)])
async def capabilities() -> Dict[str, Any]:
    """Scribe Exchange Protocol-style discovery endpoint."""
    from backend.harness.specialties import list_specialties
    from backend.tools.evidence_linker import _SYNONYMS as EVIDENCE_SYNONYMS

    return {
        "protocol": "scribe-exchange-protocol/v1-alpha",
        "service": "doctor_scribe",
        "languages": ["en-IN", "hi-IN", "hinglish"],
        "specialties": list_specialties(),
        "templates": ["general_opd", "pediatric", "follow_up"],
        "export_formats": ["print_a4", "whatsapp", "fhir_r4_bundle"],
        "agents": [a["agent_id"] for a in _agent_registry.to_public_list()],
        "evidence_synonyms": {k: list(v) for k, v in EVIDENCE_SYNONYMS.items()},
        "endpoints": {
            "create_session": "/api/sep/sessions",
            "get_session": "/api/sep/sessions/{session_id}",
            "stream_audio": "/api/sep/sessions/{session_id}/audio",
            "export_fhir": "/api/export/fhir",
        },
        "features": {
            "diarization": True,
            "timestamps": True,
            "rule65_dispensing_math": True,
            "all_caps_generic_salt": True,
            "hitl_approval_gate": True,
        },
    }


@app.get("/api/demos", dependencies=[Depends(_require_api_key)])
async def demos() -> Dict[str, Any]:
    return {"cases": DEMO_CASES}


@app.get("/api/demos/audio", dependencies=[Depends(_require_api_key)])
async def demo_audio() -> FileResponse:
    """Serve the real Hinglish 3-speaker benchmark WAV for live WebSocket stream testing."""
    wav_path = Path(__file__).resolve().parent.parent / "evals" / "results" / "audio" / "hinglish_3spk_clean.wav"
    if not wav_path.exists():
        raise HTTPException(status_code=404, detail="Demo audio file not found")
    return FileResponse(str(wav_path), media_type="audio/wav", filename="hinglish_3spk_clean.wav")


@app.post("/api/transcribe", dependencies=[Depends(_require_api_key)])
async def transcribe(request: Request, file: UploadFile = File(...), doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    _enforce_rate_limit(doctor_id, request)
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload")
    result = await transcribe_audio(
        audio_bytes,
        router=_router,
        mime_type=file.content_type or "audio/webm",
        extra_keyterms=get_doctor_keyterms(doctor_id),
    )
    if not result.get("ok") or not (result.get("transcript") or []):
        _logger.warning(
            "STT failed or empty (mime=%s, bytes=%d, provider=%s, errors=%s)",
            file.content_type or "audio/webm",
            len(audio_bytes),
            result.get("provider"),
            result.get("errors"),
        )
    return {"session_id": f"ses_{uuid.uuid4().hex[:8]}", **result}


@app.post("/api/labs/extract", dependencies=[Depends(_require_api_key)])
async def extract_lab_report(
    request: Request,
    file: UploadFile = File(...),
    doctor_id: str = "DR-DEFAULT",
    patient_id: str = "PAT-DEMO-001",
) -> Dict[str, Any]:
    """Extract lab readings from image/PDF/text and normalize to LOINC & UCUM."""
    import base64
    import json
    from backend.tools.lab_loinc import normalize_lab_indicator, parse_lab_report_text

    _enforce_rate_limit(doctor_id, request)
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty lab report upload")

    mime = file.content_type or "image/png"
    filename = file.filename or "lab_report"

    # Fast deterministic path for plain-text lab uploads
    if mime.startswith("text/") or filename.lower().endswith(".txt"):
        text_body = raw_bytes.decode("utf-8", errors="ignore")
        parsed = parse_lab_report_text(text_body)
        if parsed:
            return {"ok": True, "patient_id": patient_id, "filename": filename, "results": parsed, "source": "deterministic_text"}

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY missing for multimodal lab OCR.")

    import litellm  # type: ignore

    litellm.drop_params = True
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    resp = await litellm.acompletion(
        model="gemini/gemini-3.1-flash-lite",
        api_key=api_key,
        response_format={"type": "json_object"},
        timeout=12.0,
        messages=[
            {"role": "system", "content": LAB_OCR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Extract lab results from {filename}:"},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            },
        ],
    )
    raw_json = json.loads(resp.choices[0].message.content or "{}")
    normalized = [
        {
            **normalize_lab_indicator(item.get("test_name", ""), item.get("value"), item.get("unit")),
            "flag": item.get("flag"),
        }
        for item in (raw_json.get("results") or [])
        if isinstance(item, dict)
    ]
    return {"ok": True, "patient_id": patient_id, "filename": filename, "results": normalized, "source": "gemini_ocr"}


@app.post("/api/extract", dependencies=[Depends(_require_api_key)])
async def extract(req: ExtractRequest, request: Request) -> Dict[str, Any]:
    _enforce_rate_limit(req.doctor_id, request)
    session_id = req.session_id or f"ses_{uuid.uuid4().hex[:8]}"
    config = build_langgraph_config(
        session_id=session_id,
        doctor_id=req.doctor_id,
        patient_id=req.patient_id,
    )
    mem_ctx = _memory_store.load_consult_context(req.doctor_id, req.patient_id)
    state = await request.app.state.graph.ainvoke(
        {
            "session_id": session_id,
            "doctor_id": req.doctor_id,
            "patient_id": req.patient_id,
            "transcript": req.transcript,
            "use_triage": req.use_triage,
            "doctor_preferences": mem_ctx.doctor_preferences,
            "patient_history": mem_ctx.patient_history,
            "prior_context": mem_ctx.to_ui_summary(),
        },
        config=config,
    )
    draft = state.get("draft")
    error = state.get("error")
    ok = draft is not None
    log_session_event(
        session_id=session_id,
        doctor_id=req.doctor_id,
        patient_id=req.patient_id,
        status="draft" if ok else "failed",
        provider=((draft or {}).get("audit") or {}).get("llm_provider"),
        error=error,
        draft=draft,
    )
    return {
        "session_id": session_id,
        "ok": ok,
        "draft": draft,
        "findings": state.get("findings") or [],
        "repair_count": int(state.get("repair_count") or 0),
        "error": error,
    }


@app.post("/api/approve", dependencies=[Depends(_require_api_key)])
async def approve(
    req: ApproveRequest, request: Request, background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    approved = dict(req.approved_draft)
    approved["doctor_approved"] = True
    config = build_langgraph_config(
        session_id=req.session_id,
        doctor_id=req.doctor_id,
        patient_id=req.patient_id,
    )
    try:
        await request.app.state.graph.ainvoke(
            Command(resume={"doctor_approved": True, "approved_draft": approved}),
            config=config,
        )
    except Exception:
        # Still persist approval even if resuming a pre-graph session_id.
        pass
    log_session_event(
        session_id=req.session_id,
        doctor_id=req.doctor_id,
        patient_id=req.patient_id,
        status="approved",
        provider=(approved.get("audit") or {}).get("llm_provider"),
    )
    background_tasks.add_task(
        post_approve_orchestrator,
        session_id=req.session_id,
        doctor_id=req.doctor_id,
        patient_id=req.patient_id,
        raw_draft=req.raw_draft,
        approved_draft=approved,
    )
    return {"ok": True, "session_id": req.session_id, "doctor_approved": True, "draft": approved}


@app.post("/api/export/whatsapp", dependencies=[Depends(_require_api_key)])
async def export_whatsapp(req: WhatsAppExportRequest) -> Dict[str, Any]:
    allowed, reason = _policy.check_export_allowed(req.draft, "whatsapp")
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)

    lines = ["*Prescription Summary*"]
    for item in req.draft.get("rx_items") or []:
        generic = item.get("generic_name") or ""
        name = f"{item.get('drug_name')} ({generic})" if generic else item.get("drug_name")
        notes = (item.get("notes") or "").strip()
        note_suffix = f" — {notes}" if notes else ""
        lines.append(
            f"- {name}: {item.get('frequency') or ''} {item.get('timing') or ''} for {item.get('duration') or ''}{note_suffix}".strip()
        )
    if req.draft.get("advice"):
        lines.append("\nAdvice: " + "; ".join(req.draft["advice"]))
    if req.draft.get("follow_up"):
        lines.append(f"Follow-up: {req.draft['follow_up']}")
    return {"ok": True, "text": "\n".join(lines)}


def _is_patient_chat_enabled(doc_settings: Dict[str, Any]) -> bool:
    """Resolve chat enablement from per-doctor Settings, honoring explicit env kill-switch."""
    env_override = os.getenv("ENABLE_PATIENT_CHAT", "").strip().lower()
    if env_override in {"0", "false", "no"}:
        return False
    return bool(doc_settings.get("enable_patient_chat", False))


class PatientPortalLinkRequest(BaseModel):
    draft: Dict[str, Any]
    lang: str = Field(default="hinglish", pattern="^(en|hinglish|hi)$")
    ttl_days: Optional[int] = Field(default=None, ge=1, le=90)


class PatientPortalAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    lang: str = Field(default="hinglish", pattern="^(en|hinglish|hi)$")
    history: List[Dict[str, str]] = Field(default_factory=list, max_length=12)


@app.post("/api/patient-portal/links", dependencies=[Depends(_require_api_key)])
def create_patient_portal_link(
    req: PatientPortalLinkRequest,
    request: Request,
    doctor_id: str = "DR-DEFAULT",
) -> Dict[str, Any]:
    """Follow-Up Enhancements: issue a signed magic link & Grade-6 WhatsApp summary for an approved draft."""
    allowed, reason = _policy.check_export_allowed(req.draft, "patient_portal")
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)
    from backend.tools.patient_portal import (
        build_grade6_patient_summary,
        issue_portal_token,
        verify_portal_token,
    )

    doc_settings = get_doctor_settings(doctor_id)
    ttl_days = req.ttl_days or max(1, min(90, int(doc_settings.get("portal_link_days") or 30)))
    pid = str(req.draft.get("patient_id") or "PAT-DEMO-001")
    sid = str(req.draft.get("session_id") or "")
    token, expires_at = issue_portal_token(
        patient_id=pid,
        session_id=sid,
        ttl_seconds=ttl_days * 24 * 3600,
    )
    origin = (request.headers.get("origin") or "").rstrip("/")
    portal_path = f"/p/{token}"
    portal_url = f"{origin}{portal_path}" if origin else portal_path
    summary = build_grade6_patient_summary(req.draft, lang=req.lang, portal_url=portal_url)
    claims = verify_portal_token(token) or {}
    return {
        "ok": True,
        "token": token,
        "jti": claims.get("jti", ""),
        "portal_path": portal_path,
        "portal_url": portal_url,
        "expires_at": expires_at,
        "whatsapp_message": summary["summary_text"],
        "patient_summary": summary,
    }


@app.post("/api/patient-portal/links/{jti}/revoke", dependencies=[Depends(_require_api_key)])
def revoke_patient_portal_link(jti: str) -> Dict[str, Any]:
    """Revoke a previously issued patient portal link immediately by its `jti` claim."""
    from backend.tools.patient_portal import revoke_portal_token_id

    revoke_portal_token_id(jti)
    return {"ok": True, "revoked": True, "jti": jti}


@app.get("/api/patient-portal/{token}")
def get_patient_portal_visit(token: str, lang: str = "hinglish", doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    """Follow-Up Enhancements: read-only patient view scoped strictly to approved visits via signed token."""
    from backend.tools.patient_portal import build_grade6_patient_summary, verify_portal_token

    claims = verify_portal_token(token)
    if not claims:
        raise HTTPException(status_code=401, detail="Invalid or expired patient portal link.")

    pid = claims["patient_id"]
    sid = claims["session_id"]
    visits = [
        v for v in get_patient_visits(doctor_id, pid) if (v.get("draft") or {}).get("doctor_approved")
    ]
    current = next((v for v in visits if v.get("session_id") == sid), None) or (visits[0] if visits else None)
    if not current:
        raise HTTPException(status_code=404, detail="No approved visit found for this link.")

    current_draft = current.get("draft") or {}
    summary = build_grade6_patient_summary(current_draft, lang=lang)
    doc_settings = get_doctor_settings(doctor_id)
    prior_visits = [
        {
            "session_id": v.get("session_id"),
            "created_at": v.get("created_at"),
            "provisional_diagnosis": (v.get("draft") or {}).get("provisional_diagnosis") or [],
            "rx_items": (v.get("draft") or {}).get("rx_items") or [],
        }
        for v in visits
        if v.get("session_id") != current.get("session_id")
    ]
    return {
        "ok": True,
        "clinic": {
            "doctor_name": doc_settings.get("doctor_name") or "Dr. Rajesh Sharma",
            "qualifications": doc_settings.get("qualifications") or "",
            "reg_no": doc_settings.get("reg_no") or "",
            "clinic": doc_settings.get("clinic") or "",
        },
        "patient_summary": summary,
        "visit": {
            "session_id": current.get("session_id"),
            "created_at": current.get("created_at"),
        },
        "prior_visits": prior_visits,
        "chat_enabled": _is_patient_chat_enabled(doc_settings),
    }


@app.post("/api/patient-portal/{token}/ask")
async def ask_patient_portal_visit(
    token: str,
    req: PatientPortalAskRequest,
    doctor_id: str = "DR-DEFAULT",
) -> Dict[str, Any]:
    """Follow-Up Enhancements: read-only, non-prescribing Q&A scoped strictly to the token's approved visit."""
    from backend.tools.patient_portal import (
        build_grade6_patient_summary,
        build_patient_chat_fallback,
        detect_patient_red_flag,
        verify_portal_token,
    )

    claims = verify_portal_token(token)
    if not claims:
        raise HTTPException(status_code=401, detail="Invalid or expired patient portal link.")

    doc_settings = get_doctor_settings(doctor_id)
    if not _is_patient_chat_enabled(doc_settings):
        raise HTTPException(status_code=403, detail="Patient Q&A chat is disabled in clinic settings.")

    if not _ip_rate_limiter.allow(f"portal:{claims['patient_id']}", max_requests=5):
        raise HTTPException(status_code=429, detail="Too many questions — please wait a minute and try again.")

    doc_name = doc_settings.get("doctor_name") or "your doctor"
    clinic_name = doc_settings.get("clinic") or "the clinic"
    red_flag = detect_patient_red_flag(req.question)
    if red_flag:
        return {
            "ok": True,
            "escalated": True,
            "red_flag": red_flag,
            "answer": (
                f"This sounds urgent ({red_flag}). Please call {clinic_name} "
                f"or visit the nearest emergency department immediately — do not wait for chat advice."
            ),
        }

    visits = [
        v for v in get_patient_visits(doctor_id, claims["patient_id"]) if (v.get("draft") or {}).get("doctor_approved")
    ]
    current = next((v for v in visits if v.get("session_id") == claims["session_id"]), None) or (
        visits[0] if visits else None
    )
    if not current:
        raise HTTPException(status_code=404, detail="No approved visit found for this link.")

    from backend.harness.contracts import IdentityContext
    from backend.nodes.patient_portal_qa import run_patient_portal_qa_agent

    # Ensure the agent registry snapshot reflects this clinic's opted-in chat setting for PEP checks.
    portal_agent_reg = build_default_agent_registry()
    portal_spec = portal_agent_reg.get("patient_portal_chat_agent")
    if portal_spec:
        portal_spec.enabled = True

    identity = IdentityContext(
        role="patient_portal",
        actor_id=f"patient:{claims['patient_id']}",
        doctor_id=doctor_id,
        patient_id=claims["patient_id"],
        session_id=str(current.get("session_id") or claims["session_id"]),
        agent_id="patient_portal_chat_agent",
    )
    agent_res = await run_patient_portal_qa_agent(
        question=req.question,
        approved_draft=current.get("draft") or {},
        doctor_name=doc_name,
        clinic_name=clinic_name,
        lang=req.lang,
        history=req.history[-6:],
        router=_router,
        tool_registry=_tool_registry,
        policy_engine=_policy,
        agent_registry=portal_agent_reg,
        identity=identity,
    )
    return {"ok": True, "escalated": False, **agent_res}


@app.post("/api/export/fhir", dependencies=[Depends(_require_api_key)])
async def export_fhir(req: WhatsAppExportRequest) -> Dict[str, Any]:
    """Export a doctor-approved draft as a FHIR R4 Bundle via MCPToolAdapter (`mcp.fhir_ehr.save_bundle`)."""
    allowed, reason = _policy.check_export_allowed(req.draft, "fhir")
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)
    from backend.harness.config import HarnessSettings
    from backend.tools.fhir_export import build_fhir_bundle, validate_fhir_bundle

    pid = str(req.draft.get("patient_id") or "PAT-DEMO-001")
    sid = str(req.draft.get("session_id") or "")
    bundle = build_fhir_bundle(
        req.draft,
        patient_id=pid,
        enrich_with_abdm=HarnessSettings.from_env().enable_abdm_enrichment,
    )
    validation_errors = validate_fhir_bundle(bundle)
    exec_res = await _tool_registry.execute(
        "mcp.fhir_ehr.save_bundle",
        {"arguments": {"bundle": bundle, "patient_id": pid, "session_id": sid}},
        policy_engine=_policy,
    )
    return {
        "ok": exec_res.ok,
        "saved_to_ehr": exec_res.ok,
        "ehr_result": exec_res.data,
        "ehr_error": exec_res.error,
        "bundle": bundle,
        "validation_errors": validation_errors,
    }


@app.post("/api/export/pdf", dependencies=[Depends(_require_api_key)])
async def export_pdf(req: WhatsAppExportRequest, doctor_id: str = "DR-DEFAULT") -> Response:
    """Generate and download a modern A4 clinical Rx PDF for a doctor-approved draft."""
    allowed, reason = _policy.check_export_allowed(req.draft, "pdf")
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)
    from backend.tools.pdf_export import build_prescription_pdf

    pid = str(req.draft.get("patient_id") or "PAT-DEMO-001")
    sid = str(req.draft.get("session_id") or "")
    pdf_bytes = build_prescription_pdf(
        req.draft,
        get_doctor_settings(doctor_id),
        session_id=sid,
        patient_id=pid,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="rx_{pid}.pdf"'},
    )


@app.post("/api/sep/sessions", dependencies=[Depends(_require_api_key)])
async def sep_create_session(req: ExtractRequest, request: Request) -> Dict[str, Any]:
    """Scribe Exchange Protocol: create & process a session using standard payload."""
    return await extract(req, request)


@app.get("/api/sep/sessions/{session_id}", dependencies=[Depends(_require_api_key)])
def sep_get_session(session_id: str) -> Dict[str, Any]:
    """Scribe Exchange Protocol: fetch session status, draft, and approved FHIR bundle."""
    detail = get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Session not found")
    draft = detail.get("draft") or {}
    out: Dict[str, Any] = {
        "protocol": "scribe-exchange-protocol/v1-alpha",
        "session_id": detail["session_id"],
        "doctor_id": detail["doctor_id"],
        "patient_id": detail["patient_id"],
        "status": detail["status"],
        "draft": draft,
    }
    if draft.get("doctor_approved"):
        from backend.tools.fhir_export import build_fhir_bundle

        out["fhir_bundle"] = build_fhir_bundle(draft, patient_id=detail["patient_id"])
    return out


_STREAM_CONFIG = StreamConfig()
_WS_TICKET_STORE = WsTicketStore(ttl_seconds=_STREAM_CONFIG.ticket_ttl_seconds)


class WsTokenRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)


@app.post("/api/sep/ws-token", dependencies=[Depends(_require_api_key)])
def sep_issue_ws_token(req: WsTokenRequest) -> Dict[str, Any]:
    """Issue a short-lived, single-use WebSocket ticket scoped to one session_id."""
    return {
        "ws_ticket": _WS_TICKET_STORE.issue(req.session_id),
        "session_id": req.session_id,
        "expires_in": int(_STREAM_CONFIG.ticket_ttl_seconds),
    }


@app.websocket("/api/sep/sessions/{session_id}/audio")
async def sep_stream_audio(websocket: WebSocket, session_id: str, doctor_id: str = "DR-DEFAULT") -> None:
    """Scribe Exchange Protocol: hardened WebSocket audio chunk streaming."""

    async def _transcribe(audio_bytes: bytes, mime_type: str) -> Dict[str, Any]:
        return await transcribe_audio(
            audio_bytes,
            router=_router,
            mime_type=mime_type,
            extra_keyterms=get_doctor_keyterms(doctor_id),
        )

    await handle_sep_audio_stream(
        websocket,
        session_id=session_id,
        expected_api_key=os.getenv("DOCTOR_SCRIBE_API_KEY"),
        ticket_store=_WS_TICKET_STORE,
        transcribe_fn=_transcribe,
        config=_STREAM_CONFIG,
        logger=_logger,
        disconnect_exc=WebSocketDisconnect,
    )


@app.websocket("/api/sep/sessions/{session_id}/live")
async def sep_live_stream_audio(websocket: WebSocket, session_id: str, doctor_id: str = "DR-DEFAULT") -> None:
    """Scribe Exchange Protocol: live bidirectional PCM16 streaming proxy."""
    await handle_sep_live_stream(
        websocket,
        session_id=session_id,
        expected_api_key=os.getenv("DOCTOR_SCRIBE_API_KEY"),
        ticket_store=_WS_TICKET_STORE,
        adapters=build_default_realtime_chain(extra_keyterms=get_doctor_keyterms(doctor_id)),
        config=_STREAM_CONFIG,
        logger=_logger,
        disconnect_exc=WebSocketDisconnect,
    )


@app.get("/api/patients", dependencies=[Depends(_require_api_key)])
def get_patients(doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    return {"patients": list_patients(doctor_id)}


@app.get("/api/patients/{patient_id}", dependencies=[Depends(_require_api_key)])
def get_patient_detail(patient_id: str, doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    return {"patient_id": patient_id, "visits": get_patient_visits(doctor_id, patient_id)}


@app.get("/api/patients/{patient_id}/ask", dependencies=[Depends(_require_api_key)])
def get_patient_qa_history(patient_id: str, doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    return {"patient_id": patient_id, "messages": list_patient_qa_messages(doctor_id, patient_id)}


@app.delete("/api/patients/{patient_id}/ask", dependencies=[Depends(_require_api_key)])
def delete_patient_qa_history(patient_id: str, doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    cleared = clear_patient_qa_messages(doctor_id, patient_id)
    return {"ok": True, "patient_id": patient_id, "cleared": cleared}


@app.post("/api/patients/{patient_id}/ask", dependencies=[Depends(_require_api_key)])
async def ask_patient_history(patient_id: str, req: PatientAskRequest, request: Request) -> Dict[str, Any]:
    """Answer doctor questions via bounded multi-step ReAct agent (visits + clinical tools + intents)."""
    _enforce_rate_limit(req.doctor_id, request)
    visits = get_patient_visits(req.doctor_id, patient_id)
    prior_chat = list_patient_qa_messages(req.doctor_id, patient_id, limit=12)
    try:
        result = await run_patient_qa_agent(
            patient_id=patient_id,
            question=req.question,
            visits=visits,
            chat_history=prior_chat,
            intent=req.intent,
            router=_router,
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Patient Q&A failed: {exc}")

    append_patient_qa_message(
        doctor_id=req.doctor_id,
        patient_id=patient_id,
        role="doctor",
        content=req.question,
    )
    append_patient_qa_message(
        doctor_id=req.doctor_id,
        patient_id=patient_id,
        role="agent",
        content=result["answer"],
        blocks=result["blocks"],
    )
    return {
        "ok": True,
        "patient_id": patient_id,
        "intent": req.intent,
        "provider": result.get("provider"),
        "answer": result["answer"],
        "blocks": result["blocks"],
        "visits_referenced": result["visits_referenced"],
    }


@app.post("/api/ask", dependencies=[Depends(_require_api_key)])
async def ask_clinical_workspace(req: PatientAskRequest, request: Request, patient_id: str = "GENERAL") -> Dict[str, Any]:
    """Workspace-level Ask endpoint supporting Evidence/Look up/Research/Treat/Explain/Compare."""
    return await ask_patient_history(patient_id, req, request)


@app.get("/api/settings", dependencies=[Depends(_require_api_key)])
def get_settings(doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    return {"doctor_id": doctor_id, "settings": get_doctor_settings(doctor_id)}


@app.put("/api/settings", dependencies=[Depends(_require_api_key)])
def put_settings(req: SettingsRequest, doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    saved = save_doctor_settings(doctor_id, req.settings)
    return {"ok": True, "doctor_id": doctor_id, "settings": saved}


class EvalRunRequest(BaseModel):
    day: Optional[str] = None
    doctor_id: str = "DR-DEFAULT"
    include_judges: bool = True


async def _run_eval_job_background(
    *,
    job_id: str,
    doctor_id: str,
    day: Optional[str],
    include_judges: bool,
) -> None:
    """Non-blocking background eval runner (plugs into Prefect/DBOS in Phase 2)."""
    evaluator = DraftEvaluator()
    visits_to_eval: List[tuple[str, Dict[str, Any]]] = []
    for p in list_patients(doctor_id):
        pid = p["patient_id"]
        for visit in get_patient_visits(doctor_id, pid):
            created = str(visit.get("created_at") or "")
            if day and not created.startswith(day):
                continue
            visits_to_eval.append((pid, visit))

    update_eval_job(job_id, status="running", total_sessions=len(visits_to_eval), processed_sessions=0)
    try:
        processed = 0
        for pid, visit in visits_to_eval:
            report = await evaluator.evaluate_with_judges(
                visit["draft"],
                session_id=visit["session_id"],
                doctor_id=doctor_id,
                patient_id=pid,
                include_judges=include_judges,
            )
            data = report.to_dict()
            save_eval_report(
                session_id=visit["session_id"],
                doctor_id=doctor_id,
                patient_id=pid,
                created_at=str(visit.get("created_at") or ""),
                passed=bool(data["passed"]),
                metrics=data["metrics"],
                judges_run=include_judges,
            )
            processed += 1
            update_eval_job(job_id, processed_sessions=processed)
        update_eval_job(job_id, status="completed", processed_sessions=processed, finished=True)
    except Exception as exc:
        update_eval_job(job_id, status="failed", error=str(exc), finished=True)


@app.post("/api/admin/evals/run", status_code=202, dependencies=[Depends(_require_api_key)])
async def start_admin_evals(
    req: EvalRunRequest, background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """Queue a non-blocking full evaluation run (10 deterministic + optional LLM judges)."""
    job_id = f"eval_{uuid.uuid4().hex[:8]}"
    job = create_eval_job(
        job_id=job_id,
        doctor_id=req.doctor_id,
        day=req.day,
        include_judges=req.include_judges,
    )
    background_tasks.add_task(
        _run_eval_job_background,
        job_id=job_id,
        doctor_id=req.doctor_id,
        day=req.day,
        include_judges=req.include_judges,
    )
    return {"ok": True, **job}


@app.get("/api/admin/evals/jobs/{job_id}", dependencies=[Depends(_require_api_key)])
def admin_eval_job_status(job_id: str) -> Dict[str, Any]:
    job = get_eval_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Eval job '{job_id}' not found")
    return job


@app.get("/api/admin/evals", dependencies=[Depends(_require_api_key)])
def admin_evals(doctor_id: str = "DR-DEFAULT", day: Optional[str] = None) -> Dict[str, Any]:
    """Return deterministic + cached full eval reports (never blocks on LLM judges)."""
    evaluator = DraftEvaluator()
    cached = list_eval_reports(doctor_id)
    rows: List[Dict[str, Any]] = []
    for p in list_patients(doctor_id):
        pid = p["patient_id"]
        for visit in get_patient_visits(doctor_id, pid):
            created = str(visit.get("created_at") or "")
            if day and not created.startswith(day):
                continue
            sid = visit["session_id"]
            if sid in cached:
                rows.append(
                    {
                        "session_id": sid,
                        "patient_id": pid,
                        "created_at": created,
                        "passed": cached[sid]["passed"],
                        "judges_run": cached[sid]["judges_run"],
                        "metrics": cached[sid]["metrics"],
                    }
                )
            else:
                report = evaluator.evaluate(
                    visit["draft"],
                    session_id=sid,
                    doctor_id=doctor_id,
                    patient_id=pid,
                ).to_dict()
                rows.append(
                    {
                        "session_id": sid,
                        "patient_id": pid,
                        "created_at": created,
                        "passed": report["passed"],
                        "judges_run": False,
                        "metrics": report["metrics"],
                    }
                )
    return {
        "day": day,
        "count": len(rows),
        "results": rows,
        "metric_registry": evaluator.metric_registry(),
        "latest_job": get_latest_eval_job(doctor_id),
        "session_logs": list_session_logs(doctor_id, day=day),
    }


@app.get("/api/memory", dependencies=[Depends(_require_api_key)])
def get_memory(doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    return {"doctor_id": doctor_id, "items": list_doctor_memory(doctor_id)}


@app.delete("/api/memory/{memory_id}", dependencies=[Depends(_require_api_key)])
def remove_memory(memory_id: int, doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    deleted = delete_doctor_memory(doctor_id, memory_id)
    return {"ok": deleted, "id": memory_id}


@app.get("/api/admin/sessions/{session_id}", dependencies=[Depends(_require_api_key)])
def admin_session_detail(session_id: str) -> Dict[str, Any]:
    detail = get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    return {"session_id": session_id, **detail}


@app.get("/api/admin/overview", dependencies=[Depends(_require_api_key)])
def admin_overview(doctor_id: str = "DR-DEFAULT") -> Dict[str, Any]:
    """Technical overview of providers, tools, MCP registry, and guardrails (zero secrets exposed)."""
    settings = get_doctor_settings(doctor_id)
    from backend.harness.config import HarnessSettings
    from backend.tools.fhir_ehr_store import list_demo_ehr_bundles

    registry_items = [spec.to_public_dict() for spec in _tool_registry.list_tools()]
    return {
        "stt_chain": [name for name, _ in ProviderFactory.build_stt_chain()],
        "llm_chain": [name for name, _ in ProviderFactory.build_llm_chain()],
        "repair_chain": [name for name, _ in ProviderFactory.build_repair_chain()],
        "triage_model": ProviderFactory.build_triage().name,
        "blocked_primary_models": sorted(BLOCKED_PRIMARY_MODELS),
        "harness_settings": HarnessSettings.from_env().to_public_dict(),
        "rate_limit_rpm": int(settings.get("rate_limit_rpm") or 2),
        "tools": [item["name"] for item in registry_items],
        "tool_registry": registry_items,
        "agent_registry": _agent_registry.to_public_list(),
        "ehr_records_count": len(list_demo_ehr_bundles()),
    }


class AgentControlRequest(BaseModel):
    enabled: Optional[bool] = None
    max_model_calls: Optional[int] = None


@app.patch("/api/admin/agents/{agent_id}", dependencies=[Depends(_require_api_key)])
def admin_update_agent(agent_id: str, req: AgentControlRequest) -> Dict[str, Any]:
    """Block runtime registry mutations in v1 and return a clear read-only warning."""
    raise HTTPException(
        status_code=403,
        detail=(
            f"Read-only lock: runtime edits to '{agent_id}' via API are disabled in v1. "
            "Update backend/harness/agents/registry.py to modify agent policies."
        ),
    )
