"""Confirmations (Tier 0, free, no API): every detection must be backed by its cited page before it can appear
in the report. Checks: the quote is on the cited page, its numbers match the page, the page is inside the
section the item claims. Items that fail stay in the graph as "unconfirmed signals"."""
from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

from .library import Library
from .schema import Node

NUM = re.compile(r"(?<![A-Za-z_])\d+(?:[.,]\d+)?")
FUZZ_MIN = 95   # tolerance for ligatures and odd spacing; a paraphrase scores well below this


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"-\n(?=[a-z])", "", s)
    s = s.replace("−", "-").replace("–", "-").replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_on_page(quote: str, page_text: str) -> bool:
    q, p = _norm(quote), _norm(page_text)
    if len(q) < 8 or not p:
        return False
    if q in p:
        return True
    return fuzz.partial_ratio(q, p) >= FUZZ_MIN


def numbers_on_page(texts: list[str], page_text: str) -> bool:
    page_nums = set(NUM.findall(_norm(page_text)))
    wanted = {n for t in texts if t for n in NUM.findall(_norm(t)) if len(n) >= 2 or "." in n or "," in n}
    return wanted <= page_nums


def confirm(lib: Library, n: Node) -> bool:
    if n.stub or not n.doc_id or not n.source_page or n.doc_id not in lib.docs:
        n.checks, n.confirmed = {}, None
        return False
    doc = lib.docs[n.doc_id]
    page = doc.pages[n.source_page - 1] if 1 <= n.source_page <= len(doc.pages) else ""
    quote = n.quote or n.verbatim or n.transcribed or ""
    s = lib.sections.get(n.section_id or "")
    n.checks = {
        "quote_on_page": bool(quote) and quote_on_page(quote, page),
        # Numbers in what the item claims the page says (its quote and exact wording; for formulas, the
        # AI-written LaTeX too) must all appear on that page.
        "numbers_match": numbers_on_page([quote, n.verbatim or "", (n.latex or "") if n.kind == "formula" else ""], page),
        "page_in_section": s is None or s.page_start <= n.source_page <= s.page_end,
    }
    n.confirmed = all(n.checks.values())
    return n.confirmed


def confirm_all(lib: Library, nodes: list[Node]) -> dict:
    checked = [n for n in nodes if not n.stub]
    passed = [n.id for n in checked if confirm(lib, n)]
    return {"passed": len(passed), "total": len(checked),
            "unconfirmed": [n.id for n in checked if not n.confirmed]}
