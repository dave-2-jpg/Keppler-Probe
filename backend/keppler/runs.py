"""Saving and loading runs: data/runs/<id>/{manifest,sections,graph,trace}.json."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import RUNS_DIR
from .schema import Graph, RunManifest, Section, TraceEvent


def new_run_id(title: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:40] or 'run'}-{stamp}"


def _dump(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def save_run(manifest: RunManifest, sections: list[Section], status: dict[str, str],
             scores: dict[str, dict[str, float]], graph: Graph, events: list[TraceEvent]) -> Path:
    d = RUNS_DIR / manifest.id
    d.mkdir(parents=True, exist_ok=True)
    _dump(d / "manifest.json", manifest.model_dump())
    _dump(d / "sections.json", [{**s.model_dump(), "status": status.get(s.id, "unvisited"),
                                  "score": scores.get(s.id, {})} for s in sections])
    _dump(d / "graph.json", graph.model_dump())
    _dump(d / "trace.json", [e.model_dump() for e in events])
    return d


def list_runs() -> list[dict]:
    out = []
    if RUNS_DIR.exists():
        for d in RUNS_DIR.iterdir():
            m = d / "manifest.json"
            if m.exists():
                out.append(json.loads(m.read_text(encoding="utf-8")))
    return sorted(out, key=lambda m: m["created"], reverse=True)


def run_file(run_id: str, name: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9\-]+", run_id):
        return None
    p = RUNS_DIR / run_id / f"{name}.json"
    return p if p.exists() else None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
