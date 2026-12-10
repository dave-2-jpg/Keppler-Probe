"""The search loop (Search-Mechanic.md section 5): best-first over the section tree, with a token budget,
prerequisite following, then merge and audit. Also the free dry-run planner."""
from __future__ import annotations

import heapq
import itertools
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .config import (MAX_PREREQ_HOPS, MAX_READ_TOKENS, PREREQ_BOOST, PRICES, READER_CONCURRENCY, READER_MODEL,
                     SMALL_MODEL, VISION_EQ_DENSITY, VISION_MAX_PAGES)
from .graph import GraphBuilder, name_key
from .library import Library
from .llm import STR, arr, obj, structured
from .reader import normalize_text, read_section
from .schema import Graph, Section
from .scout import Scout
from .trace import Trace

MIN_SCORE_FRACTION = 0.35   # goal mode: skip sections scoring below this fraction of the best section
STALL_BATCHES = 3           # goal mode: stop after this many batches that add no new nodes


@dataclass
class SearchResult:
    graph: Graph
    spent: int
    status: dict[str, str] = field(default_factory=dict)        # section id -> read/opened/skipped/unvisited
    scores: dict[str, dict[str, float]] = field(default_factory=dict)
    flagged: list[str] = field(default_factory=list)


def _cutoff(lib: Library, scout: Scout) -> float:
    if scout.coverage:
        return 0.0
    best = max((scout.score(s) for s in lib.leaves()), default=0.0)
    return best * MIN_SCORE_FRACTION


def _needs_opening(s: Section) -> bool:
    return bool(s.children) and s.tokens > MAX_READ_TOKENS


def plan_reads(lib: Library, scout: Scout, budget: int) -> tuple[list[Section], list[Section]]:
    """Simulate the scouting part of the loop (no prerequisite following). Returns (to_read, skipped)."""
    cutoff, spent = _cutoff(lib, scout), 0
    heap = [(-scout.score(s), i, s.id) for i, s in enumerate(lib.top_level())]
    heapq.heapify(heap)
    counter = itertools.count(len(heap))
    to_read, skipped = [], []
    while heap:
        neg, _, sid = heapq.heappop(heap)
        s = lib.sections[sid]
        if _needs_opening(s):
            for c in lib.children(s):
                heapq.heappush(heap, (-scout.score(c), next(counter), c.id))
        elif -neg < cutoff or spent + s.tokens > budget:
            skipped.append(s)
        else:
            spent += s.tokens
            to_read.append(s)
    return to_read, skipped


def estimate_cost(lib: Library, to_read: list[Section], missing_index: int, coverage: bool) -> dict[str, float]:
    small_in = missing_index * 700 + (0 if coverage else len(lib.sections) * 70)
    small_out = missing_index * 80 + (0 if coverage else len(lib.sections) * 12)
    reader_in = reader_out = 0
    for s in to_read:
        reader_in += int(s.tokens * 1.15) + 2500
        if s.equation_count / max(1, s.pages) >= VISION_EQ_DENSITY and s.pages <= VISION_MAX_PAGES:
            reader_in += 1600 * s.pages
        reader_out += 3500   # extraction JSON plus thinking
    ps, pr = PRICES.get(SMALL_MODEL, (0, 0)), PRICES.get(READER_MODEL, (0, 0))
    usd = (small_in * ps[0] + small_out * ps[1] + reader_in * pr[0] + reader_out * pr[1]) / 1e6
    return {"small_in": small_in, "small_out": small_out, "reader_in": reader_in, "reader_out": reader_out,
            "usd": round(usd * 1.25, 2)}   # +25%: retries and prerequisite follow-ups


def _locate(lib: Library, scout: Scout, name: str, aliases: list[str], exclude: set[str]) -> Section | None:
    keys = {name_key(x) for x in [name, *aliases] if name_key(x)}
    for doc in lib.docs.values():
        for term, pages in doc.back_index.items():
            if name_key(term) in keys:
                s = lib.smallest_section_containing(doc.doc.id, pages[0])
                if s and s.id not in exclude:
                    return s
    return scout.best_match(name, exclude)


