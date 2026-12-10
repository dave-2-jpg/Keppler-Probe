"""The search loop: Tier-0 candidate selection (also the free `plan`), Tier-1 pruning, best-first Tier-2
reading under a hard token budget, prerequisite following (free index lookup first), then merge and audit."""
from __future__ import annotations

import heapq
import itertools
import random
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .config import (MAX_PREREQ_HOPS, MAX_READ_TOKENS, PREREQ_BOOST, PRICES, READER_CONCURRENCY, READER_MODEL,
                     SCOUT_MIN_SEM, SMALL_MODEL, VISION_EQ_DENSITY, VISION_MAX_PAGES)
from .graph import GraphBuilder, name_key
from .library import Library
from .llm import STR, arr, obj, structured
from .events import Probe
from .reader import ReadResult, book_outline, normalize_text, read_section
from .schema import Graph, Node, Section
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
    over_budget: list[str] = field(default_factory=list)


def _cutoff(lib: Library, scout: Scout) -> float:
    if scout.coverage:
        return 0.0
    best = max((scout.score(s) for s in lib.leaves()), default=0.0)
    return best * MIN_SCORE_FRACTION


def _needs_opening(s: Section) -> bool:
    return bool(s.children) and s.tokens > MAX_READ_TOKENS


def plan_reads(lib: Library, scout: Scout, budget: int) -> tuple[list[Section], list[Section], list[Section]]:
    """Tier 0 (free): the candidate set. Best-first over the section tree by score, opening oversized sections,
    stopping at the budget. `plan` and `run` both call this with Tier-0 scores, so the plan's estimate covers
    exactly the pages the run may read; Tier 1 can only remove candidates, and only prerequisite follow-ups
    can add pages. Returns (candidates, skipped, opened)."""
    cutoff, spent = _cutoff(lib, scout), 0
    heap = [(-scout.score(s), i, s.id) for i, s in enumerate(lib.top_level())]
    heapq.heapify(heap)
    counter = itertools.count(len(heap))
    to_read, skipped, opened = [], [], []
    while heap:
        neg, _, sid = heapq.heappop(heap)
        s = lib.sections[sid]
        if _needs_opening(s):
            opened.append(s)
            for c in lib.children(s):
                heapq.heappush(heap, (-scout.score(c), next(counter), c.id))
        elif -neg < cutoff or spent + s.tokens > budget:
            skipped.append(s)
        else:
            spent += s.tokens
            to_read.append(s)
    return to_read, skipped, opened


def estimate_cost(lib: Library, to_read: list[Section], missing_index: int, coverage: bool) -> dict[str, float]:
    """Upper bound for a run: index the uncached candidates, scout every candidate card, read every candidate."""
    n = len(to_read)
    small_in = missing_index * 550 + (0 if coverage else n * 520)
    small_out = missing_index * 80 + (0 if coverage else n * 30)
    reader_in = reader_out = 0
    for s in to_read:
        reader_in += int(s.tokens * 1.15) + 2500
        if s.equation_count / max(1, s.pages) >= VISION_EQ_DENSITY and s.pages <= VISION_MAX_PAGES:
            reader_in += 1600 * s.pages
        reader_out += 3500   # extraction JSON plus thinking
    ps, pr = PRICES.get(SMALL_MODEL, (0, 0)), PRICES.get(READER_MODEL, (0, 0))
    usd = (small_in * ps[0] + small_out * ps[1] + reader_in * pr[0] + reader_out * pr[1]) / 1e6
    return {"small_in": small_in, "small_out": small_out, "reader_in": reader_in, "reader_out": reader_out,
            "usd": round(usd * 1.1, 2)}   # +10%: retries after validation errors


def _locate(lib: Library, scout: Scout, name: str, aliases: list[str], exclude: set[str]) -> Section | None:
    keys = {name_key(x) for x in [name, *aliases] if name_key(x)}
    for doc in lib.docs.values():
        for term, pages in doc.back_index.items():
            if name_key(term) in keys:
                s = lib.smallest_section_containing(doc.doc.id, pages[0])
                if s and s.id not in exclude:
                    return s
    return scout.best_match(name, exclude)


def resolve_from_index(lib: Library, stub: Node) -> Node | None:
    """Tier 0 (free): resolve a prerequisite from the book's own index and outline, without the reader.
    Looks for a Definition/Theorem block that names it on a page the back-of-book index (or a section title)
    points to, and copies its statement from the page."""
    names = [x for x in [stub.name, *stub.aliases] if len(x) >= 3]
    keys = {name_key(x) for x in names}
    for doc in lib.docs.values():
        pages: list[int] = []
        for term, ps in doc.back_index.items():
            if name_key(term) in keys:
                pages.extend(ps)
        for s in doc.sections:
            if any(name_key(x) and name_key(x) in name_key(s.title) for x in names):
                pages.extend(range(s.page_start, min(s.page_end, s.page_start + 2) + 1))
        for p in dict.fromkeys(pages):
            for m in doc.marks_on(p, ("definition", "theorem")):
                if not any(name_key(x) in name_key(m["t"][:300]) for x in names):
                    continue
                text = re.sub(r"\s+", " ", m["t"]).strip()
                statement = re.split(r"(?<=[.!?])\s", text, maxsplit=2)
                verbatim = " ".join(statement[:2])[:500]
                sec = lib.smallest_section_containing(doc.doc.id, p)
                return stub.model_copy(update={
                    "kind": m["k"], "stub": False, "verbatim": verbatim, "verbatim_status": "verified",
                    "quote": " ".join(text.split()[:20]), "doc_id": doc.doc.id, "source_page": p,
                    "section_id": sec.id if sec else None, "chapter_id": lib.chapter_of(sec.id).id if sec else None,
                    "importance": 2, "resolved_by": "index",
                    "plain_english": ""})
    return None


