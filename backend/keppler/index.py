"""Stage 1 (Tier 1, small model, cached per section): one-line summaries and key terms for the Tier-0
candidate sections only, from compact cards (title, pages, headings, first ~300 words). Goal-independent, so
a new goal reuses it."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from .cache import DiskCache, stable_hash
from .config import PROMPT_VERSION, READER_CONCURRENCY, SMALL_MODEL
from .library import Library
from .llm import STR, arr, obj, structured
from .schema import Section
from .scout import first_words, section_headings
from .trace import Trace

BATCH = 12
_cache = DiskCache("index")

SYSTEM = (
    "You build a study index for a textbook. For each section card you are given its title, pages, headings and "
    "opening words. Write a one-sentence summary of what the section teaches (max 30 words) and up to 6 key terms "
    "(names of concepts, theorems or formulas exactly as the book names them). Use the section id given."
)
SCHEMA = obj({"entries": arr(obj({"id": STR, "summary": STR, "key_terms": arr(STR)}))})


def _card(lib: Library, s: Section) -> str:
    heads = "; ".join(section_headings(lib, s, 8))
    return (f'<section id="{s.id}" title="{s.title}" pages="{s.page_start}-{s.page_end}">\n'
            + (f"headings: {heads}\n" if heads else "") + f"{first_words(lib, s)}\n</section>")


def _key(lib: Library, s: Section) -> str:
    return stable_hash([PROMPT_VERSION, "card", _card(lib, s)])


def apply_cached(lib: Library, only: list[Section] | None = None) -> int:
    """Fill summaries from the cache only (free). Returns how many of `only` (default: all) are still missing."""
    missing = 0
    for s in (only if only is not None else lib.sections.values()):
        hit = _cache.get(_key(lib, s))
        if hit:
            s.summary, s.key_terms = hit["summary"], hit["key_terms"]
        else:
            missing += 1
    return missing


def build_index(lib: Library, trace: Trace, only: list[Section] | None = None) -> None:
    targets = list(only if only is not None else lib.sections.values())
    apply_cached(lib, targets)
    todo = [s for s in targets if not s.summary]
    trace.emit("index", "start", f"Indexing {len(todo)} of {len(targets)} candidate sections "
               f"({len(targets) - len(todo)} cached; {len(lib.sections) - len(targets)} ruled out for free)")
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]

    def run(batch: list[Section]) -> dict:
        return structured(model=SMALL_MODEL, system=SYSTEM, content="\n\n".join(_card(lib, s) for s in batch),
                          schema=SCHEMA, max_tokens=4000)

    with ThreadPoolExecutor(max_workers=READER_CONCURRENCY) as pool:
        for batch, out in zip(batches, pool.map(run, batches)):
            by_id = {e["id"]: e for e in out["entries"]}
            for s in batch:
                e = by_id.get(s.id)
                if not e:
                    continue
                s.summary, s.key_terms = e["summary"].strip(), [t.strip() for t in e["key_terms"]][:6]
                _cache.put(_key(lib, s), {"summary": s.summary, "key_terms": s.key_terms})
                trace.emit("index", "indexed", f"Indexed “{s.title}”", s.id, summary=s.summary)
