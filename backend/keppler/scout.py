"""Stage 2: score sections against the goal.

Tier 0 (free): BM25 over titles, headings, index entries and first paragraphs, with goal terms expanded by
the book's own index; formula density; back-of-book index hits.
Tier 1 (small model, cached per goal + section card): rates only the Tier-0 candidates, from compact cards,
in batches, and gives a reason for each score."""
from __future__ import annotations

import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .cache import DiskCache, stable_hash
from .config import PROMPT_VERSION, READER_CONCURRENCY, SMALL_MODEL, W_EQ, W_IDX, W_KW, W_SEM
from .library import Library
from .llm import INT, STR, arr, obj, structured
from .schema import Section
from .trace import Trace

STOP = set("a an and are as at be by for from how in is it of on or the to with what why this that these "
           "me my i we our you your teach learn about study exam midterm final chapter chapters".split())
_sem_cache = DiskCache("scout")
SEM_BATCH = 24
CARD_WORDS = 300
EXPANSION_WEIGHT = 0.5

SEM_SYSTEM = (
    "You are the scout for a study tool. Given a student's goal and compact cards for textbook sections (title, "
    "pages, headings, opening words, local keyword hits), rate how useful reading each section is for that goal, "
    "0 (irrelevant) to 10 (essential), with a reason of at most 15 words. Sections that define prerequisites of "
    "the goal are useful too. Return one rating per section id."
)
SEM_SCHEMA = obj({"ratings": arr(obj({"id": STR, "score": INT, "reason": STR}))})


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z0-9\-]+", text.lower()) if w not in STOP]


