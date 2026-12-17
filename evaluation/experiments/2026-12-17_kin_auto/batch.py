"""Generate only unique requests. Preserve the existing D1 answers when the inputs are identical."""
import asyncio
import json
import sys
from pathlib import Path

from generate import OPTIONS, build_messages, run_jobs
from reader import PREVIOUS, ROOT, build_context, contexts, digest, load, read_questions


async def main(name, baseline_only=False):
    destination = ROOT / (name + "_generation")
    destination.mkdir(exist_ok=True, parents=True)
    rows = contexts(name)
    questions = read_questions(name)
    tasks, mapping = {}, {}
    decisions = {} if baseline_only else json.loads((ROOT / (name + "_cards.json")).read_text())
    for qid, q in sorted(questions.items()):
        # This condition selects the evaluation population only, after routing.
        if name == "v3" and not qid.startswith("V3_KIN_"):
            continue
        sources = rows[qid]
        rendered = build_context(sources)
        mapping[qid] = {}
        blocks = {"plain": ""}
        if not baseline_only:
            entry = decisions[qid]
            for key in ("original", "quotes", "rows", "full"):
                blocks[key] = entry[key]
        for key, card in blocks.items():
            payload = {**OPTIONS, "messages": build_messages(q, rendered, card)}
            signature = digest(payload)
            mapping[qid][key] = signature
            tasks[signature] = (qid, payload, sources, q)
    path = destination / "arm_keys.json"
    if path.exists():
        for k, m in json.loads(path.read_text()).items():
            assert m.items() <= mapping[k].items()
    path.write_text(json.dumps(mapping, indent=2))
    output = destination / "answers.jsonl"
    if not output.exists():
        have = set()
        with output.open("x") as f:
            for old in (PREVIOUS, PREVIOUS / "pilot"):
                if not (old / "answers.jsonl").exists():
                    continue
                for r in load(old / "answers.jsonl"):
                    if r["key"] in tasks and r["key"] not in have:
                        print(json.dumps(r, ensure_ascii=False), file=f)
                        have.add(r["key"])
    await run_jobs(tasks, destination)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], "--baseline" in sys.argv))
