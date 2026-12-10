"""A small hand-written sample run (no PDF, no API) so the website can be developed and tried offline.
It is marked `sample: true` and the UI labels it as sample data."""
from __future__ import annotations

from pathlib import Path

from .celestial import assign_bodies
from .runs import now_iso, save_run
from .schema import Document, Edge, Graph, Node, RunManifest, Section
from .trace import Trace

DOC = "sample-linear-algebra"

SECTIONS = [  # (key, title, level, parent, pages, eq)
    ("c1", "1 Vectors and Matrices", 1, None, (1, 30), 60),
    ("c1s1", "1.1 Vectors", 2, "c1", (1, 9), 12),
    ("c1s2", "1.2 Matrix Multiplication", 2, "c1", (10, 20), 30),
    ("c1s3", "1.3 History Notes", 2, "c1", (21, 30), 0),
    ("c2", "2 Linear Systems", 1, None, (31, 70), 120),
    ("c2s1", "2.1 Gaussian Elimination", 2, "c2", (31, 44), 40),
    ("c2s2", "2.2 Rank and Invertibility", 2, "c2", (45, 58), 45),
    ("c2s3", "2.3 Determinants", 2, "c2", (59, 70), 50),
    ("c3", "3 Eigenvalues", 1, None, (71, 110), 140),
    ("c3s1", "3.1 Eigenvalues and Eigenvectors", 2, "c3", (71, 84), 50),
    ("c3s2", "3.2 Diagonalization", 2, "c3", (85, 97), 45),
    ("c3s3", "3.3 The Spectral Theorem", 2, "c3", (98, 110), 45),
]

N = [  # id, kind, name, section, page, importance, latex, plain english, verbatim
    ("vector", "definition", "Vector", "c1s1", 2, 4, r"\mathbf{v} = (v_1, \dots, v_n)",
     "A list of numbers that you can add together and stretch by a number.",
     "A vector in R^n is an ordered list of n real numbers."),
    ("dot-product", "formula", "Dot product", "c1s1", 5, 3, r"\mathbf{u}\cdot\mathbf{v} = \sum_i u_i v_i",
     "Multiply matching entries and add them up; it measures how much two vectors point the same way.", None),
    ("matrix", "definition", "Matrix", "c1s2", 10, 4, None,
     "A rectangular grid of numbers that describes a linear transformation.",
     "An m by n matrix is a rectangular array of numbers with m rows and n columns."),
    ("matrix-multiplication", "formula", "Matrix multiplication", "c1s2", 12, 4, r"(AB)_{ij} = \sum_k A_{ik} B_{kj}",
     "Entry (i, j) of AB is the dot product of row i of A with column j of B.", None),
    ("cayley", "person", "Arthur Cayley", "c1s3", 22, 1, None,
     "19th-century mathematician credited with the modern definition of matrix multiplication.", None),
    ("gaussian-elimination", "concept", "Gaussian elimination", "c2s1", 32, 5, None,
     "A step-by-step recipe that uses row operations to turn a system of equations into an easy triangular one.",
     None),
    ("row-echelon-form", "definition", "Row echelon form", "c2s1", 35, 3, None,
     "A staircase shape: each row's first nonzero entry sits to the right of the one above it.",
     "A matrix is in row echelon form if all zero rows are at the bottom and each leading entry is to the right of the leading entry in the row above."),
    ("elimination-example", "example", "Solving a 3×3 system", "c2s1", 40, 2, None,
     "A worked example applying elimination to three equations in three unknowns.", None),
    ("rank", "definition", "Rank", "c2s2", 46, 4, r"\operatorname{rank}(A)",
     "The number of truly independent rows (or columns) a matrix has.",
     "The rank of A is the number of pivots in its row echelon form."),
    ("invertible-matrix-theorem", "theorem", "Invertible Matrix Theorem", "c2s2", 52, 5, None,
     "For a square matrix, being invertible, having full rank, having only the zero solution to Ax = 0, and having a nonzero determinant all mean the same thing.",
     "Let A be an n by n matrix. Then A is invertible if and only if rank A = n, if and only if Ax = 0 has only the trivial solution."),
    ("determinant", "definition", "Determinant", "c2s3", 60, 5, r"\det(A) = \sum_{\sigma} \operatorname{sgn}(\sigma) \prod_i a_{i\sigma(i)}",
     "A single number computed from a square matrix that tells you how it scales area or volume; zero means it squashes space flat.",
     None),
    ("det-product-rule", "theorem", "Product rule for determinants", "c2s3", 66, 4, r"\det(AB) = \det(A)\det(B)",
     "The scaling factor of doing two transformations in a row is the product of their scaling factors.",
     "For n by n matrices A and B, det(AB) = det(A) det(B)."),
    ("eigenvalue", "definition", "Eigenvalue and eigenvector", "c3s1", 72, 5, r"A\mathbf{v} = \lambda \mathbf{v}",
     "A direction the matrix only stretches (never turns); the stretch factor is the eigenvalue.",
     "A nonzero vector v is an eigenvector of A with eigenvalue λ if Av = λv."),
    ("characteristic-polynomial", "formula", "Characteristic polynomial", "c3s1", 76, 4, r"p(\lambda) = \det(A - \lambda I)",
     "Eigenvalues are exactly the roots of this polynomial.", None),
    ("diagonalization", "theorem", "Diagonalization theorem", "c3s2", 86, 5, r"A = PDP^{-1}",
     "If a matrix has enough independent eigenvectors, you can rewrite it as a simple diagonal matrix in a new basis.",
     "An n by n matrix A is diagonalizable if and only if A has n linearly independent eigenvectors."),
    ("diag-example", "example", "Diagonalizing a 2×2 matrix", "c3s2", 90, 2, None,
     "Worked example finding P and D for a 2×2 matrix.", None),
    ("symmetric-matrix", "definition", "Symmetric matrix", "c3s3", 98, 3, r"A^T = A",
     "A matrix that equals its own mirror image across the diagonal.", "A matrix A is symmetric if A^T = A."),
    ("spectral-theorem", "theorem", "Spectral theorem", "c3s3", 101, 5, r"A = Q\Lambda Q^T",
     "Every symmetric matrix can be rotated into a diagonal one: its eigenvectors are perpendicular and its eigenvalues are real.",
     "If A is a real symmetric matrix, then A has an orthonormal basis of eigenvectors and all of its eigenvalues are real."),
]