class BM25:
    def __init__(self, docs: dict[str, list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.avg = sum(len(d) for d in docs.values()) / max(1, len(docs))
        df: Counter[str] = Counter()
        for d in docs.values():
            df.update(set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = {k: Counter(d) for k, d in docs.items()}

    def score(self, query: list[str], key: str) -> float:
        tf, dl, s = self.tf[key], len(self.docs[key]), 0.0
        for t in query:
            if t in tf:
                f = tf[t]
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
        return s


def section_headings(lib: Library, s: Section, limit: int = 8) -> list[str]:
    doc = lib.doc_of(s)
    out: list[str] = []
    for p in range(s.page_start, s.page_end + 1):
        for m in doc.marks_on(p, ("heading",)):
            if m["t"] not in out and m["t"] != s.title:
                out.append(m["t"])
    return out[:limit]


def section_index_terms(lib: Library, s: Section) -> list[str]:
    doc = lib.doc_of(s)
    return [t for t, pages in doc.back_index.items() if any(s.page_start <= p <= s.page_end for p in pages)]


def first_words(lib: Library, s: Section, n: int = CARD_WORDS) -> str:
    words = re.sub(r"\[\[page \d+\]\]", " ", lib.text(s, max_pages=2)).split()
    return " ".join(words[:n])


def section_doc(lib: Library, s: Section) -> list[str]:
    """Tier-0 search text: title, headings, back-index entries and first paragraphs. Local only (no model
    output), so `plan` and `run` rank identically."""
    return tokenize(" ".join([s.title] * 3 + section_headings(lib, s) * 2 + section_index_terms(lib, s) * 2
                             + [first_words(lib, s, 160)]))


class Scout:
    def __init__(self, lib: Library, goal: str, coverage: bool):
        self.lib, self.goal, self.coverage = lib, goal, coverage
        self.query = tokenize(goal)
        self.expansion = self._expand()
        self.bm25 = BM25({sid: section_doc(lib, s) for sid, s in lib.sections.items()})
        self.sem: dict[str, float] = {}
        self.reasons: dict[str, str] = {}
        kw_raw = {sid: self.bm25.score(self.query, sid) + EXPANSION_WEIGHT * self.bm25.score(self.expansion, sid)
                  for sid in lib.sections}
        top = max(kw_raw.values(), default=0) or 1.0
        self.kw = {k: v / top for k, v in kw_raw.items()}
        self.idx = self._index_hits()

    def _expand(self) -> list[str]:
        """Goal terms expanded with synonyms from the book's own index ("IK, see inverse kinematics")."""
        goal, q = self.goal.lower(), set(self.query)
        extra: set[str] = set()
        for doc in self.lib.docs.values():
            for term, others in doc.synonyms.items():
                words = [w for w in tokenize(term) if len(w) >= 3]
                if term in goal or (words and all(w in q for w in words)):
                    for o in others:
                        extra.update(tokenize(o))
        return sorted(extra - q)

    def card(self, s: Section) -> str:
        hits = sorted({w for w in self.query + self.expansion if w in set(section_doc(self.lib, s))})
        heads = "; ".join(section_headings(self.lib, s, 6))
        return (f'<card id="{s.id}">\n{s.title} (pp. {s.page_start}-{s.page_end})\n'
                + (f"headings: {heads}\n" if heads else "")
                + (f"keyword hits: {', '.join(hits)}\n" if hits else "keyword hits: none\n")
                + f"opening: {first_words(self.lib, s)}\n</card>")

    def _index_hits(self) -> dict[str, float]:
        hits: Counter[str] = Counter()
        goal = self.goal.lower()
        for doc in self.lib.docs.values():
            for term, pages in doc.back_index.items():
                words = [w for w in tokenize(term) if len(w) >= 4]
                if term in goal or (words and all(w in self.query for w in words)):
                    for p in pages:
                        s = self.lib.smallest_section_containing(doc.doc.id, p)
                        while s:  # credit the section and its ancestors
                            hits[s.id] += 1
                            s = self.lib.sections.get(s.parent) if s.parent else None
        top = max(hits.values(), default=0) or 1
        return {sid: hits[sid] / top for sid in self.lib.sections}

    def eq(self, s: Section) -> float:
        return min(1.0, (s.equation_count / max(1, s.pages)) / 8.0)

    def _sem_key(self, s: Section) -> str:
        return stable_hash([PROMPT_VERSION, "card", self.goal, self.card(s)])

    def rate_semantics(self, trace: Trace, only: list[Section] | None = None, use_llm: bool = True) -> None:
        """Tier 1: ask the small model how relevant each candidate section is. Only `only` (the Tier-0
        candidates) is rated; with use_llm=False only cached ratings are used (free)."""
        if self.coverage:
            return
        todo = []
        for s in (only if only is not None else list(self.lib.sections.values())):
            hit = _sem_cache.get(self._sem_key(s))
            if hit is not None:
                self.sem[s.id], self.reasons[s.id] = hit["score"], hit["reason"]
            else:
                todo.append(s)
        if not use_llm or not todo:
            return
        trace.emit("scout", "rating", f"Scout rating {len(todo)} candidate sections against the goal "
                   f"({len(self.lib.sections) - len(todo)} not sent: cached or ruled out for free)")
        batches = [todo[i:i + SEM_BATCH] for i in range(0, len(todo), SEM_BATCH)]

        def rate(batch: list[Section]) -> dict:
            return structured(model=SMALL_MODEL, system=SEM_SYSTEM, schema=SEM_SCHEMA, max_tokens=4000,
                              content=f"Goal: {self.goal}\n\n" + "\n".join(self.card(s) for s in batch))

        with ThreadPoolExecutor(max_workers=READER_CONCURRENCY) as pool:
            for batch, out in zip(batches, pool.map(rate, batches)):
                got = {r["id"]: r for r in out["ratings"]}
                for s in batch:
                    if s.id in got:
                        r = got[s.id]
                        self.sem[s.id] = max(0, min(10, r["score"])) / 10
                        self.reasons[s.id] = r["reason"].strip()
                        _sem_cache.put(self._sem_key(s), {"score": self.sem[s.id], "reason": self.reasons[s.id]})

    def score(self, s: Section) -> float:
        if self.coverage:
            return 1.0 + self.eq(s)
        parts = [W_KW * self.kw.get(s.id, 0), W_EQ * self.eq(s), W_IDX * self.idx.get(s.id, 0)]
        weights = W_KW + W_EQ + W_IDX
        if self.sem:
            parts.append(W_SEM * self.sem.get(s.id, 0))
            weights += W_SEM
        return round(4 * sum(parts) / weights, 4)   # 0..4 scale

    def breakdown(self, s: Section) -> dict[str, float]:
        return {"sem": round(self.sem.get(s.id, 0), 3), "kw": round(self.kw.get(s.id, 0), 3),
                "eq": round(self.eq(s), 3), "idx": round(self.idx.get(s.id, 0), 3), "score": self.score(s)}

    def tier0(self) -> "Scout":
        """A copy that scores with Tier-0 signals only (what `plan` sees)."""
        t = Scout.__new__(Scout)
        t.__dict__.update(self.__dict__)
        t.sem, t.reasons = {}, {}
        return t

    def best_match(self, name: str, exclude: set[str]) -> Section | None:
        """Find the section most likely to define `name` (used to locate prerequisites)."""
        q = tokenize(name)
        if not q:
            return None
        scored = [(self.bm25.score(q, sid), s) for sid, s in self.lib.sections.items()
                  if sid not in exclude and not s.children]
        scored.sort(key=lambda x: -x[0])
        return scored[0][1] if scored and scored[0][0] > 0 else None
