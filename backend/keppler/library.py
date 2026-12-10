"""A run can span several PDFs; the Library joins their section trees into one searchable forest."""
from __future__ import annotations

from pathlib import Path

from .parse import ParsedDoc, parse_pdf
from .schema import Section


class Library:
    def __init__(self, docs: list[ParsedDoc]):
        self.docs = {d.doc.id: d for d in docs}
        self.sections: dict[str, Section] = {s.id: s for d in docs for s in d.sections}

    @classmethod
    def load(cls, paths: list[Path]) -> "Library":
        return cls([parse_pdf(p) for p in paths])

    def doc_of(self, s: Section) -> ParsedDoc:
        return self.docs[s.doc_id]

    def text(self, s: Section, max_pages: int | None = None) -> str:
        return self.doc_of(s).section_text(s, max_pages)

    def top_level(self) -> list[Section]:
        return [s for s in self.sections.values() if s.parent is None]

    def children(self, s: Section) -> list[Section]:
        return [self.sections[c] for c in s.children]

    def chapter_of(self, section_id: str) -> Section:
        s = self.sections[section_id]
        while s.parent:
            s = self.sections[s.parent]
        return s

    def leaves(self) -> list[Section]:
        return [s for s in self.sections.values() if not s.children]

    def smallest_section_containing(self, doc_id: str, page: int) -> Section | None:
        best = None
        for s in self.sections.values():
            if s.doc_id == doc_id and s.page_start <= page <= s.page_end:
                if best is None or s.pages < best.pages or (s.pages == best.pages and s.level > best.level):
                    best = s
        return best
