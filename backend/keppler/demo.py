"""A small sample run with no API calls, so the website can be developed and tried offline.

It writes a short sample PDF, then runs the real free pipeline on it: Tier-0 parse and ranking, the
probe-survey event stream (real bounding boxes from the page), prerequisite lookups in the index, and the
local confirmations. Only the two model tiers are replaced by hand-written answers (scout ratings and the
reader's extractions below). The run is marked `sample: true` and the website labels it as sample data."""
from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from .celestial import assign_bodies
from .confirm import confirm_all
from .config import RUNS_DIR
from .events import EventLog, Probe
from .library import Library
from .reader import ReadResult
from .runs import now_iso, save_run, start_run
from .schema import Edge, Node, RunManifest
from .search import audit, plan_reads, run_search
from .scout import Scout
from .trace import Trace

RUN_ID = "sample-linear-algebra"
TITLE = "Sample: Linear Algebra Notes"
GOAL = "Final exam: eigenvalues, diagonalization and the spectral theorem"

# key, title, level, pages (inclusive)
SECTIONS = [
    ("c1", "1 Vectors and Matrices", 1, (1, 9)),
    ("c1s1", "1.1 Vectors", 2, (1, 3)),
    ("c1s2", "1.2 Matrix Multiplication", 2, (4, 6)),
    ("c1s3", "1.3 History Notes", 2, (7, 9)),
    ("c2", "2 Linear Systems", 1, (10, 18)),
    ("c2s1", "2.1 Gaussian Elimination", 2, (10, 12)),
    ("c2s2", "2.2 Rank and Invertibility", 2, (13, 15)),
    ("c2s3", "2.3 Determinants", 2, (16, 18)),
    ("c3", "3 Eigenvalues", 1, (19, 27)),
    ("c3s1", "3.1 Eigenvalues and Eigenvectors", 2, (19, 21)),
    ("c3s2", "3.2 Diagonalization", 2, (22, 24)),
    ("c3s3", "3.3 The Spectral Theorem", 2, (25, 27)),
]
INDEX_PAGES = (28, 29)

