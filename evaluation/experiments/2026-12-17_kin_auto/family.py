"""A versioned in-memory view. No write access to any graph database is needed."""
from collections import defaultdict
from dataclasses import dataclass
import re

from reader import GRAPH, HERE, TEXT, load


@dataclass(frozen=True)
class Edge:
    a: str
    b: str
    op: str
    units: tuple


def ordered(*parts):
    return tuple(dict.fromkeys(x for part in parts for x in part))


class Family:
    def __init__(self, stage="enriched"):
        assert stage in ("original", "identity", "enriched")
        self.verses = {r["unit_key"]: r["text"] for r in load(TEXT / "verse_units.jsonl")}
        self.people = {n["id"]: n["props"] for n in load(GRAPH / "kg_nodes.jsonl") if n["kind"] == "Person"}
        self.edges, self.sex, self.proof, self.identity = {}, {}, {}, {}
        self.touched = set()
        for e in load(GRAPH / "kg_edges.jsonl"):
            op = {"PARENT_OF": "P", "SIBLING_OF": "B", "SPOUSE_OF": "S"}.get(e["type"])
            if not op:
                continue
            a, b, p = e["src"], e["dst"], e["props"]
            self.add(a, b, op, tuple(p["evidence_units"]))
            if op == "P" and p["role"] == "M":
                self.sex[a] = "女"
                self.proof[a] = (p["evidence_units"][0],)
        assert len(self.people) == 1888 and len(self.edges) == 1572
        before = set(self.edges.values())
        if stage != "original":
            self.overlay(stage)
        self.patched = set(self.edges.values()) - before
        self.by_name, self.adj = defaultdict(set), defaultdict(list)
        for pid, p in self.people.items():
            for n in p["surfaces"]:
                self.by_name[n].add(pid)
        for e in self.edges.values():
            if self.people[e.a]["kin_conflict"] or self.people[e.b]["kin_conflict"]:
                continue
            self.adj[e.a].append(("D" if e.op == "P" else e.op, e.b, e))
            self.adj[e.b].append(("U" if e.op == "P" else e.op, e.a, e))
        self.validate()

    def add(self, a, b, op, units):
        assert a in self.people and b in self.people and a != b and units
        if op != "P" and b < a:
            a, b = b, a
        assert (a, b, op) not in self.edges, (a, b, op)
        self.edges[a, b, op] = Edge(a, b, op, units)

    def name(self, pid):
        return self.people[pid]["label"]

    def overlay(self, stage):
        for line in (HERE / "overlay.txt").read_text().splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            op, *tokens = line.split()
            args = [s for s in tokens if "." not in s]
            units = tuple(s for s in tokens if "." in s)
            assert units and all(u in self.verses for u in units)
            body = " ".join(self.verses[u] for u in units)
            if stage == "identity" and op not in ("link", "move", "retarget", "retail", "new", "mention"):
                continue
            if op == "new":
                a, label = args
                if stage == "identity" and a != "kenaz_jr":
                    continue
                assert a not in self.people and label in body
                self.people[a] = dict(label=label, surfaces=[label], mention_units=list(units), kin_conflict=False)
                self.touched.add(label)
                continue
            for pid in args:
                self.touched.update(self.people[pid]["surfaces"])
            if op == "mention":
                pid, = args
                assert all(self.name(pid) in self.verses[u] for u in units)
                self.people[pid]["mention_units"] = ordered(self.people[pid]["mention_units"], units)
            elif op in ("F", "M"):
                for pid in args:
                    assert any(n in body for n in self.people[pid]["surfaces"])
                    sex = "男" if op == "F" else "女"
                    assert self.sex.get(pid, sex) == sex
                    self.sex[pid], self.proof[pid] = sex, units
            elif op in ("P", "S", "B"):
                a, b = args
                assert all(self.name(p) in body for p in (a, b)), line
                self.add(a, b, op, units)
                for p in args:
                    self.people[p]["mention_units"] = ordered(self.people[p]["mention_units"],
                                                              [u for u in units if self.name(p) in self.verses[u]])
            elif op in ("link", "move"):
                a, b = args
                assert self.name(a) == self.name(b) and self.name(a) in body
                left, right = self.people[a], self.people[b]
                moved = left["mention_units"] if op == "link" else units
                assert set(moved) <= set(left["mention_units"])
                left["mention_units"] = tuple(u for u in left["mention_units"] if u not in moved)
                right["mention_units"] = ordered(right["mention_units"], moved)
                if op == "link":
                    assert not (left["kin_conflict"] or right["kin_conflict"])
                    for key, edge in list(self.edges.items()):
                        if a in (edge.a, edge.b):
                            del self.edges[key]
                            self.add(b if edge.a == a else edge.a, b if edge.b == a else edge.b,
                                     edge.op, edge.units)
                    assert a not in self.sex
                    del self.people[a]
                    self.identity[b] = ordered(self.identity.get(b, ()), units)
            elif op in ("retarget", "retail"):
                a, b, replacement = args
                old = self.edges.pop((a, b, "P"))
                assert self.name(replacement) == self.name(a if op == "retarget" else b)
                if op == "retail":
                    self.people[b]["mention_units"] = [u for u in self.people[b]["mention_units"] if u not in units]
                    b = replacement
                else:
                    a = replacement
                self.add(a, b, "P", ordered(units, old.units))
            else:
                raise ValueError(op)

    def validate(self):
        parent = defaultdict(list)
        for edge in self.edges.values():
            assert all(u in self.verses for u in edge.units)
            if edge.op == "P":
                parent[edge.b].append(edge.a)
        done = set()

        def visit(pid, chain):
            if pid in done:
                return
            assert pid not in chain, (pid, chain)
            for ancestor in parent[pid]:
                visit(ancestor, chain | {pid})
            done.add(pid)
        for p in self.people:
            visit(p, set())

    def siblings(self, pid):
        direct = {b: [e] for d, b, e in self.adj[pid] if d == "B"}
        for d, a, parent in self.adj[pid]:
            if d == "U":
                for direction, b, child in self.adj[a]:
                    if direction == "D" and b != pid:
                        direct.setdefault(b, [parent, child])
        return direct

    def neighbors(self, pid, step):
        if step == "手足":
            return list(self.siblings(pid).items())
        direction = "U" if step in ("親", "父", "母") else "S" if step == "配" else "D"
        sex = {"父": "男", "母": "女", "子": "男", "女": "女"}.get(step)
        candidates = [(p, [e]) for d, p, e in self.adj[pid] if d == direction]
        if not sex:
            return candidates
        confirmed = [pair for pair in candidates if self.sex.get(pair[0]) == sex]
        return confirmed or [pair for pair in candidates if pair[0] not in self.sex]

    def paths(self, start, end, blood=False):
        frontier = [((start,), (), "")]
        for _ in range(5):
            found, more = [], []
            for nodes, edges, kinds in frontier:
                for direction, p, edge in self.adj[nodes[-1]]:
                    if p in nodes or (blood and direction == "S"):
                        continue
                    desc = kinds + direction
                    if not re.fullmatch(r"S?U*B?D*S?", desc):
                        continue
                    item = (nodes + (p,), edges + (edge,), desc)
                    if p == end:
                        found.append(item)
                    else:
                        more.append(item)
            if found:
                return found
            frontier = more
        return []


if __name__ == "__main__":
    from collections import Counter
    from kin_check import audit
    for version in ("original", "identity", "enriched"):
        g = Family(version)
        view = defaultdict(dict)
        for edge in g.edges.values():
            rel = {"P": ">", "B": "~", "S": "="}[edge.op]
            view[rel][edge.a, edge.b] = ",".join(edge.units)
            if rel != ">":
                view[rel][edge.b, edge.a] = ",".join(edge.units)
        for p in g.people:
            for b, edges in g.siblings(p).items():
                view["~"].setdefault((p, b), "+".join(e.units[0] for e in edges))
        cases = (HERE.parent / "2026-12-17_kg_ablation/kin_patterns.txt").read_text().splitlines()
        results = {}
        for line in cases:
            q, *pattern = line.split()
            results[q] = "skip" if pattern[0] == "-" else audit(g.people, view, pattern)[0]
        print(version, len(g.people), len(g.edges), Counter(results.values()),
              [q for q, s in results.items() if s != "match"])