def run_search(lib: Library, goal: str, coverage: bool, budget: int, trace: Trace,
               max_hops: int = MAX_PREREQ_HOPS, concurrency: int = READER_CONCURRENCY) -> SearchResult:
    scout = Scout(lib, goal, coverage)
    scout.rate_semantics(trace)
    scores = {sid: scout.breakdown(s) for sid, s in lib.sections.items()}
    trace.emit("scout", "scores", "Scout scored every section", scores=scores)
    cutoff = _cutoff(lib, scout)

    counter = itertools.count()
    heap: list[tuple[float, int, str, int, str]] = []   # (-score, tiebreak, section id, depth, reason)
    for s in lib.top_level():
        heapq.heappush(heap, (-scout.score(s), next(counter), s.id, 0, "score"))

    builder = GraphBuilder()
    status: dict[str, str] = {}
    depth_of: dict[str, int] = {}
    attempted_prereqs: set[str] = set()
    flagged: list[str] = []
    spent, stall = 0, 0

    while heap and spent < budget and stall < STALL_BATCHES:
        batch: list[Section] = []
        while heap and len(batch) < concurrency:
            neg, _, sid, depth, reason = heapq.heappop(heap)
            if sid in status:
                continue
            s = lib.sections[sid]
            if _needs_opening(s):
                status[sid] = "opened"
                trace.emit("scout", "open", f"Opening “{s.title}” ({s.tokens:,} tokens) into "
                           f"{len(s.children)} subsections", sid, children=s.children)
                for c in lib.children(s):
                    heapq.heappush(heap, (-(scout.score(c) + (PREREQ_BOOST if reason == "prereq" else 0)),
                                          next(counter), c.id, depth, reason))
                continue
            if reason == "score" and -neg < cutoff:
                status[sid] = "skipped"
                trace.emit("scout", "skip", f"Skipping “{s.title}” (score {-neg:.2f} below cutoff)", sid)
                continue
            if spent + s.tokens > budget:
                status[sid] = "skipped"
                trace.emit("scout", "skip", f"Skipping “{s.title}”: would exceed the budget", sid)
                continue
            status[sid] = "read"
            depth_of[sid] = depth
            spent += s.tokens
            batch.append(s)
            trace.emit("read", "start", f"Reading “{s.title}” (p. {s.page_start}–{s.page_end})", sid,
                       reason=reason, depth=depth, tokens=s.tokens)
        if not batch:
            continue

        known = builder.known()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(lambda sec: read_section(lib, sec, goal, known), batch))

        added = 0
        for r in results:
            new = builder.merge(r)
            added += len(new)
            if r.flagged:
                flagged.append(r.section_id)
            names = [builder.nodes[i].name for i in new if i in builder.nodes]
            trace.emit("read", "done", f"Found {len(new)} new nodes in “{lib.sections[r.section_id].title}”"
                       + (" (flagged for review)" if r.flagged else ""), r.section_id,
                       new_nodes=new, names=names, vision=r.used_vision, flagged=r.flagged, errors=r.errors)
        stall = 0 if (added or coverage) else stall + 1

        # Stage 4: follow prerequisites that nothing defines yet.
        for stub in builder.undefined_prerequisites():
            if stub.id in attempted_prereqs:
                continue
            attempted_prereqs.add(stub.id)
            sources = [builder.nodes[e.source].section_id for e in builder.edges.values()
                       if e.target == stub.id and e.type == "depends_on" and e.source in builder.nodes]
            depth = min((depth_of.get(sid, 0) for sid in sources if sid), default=0) + 1
            from_sid = next((sid for sid in sources if sid), None)
            if depth > max_hops:
                trace.emit("follow", "limit", f"Not chasing “{stub.name}”: depth limit {max_hops}", from_sid)
                continue
            target = _locate(lib, scout, stub.name, stub.aliases, set(status))
            if target is None:
                trace.emit("follow", "missing", f"No section found that defines “{stub.name}”", from_sid,
                           prereq=stub.id)
                continue
            heapq.heappush(heap, (-(scout.score(target) + PREREQ_BOOST), next(counter), target.id, depth, "prereq"))
            trace.emit("follow", "prereq", f"Prerequisite “{stub.name}” → queued “{target.title}”", from_sid,
                       prereq=stub.id, target=target.id, depth=depth)

    for s in lib.sections.values():
        status.setdefault(s.id, "unvisited")
    return SearchResult(graph=builder.graph(), spent=spent, status=status, scores=scores, flagged=flagged)


RECALL_SCHEMA = obj({"essential": {"type": "boolean"}, "missed_items": arr(STR)})


def audit(lib: Library, goal: str, res: SearchResult, trace: Trace, recall_samples: int = 3) -> dict:
    g = res.graph
    ids = {n.id for n in g.nodes}
    bad_edges = [e for e in g.edges if e.source not in ids or e.target not in ids or e.source == e.target]
    g.edges = [e for e in g.edges if e not in bad_edges]

    # Citation spot-check: the node's name (or an alias) should appear on or next to its cited page.
    rng = random.Random(0)
    candidates = [n for n in g.nodes if not n.stub and n.verbatim_status != "verified" and n.source_page]
    sample = rng.sample(candidates, min(25, len(candidates)))
    failed = []
    for n in sample:
        doc = lib.docs[n.doc_id]
        pages = " ".join(doc.pages[p - 1] for p in range(max(1, n.source_page - 1),
                                                         min(doc.doc.page_count, n.source_page + 1) + 1))
        hay = normalize_text(pages).lower()
        if not any(normalize_text(x).lower() in hay for x in [n.name, *n.aliases] if len(x) >= 3):
            failed.append(n.id)
    trace.emit("audit", "citations", f"Citation spot-check: {len(sample) - len(failed)}/{len(sample)} names "
               "found on their cited pages", failed=failed)

    # Recall check: does a sample of rejected sections hide anything essential?
    recall = []
    if goal and recall_samples:
        rejected = [lib.sections[sid] for sid, st in res.status.items()
                    if st in ("skipped", "unvisited") and not lib.sections[sid].children]
        for s in rng.sample(rejected, min(recall_samples, len(rejected))):
            out = structured(model=SMALL_MODEL, schema=RECALL_SCHEMA, max_tokens=1500,
                             system="You check whether a study tool skipped something important. Answer whether "
                                    "this section contains content essential for the student's goal, and list "
                                    "the essential items it would have missed (empty if none).",
                             content=f"Goal: {goal}\n\nSection: {s.title}\n\n{lib.text(s, max_pages=6)[:20000]}")
            recall.append({"section": s.id, "title": s.title, **out})
            trace.emit("audit", "recall", f"Recall check “{s.title}”: "
                       + ("essential content missed!" if out["essential"] else "nothing essential"), s.id, **out)

    verified = sum(n.verbatim_status == "verified" for n in g.nodes)
    unverified = sum(n.verbatim_status == "unverified" for n in g.nodes)
    stubs = sum(n.stub for n in g.nodes)
    return {"dropped_edges": len(bad_edges), "citation_sample": len(sample), "citation_failed": failed,
            "verbatim_verified": verified, "verbatim_unverified": unverified, "unresolved_prerequisites": stubs,
            "flagged_sections": res.flagged, "recall_checks": recall}
