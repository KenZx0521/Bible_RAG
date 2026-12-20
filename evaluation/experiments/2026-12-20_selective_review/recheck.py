"""Exercise the final citation parser on the same API requests and cached completions."""
import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import paired


def main():
    root = paired.OUT
    engine = paired.engine
    here = paired.HERE
    cases = engine.read(here / "panel.json") + engine.read(here.parent / "2026-12-20_evidence_review/panel.json")
    questions = {r[0]: r[2] for r in cases}
    assert len(questions) == 46
    with TemporaryDirectory() as folder:
        temp = Path(folder)
        shutil.copytree(root / "cache", temp / "cache", ignore=shutil.ignore_patterns("*.lock"))
        engine.questions = lambda _: questions
        engine.run = paired.paired
        engine.OUT = paired.OUT = temp
        asyncio.run(engine.main("holdout", ["base", "candidate"]))
        for arm in ("base", "candidate"):
            for qid in questions:
                path = Path(arm, qid + ".json")
                a, b = [engine.read(directory / path) for directory in (root, temp)]
                for field in ("question", "answer", "calls"):
                    assert a[field] == b[field], (path, field)
                assert [(s["id"], s["context"]) for s in a["sources"]] == [(s["id"], s["context"]) for s in b["sources"]]
                assert a["retrieval_stats"].get("evidence_review") == b["retrieval_stats"].get("evidence_review")
        print("Matched 92 handler responses, including review traces and request hashes.")


if __name__ == "__main__":
    main()
