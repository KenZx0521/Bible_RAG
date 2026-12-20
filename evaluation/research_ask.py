"""Run the interactive research question on the deployed staging release."""

import argparse
import asyncio
import json
import runpy
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

import collect


async def reviewed(questions, selective=False):
    # Import the frozen components only after binding the staging build.
    from ask_events import Episodes, inputs, session
    from run_revision import Session, answer
    from serving import context
    from utils import evidence_review

    async with session() as (_, original, solver):
        runtime = original, solver, Episodes(solver.g, inputs()[1])
        with TemporaryDirectory() as folder:
            async with Session(Path(folder)) as client:
                for q in questions:
                    retrieved = await collect.retrieve("query", q, True)
                    row = await answer(client, runtime, "query", "D1", q, retrieved)
                    draft = row["answer"]
                    response, audit = draft, {"status": "direct", "calls": 0}
                    if row["method"] == "generated" and draft:
                        sources = [retrieved["sources"][key] for key in row["sources"]]
                        response, audit = await evidence_review.check(
                            q, draft, sources, context.active().lexicon, entities=True, subquestions=True,
                            selective=selective)
                    print(json.dumps(dict(question=q, method=row["method"], passages=row["sources"],
                                          draft=draft, answer=response, evidence_review=audit),
                                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    # The archived retriever uses BUILD both for its startup check and the
    # Neo4j reads. Bind both before the question modules import that value.
    # The benchmark runners and their frozen configuration remain unchanged.
    if collect.settings.rag_env != "staging" or collect.settings.rag_build_id != "b20261218_cea0f690":
        raise ValueError("Expected staging build b20261218_cea0f690")
    collect.BUILD = collect.settings.rag_build_id
    if {"--evidence-review", "--selective-review"}.intersection(sys.argv[1:]):
        parser = argparse.ArgumentParser(description="D1 with optional evidence review")
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--evidence-review", action="store_true")
        mode.add_argument("--selective-review", action="store_true")
        parser.add_argument("questions", nargs="+")
        args = parser.parse_args()
        asyncio.run(reviewed(args.questions, selective=args.selective_review))
    else:
        runpy.run_module("ask_events", run_name="__main__")
