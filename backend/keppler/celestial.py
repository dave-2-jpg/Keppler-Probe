"""Hierarchy mapping: chapter = constellation, key theorem/concept = star, supporting concept = planet,
formula/example = moon, person = comet, unresolved prerequisite = dim star."""
from __future__ import annotations

from collections import Counter, defaultdict

from .schema import Graph, Node


def assign_bodies(g: Graph) -> Graph:
    nodes = {n.id: n for n in g.nodes}
    neighbours: dict[str, set[str]] = defaultdict(set)
    dependents: Counter[str] = Counter()
    for e in g.edges:
        neighbours[e.source].add(e.target)
        neighbours[e.target].add(e.source)
        if e.type == "depends_on":
            dependents[e.target] += 1

    for n in g.nodes:
        n.orbits = None
        if n.stub:
            n.body = "dim_star"
        elif n.kind == "person":
            n.body = "comet"
        elif n.kind == "theorem" or (n.kind in ("definition", "concept") and n.importance >= 4):
            n.body = "star"
        elif n.kind in ("definition", "concept"):
            n.body = "planet"
        else:
            n.body = "moon"
        n.brightness = round(min(1.0, 0.25 + 0.13 * n.importance + 0.05 * min(4, dependents[n.id])), 3)

    by_chapter: dict[str | None, list[Node]] = defaultdict(list)
    for n in g.nodes:
        by_chapter[n.chapter_id].append(n)
    for chapter, members in by_chapter.items():
        if chapter and not any(m.body == "star" for m in members):
            best = max((m for m in members if m.body in ("planet", "moon")),
                       key=lambda m: (m.importance, dependents[m.id]), default=None)
            if best:
                best.body = "star"

    def host(n: Node, allowed: tuple[str, ...]) -> str | None:
        cands = [nodes[i] for i in neighbours[n.id] if i in nodes and nodes[i].body in allowed]
        same = [c for c in cands if c.chapter_id == n.chapter_id] or cands
        if same:
            return max(same, key=lambda c: (c.importance, dependents[c.id])).id
        chapter_stars = [m for m in by_chapter[n.chapter_id] if m.body == "star" and m.id != n.id]
        if chapter_stars and "star" in allowed:
            return max(chapter_stars, key=lambda c: (c.importance, dependents[c.id])).id
        return None

    for n in g.nodes:
        if n.body == "planet":
            n.orbits = host(n, ("star",))
            if n.orbits is None:
                n.body = "star"
    for n in g.nodes:
        if n.body == "moon":
            n.orbits = host(n, ("planet", "star"))
            if n.orbits is None:
                n.body = "planet"
                n.orbits = host(n, ("star",))
                if n.orbits is None:
                    n.body = "star"
    return g