# id, kind, name, section, page, importance, latex, plain English, label printed in the PDF, statement printed
N = [
    ("vector", "definition", "Vector", "c1s1", 1, 4, r"\mathbf{v} = (v_1, \dots, v_n)",
     "A list of numbers that you can add together and stretch by a number.",
     "Definition 1.1 (Vector).", "A vector in R^n is an ordered list of n real numbers."),
    ("dot-product", "formula", "Dot product", "c1s1", 2, 3, r"\mathbf{u}\cdot\mathbf{v} = \sum_i u_i v_i",
     "Multiply matching entries and add them up; it measures how much two vectors point the same way.",
     "Dot product.", "u · v = u1 v1 + u2 v2 + ... + un vn        (1.2)"),
    ("matrix", "definition", "Matrix", "c1s2", 4, 4, None,
     "A rectangular grid of numbers that describes a linear transformation.",
     "Definition 1.4 (Matrix).", "An m by n matrix is a rectangular array of numbers with m rows and n columns."),
    ("matrix-multiplication", "formula", "Matrix multiplication", "c1s2", 5, 4, r"(AB)_{ij} = \sum_k A_{ik} B_{kj}",
     "Entry (i, j) of AB is the dot product of row i of A with column j of B.",
     "Matrix multiplication.", "(AB)ij = Ai1 B1j + Ai2 B2j + ... + Ain Bnj        (1.5)"),
    ("gaussian-elimination", "concept", "Gaussian elimination", "c2s1", 10, 5, None,
     "A step-by-step recipe that uses row operations to turn a system of equations into an easy triangular one.",
     "Gaussian elimination.", "Gaussian elimination uses row operations to reduce a linear system to row echelon form."),
    ("row-echelon-form", "definition", "Row echelon form", "c2s1", 11, 3, None,
     "A staircase shape: each row's first nonzero entry sits to the right of the one above it.",
     "Definition 2.2 (Row echelon form).",
     "A matrix is in row echelon form if all zero rows are at the bottom and each leading entry is to the right "
     "of the leading entry in the row above."),
    ("elimination-example", "example", "Solving a 3×3 system", "c2s1", 12, 2, None,
     "A worked example applying elimination to three equations in three unknowns.",
     "Example 2.3 (Solving a 3×3 system).", "We solve x + y + z = 6, 2y + 5z = -4, 2x + 5y - z = 27 by elimination."),
    ("rank", "definition", "Rank", "c2s2", 13, 4, r"\operatorname{rank}(A)",
     "The number of truly independent rows (or columns) a matrix has.",
     "Definition 2.4 (Rank).", "The rank of A is the number of pivots in its row echelon form."),
    ("invertible-matrix-theorem", "theorem", "Invertible Matrix Theorem", "c2s2", 14, 5, None,
     "For a square matrix, being invertible, having full rank, having only the zero solution to Ax = 0, and having "
     "a nonzero determinant all mean the same thing.",
     "Theorem 2.5 (Invertible Matrix Theorem).",
     "Let A be an n by n matrix. Then A is invertible if and only if rank A = n, if and only if Ax = 0 has only "
     "the trivial solution."),
    ("determinant", "definition", "Determinant", "c2s3", 16, 5,
     r"\det(A) = \sum_{\sigma} \operatorname{sgn}(\sigma) \prod_i a_{i\sigma(i)}",
     "A single number computed from a square matrix that tells you how it scales area or volume; zero means it "
     "squashes space flat.",
     "Definition 2.6 (Determinant).", "The determinant of a square matrix A is the signed volume scaling factor of "
     "the linear map x -> Ax."),
    ("det-product-rule", "theorem", "Product rule for determinants", "c2s3", 17, 4, r"\det(AB) = \det(A)\det(B)",
     "The scaling factor of doing two transformations in a row is the product of their scaling factors.",
     "Theorem 2.7 (Product rule for determinants).", "For n by n matrices A and B, det(AB) = det(A) det(B)."),
    ("det-sum-pitfall", "pitfall", "det(A + B) is not det(A) + det(B)", "c2s3", 18, 3, None,
     "The determinant does not split over sums: in general det(A + B) differs from det(A) + det(B).",
     "Common mistake.", "In general det(A + B) is not equal to det(A) + det(B); the determinant is not additive."),
    ("eigenvalue", "definition", "Eigenvalue and eigenvector", "c3s1", 19, 5, r"A\mathbf{v} = \lambda \mathbf{v}",
     "A direction the matrix only stretches (never turns); the stretch factor is the eigenvalue.",
     "Definition 3.1 (Eigenvalue and eigenvector).", "A nonzero vector v is an eigenvector of A with eigenvalue λ if "
     "Av = λv."),
    ("characteristic-polynomial", "formula", "Characteristic polynomial", "c3s1", 20, 4,
     r"p(\lambda) = \det(A - \lambda I)",
     "Eigenvalues are exactly the roots of this polynomial.",
     "Characteristic polynomial.", "p(λ) = det(A − λI)        (3.2)"),
    ("cayley", "person", "Arthur Cayley", "c3s1", 21, 1, None,
     "19th-century mathematician who stated the Cayley–Hamilton theorem: every square matrix satisfies its own "
     "characteristic polynomial.",
     "Historical note.", "Arthur Cayley stated in 1858 that every square matrix satisfies its own characteristic "
     "polynomial, now called the Cayley–Hamilton theorem."),
    ("diagonalization", "theorem", "Diagonalization theorem", "c3s2", 22, 5, r"A = PDP^{-1}",
     "If a matrix has enough independent eigenvectors, you can rewrite it as a simple diagonal matrix in a new basis.",
     "Theorem 3.3 (Diagonalization theorem).",
     "An n by n matrix A is diagonalizable if and only if A has n linearly independent eigenvectors."),
    ("diag-example", "example", "Diagonalizing a 2×2 matrix", "c3s2", 23, 2, None,
     "Worked example finding P and D for a 2×2 matrix.",
     "Example 3.4 (Diagonalizing a 2×2 matrix).", "Let A = [[4, 1], [2, 3]]. Its eigenvalues are 5 and 2, so A = PDP^-1."),
    ("repeated-eigenvalue-pitfall", "pitfall", "Repeated eigenvalues do not guarantee diagonalizability", "c3s2",
     24, 4, None,
     "A repeated eigenvalue can come with too few independent eigenvectors, and then the matrix cannot be "
     "diagonalized; count eigenvectors, not eigenvalues.",
     "Common mistake.", "A matrix with a repeated eigenvalue need not be diagonalizable: the matrix [[1, 1], [0, 1]] "
     "has the single eigenvalue 1 but only one independent eigenvector."),
    ("symmetric-matrix", "definition", "Symmetric matrix", "c3s3", 25, 3, r"A^T = A",
     "A matrix that equals its own mirror image across the diagonal.",
     "Definition 3.5 (Symmetric matrix).", "A matrix A is symmetric if A^T = A."),
    ("spectral-theorem", "theorem", "Spectral theorem", "c3s3", 26, 5, r"A = Q\Lambda Q^T",
     "Every symmetric matrix can be rotated into a diagonal one: its eigenvectors are perpendicular and its "
     "eigenvalues are real.",
     "Theorem 3.6 (Spectral theorem).", "If A is a real symmetric matrix, then A has an orthonormal basis of "
     "eigenvectors and all of its eigenvalues are real."),
]
VERBATIM_KINDS = ("definition", "theorem")
# Printed on page 3 but not extracted by the sample reader: the probe resolves it from the index for free.
ORTHOGONALITY = ("Definition 1.3 (Orthogonality).", "Vectors u and v are orthogonal if u · v = 0.")
# A deliberately wrong quote, so the sample shows what an unconfirmed signal looks like.
BAD_QUOTES = {"diag-example": "We diagonalize a two by two matrix step by step."}

