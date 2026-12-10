"""Data model: sections, graph nodes/edges, celestial bodies, trace events, run manifest."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

NodeKind = Literal["theorem", "definition", "concept", "formula", "example", "pitfall", "person"]
EdgeType = Literal["depends_on", "proves", "generalizes", "example_of", "uses_formula", "related_to"]
NODE_KINDS: tuple[str, ...] = NodeKind.__args__  # type: ignore[attr-defined]
EDGE_TYPES: tuple[str, ...] = EdgeType.__args__  # type: ignore[attr-defined]

VerbatimStatus = Literal["verified", "unverified", "none"]
Body = Literal["star", "planet", "moon", "comet", "dim_star"]


class Section(BaseModel):
    id: str
    doc_id: str
    title: str
    level: int                      # 1 = chapter
    page_start: int                 # 1-based, inclusive
    page_end: int
    parent: Optional[str] = None
    children: list[str] = Field(default_factory=list)
    tokens: int = 0
    equation_count: int = 0
    summary: str = ""
    key_terms: list[str] = Field(default_factory=list)

    @property
    def pages(self) -> int:
        return self.page_end - self.page_start + 1


class Document(BaseModel):
    id: str
    title: str
    file_name: str
    sha256: str
    page_count: int
    has_toc: bool
    has_back_index: bool


class Node(BaseModel):
    id: str
    kind: NodeKind
    name: str
    aliases: list[str] = Field(default_factory=list)
    verbatim: Optional[str] = None          # exact text copied from the PDF page (only when verified)
    verbatim_status: VerbatimStatus = "none"
    transcribed: Optional[str] = None       # the reader's own transcription, shown only when unverified
    plain_english: str = ""                 # AI-written
    latex: Optional[str] = None             # AI-written
    importance: int = 3                     # 1..5
    doc_id: Optional[str] = None
    source_page: Optional[int] = None
    section_id: Optional[str] = None
    chapter_id: Optional[str] = None
    stub: bool = False                      # referenced as a prerequisite but never defined
    quote: Optional[str] = None             # short exact span from the cited page (reader or Tier 0)
    confirmed: Optional[bool] = None        # local confirmations passed (None = not checked)
    checks: dict[str, bool] = Field(default_factory=dict)  # quote_on_page, numbers_match, page_in_section
    resolved_by: Literal["reader", "index", "sample"] = "reader"
    # celestial layout hints, filled in by celestial.py
    body: Body = "planet"
    orbits: Optional[str] = None
    brightness: float = 0.5


class Edge(BaseModel):
    source: str
    target: str
    type: EdgeType


class Graph(BaseModel):
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)


class TraceEvent(BaseModel):
    seq: int
    stage: Literal["parse", "index", "scout", "read", "follow", "merge", "audit", "done"]
    type: str
    message: str
    section_id: Optional[str] = None
    data: dict[str, Any] = Field(default_factory=dict)


class RunManifest(BaseModel):
    id: str
    title: str
    goal: str
    mode: Literal["goal", "coverage"]
    created: str
    documents: list[Document]
    budget_tokens: int
    spent_tokens: int = 0
    sections_read: int = 0
    sections_total: int = 0
    node_count: int = 0
    edge_count: int = 0
    usage: dict[str, dict[str, int]] = Field(default_factory=dict)
    cost_usd: float = 0.0
    audit: dict[str, Any] = Field(default_factory=dict)
    sample: bool = False
    live: bool = False                      # the run is still in progress (events.jsonl is growing)
