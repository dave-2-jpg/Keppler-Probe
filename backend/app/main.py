"""Read-only API over saved runs. Start: `uvicorn app.main:app --reload` from backend/."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from keppler.config import ROOT_DIR
from keppler.runs import list_runs, run_file

app = FastAPI(title="Keppler-Probe API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET"], allow_headers=["*"])


@app.get("/api/runs")
def runs() -> list[dict]:
    return list_runs()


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
