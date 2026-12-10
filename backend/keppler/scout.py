"""Stage 2: score every section against the goal with a hybrid of meaning, keywords, formulas and the index."""
from __future__ import annotations

import math
import re
from collections import Counter

from .cache import DiskCache, stable_hash
from .config import PROMPT_VERSION, SMALL_MODEL, W_EQ, W_IDX, W_KW, W_SEM
from .library import Library
from .llm import INT, STR, arr, obj, structured
from .schema import Section
from .trace import Trace

STOP = set("a an and are as at be by for from how in is it of on or the to with what why this that these "
           "me my i we our you your teach learn about study exam midterm final chapter chapters".split())
_sem_cache = DiskCache("scout")
SEM_BATCH = 40

SEM_SYSTEM = (
    "You are the scout for a study tool. Given a student's goal and a list of textbook sections (title, summary, "
    "key terms), rate how useful reading each section is for that goal, 0 (irrelevant) to 10 (essential). "
    "Sections that define prerequisites of the goal are useful too. Return one rating per section id."
)
SEM_SCHEMA = obj({"ratings": arr(obj({"id": STR, "score": INT}))})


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


def section_doc(lib: Library, s: Section) -> list[str]:
    preview = lib.text(s, max_pages=1)[:800]
    return tokenize(" ".join([s.title] * 3 + s.key_terms * 2 + [s.summary, preview]))


class Scout:
    def __init__(self, lib: Library, goal: str, coverage: bool):
        self.lib, self.goal, self.coverage = lib, goal, coverage
        self.query = tokenize(goal)
        self.bm25 = BM25({sid: section_doc(lib, s) for sid, s in lib.sections.items()})
        self.sem: dict[str, float] = {}
        kw_raw = {sid: self.bm25.score(self.query, sid) for sid in lib.sections}
        top = max(kw_raw.values(), default=0) or 1.0
        self.kw = {k: v / top for k, v in kw_raw.items()}
        self.idx = self._index_hits()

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

    def rate_semantics(self, trace: Trace, use_llm: bool = True) -> None:
        """Ask the small model how relevant each section is. With use_llm=False only cached ratings are used."""
        if self.coverage:
            return
        todo = []
        for sid, s in self.lib.sections.items():
            hit = _sem_cache.get(stable_hash([PROMPT_VERSION, self.goal, s.title, s.summary]))
            if hit is not None:
                self.sem[sid] = hit
            else:
                todo.append(s)
        if not use_llm or not todo:
            return
        trace.emit("scout", "rating", f"Scout rating {len(todo)} sections against the goal")
        for i in range(0, len(todo), SEM_BATCH):
            batch = todo[i:i + SEM_BATCH]
            listing = "\n".join(f'- id={s.id} | {s.title} | {s.summary} | terms: {", ".join(s.key_terms)}'
                                for s in batch)
            out = structured(model=SMALL_MODEL, system=SEM_SYSTEM, schema=SEM_SCHEMA, max_tokens=4000,
                             content=f"Goal: {self.goal}\n\nSections:\n{listing}")
            got = {r["id"]: max(0, min(10, r["score"])) / 10 for r in out["ratings"]}
            for s in batch:
                if s.id in got:
                    self.sem[s.id] = got[s.id]
                    _sem_cache.put(stable_hash([PROMPT_VERSION, self.goal, s.title, s.summary]), got[s.id])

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

    def best_match(self, name: str, exclude: set[str]) -> Section | None:
        """Find the section most likely to define `name` (used to locate prerequisites)."""
        q = tokenize(name)
        if not q:
            return None
        scored = [(self.bm25.score(q, sid), s) for sid, s in self.lib.sections.items()
                  if sid not in exclude and not s.children]
        scored.sort(key=lambda x: -x[0])
        return scored[0][1] if scored and scored[0][0] > 0 else None