E = [
    ("dot-product", "vector", "depends_on"), ("matrix-multiplication", "matrix", "depends_on"),
    ("matrix-multiplication", "dot-product", "uses_formula"), ("cayley", "characteristic-polynomial", "related_to"),
    ("gaussian-elimination", "matrix", "depends_on"), ("row-echelon-form", "gaussian-elimination", "related_to"),
    ("elimination-example", "gaussian-elimination", "example_of"), ("rank", "row-echelon-form", "depends_on"),
    ("invertible-matrix-theorem", "rank", "depends_on"), ("invertible-matrix-theorem", "determinant", "depends_on"),
    ("det-product-rule", "determinant", "depends_on"), ("determinant", "matrix", "depends_on"),
    ("det-sum-pitfall", "determinant", "related_to"),
    ("eigenvalue", "matrix", "depends_on"), ("characteristic-polynomial", "determinant", "depends_on"),
    ("characteristic-polynomial", "eigenvalue", "related_to"), ("diagonalization", "eigenvalue", "depends_on"),
    ("diagonalization", "invertible-matrix-theorem", "depends_on"), ("diag-example", "diagonalization", "example_of"), ("repeated-eigenvalue-pitfall", "diagonalization", "related_to"),
    ("spectral-theorem", "symmetric-matrix", "depends_on"), ("spectral-theorem", "diagonalization", "generalizes"),
    ("spectral-theorem", "orthogonality", "depends_on"),
]
NAMES = {n[0]: n[2] for n in N} | {"orthogonality": "Orthogonality"}

# Hand-written stand-in for the Tier-1 scout (score 0-10, reason).
SCOUT = {
    "c3s1": (10, "defines eigenvalues, the core of the goal"), "c3s2": (10, "diagonalization theorem, named in goal"),
    "c3s3": (10, "spectral theorem, named in goal"), "c2s3": (7, "determinants feed the characteristic polynomial"),
    "c2s2": (6, "invertibility used by diagonalization"), "c2s1": (4, "elimination, background only"),
    "c1s1": (3, "vector basics"), "c1s2": (3, "matrix basics"), "c1s3": (0, "history, not examinable"),
}

FILLER = ("This page belongs to a short sample document generated for the Keppler-Probe demo. It is not "
          "taken from a real textbook.")


def _write_pdf(path: Path) -> None:
    doc = fitz.open()
    by_page: dict[int, list[tuple[str, str]]] = {}
    for nid, kind, _name, _sec, page, *_rest in N:
        label, text = _rest[-2], _rest[-1]
        by_page.setdefault(page, []).append((label, text))
    by_page.setdefault(3, []).append(ORTHOGONALITY)
    chapter_first = {pages[0]: title for key, title, level, pages in SECTIONS if level == 1}
    section_first = {pages[0]: title for key, title, level, pages in SECTIONS if level == 2}
    for p in range(1, INDEX_PAGES[1] + 1):
        page = doc.new_page(width=595, height=842)
        html = ""
        if p in chapter_first:
            html += f"<h1 style='font-size:22pt'>{chapter_first[p]}</h1>"
        if p in section_first:
            html += f"<h2 style='font-size:15pt'>{section_first[p]}</h2>"
        for label, text in by_page.get(p, []):
            if text.rstrip().endswith(")") and "        (" in text:   # display equation
                html += f"<p><b>{label}</b></p><p style='margin-left:40pt'>{text.replace('        ', ' &nbsp; &nbsp; ')}</p>"
            else:
                html += f"<p><b>{label}</b> {text}</p>"
        if p == INDEX_PAGES[0]:
            html += "<h1 style='font-size:22pt'>Index</h1>"
            entries = [(n[2].lower(), n[4]) for n in N if n[1] != "person"] + [("orthogonality", 3)]
            html += "".join(f"<p>{t}, {pg}</p>" for t, pg in sorted(entries))
            html += "<p>IMT, see invertible matrix theorem</p><p>spectral decomposition, see spectral theorem</p>"
        if p not in range(*INDEX_PAGES):
            html += f"<p style='color:#555'>{FILLER}</p>"
        page.insert_htmlbox(fitz.Rect(60, 60, 535, 790), f"<div style='font-size:11pt'>{html}</div>")
        page.insert_text((290, 815), str(p), fontsize=9)
    toc = [[level, title, pages[0]] for _k, title, level, pages in SECTIONS] + [[1, "Index", INDEX_PAGES[0]]]
    doc.set_toc(toc)
    doc.set_metadata({"title": TITLE})
    doc.subset_fonts()
    doc.save(path, garbage=4, deflate=True)
    doc.close()


