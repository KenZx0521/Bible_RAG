"""Post hoc comparator. Replay r15's two archived card draws on this run's D1 sources."""
import asyncio
import hashlib
import json

from generate import OPTIONS, build_messages, run_jobs
from reader import ROOT, V3, build_context, contexts, digest, load, read_questions


def prepare():
    qs, src = read_questions("v3"), contexts("v3")
    cached = {r["key"]: r for r in load(ROOT / "v3_generation/answers.jsonl")}
    folder = V3.parents[1] / "run_r15c6"
    tasks, index = {}, {}
    for arm in ("G", "G2"):
        old = {r["qid"]: r for r in load(folder / (arm + ".jsonl"))}
        same, active = 0, 0
        for k, q in sorted(qs.items()):
            if not k.startswith("V3_KIN_"):
                continue
            r = old[k]
            assert r["question_sha256"] == hashlib.sha256(q.encode()).hexdigest()
            assert not r["errors"]
            same_order = [s["id"] for s in r["sources"]] == [s["id"] for s in src[k]]
            same += same_order
            card = r["aux_card"]
            assert not card or card["kind"] == "kin"
            active += bool(card)
            msg = build_messages(q, build_context(src[k]), card["text"] if card else "")
            payload = {**OPTIONS, "messages": msg}
            key = digest(payload)
            index.setdefault(k, {})[arm] = dict(key=key, same_order=same_order, active=bool(card))
            if key not in cached:
                tasks[key] = (k, payload, src[k], q)
        print(arm, "same ID order", same, "active cards", active)
    assert len(index) == 35
    return tasks, cached, index


if __name__ == "__main__":
    folder = ROOT / "replay"
    folder.mkdir(exist_ok=True)
    jobs, _, keys = prepare()
    (folder / "arm_keys.json").write_text(json.dumps(keys, indent=2))
    asyncio.run(run_jobs(jobs, folder))
