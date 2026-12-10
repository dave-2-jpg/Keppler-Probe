"""Stage 5 helpers: merge reader output into one graph (dedupe by aliases), stubs for missing prerequisites."""
from __future__ import annotations

import re

from .reader import ReadResult
from .schema import Edge, Graph, Node


def name_key(name: str) -> str:
    s = re.sub(r"^(the|a|an)\s+", "", name.lower().strip())
    return re.sub(r"[^a-z0-9]+", "", s)


class GraphBuilder:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: dict[tuple[str, str, str], Edge] = {}
        self.keys: dict[str, str] = {}   # name/alias key -> node id

    def _resolve(self, node_id: str, name: str = "", aliases: list[str] | None = None) -> str | None:
        if node_id in self.nodes:
            return node_id
        for label in [name, *(aliases or []), node_id.replace("-", " ")]:
            k = name_key(label) if label else ""
            if k and k in self.keys:
                return self.keys[k]
        return None

    def _index(self, n: Node) -> None:
        for label in [n.name, *n.aliases, n.id.replace("-", " ")]:
            k = name_key(label)
            if k:
                self.keys.setdefault(k, n.id)

    def known(self) -> dict[str, str]:
        return {i: n.name for i, n in self.nodes.items() if not n.stub}

    def merge(self, r: ReadResult) -> list[str]:
        """Merge one section's result. Returns ids of genuinely new (non-stub) nodes."""
        id_map: dict[str, str] = {}
        new: list[str] = []
        for n in r.nodes:
            existing_id = self._resolve(n.id, n.name, n.aliases)
            if existing_id is None:
                self.nodes[n.id] = n
                self._index(n)
                id_map[n.id] = n.id
                new.append(n.id)
                continue
            id_map[n.id] = existing_id
            old = self.nodes[existing_id]
            if old.stub:
                self.nodes[existing_id] = n.model_copy(update={"id": existing_id,
                                                               "aliases": sorted(set(old.aliases + n.aliases))})
                new.append(existing_id)
            else:
                old.aliases = sorted(set(old.aliases + n.aliases + ([n.name] if n.name != old.name else [])))
                old.importance = max(old.importance, n.importance)
                if old.verbatim_status != "verified" and n.verbatim_status == "verified":
                    old.verbatim, old.verbatim_status, old.transcribed = n.verbatim, "verified", None
                    old.source_page, old.section_id, old.doc_id = n.source_page, n.section_id, n.doc_id
                old.latex = old.latex or n.latex
                old.plain_english = old.plain_english or n.plain_english
            self._index(self.nodes[existing_id])

        for pid, pname in r.prerequisites.items():
            if pid in id_map:
                continue
            existing_id = self._resolve(pid, pname)
            if existing_id:
                id_map[pid] = existing_id
            else:
                stub = Node(id=pid, kind="concept", name=pname, stub=True, importance=2)
                self.nodes[pid] = stub
                self._index(stub)
                id_map[pid] = pid

        for e in r.edges:
            src = id_map.get(e.source) or self._resolve(e.source)
            tgt = id_map.get(e.target) or self._resolve(e.target)
            if src and tgt and src != tgt:
                self.edges[(src, tgt, e.type)] = Edge(source=src, target=tgt, type=e.type)
        return new

    def undefined_prerequisites(self) -> list[Node]:
        targets = {e.target for e in self.edges.values() if e.type == "depends_on"}
        return [n for n in self.nodes.values() if n.stub and n.id in targets]

    def graph(self) -> Graph:
        return Graph(nodes=list(self.nodes.values()), edges=list(self.edges.values()))
