"""Stage 3 (Tier 2, large model, cached by inputs): the reader extracts nodes and edges from the selected
pages of one section only, then code validates and verifies them. The instructions and the book outline are
a shared, prompt-cached prefix across reader calls."""
from __future__ import annotations

import base64
import re
import unicodedata
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .config import READER_EFFORT, READER_MODEL, VERBATIM_MIN_SCORE, VISION_EQ_DENSITY, VISION_MAX_PAGES
from .library import Library
from .llm import INT, STR, LLMError, arr, obj, structured
from .schema import EDGE_TYPES, NODE_KINDS, Edge, Node, Section

SYSTEM = """You are the reader agent of a study tool that turns textbooks into a knowledge map for exam revision.

You get one textbook section (text with [[page N]] markers; sometimes also the page images) and the student's goal.
Extract only what serves the goal and is worth studying: theorems and results, definitions, core concepts,
key equations, important worked examples, common pitfalls the book warns about, prerequisite concepts, and
people the book credits for a result. Skip anecdotes, exercises and filler.

For each node:
- id: lowercase-kebab-case from its name (e.g. "inverse-kinematics"). Reuse an id from KNOWN NODES when the
  section talks about the same thing.
- kind: theorem | definition | concept | formula | example | pitfall | person.
- verbatim: for theorems, definitions and formulas, copy the statement EXACTLY as printed, word for word,
  from the section text (no paraphrase, no fixes). Otherwise empty string.
- plain_english: 1-3 sentences a struggling student understands; no jargon left unexplained.
- latex: the key formula in LaTeX (no $ delimiters) if the node has one, else empty string.
- importance: 1-5, how likely it is to matter on an exam for this goal.
- page: the [[page N]] where it is stated.
- quote: a short span (5-25 words) copied EXACTLY from that page that shows the item, e.g. the start of its
  statement or the line containing the equation. Never paraphrase it; it is used to find and confirm the item.
- aliases: other names the book uses for it.

Edges (source -> target): depends_on (source needs target first), proves, generalizes, example_of,
uses_formula, related_to. Add a depends_on edge for every prerequisite the section relies on, even if it is
defined elsewhere; list such outside targets in "prerequisites" with their id and name, unless they are in
KNOWN NODES. Never point an edge at a node to itself."""

SCHEMA = obj({
    "nodes": arr(obj({
        "id": STR, "kind": {"type": "string", "enum": list(NODE_KINDS)}, "name": STR, "aliases": arr(STR),
        "verbatim": STR, "quote": STR, "plain_english": STR, "latex": STR, "importance": INT, "page": INT})),
    "edges": arr(obj({"source": STR, "target": STR, "type": {"type": "string", "enum": list(EDGE_TYPES)}})),
    "prerequisites": arr(obj({"id": STR, "name": STR})),
})


@dataclass
class ReadResult:
    section_id: str
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    prerequisites: dict[str, str] = field(default_factory=dict)  # id -> name
    errors: list[str] = field(default_factory=list)
    used_vision: bool = False
    flagged: bool = False


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s).lower()).strip("-")


def normalize_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"-\n(?=[a-z])", "", s)       # re-join words hyphenated across lines
    return re.sub(r"\s+", " ", s).strip()


def verify_verbatim(claim: str, page_text: str) -> str | None:
    """Return the matching span copied from the page text, or None if the claim isn't really on the page."""
    claim_n, page_n = normalize_text(claim), normalize_text(page_text)
    if len(claim_n) < 12 or not page_n:
        return None
    al = fuzz.partial_ratio_alignment(claim_n, page_n)
    if al is None or al.score < VERBATIM_MIN_SCORE:
        return None
    return page_n[al.dest_start:al.dest_end].strip()


def _validate(raw: dict, s: Section, known: set[str]) -> list[str]:
    errs: list[str] = []
    ids = {n["id"] for n in raw["nodes"]}
    prereq_ids = {p["id"] for p in raw["prerequisites"]}
    for n in raw["nodes"]:
        if not n["id"] or slug(n["id"]) != n["id"]:
            errs.append(f'node id "{n["id"]}" must be lowercase-kebab-case')
        if not (s.page_start <= n["page"] <= s.page_end):
            errs.append(f'node "{n["id"]}" cites page {n["page"]} outside this section '
                        f"({s.page_start}-{s.page_end})")
        if not 1 <= n["importance"] <= 5:
            errs.append(f'node "{n["id"]}" importance must be 1-5')
    for e in raw["edges"]:
        if e["source"] == e["target"]:
            errs.append(f'edge {e["source"]} -> itself is a self-loop')
        for end in (e["source"], e["target"]):
            if end not in ids and end not in known and end not in prereq_ids:
                errs.append(f'edge endpoint "{end}" is not a node, a known node, or a listed prerequisite')
    return errs