def _sample_reader(lib: Library, s, goal: str, known: dict[str, str], outline: str = "") -> ReadResult:
    """Stand-in for the Tier-2 reader: returns the hand-written items for the section."""
    # The reader gets the whole section, subsections included.
    keys = {k for k, title, _lvl, (a, b) in SECTIONS if s.page_start <= a and b <= s.page_end}
    r = ReadResult(section_id=s.id)
    here = set()
    for nid, kind, name, sec, page, imp, latex, plain, label, text in N:
        if sec not in keys:
            continue
        here.add(nid)
        verbatim = text if kind in VERBATIM_KINDS else None
        quote = BAD_QUOTES.get(nid, " ".join(text.split()[:14]))
        home = lib.smallest_section_containing(s.doc_id, page) or s
        r.nodes.append(Node(id=nid, kind=kind, name=name, doc_id=s.doc_id, source_page=page, section_id=home.id,
                            chapter_id=lib.chapter_of(home.id).id, importance=imp, latex=latex, plain_english=plain,
                            verbatim=verbatim, verbatim_status="verified" if verbatim else "none", quote=quote,
                            resolved_by="sample"))
    for src, tgt, ty in E:
        if src in here:
            r.edges.append(Edge(source=src, target=tgt, type=ty))
            if tgt not in here and tgt not in known:
                r.prerequisites[tgt] = NAMES[tgt]
    return r


def build_demo() -> Path:
    out = RUNS_DIR / RUN_ID
    out.mkdir(parents=True, exist_ok=True)
    for old in ("events.jsonl", "sample.pdf"):
        (out / old).unlink(missing_ok=True)
    pdf = out / "sample.pdf"
    _write_pdf(pdf)

    trace = Trace(verbose=False)
    lib = Library.load([pdf])
    d = next(iter(lib.docs.values()))
    trace.emit("parse", "doc", f"Parsed “{d.doc.title}”: {d.doc.page_count} pages, {len(lib.sections)} sections "
               "(PDF bookmarks), back-of-book index: " + ("yes" if d.doc.has_back_index else "no"), doc=d.doc.id)
    for s in lib.sections.values():
        s.summary = f"Sample summary of {s.title.split(' ', 1)[1]}."
    budget = 150_000
    scout = Scout(lib, GOAL, coverage=False)
    cands, skipped, opened = plan_reads(lib, scout, budget)
    trace.emit("index", "start", f"Indexing 0 of {len(cands)} candidate sections (sample summaries)")

    manifest = RunManifest(id=RUN_ID, title="Sample: Linear Algebra (demo data)", goal=GOAL, mode="goal",
                           created=now_iso(), documents=[d.doc], budget_tokens=budget, sections_total=len(lib.sections),
                           sample=True, live=True,
                           audit={"note": "Sample data: a generated PDF with hand-written answers in place of the "
                                          "model calls. Parse, ranking, events and confirmations are real."})
    start_run(manifest, list(lib.sections.values()), {d.doc.id: "sample.pdf"})
    probe = Probe(lib, EventLog(out / "events.jsonl"), scout.query + scout.expansion)
    probe.start(manifest.title, GOAL, cands)

    for s in lib.sections.values():   # stand-in for the Tier-1 scout
        key = next(k for k, title, *_ in SECTIONS if title == s.title)
        if key in SCOUT:
            scout.sem[s.id], scout.reasons[s.id] = SCOUT[key][0] / 10, SCOUT[key][1]
    res = run_search(lib, GOAL, False, budget, trace, scout, cands, skipped, opened, concurrency=2, probe=probe,
                     reader=_sample_reader)
    trace.emit("merge", "graph", f"Merged graph: {len(res.graph.nodes)} nodes, {len(res.graph.edges)} edges")
    checks = confirm_all(lib, res.graph.nodes)
    trace.emit("audit", "confirm", f"Confirmations: {checks['passed']}/{checks['total']} items backed by their "
               "cited page", unconfirmed=checks["unconfirmed"])
    report = audit(lib, GOAL, res, trace, recall_samples=0)
    report["confirmations"] = checks
    report["note"] = manifest.audit["note"]
    graph = assign_bodies(res.graph)
    probe.confirmations(graph.nodes, checks)
    probe.close()
    trace.emit("done", "done", "Constellation ready")
    manifest = manifest.model_copy(update=dict(
        spent_tokens=res.spent, sections_read=sum(v == "read" for v in res.status.values()),
        node_count=len(graph.nodes), edge_count=len(graph.edges), audit=report, live=False))
    save_run(manifest, list(lib.sections.values()), res.status, res.scores, graph, trace.events)
    return out