def _goal_covered(goal_terms: list[str], builder: GraphBuilder) -> bool:
    if not goal_terms:
        return False
    hay = " ".join(f"{n.name} {' '.join(n.aliases)} {n.quote or ''} {n.verbatim or ''}"
                   for n in builder.nodes.values() if not n.stub).lower()
    return all(t in hay for t in goal_terms)


def run_search(lib: Library, goal: str, coverage: bool, budget: int, trace: Trace, scout: Scout,
               candidates: list[Section], planned_skips: list[Section] = (), opened: list[Section] = (),
               max_hops: int = MAX_PREREQ_HOPS, concurrency: int = READER_CONCURRENCY,
               probe: Probe | None = None, reader=read_section) -> SearchResult:
    """Tier 2: read the candidates Tier 1 kept, best first, then follow prerequisites (free lookups first)."""
    scores = {sid: scout.breakdown(s) for sid, s in lib.sections.items()}
    trace.emit("scout", "scores", "Scout scored every section", scores=scores,
               reasons={k: v for k, v in scout.reasons.items()})
    status: dict[str, str] = {}
    for s in opened:
        status[s.id] = "opened"
        trace.emit("scout", "open", f"Opening “{s.title}” ({s.tokens:,} tokens) into {len(s.children)} "
                   "subsections", s.id, children=s.children)
    for s in planned_skips:
        status[s.id] = "skipped"
        trace.emit("scout", "skip", f"Skipping “{s.title}” (Tier 0: below cutoff or over budget)", s.id)

    counter = itertools.count()
    heap: list[tuple[float, int, str, int, str]] = []   # (-score, tiebreak, section id, depth, reason)
    for s in candidates:
        if not coverage and scout.sem and s.id in scout.sem and scout.sem[s.id] < SCOUT_MIN_SEM:
            status[s.id] = "skipped"
            trace.emit("scout", "skip", f"Skipping “{s.title}” (Tier 1: {scout.reasons.get(s.id, 'not relevant')})",
                       s.id)
            continue
        heapq.heappush(heap, (-scout.score(s), next(counter), s.id, 0, "score"))

    goal_terms = [t for t in scout.query if len(t) >= 4]
    builder = GraphBuilder()
    depth_of: dict[str, int] = {}
    attempted_prereqs: set[str] = set()
    flagged: list[str] = []
    over_budget: list[str] = []
    spent, stall = 0, 0
    outline = book_outline(lib)

    while heap and stall < STALL_BATCHES:
        if not coverage and _goal_covered(goal_terms, builder) and heap[0][4] == "score" \
                and scout.sem.get(heap[0][2], 1.0) < 0.7:
            left = [lib.sections[sid].title for _, _, sid, _, r in heap if r == "score" and sid not in status]
            trace.emit("scout", "covered", f"Goal covered: every goal term appears in a detected item; "
                       f"not reading {len(left)} lower-rated candidates", skipped=left)
            for _, _, sid, _, _ in heap:
                status.setdefault(sid, "skipped")
            break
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
            if spent + s.tokens > budget:   # hard cap, checked before every reader call
                status[sid] = "skipped"
                over_budget.append(sid)
                trace.emit("scout", "skip", f"Skipping “{s.title}”: would exceed the budget", sid)
                continue
            status[sid] = "read"
            depth_of[sid] = depth
            spent += s.tokens
            batch.append(s)
            trace.emit("read", "start", f"Reading “{s.title}” (p. {s.page_start}–{s.page_end})", sid,
                       reason=reason, depth=depth, tokens=s.tokens)
            if probe:
                probe.survey(s)
        if not batch:
            continue

        known = builder.known()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(lambda sec: reader(lib, sec, goal, known, outline), batch))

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
            if probe:
                for i in new:
                    probe.detect(builder.nodes[i])
        stall = 0 if (added or coverage) else stall + 1

        # Stage 4: prerequisites nothing defines yet. Free lookup in the book's index and outline first;
        # the reader only gets pages when that cannot resolve it.
        for stub in builder.undefined_prerequisites():
            if stub.id in attempted_prereqs:
                continue
            attempted_prereqs.add(stub.id)
            sources = [builder.nodes[e.source].section_id for e in builder.edges.values()
                       if e.target == stub.id and e.type == "depends_on" and e.source in builder.nodes]
            depth = min((depth_of.get(sid, 0) for sid in sources if sid), default=0) + 1
            from_sid = next((sid for sid in sources if sid), None)
            local = resolve_from_index(lib, stub)
            if local is not None:
                builder.merge(ReadResult(section_id=local.section_id or "", nodes=[local]))
                trace.emit("follow", "resolved", f"Prerequisite “{stub.name}” resolved from the book's index "
                           f"(p. {local.source_page}, no API call)", from_sid, prereq=stub.id,
                           target=local.section_id)
                if probe:
                    probe.detect(builder.nodes[stub.id])
                continue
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
    if over_budget:
        trace.emit("scout", "budget", f"Budget reached: {len(over_budget)} sections not read", skipped=over_budget)
    return SearchResult(graph=builder.graph(), spent=spent, status=status, scores=scores, flagged=flagged,
                        over_budget=over_budget)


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
        def inside_read(sid: str) -> bool:   # a subsection of a section that was read whole
            p = lib.sections[sid].parent
            while p:
                if res.status.get(p) == "read":
                    return True
                p = lib.sections[p].parent
            return False

        rejected = [lib.sections[sid] for sid, st in res.status.items()
                    if st in ("skipped", "unvisited") and not lib.sections[sid].children and not inside_read(sid)]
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