def book_outline(lib: Library) -> str:
    """Section titles and page ranges: shared by every reader call, so it sits in the cached prefix."""
    lines = []
    for d in lib.docs.values():
        lines.append(f"BOOK: {d.doc.title} ({d.doc.page_count} pages)")
        for s in d.sections:
            lines.append(f"{'  ' * (s.level - 1)}{s.title} (pp. {s.page_start}-{s.page_end})")
    return "BOOK OUTLINE (for orientation; read only the section you are given):\n" + "\n".join(lines)


def read_section(lib: Library, s: Section, goal: str, known: dict[str, str], outline: str = "") -> ReadResult:
    """Call the reader; on validation failure retry once with the errors, then flag the section."""
    text = lib.text(s)
    density = s.equation_count / max(1, s.pages)
    use_vision = density >= VISION_EQ_DENSITY and s.pages <= VISION_MAX_PAGES
    known_list = "\n".join(f"- {i}: {n}" for i, n in sorted(known.items())) or "(none yet)"
    content: list[dict] = []
    if use_vision:
        pdf = base64.standard_b64encode(lib.doc_of(s).page_pdf_bytes(s.page_start, s.page_end)).decode()
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                        "data": pdf},
                        "title": f"Pages {s.page_start}-{s.page_end} (page images; use them to read formulas)"})
    content.append({"type": "text", "text": f"GOAL: {goal}\n\nKNOWN NODES:\n{known_list}\n\n"
                                            f"SECTION: {s.title} (pages {s.page_start}-{s.page_end})\n\n{text}"})

    result = ReadResult(section_id=s.id, used_vision=use_vision)
    raw = None
    for attempt in range(2):
        try:
            raw = structured(model=READER_MODEL, system=[SYSTEM, outline] if outline else SYSTEM,
                             content=content, schema=SCHEMA, max_tokens=16000, effort=READER_EFFORT)
        except LLMError as e:
            result.errors = [str(e)]
            result.flagged = True
            return result
        errs = _validate(raw, s, set(known))
        if not errs:
            break
        result.errors = errs
        if attempt == 0:
            content = content + [{"type": "text", "text": "Your previous answer failed validation:\n- "
                                  + "\n- ".join(errs) + "\nReturn a corrected answer."}]
    else:
        result.flagged = True

    # Keep what is valid even when flagged; drop only the broken parts.
    doc = lib.doc_of(s)
    for n in raw["nodes"]:
        if not (s.page_start <= n["page"] <= s.page_end) or not n["id"]:
            continue
        node = Node(id=slug(n["id"]), kind=n["kind"], name=n["name"].strip(),
                    aliases=[a.strip() for a in n["aliases"] if a.strip()], plain_english=n["plain_english"].strip(),
                    latex=n["latex"].strip() or None, importance=max(1, min(5, n["importance"])),
                    doc_id=s.doc_id, source_page=n["page"], section_id=s.id,
                    chapter_id=lib.chapter_of(s.id).id, quote=n["quote"].strip() or None)
        claim = n["verbatim"].strip()
        if claim:
            pages_text = "\n".join(doc.pages[p - 1] for p in range(max(s.page_start, n["page"] - 1),
                                                                  min(s.page_end, n["page"] + 1) + 1))
            span = verify_verbatim(claim, pages_text)
            if span:
                node.verbatim, node.verbatim_status = span, "verified"
            else:
                node.transcribed, node.verbatim_status = claim, "unverified"
        result.nodes.append(node)
    valid_ids = {n.id for n in result.nodes} | set(known) | {slug(p["id"]) for p in raw["prerequisites"]}
    for e in raw["edges"]:
        src, tgt = slug(e["source"]), slug(e["target"])
        if src != tgt and src in valid_ids and tgt in valid_ids:
            result.edges.append(Edge(source=src, target=tgt, type=e["type"]))
    result.prerequisites = {slug(p["id"]): p["name"] for p in raw["prerequisites"] if p["id"]}
    return result
