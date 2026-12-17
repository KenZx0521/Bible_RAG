"""Post hoc. Infer sex of the named child from explicit terms in parent-edge citations."""
import asyncio
import json
from collections import Counter, defaultdict

from family import Family
from generate import OPTIONS, build_messages, run_jobs
from reader import ROOT, TEXT, build_context, contexts, digest, load, read_questions
from solve import Solver


def infer(g):
    spans = defaultdict(list)
    for t in load(TEXT / "name_spans.jsonl"):
        if t["region"] == "body" and not t["merge_group"]:
            spans[t["container_id"]].append(t)
    evidence = defaultdict(lambda: defaultdict(set))
    for (a, b, op), edge in g.edges.items():
        if op != "P" or any(g.people[p]["kin_conflict"] for p in (a, b)):
            continue
        for u in edge.units:
            body = g.verses[u]
            ts = sorted(spans[u], key=lambda t: t["start"])
            for left, right in zip(ts, ts[1:]):
                gap = body[left["end"]:right["start"]]
                for kin, sex in [("兒子", "男"), ("女兒", "女")]:
                    if gap == "的" + kin + "是":
                        x, y = left, right
                    elif gap == "是" and body[right["end"]:].startswith("的" + kin):
                        x, y = right, left
                    else:
                        continue
                    if all({p for p in g.by_name.get(t["surface"], ())
                            if u in g.people[p]["mention_units"]} == {pid}
                           for t, pid in [(x, a), (y, b)]):
                        # A child being someone's son gives no sex information about that parent.
                        evidence[b][sex].add(u)
    new = {}
    for pid, proof in evidence.items():
        if pid in g.sex or len(proof) != 1:
            continue
        (sex, units), = proof.items()
        g.sex[pid] = sex
        g.proof[pid] = tuple(sorted(units))
        new[pid] = [sex, g.proof[pid]]
    return new


def prepare():
    solvers = {}
    for stage in ("original", "enriched"):
        graph = Family(stage)
        new = infer(graph)
        print(stage, "new tags", Counter(s for s, _ in new.values()))
        solvers[stage] = Solver(graph)
    tasks, cached, mapping = {}, {}, {}
    for dataset in ("v3", "fresh"):
        src = contexts(dataset)
        reads = {r["qid"]: r["query"] for r in load(ROOT / (dataset + "_readings.jsonl"))}
        d = ROOT / (dataset + "_generation")
        for r in load(d / "answers.jsonl"):
            cached[r["key"]] = r
        for k, q in read_questions(dataset).items():
            if dataset == "v3" and not k.startswith("V3_KIN_"):
                continue
            mapping[k] = {}
            for stage, solver in solvers.items():
                card = solver.render(q, src[k], reads.get(k))
                msg = build_messages(q, build_context(src[k]), card["full"])
                payload = {**OPTIONS, "messages": msg}
                key = digest(payload)
                mapping[k][stage] = dict(key=key, status=card["status"], ids=card.get("ids", []),
                                         terms=card.get("terms", []))
                if key not in cached:
                    tasks[key] = (k, payload, src[k], q)
    return tasks, cached, mapping


if __name__ == "__main__":
    target = ROOT / "direction"
    target.mkdir(exist_ok=True)
    jobs, _, index = prepare()
    (target / "arm_keys.json").write_text(json.dumps(index, ensure_ascii=False, indent=2))
    asyncio.run(run_jobs(jobs, target))
