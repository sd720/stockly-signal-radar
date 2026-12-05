from __future__ import annotations

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config_loader import (
    PROJECT_ROOT,
    load_icp_config,
    load_scoring_config,
    load_signals,
    load_sources_config,
)
from backend.models import ScanRequest
from backend.orchestrator import SignalRadarOrchestrator
from backend.storage import ScanStorage

load_dotenv(PROJECT_ROOT / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from backend.detection.semantic_local import LocalEmbeddingClassifier

        LocalEmbeddingClassifier._get_model()
    except Exception:
        pass
    yield


app = FastAPI(
    title="Stockly Signal Radar API",
    description="AI-powered GTM buying-signal radar for manufacturing ERP supply planning (Analytos Labs).",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = ScanStorage()
orchestrator = SignalRadarOrchestrator(storage=storage)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "stockly-signal-radar"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/api/config/signals")
def get_signals_config():
    return {"signals": [s.model_dump() for s in load_signals()]}


@app.get("/api/config/icp")
def get_icp_config():
    return load_icp_config()


@app.get("/api/config/scoring")
def get_scoring_config():
    return load_scoring_config()


@app.get("/api/config/sources")
def get_sources_config():
    return load_sources_config()


@app.post("/api/scans")
def start_scan(req: ScanRequest):
    result = orchestrator.run_scan(req)
    return result.model_dump()


@app.post("/api/lookup")
def single_company_lookup(
    domain_or_name: str = Query(..., description="Company domain (e.g. formlabs.com) or name"),
    use_cache: bool = True,
    use_llm: bool = True,
):
    cleaned = domain_or_name.strip().lower().removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
    is_domain = "." in cleaned and " " not in cleaned
    req = ScanRequest(
        mode="single_company",
        target_domain=cleaned if is_domain else None,
        companies=None if is_domain else [domain_or_name.strip()],
        query=None if is_domain else domain_or_name.strip(),
        use_cache=use_cache,
        use_llm=use_llm,
        max_docs_per_source=50,
    )
    result = orchestrator.run_scan(req)
    return result.model_dump()


@app.get("/api/runs")
def list_runs():
    return {"runs": [r.model_dump() for r in storage.list_runs()]}


@app.get("/api/runs/latest")
def get_latest_run():
    scan = storage.load_latest_scan()
    if not scan:
        return {"run_log": None, "companies": [], "filtered_out_companies": []}
    return scan.model_dump()


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    scan = storage.load_scan(run_id)
    if not scan:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return scan.model_dump()


@app.get("/api/companies")
def list_companies(
    tier: Optional[str] = None,
    signal_id: Optional[str] = None,
    source_type: Optional[str] = None,
    search: Optional[str] = None,
    run_id: Optional[str] = None,
):
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        return {"run_log": None, "companies": []}

    companies = scan.companies
    if tier and tier.lower() != "all":
        companies = [c for c in companies if c.tier.lower() == tier.lower()]
    if signal_id and signal_id.lower() != "all":
        companies = [c for c in companies if any(s.signal_id == signal_id for s in c.signals)]
    if source_type and source_type.lower() != "all":
        companies = [c for c in companies if source_type in c.source_types]
    if search:
        q = search.lower().strip()
        companies = [
            c
            for c in companies
            if q in c.company.lower()
            or q in (c.domain or "").lower()
            or q in (c.location or "").lower()
            or any(q in s.evidence_quote.lower() for s in c.signals)
        ]

    return {
        "run_log": scan.run_log.model_dump(),
        "total": len(companies),
        "companies": [c.model_dump() for c in companies],
    }


@app.get("/api/companies/{canonical_key}")
def get_company_detail(canonical_key: str, run_id: Optional[str] = None):
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        raise HTTPException(status_code=404, detail="No scan data available")
    for c in scan.companies:
        if c.canonical_key == canonical_key or c.company.lower() == canonical_key.lower():
            return c.model_dump()
    raise HTTPException(status_code=404, detail=f"Company '{canonical_key}' not found")


@app.get("/api/export/companies.csv")
def export_companies_csv(run_id: Optional[str] = None):
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        raise HTTPException(status_code=404, detail="No scan data available")
    csv_text = storage.companies_to_csv(scan.companies)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="signal_radar_companies.csv"'},
    )


@app.get("/api/export/signals.csv")
def export_signals_csv(run_id: Optional[str] = None):
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        raise HTTPException(status_code=404, detail="No scan data available")
    csv_text = storage.signals_to_csv(scan.companies)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="signal_radar_signals.csv"'},
    )


@app.get("/api/export/json")
def export_json(run_id: Optional[str] = None):
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        raise HTTPException(status_code=404, detail="No scan data available")
    return Response(
        content=json.dumps(scan.model_dump(), indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="signal_radar_export.json"'},
    )


@app.post("/api/export/webhook")
def push_to_crm_webhook(
    webhook_url: Optional[str] = None,
    min_tier: str = "Warm",
    run_id: Optional[str] = None,
):
    target_url = webhook_url or os.getenv("CRM_WEBHOOK_URL", "").strip()
    if not target_url:
        raise HTTPException(status_code=400, detail="Provide webhook_url or set CRM_WEBHOOK_URL")
    scan = storage.load_scan(run_id) if run_id else storage.load_latest_scan()
    if not scan:
        raise HTTPException(status_code=404, detail="No scan data available")

    allowed_tiers = {"Hot"} if min_tier == "Hot" else ({"Hot", "Warm"} if min_tier == "Warm" else {"Hot", "Warm", "Watch"})
    accounts = [c.model_dump() for c in scan.companies if c.tier in allowed_tiers]
    resp = httpx.post(target_url, json={"source": "stockly_signal_radar", "accounts": accounts}, timeout=10.0)
    return {"pushed_count": len(accounts), "status_code": resp.status_code}


@app.get("/api/evaluation")
def get_evaluation_report():
    eval_out = PROJECT_ROOT / "outputs" / "evaluation_results.json"
    if not eval_out.exists():
        return {"available": False, "message": "Run scripts/evaluate.py to generate evaluation results."}
    with open(eval_out, "r", encoding="utf-8") as f:
        return {"available": True, **json.load(f)}


# Serve built React frontend if present
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
