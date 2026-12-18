"""Check new proof coverage against the old inputs and sources. Leave the initial run frozen."""

import asyncio
from collections import Counter
import csv
import json
from pathlib import Path
import re
import time

import replay
import sample
from replay import collect, context, graph, pairs, startup, verify
import kin_calculation
from utils.llm import get_llm_client

HERE = sample.HERE
BASE = replay.OUT


def load(path):
    return json.loads(path.read_text())


def citation(unit):
    book, chapter, verse = unit.split(".")
    return f"【{sample.BOOKS[book]} {chapter}:{verse}】"


def check(qid, row, truth, lists):
    """Verify the conclusion, graph direction and cited lists independently of the solver."""
    assert row["route"] == "R3" and row["evidence"] and row["calc"] == "computed", (qid, row["answer"])
    names = truth["names"]
    a, b = names[-2:]
    if qid.endswith("b"):
        a, b = b, a
    *facts, end = [line for line in row["answer"].splitlines() if line.strip()]
    op, = [r for r in row["trace"] if r["op"] == "kin_calculation"]
    units = row["card"]["evidence"]
    assert op["injected"] == ("answer" if qid[-1] in "cd" else "prompt") and units
    assert set(e[-1] for e in op["edges"]) <= set(units)
    assert all(u in lists for u in units)
    assert set(re.findall("【[^】]+】", row["answer"])) == {citation(u) for u in units}
    if qid[-1] in "cd":
        assert len(facts) == len(units) == 1 and all(n in facts[0] for n in names)
        assert not op["edges"] and op["hops"] == 0
    if qid.endswith("d"):
        assert end.startswith("答案：不能。") and truth["insufficient"] in end, (qid, end)
        children = lists[units[0]][names[0]]
        assert a in children and b in children
        if truth["insufficient"] == "長幼":
            assert children.index(a) < children.index(b)
    elif qid.endswith("c"):
        assert truth["next"] in end and "兄弟" in end and units == truth["units"], (qid, end, units)
        children = lists[units[0]][names[0]]
        assert children[children.index(a) + 1] == truth["next"]
    else:
        assert end == f"答案：{a}和{b}是{truth['relation']}。", (qid, end)
        path = [names[1], names[0], names[2]] if len(names) == 3 else [names[3], names[1], names[0], names[2], names[4]]
        assert op["names"] == (path if path[0] == a else path[::-1]), qid
        assert op["hops"] == len(op["edges"]) == len(path) - 1
        labels = dict(zip(op["nodes"], op["names"], strict=True))
        for i, (p, kind, child, ref) in enumerate(op["edges"]):
            assert kind == "PARENT_OF" and labels[child] in lists[ref][labels[p]]
            assert any(labels[p] in line and labels[child] in line and line.endswith(citation(ref)) for line in facts)
            assert [p, child] == op["nodes"][i:i+2][::-1 if i < op["hops"] // 2 else 1]
    return dict(hops=op["hops"], evidence=units, answer_hash=replay.digest(row["answer"]))


async def main():
    baseline = load(BASE / "run.json")
    frozen = load(HERE / "freeze.json")
    version = sample.manifest()
    assert baseline["frozen"] == frozen
    assert all(v == version[k] for k, v in frozen.items() if k != "backend")
    meta = load(verify.BASE / "run.json")
    cfg = collect.settings
    assert cfg.rag_env == "staging" and meta["build"] == baseline["build"]
    assert cfg.rag_build_id in (meta["build"], "b20261218_cea0f690")
    assert cfg.rag_gen_card and cfg.rag_regnal_card and all(getattr(cfg, k) == v for k, v in meta["config"].items())
    assert cfg.llm_provider == "vllm" and cfg.vllm_base_url + "/v1" == replay.generate.URL
    assert cfg.vllm_model == baseline["options"]["model"] and await get_llm_client().health_check()
    questions = load(HERE / "questions.json")
    truth = load(HERE / "truth.json")
    lists = {}
    for unit, parent, children in sample.families():
        lists.setdefault(unit, {})[parent] = children
    dst = BASE / "regression" / str(time.time_ns())
    dst.mkdir(parents=True)
    print("Output", dst)
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fp == meta["encoders"]
    try:
        await startup.run(fp)
        active = context.active()
        assert active.build.build_id == cfg.rag_build_id and (await graph.usable()).ready
        if cfg.rag_build_id == meta["build"]:
            lexicon = pairs.ROOT / "layers/route/route@d785434cacc3/routing_lexicon.json"
            active = pairs.candidate(active)
            context.install(active, context.handshake())
        else:
            lexicon = active.build.contracts_dir / "routing_lexicon.json"
        assert sample.sha(lexicon) == baseline["lexicon"]
        summary = dict(build=cfg.rag_build_id, backend=version["backend"], runner=sample.sha(Path(__file__)), checked={})
        for qid, question in questions.items():
            baseline_rows = load(BASE / f"{qid}.json")
            rows = {arm: await replay.ask(qid, question, arm) for arm in "BC"}
            sample.freeze(dst / f"{qid}.json", rows)
            checked = {}
            for arm, row in rows.items():
                assert row["used_pair"] == (arm == "C"), (qid, arm)
                assert row["ids"] == baseline_rows[arm]["ids"], (qid, arm, row["ids"])
                checked[arm] = check(qid, row, truth[qid[:3]], lists)
            summary["checked"][qid] = checked
            if len(summary["checked"]) % 10 == 0:
                print("Verified both arms", len(summary["checked"]))
        print("Hops", Counter(r["B"]["hops"] for r in summary["checked"].values()))
        counts, cases = await kin_calculation.screen(active)
        old = [await kin_calculation.replay(*case) for case in cases]
        kin_calculation.check_family(old)
        sample.freeze(dst / "kin_family.json", dict(screen=counts, rows=old))
        summary["original_screen"] = counts
        sample.freeze(dst / "summary.json", summary)
        with (dst / "regression.tsv").open("w", newline="") as stream:
            table = csv.writer(stream, delimiter="\t", lineterminator="\n")
            table.writerow(["qid", "B_hops", "C_hops", "B_units", "C_units", "B_hash", "C_hash"])
            for qid, checked in sorted(summary["checked"].items()):
                b, c = checked["B"], checked["C"]
                table.writerow([qid, b["hops"], c["hops"], ",".join(b["evidence"]), ",".join(c["evidence"]),
                                b["answer_hash"][:12], c["answer_hash"][:12]])
        print("Verified", len(questions), "pairs plus", len(old), "original proofs")
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
