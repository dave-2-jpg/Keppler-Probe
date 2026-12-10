"""Stage 1: one-line summaries and key terms for every section, by the small model. Cached per section."""
from __future__ import annotations

from .cache import DiskCache, stable_hash
from .config import PROMPT_VERSION, SMALL_MODEL
from .library import Library
from .llm import STR, arr, obj, structured
from .schema import Section
from .trace import Trace

PREVIEW_CHARS = 1800
BATCH = 8
_cache = DiskCache("index")

SYSTEM = (
    "You build a study index for a textbook. For each section you are given its title and the start of its "
    "text. Write a one-sentence summary of what the section teaches (max 30 words) and up to 6 key terms "
    "(names of concepts, theorems or formulas exactly as the book names them). Use the section id given."
)
SCHEMA = obj({"entries": arr(obj({"id": STR, "summary": STR, "key_terms": arr(STR)}))})


def _key(lib: Library, s: Section) -> str:
    return stable_hash([PROMPT_VERSION, s.title, lib.text(s, max_pages=2)[:PREVIEW_CHARS]])


def apply_cached(lib: Library) -> int:
    """Fill summaries from the cache only (free). Returns how many sections are still missing."""
    missing = 0
    for s in lib.sections.values():
        hit = _cache.get(_key(lib, s))
        if hit:
            s.summary, s.key_terms = hit["summary"], hit["key_terms"]
        else:
            missing += 1
    return missing


def build_index(lib: Library, trace: Trace) -> None:
    apply_cached(lib)
    todo = [s for s in lib.sections.values() if not s.summary]
    trace.emit("index", "start", f"Indexing {len(todo)} of {len(lib.sections)} sections "
               f"({len(lib.sections) - len(todo)} cached)")
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        body = "\n\n".join(
            f'<section id="{s.id}" title="{s.title}">\n{lib.text(s, max_pages=2)[:PREVIEW_CHARS]}\n</section>'
            for s in batch)
        out = structured(model=SMALL_MODEL, system=SYSTEM, content=body, schema=SCHEMA, max_tokens=4000)
        by_id = {e["id"]: e for e in out["entries"]}
        for s in batch:
            e = by_id.get(s.id)
            if not e:
                continue
            s.summary, s.key_terms = e["summary"].strip(), [t.strip() for t in e["key_terms"]][:6]
            _cache.put(_key(lib, s), {"summary": s.summary, "key_terms": s.key_terms})
            trace.emit("index", "indexed", f"Indexed “{s.title}”", s.id, summary=s.summary)