E = [
    ("dot-product", "vector", "depends_on"), ("matrix-multiplication", "matrix", "depends_on"),
    ("matrix-multiplication", "dot-product", "uses_formula"), ("cayley", "matrix-multiplication", "related_to"),
    ("gaussian-elimination", "matrix", "depends_on"), ("row-echelon-form", "gaussian-elimination", "related_to"),
    ("elimination-example", "gaussian-elimination", "example_of"), ("rank", "row-echelon-form", "depends_on"),
    ("invertible-matrix-theorem", "rank", "depends_on"), ("invertible-matrix-theorem", "determinant", "depends_on"),
    ("det-product-rule", "determinant", "depends_on"), ("determinant", "matrix", "depends_on"),
    ("eigenvalue", "matrix", "depends_on"), ("characteristic-polynomial", "determinant", "depends_on"),
    ("characteristic-polynomial", "eigenvalue", "related_to"), ("diagonalization", "eigenvalue", "depends_on"),
    ("diagonalization", "invertible-matrix-theorem", "depends_on"), ("diag-example", "diagonalization", "example_of"),
    ("spectral-theorem", "symmetric-matrix", "depends_on"), ("spectral-theorem", "diagonalization", "generalizes"),
    ("spectral-theorem", "orthogonality", "depends_on"),
]


