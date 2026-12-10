"""The probe-survey event stream: data/runs/<run_id>/events.jsonl, replayed live or afterwards by the website.

Tier 0, free: every bounding box comes from the parse (layout marks) or from `page.search_for()`, never from
a model, so the animation costs no tokens.

Events (one JSON object per line):
  {"t":"run","title":..,"goal":..,"docs":[{"id","title","file","pages"}]}
  {"t":"section","doc":..,"page":50,"title":"Forward Kinematics","id":<section id>}
  {"t":"page","doc":..,"page":52,"w":612,"h":792}
  {"t":"look","doc":..,"page":52,"bbox":[x0,y0,x1,y1],"kind":"definition"}   observed (cyan)
  {"t":"extract","doc":..,"page":52,"bbox":[..],"item_id":"i7"}              detected (amber pulse, dip)
  {"t":"item","id":"i7","type":"equation","text":..,"value":..,"page":52,"doc":..,"section":..,"importance":3}
  {"t":"progress","done":11,"total":34}
  {"t":"confirm","id":"i7","ok":true,"checks":{..}}
  {"t":"report","findings":[..],"checks":{"passed":6,"total":6}}
Coordinates are PDF points with the origin at the page's top-left (PyMuPDF convention).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import pymupdf as fitz

from .library import Library
from .schema import Node, Section

LOOK_KINDS = ("heading", "definition", "theorem", "example", "pitfall", "equation", "caption")
MAX_PAGES_PER_SECTION = 6
MAX_LOOKS_PER_PAGE = 7
MAX_HITS_PER_PAGE = 3
OBJECT_KINDS = ("definition", "theorem", "example", "pitfall")


class EventLog:
    def __init__(self, path: Path | None):
        self.path = path
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def emit(self, t: str, **data: Any) -> None:
        ev = {"t": t, **data}
        with self._lock:
            self.events.append(ev)
            if self.path:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def _rect(r: "fitz.Rect") -> list[float]:
    return [round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1)]


class Probe:
    """Turns pipeline progress into survey events. Call it from one thread only (PyMuPDF is not thread-safe)."""

    def __init__(self, lib: Library, log: EventLog, goal_terms: list[str]):
        self.lib, self.log = lib, log
        self.terms = [t for t in goal_terms if len(t) >= 4][:8]
        self._pdfs: dict[str, fitz.Document] = {}
        self.done = 0
        self.total = 0

    def _page(self, doc_id: str, page: int) -> "fitz.Page | None":
        d = self.lib.docs[doc_id]
        if doc_id not in self._pdfs:
            try:
                self._pdfs[doc_id] = fitz.open(d.path)
            except Exception:  # noqa: BLE001 - a missing file only costs the keyword hits
                return None
        return self._pdfs[doc_id][page - 1]

    def close(self) -> None:
        for p in self._pdfs.values():
            p.close()
        self._pdfs.clear()

    def start(self, title: str, goal: str, candidates: list[Section]) -> None:
        self.log.emit("run", title=title, goal=goal, docs=[
            {"id": d.doc.id, "title": d.doc.title, "file": d.doc.file_name, "pages": d.doc.page_count}
            for d in self.lib.docs.values()])
        # Expected objects: Tier-0 definition/theorem/example/pitfall blocks on the candidate pages.
        est = 0
        for s in candidates:
            d = self.lib.doc_of(s)
            est += sum(len(d.marks_on(p, OBJECT_KINDS)) for p in range(s.page_start, s.page_end + 1))
        self.total = max(est, 3 * len(candidates))
        self.log.emit("progress", done=0, total=self.total)

    def _page_event(self, doc_id: str, page: int) -> None:
        w, h = self.lib.docs[doc_id].page_sizes[page - 1]
        self.log.emit("page", doc=doc_id, page=page, w=w, h=h)

    def survey(self, s: Section) -> None:
        """The probe slews to a section and examines its most promising pages (not page 1 to N)."""
        d = self.lib.doc_of(s)
        self.log.emit("section", doc=s.doc_id, page=s.page_start, title=s.title, id=s.id)
        pages = range(s.page_start, s.page_end + 1)
        ranked = sorted(pages, key=lambda p: -len(d.marks_on(p, LOOK_KINDS)))[:MAX_PAGES_PER_SECTION]
        for p in sorted(ranked):
            looks = [(m["b"], m["k"]) for m in d.marks_on(p, LOOK_KINDS)][:MAX_LOOKS_PER_PAGE]
            pg = self._page(s.doc_id, p)
            if pg is not None:
                hits = 0
                for term in self.terms:
                    for r in pg.search_for(term)[:1]:
                        looks.append((_rect(r), "keyword"))
                        hits += 1
                    if hits >= MAX_HITS_PER_PAGE:
                        break
            if not looks:
                continue
            self._page_event(s.doc_id, p)
            for bbox, kind in sorted(looks, key=lambda x: (x[0][1], x[0][0])):
                self.log.emit("look", doc=s.doc_id, page=p, bbox=bbox, kind=kind)

    def locate(self, n: Node) -> list[float] | None:
        """Where on its page an item is: its quote, then its first words, then its name, then a Tier-0 block."""
        if not n.doc_id or not n.source_page:
            return None
        pg = self._page(n.doc_id, n.source_page)
        if pg is not None:
            q = re.sub(r"\s+", " ", n.quote or n.verbatim or "").strip()
            for needle in (q, " ".join(q.split()[:8]), n.name):
                if len(needle) < 3:
                    continue
                rects = pg.search_for(needle)
                if rects:
                    u = rects[0]
                    for r in rects[1:4]:   # a quote can wrap onto following lines
                        if r.y0 - u.y1 < 20:
                            u |= r
                    return _rect(u)
        d = self.lib.docs[n.doc_id]
        name = n.name.lower()
        for m in d.marks_on(n.source_page):
            if name in m["t"].lower():
                return m["b"]
        return None

    def detect(self, n: Node) -> None:
        if n.stub or not n.doc_id or not n.source_page:
            return
        bbox = self.locate(n)
        self._page_event(n.doc_id, n.source_page)
        if bbox:
            self.log.emit("extract", doc=n.doc_id, page=n.source_page, bbox=bbox, item_id=n.id)
        self.log.emit("item", id=n.id, type=n.kind, text=n.name, value=n.latex or n.quote or "",
                      page=n.source_page, doc=n.doc_id, section=n.section_id, importance=n.importance,
                      resolved_by=n.resolved_by)
        self.done += 1
        self.total = max(self.total, self.done)
        self.log.emit("progress", done=self.done, total=self.total)

    def confirmations(self, nodes: list[Node], checks: dict) -> None:
        for n in nodes:
            if not n.stub and n.confirmed is not None:
                self.log.emit("confirm", id=n.id, ok=bool(n.confirmed), checks=n.checks)
        findings = [{"id": n.id, "type": n.kind, "text": n.name, "value": n.latex or n.quote or "",
                     "page": n.source_page, "doc": n.doc_id, "importance": n.importance,
                     "confirmed": bool(n.confirmed)} for n in nodes if not n.stub]
        self.log.emit("progress", done=self.done, total=max(self.total, self.done))
        self.log.emit("report", findings=findings, checks={"passed": checks["passed"], "total": checks["total"]})
