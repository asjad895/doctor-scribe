# Doctor Scribe — Tool Registry, Catalog Search & Rules Architecture

## 1. Boundary Rule (JobPilot Pattern)
- **`backend/tools/`** — Raw, standalone deterministic tools (`drug_lookup.py`, `rule65_math.py`, `quote_verify.py`). **Never** imports `backend.harness.*`.
- **`backend/harness/tools/`** — `ToolRegistry`, `ToolSpec`, `CircuitBreaker`, and `MCPToolAdapter`. Wraps raw tools and external MCP servers with schemas, policies, and timeouts.

## 2. Execution Flow (`ToolRegistry.execute`)

```mermaid
flowchart LR
    CALL["Caller (safety_gate / pipeline)"] --> LOOK["1. Lookup ToolSpec"]
    LOOK --> POL["2. PolicyEngine.check_tool_call()"]
    POL --> CB{"3. CircuitBreaker open?"}
    CB -- "Yes" --> FAIL["Return ok=False (fast fail)"]
    CB -- "No" --> VAL["4. Pydantic params_model validate"]
    VAL --> RUN["5. asyncio.wait_for(handler, timeout)"]
    RUN -- "OK" --> OK["record_success() → ToolExecutionResult(ok=True)"]
    RUN -- "Err/Timeout" --> ERR["record_failure() → ToolExecutionResult(ok=False)"]
```

## 3. Drug / Medicine Catalog Search Pipeline (`drug_lookup.py`)
1. **Exact Match (`O(1)`):** Lowercased brand lookup (e.g., `"dolo 650"` → `PARACETAMOL`, score `100.0`).
2. **Fuzzy Match (`≥85%`):** `RapidFuzz` (`fuzz.WRatio`) when installed, else Python `difflib.get_close_matches`—catches speech/STT typos (e.g., `"augmntin 625"`).
3. **Catalog Source:** `catalog.load_csv(path)` loads the MIT-licensed `Indian-Medicine-Dataset` (200K+ brands) or any hospital's custom formulary CSV. Minimal seed map used offline when no CSV is present.
4. **Optional Semantic Fallback:** If exact + fuzzy miss, optionally query `Gemini Embedding 2` via `ToolRegistry`.
5. **Hard Safety Override (`FR-08`):** The LLM's generic name is **always replaced** by the catalog's verified **`ALL CAPS`** salt name. Unmatched brands set `needs_verify: true` (never silently guessed).

## 4. Domain-Specific Rules vs. Prompts
| Layer | Lives Where | Responsibility |
| :--- | :--- | :--- |
| **Static Prompt Prefix** | `backend/providers/llm_litellm.py` | Hinglish/English mixed script, `speaker_roles` (>2 speakers), verbatim `source_quote`, doctor-only Rx, self-corrections, strict JSON schema (cached for ~97.5% input discount). |
| **Deterministic Code Rules** | `backend/tools/` + `EvidenceLedger` | `ALL CAPS` generic salt (`FR-08`), `Rule 65(10)(c)` quantity math (`FR-09`), verbatim `source_quote` match, English/Hinglish negation-flip sweep (`nahi`, `mat dena`, `denies`, `no`), >2 speaker doctor-only attribution. |
| **3-Layer Failure Ratchet** | `AGENTS.md` + `EvidenceLedger` + tests | When `post_approve_orchestrator` catches a `spelling_brand` or `factual_error` edit, add: (1) 1-line prompt rule or CSV alias, (2) deterministic validator, (3) unit test. |

## 5. Adding a New Tool or Hospital MCP Integration (Zero `pipeline.py` Changes)
- **Native Tool:** Write function in `backend/tools/`, define a Pydantic `params_model`, call `registry.register(ToolSpec(...))`.
- **External MCP Server (ABDM / HIS / EMR / Pharmacy):** Call `register_mcp_tools(registry, MCPServerConfig(...), caller)` in `backend/harness/tools/mcp_adapter.py`. All MCP tools automatically inherit `PolicyEngine`, Pydantic validation, timeouts, and `CircuitBreaker`.
- **Phase 1.5 / Phase 2 Interop Extensions:**
  - **Clinic Formulary Lexicon:** Custom clinic brands from `doctor_settings.clinic_formulary` feed both `<doctor_preferences>` and `SarvamSaarasSTT` `keyterms`.
  - **Demo FHIR EHR MCP (`mcp.fhir_ehr.save_bundle`, `mcp.fhir_ehr.list_records`):** Registered in `ToolRegistry` via `MCPToolAdapter`, persisting validated FHIR R4 Bundles to `backend/data/demo_ehr_fhir.json` and visible in **Admin → Harness Tool & MCP Registry**.
  - **Scribe Exchange Protocol (`MedScribeAlliance/scribe-emr-protocol`):** `GET /api/capabilities`, `POST /api/sep/sessions`, `GET /api/sep/sessions/{session_id}`, and `WS /api/sep/sessions/{session_id}/audio`.
  - **Phase 2 Live EHR (`HealthChain` `FHIRToolkit`):** Swap `demo_ehr_fhir.json` caller for a live Medplum / Epic / CARE FHIR MCP server with zero graph changes.

## 6. MCP Security & Context Hygiene
- **Prompt-injection defense:** Only allowlist reviewed tools (`MCPServerConfig.allowed_tools`); never inject raw untrusted MCP tool descriptions straight into clinical prompts.
- **Progressive disclosure & focused menu:** Never dump all MCP schemas at startup; keep ≤10 focused tools visible only when needed.
- **Tool-call offloading:** Keep full transcripts/logs in `SqliteSaver`/disk and pass only the needed slice into any LLM call.
