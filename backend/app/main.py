"""Read-only API over saved runs. Start: `uvicorn app.main:app --reload` from backend/."""
from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from keppler.config import ROOT_DIR
from keppler.runs import list_runs, run_file, source_pdf

# Windows registries often map .mjs to text/plain; browsers refuse module scripts (the pdf.js worker) served that way.
mimetypes.add_type("text/javascript", ".mjs")

app = FastAPI(title="Keppler-Probe API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET"], allow_headers=["*"])


@app.get("/api/runs")
def runs() -> list[dict]:
    return list_runs()


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, since: int = 0) -> dict:
    """Survey events from line `since` on; poll it while the manifest says the run is live."""
    p = run_file(run_id, "events", "jsonl")
    if p is None:
        return {"events": [], "next": since, "exists": False}
    lines = p.read_text(encoding="utf-8").splitlines()
    events = []
    for line in lines[since:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:   # a line still being written
            break
    return {"events": events, "next": since + len(events), "exists": True}


@app.get("/api/runs/{run_id}/pdf/{doc_id}")
def run_pdf(run_id: str, doc_id: str) -> FileResponse:
    p = source_pdf(run_id, doc_id)
    if p is None:
        raise HTTPException(404, "PDF not available for this document")
    return FileResponse(p, media_type="application/pdf")


@app.get("/api/runs/{run_id}/{part}")
def run_part(run_id: str, part: str):
    if part not in ("manifest", "sections", "graph", "trace"):
        raise HTTPException(404, "Unknown part")
    p = run_file(run_id, part)
    if p is None:
        raise HTTPException(404, "Run not found")
    return json.loads(p.read_text(encoding="utf-8"))


# Serve the built frontend (frontend/dist) when present, so one process can host everything.
DIST = ROOT_DIR / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str) -> FileResponse:
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