def build_demo() -> Path:
    sid = lambda k: f"{DOC}:{k}"  # noqa: E731
    sections: list[Section] = []
    for key, title, level, parent, (a, b), eq in SECTIONS:
        sections.append(Section(id=sid(key), doc_id=DOC, title=title, level=level,
                                parent=sid(parent) if parent else None, page_start=a, page_end=b,
                                tokens=(b - a + 1) * 600, equation_count=eq,
                                summary=f"Sample summary of {title[4:] if title[1] == '.' else title[2:]}."))
    by_id = {s.id: s for s in sections}
    for s in sections:
        if s.parent:
            by_id[s.parent].children.append(s.id)

    nodes = []
    for nid, kind, name, sec, page, imp, latex, plain, verbatim in N:
        chapter = sid(sec[:2])
        nodes.append(Node(id=nid, kind=kind, name=name, doc_id=DOC, source_page=page, section_id=sid(sec),
                          chapter_id=chapter, importance=imp, latex=latex, plain_english=plain,
                          verbatim=verbatim, verbatim_status="verified" if verbatim else "none"))
    nodes.append(Node(id="orthogonality", kind="concept", name="Orthogonality", stub=True, importance=2))
    graph = assign_bodies(Graph(nodes=nodes, edges=[Edge(source=s, target=t, type=ty) for s, t, ty in E]))

    goal = "Final exam: eigenvalues, diagonalization and the spectral theorem"
    status = {sid(k): "read" for k in ["c1s2", "c2s2", "c2s3", "c3s1", "c3s2", "c3s3", "c1s1", "c2s1"]}
    status.update({sid("c1"): "opened", sid("c2"): "opened", sid("c3"): "opened", sid("c1s3"): "read"})
    scores = {s.id: {"sem": 0.0, "kw": 0.0, "eq": 0.0, "idx": 0.0, "score": 0.0} for s in sections}
    for k, sc in {"c3": 3.4, "c3s1": 3.6, "c3s2": 3.8, "c3s3": 3.7, "c2": 2.2, "c2s1": 1.4, "c2s2": 2.0,
                  "c2s3": 2.4, "c1": 1.1, "c1s1": 0.9, "c1s2": 1.3, "c1s3": 0.2}.items():
        scores[sid(k)]["score"] = sc

    t = Trace(verbose=False)
    t.emit("parse", "doc", "Parsed “Sample: Linear Algebra Notes”: 110 pages, 12 sections (PDF bookmarks)")
    t.emit("index", "start", "Indexing 12 of 12 sections (0 cached)")
    for s in sections:
        t.emit("index", "indexed", f"Indexed “{s.title}”", s.id, summary=s.summary)
    t.emit("scout", "scores", "Scout scored every section", scores=scores)
    script = [
        ("open", "c3"), ("read", "c3s2"), ("read", "c3s3"), ("read", "c3s1"), ("open", "c2"),
        ("follow", "c3s2", "invertible-matrix-theorem", "c2s2"), ("follow", "c3s1", "determinant", "c2s3"),
        ("read", "c2s3"), ("read", "c2s2"), ("follow", "c2s2", "rank", "c2s1"), ("read", "c2s1"),
        ("open", "c1"), ("follow", "c2s1", "matrix", "c1s2"), ("read", "c1s2"), ("read", "c1s1"),
        ("missing", "c3s3", "orthogonality"), ("read", "c1s3"),
    ]
    found = {s: [n[0] for n in N if n[3] == s] for s in {n[3] for n in N}}
    for step in script:
        kind, key = step[0], step[1]
        s = by_id[sid(key)]
        if kind == "open":
            t.emit("scout", "open", f"Opening “{s.title}” into {len(s.children)} subsections", s.id,
                   children=s.children)
        elif kind == "read":
            t.emit("read", "start", f"Reading “{s.title}” (p. {s.page_start}–{s.page_end})", s.id,
                   reason="score", depth=0, tokens=s.tokens)
            new = found.get(key, [])
            t.emit("read", "done", f"Found {len(new)} new nodes in “{s.title}”", s.id, new_nodes=new,
                   names=[n.name for n in nodes if n.id in new], vision=False, flagged=False, errors=[])
        elif kind == "follow":
            target = by_id[sid(step[3])]
            t.emit("follow", "prereq", f"Prerequisite “{step[2]}” → queued “{target.title}”", s.id,
                   prereq=step[2], target=target.id, depth=1)
        elif kind == "missing":
            t.emit("follow", "missing", f"No section found that defines “{step[2]}”", s.id, prereq=step[2])
        elif kind == "skip":
            status[s.id] = "skipped"
            t.emit("scout", "skip", f"Skipping “{s.title}” (score below cutoff)", s.id)
    t.emit("merge", "graph", f"Merged graph: {len(graph.nodes)} nodes, {len(graph.edges)} edges")
    t.emit("audit", "citations", "Citation spot-check: sample data, not checked")
    t.emit("done", "done", "Constellation ready")

    doc = Document(id=DOC, title="Sample: Linear Algebra Notes", file_name="(sample, no PDF)", sha256="sample",
                   page_count=110, has_toc=True, has_back_index=False)
    manifest = RunManifest(id="sample-linear-algebra", title="Sample: Linear Algebra (demo data)", goal=goal,
                           mode="goal", created=now_iso(), documents=[doc], budget_tokens=150000,
                           spent_tokens=sum(s.tokens for s in sections if status.get(s.id) == "read"),
                           sections_read=sum(v == "read" for v in status.values()), sections_total=len(sections),
                           node_count=len(graph.nodes), edge_count=len(graph.edges), sample=True,
                           audit={"note": "Hand-written sample data. Not extracted from a real PDF."})
    return save_run(manifest, sections, status, scores, graph, t.events)
