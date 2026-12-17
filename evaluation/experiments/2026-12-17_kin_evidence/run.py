"""Paired offline experiment on D1. No question or answer files are inputs to graph compilation."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from evidence import EvidenceGraph, Family, inputs
from generate import OPTIONS, build_messages, run_jobs
from reader import ROOT as OLD, PREVIOUS, build_context, contexts, digest, load, payload, read_questions, relevant
from solve import Solver, decide

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("KIN_EVIDENCE_DIR", "evaluation/results_kin_evidence_20261217"))
ARMS = ("plain", "original", "typed", "quotes", "full")


def manifest():
    base = HERE.parent / "2026-12-17_kin_auto"
    files = [*map(HERE.joinpath, ("design.md", "evidence.py", "run.py", "challenge.py")),
             Path("ragdata/src/ragdata/kg/kin_evidence.py"),
             *map(base.joinpath, ("family.py", "reader.py", "solve.py")),
             HERE.parent / "2026-12-17_kg_ablation/generate.py"]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


class Grounded(Solver):
    def render(self, q, sources, reading):
        card = super().render(q, sources, reading)
        if not card["full"]:
            return card
        # Avoid using an untyped parent to answer a question about a specific parental line.
        mode, _, _, chain, _ = decide(q, reading, self.names)
        if mode == "relative":
            for p, step in zip(card["ids"][1:], re.findall(r"手足|.", chain)):
                if step in ("父", "母") and self.g.sex.get(p) != {"父": "男", "母": "女"}[step]:
                    card.update(full=card["quotes"], terms=[], status="quotes_only")
                    return card
        for change in self.g.changes:
            if change["rule"] == "royal_alias" and change["b"] in card["ids"]:
                alias, name = change["names"]
                card["full"] = card["full"].replace(name + " 跨處對應依據", f"{name}（又名{alias}）跨處對應依據")
        return card


def compile_graphs():
    c, rulers = inputs()
    return dict(original=Solver(Family("original")), typed=Grounded(EvidenceGraph(c)),
                full=Grounded(EvidenceGraph(c, rulers)))


def prepare(name, solvers):
    old = OLD if name != "challenge" else OUT / "challenge_input"
    if name == "challenge":
        assert manifest() == json.loads((OUT / "freeze.json").read_text())
        questions = json.loads((old / "fresh_questions.json").read_text())
        sources = {}
        for r in load(old / "fresh.jsonl"):
            ids = r["arms"].get("D1", r["arms"]["N"])["ids"]
            sources[r["qid"]] = [r["sources"][i] for i in ids]
    else:
        questions, sources = read_questions(name), contexts(name)
    reads = {r["qid"]: r for r in load(old / (("v3" if name == "v3" else "fresh") + "_readings.jsonl"))}
    assert reads.keys() == {k for k, q in questions.items() if relevant(q)}
    cache = {}
    if name != "challenge":
        for f in (OLD / (name + "_generation"), OLD / "direction", OLD / "replay"):
            for answer in load(f / "answers.jsonl"):
                cache[answer["key"]] = answer
    jobs, details, reuse = {}, {}, {}
    for k, q in questions.items():
        src, row = sources[k], reads.get(k)
        if row:
            assert digest(payload(q, src)) == row["key"]
        cards = {key: solver.render(q, src, row and row["query"]) for key, solver in solvers.items()}
        details[k] = dict(cards=cards, keys={})
        if name == "v3" and not k.startswith("V3_KIN_"):
            continue
        blocks = {"plain": "", "quotes": cards["full"]["quotes"], **{a: c["full"] for a, c in cards.items()}}
        for arm in ARMS:
            messages = build_messages(q, build_context(src), blocks[arm])
            body = dict(OPTIONS, messages=messages)
            key = digest(body)
            details[k]["keys"][arm] = key
            if key in cache:
                assert cache[key]["qid"] == k
                reuse[key] = cache[key]
            else:
                jobs[key] = (k, body, src, q)
    return jobs, reuse, details


async def main(names):
    solvers = compile_graphs()
    OUT.mkdir(exist_ok=True, parents=True)
    g = solvers["full"].g
    (OUT / "changes.json").write_text(json.dumps(g.changes, ensure_ascii=False, indent=2))
    proof = {p: [g.name(p), g.sex[p], g.proof[p]] for p in sorted(g.sex)}
    (OUT / "roles.json").write_text(json.dumps(proof, ensure_ascii=False))
    for name in names:
        jobs, reuse, details = prepare(name, solvers)
        folder = OUT / name
        folder.mkdir(exist_ok=True)
        path = folder / "details.json"
        packed = json.dumps(details, sort_keys=True, ensure_ascii=False)
        if path.exists():
            assert path.read_text() == packed
        else:
            path.write_text(packed)
        print(name, "reused", len(reuse), "new", len(jobs))
        if jobs:
            await run_jobs(jobs, folder)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
