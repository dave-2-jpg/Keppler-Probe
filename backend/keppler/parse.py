"""Stage 0: parse a PDF into pages, a section tree, equation counts and the back-of-book index. No AI."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz

from .cache import DiskCache, file_sha256
from .config import est_tokens
from .schema import Document, Section

PARSE_VERSION = "p1"
_cache = DiskCache("parse")

SKIP_TITLES = re.compile(r"^\s*(table of )?contents\s*$|^\s*index\s*$", re.I)
EQ_NUMBER = re.compile(r"\(\s*\d+(\.\d+)*[a-z]?\s*\)\s*$")
MATH_CHARS = set("=≤≥∑∫∂√∞≈≠±→∈∀∃∇⊂⊆∪∩×·λθαβγδεμσπφωΔΣΩ")
HEADING = re.compile(r"^(?:chapter\s+(\d{1,2})\b.*|(\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+[A-Z][^\n]{2,80})$", re.I)
INDEX_LINE = re.compile(r"^(?P<term>[^\d,][^,]{1,80}?),\s*(?P<pages>\d[\d,\s–\-]*)$")


@dataclass
class ParsedDoc:
    doc: Document
    path: Path
    pages: list[str]                 # pages[0] is page 1
    sections: list[Section]
    back_index: dict[str, list[int]] # term (lowercase) -> PDF page numbers (1-based)
    eq_per_page: list[int]

    def section_text(self, s: Section, max_pages: int | None = None) -> str:
        end = s.page_end if max_pages is None else min(s.page_end, s.page_start + max_pages - 1)
        return "\n".join(f"[[page {p}]]\n{self.pages[p - 1]}" for p in range(s.page_start, end + 1))

    def page_pdf_bytes(self, start: int, end: int) -> bytes:
        src = fitz.open(self.path)
        out = fitz.open()
        out.insert_pdf(src, from_page=start - 1, to_page=end - 1)
        data = out.tobytes()
        out.close()
        src.close()
        return data


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:24] or "doc"


def _count_equations(text: str) -> int:
    n = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if EQ_NUMBER.search(line) or (len(line) < 120 and sum(c in MATH_CHARS for c in line) >= 2):
            n += 1
    return n


def _page_offset(pages: list[str]) -> int:
    """PDF page number minus printed page number, estimated from standalone page-number lines."""
    votes: Counter[int] = Counter()
    for i, text in enumerate(pages):
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        for l in lines[:3] + lines[-3:]:
            if l.isdigit() and 0 < int(l) <= len(pages):
                votes[(i + 1) - int(l)] += 1
    return votes.most_common(1)[0][0] if votes else 0


def _ranges(entries: list[tuple[int, str, int]], n_pages: int) -> list[tuple[int, str, int, int]]:
    out = []
    for i, (lvl, title, page) in enumerate(entries):
        end = n_pages
        for lvl2, _, page2 in entries[i + 1:]:
            if lvl2 <= lvl:
                end = page2 - 1
                break
        out.append((lvl, title, page, max(page, end)))
    return out


def _detect_headings(pages: list[str]) -> list[tuple[int, str, int]]:
    seen: set[str] = set()
    found: list[tuple[int, str, int]] = []
    for i, text in enumerate(pages):
        for line in text.splitlines()[:40]:
            line = line.strip()
            m = HEADING.match(line)
            if not m:
                continue
            number = m.group(1) or m.group(2)
            if number in seen:   # running headers repeat on every page
                continue
            seen.add(number)
            level = 1 if m.group(1) else number.count(".") + 1
            found.append((level, line, i + 1))
    return found


def _back_index(pages: list[str], toc: list[tuple[int, str, int]], offset: int) -> dict[str, list[int]]:
    start = next((p for _, t, p in toc if re.match(r"^\s*index\s*$", t, re.I)), None)
    if start is None:
        lo = int(len(pages) * 0.85)
        start = next((i + 1 for i in range(lo, len(pages))
                      if any(l.strip().lower() == "index" for l in pages[i].splitlines()[:5])), None)
    if start is None:
        return {}
    index: dict[str, list[int]] = {}
    for text in pages[start - 1:]:
        for line in text.splitlines():
            m = INDEX_LINE.match(line.strip())
            if not m:
                continue
            nums: list[int] = []
            for part in m.group("pages").split(","):
                part = part.strip()
                rng = re.split(r"[–-]", part)
                if rng and rng[0].isdigit():
                    nums.append(int(rng[0]) + offset)
            nums = [n for n in nums if 1 <= n <= len(pages)]
            if nums:
                index.setdefault(m.group("term").strip().lower(), []).extend(nums)
    return index


def parse_pdf(path: Path) -> ParsedDoc:
    path = Path(path).resolve()
    sha = file_sha256(path)
    doc_id = f"{_slug(path.stem)}-{sha[:6]}"
    cached = _cache.get(f"{PARSE_VERSION}-{sha}")
    if cached:
        return ParsedDoc(doc=Document(**cached["doc"]), path=path, pages=cached["pages"],
                         sections=[Section(**s) for s in cached["sections"]],
                         back_index=cached["back_index"], eq_per_page=cached["eq_per_page"])

    pdf = fitz.open(path)
    pages = [p.get_text("text") for p in pdf]
    n = len(pages)
    title = (pdf.metadata or {}).get("title") or path.stem
    raw_toc = [(lvl, t.strip(), p) for lvl, t, p in pdf.get_toc(simple=True) if 1 <= p <= n and t.strip()]
    pdf.close()

    has_toc = len(raw_toc) >= 3
    entries = [e for e in raw_toc if e[0] <= 3] if has_toc else _detect_headings(pages)
    if len(entries) < 3:  # no usable structure: fall back to fixed page chunks
        entries = [(1, f"Pages {p}–{min(p + 9, n)}", p) for p in range(1, n + 1, 10)]
    entries = [e for e in entries if not SKIP_TITLES.match(e[1])]

    eq_per_page = [_count_equations(t) for t in pages]
    sections: list[Section] = []
    stack: list[Section] = []
    for k, (lvl, t, start, end) in enumerate(_ranges(entries, n)):
        while stack and stack[-1].level >= lvl:
            stack.pop()
        parent = stack[-1] if stack else None
        text = "\n".join(pages[start - 1:end])
        s = Section(id=f"{doc_id}:s{k}", doc_id=doc_id, title=t, level=lvl if parent else 1,
                    page_start=start, page_end=end, parent=parent.id if parent else None,
                    tokens=est_tokens(text), equation_count=sum(eq_per_page[start - 1:end]))
        if parent:
            parent.children.append(s.id)
        sections.append(s)
        stack.append(s)

    offset = _page_offset(pages)
    back_index = _back_index(pages, raw_toc, offset)
    doc = Document(id=doc_id, title=title, file_name=path.name, sha256=sha, page_count=n,
                   has_toc=has_toc, has_back_index=bool(back_index))
    _cache.put(f"{PARSE_VERSION}-{sha}", {"doc": doc.model_dump(), "pages": pages,
                                          "sections": [s.model_dump() for s in sections],
                                          "back_index": back_index, "eq_per_page": eq_per_page})
    return ParsedDoc(doc=doc, path=path, pages=pages, sections=sections,
                     back_index=back_index, eq_per_page=eq_per_page)
