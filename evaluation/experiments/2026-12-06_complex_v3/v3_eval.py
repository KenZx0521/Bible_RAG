#!/usr/bin/env python3
"""The graph at the answer, on the complex-relation questions written blind on 2026-12-06 (V3).

The questions were written from sampled passages by authors who saw only the text, verified by others,
and not read by whoever built the kinship line until its code was frozen: a confirmation number, unlike
NEW82 and OLD31.

Arms, all on the same backend, image and build, each asked twice (the answers of one context differ run
to run, and the reading step's reply does too; the average of two runs halves that noise's variance):
  G   event_registry, graph_walk, kin_card, kin_read, and the chronology and Genesis cards
  R   G without kin_read: what r14 does
  N   the same flow without the graph: graph_strategies=[event_registry], no chronology or Genesis card
  S   semantic_only (asked once)

Every arm writes its strategies out, so a backend that does not know kin_read refuses G instead of
answering it as R; each answer is kept with the strategies the backend says it ran, and one that ran
others is not kept. Nor is an answer made while something did not answer: the generator, a strategy,
Neo4j for the walk or the card, the reading step's call. Such a question is asked again, so an arm is
what its name says for every question. A reading step that ran out of what it is given did run: its
reply was cut at its tokens (no JSON) or had not come within its time, whichever the server's speed made
come first. That answer is G's, and the report counts it.

The run keeps the image that answered, the switches it was started with and the generator it calls
(health.json), and the judge that scored (<arm>.judge.json), each answer with the hash of the question's
wording it was asked with, and each score with the hash of that wording and of the answer it is of: answers
collected again are not read with old scores, and a question edited since is asked and judged again.

Anything that uses the graph counts as the graph's help, the cards included, so N turns all of it off.
Questions of one unit (the same people or events, at most two) are not independent: the bootstrap and
the sign test are over units. Units of different categories that share people or events are one cluster;
``pairs_by_cluster`` is the same comparison resampled over clusters.

From evaluation/, with BACKEND_URL set to the backend under test:
  .venv/bin/python experiments/2026-12-06_complex_v3/v3_eval.py collect --out DIR
  .venv/bin/python experiments/2026-12-06_complex_v3/v3_eval.py judge --out DIR
  .venv/bin/python experiments/2026-12-06_complex_v3/v3_eval.py report --out DIR
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable, Mapping

import httpx
import numpy as np
from scipy import stats

EVAL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(EVAL_ROOT))

from src.config import settings  # noqa: E402  (src puts the repo's packages/ on the path)
from src.graph_usage import NOTHING_FOR_THE_CARD  # noqa: E402
from src.llm.served_models import served_models  # noqa: E402
from src.metrics.coverage_eval import compute_coverage  # noqa: E402
from src.models import EvalSample, GroundTruthItem  # noqa: E402
from src.rag_client import NO_KEEPALIVE, parse_sources, query_rag  # noqa: E402
from src.run_record import backend_runtime, eval_code_state, generator_info, now_iso  # noqa: E402
from src.slot_coverage import keyed_slots, load_verse_index  # noqa: E402
from src.validity import GENERATION_ERROR_PREFIX, infra_failed  # noqa: E402

from ragcommon import ids  # noqa: E402

QUESTIONS = settings.rag_store / "reports/complex_v3_20261206/final/questions_v3.json"
CONTRACTS = settings.rag_store / "contracts"

_R14 = ["event_registry", "graph_walk", "kin_card"]
_READ = [*_R14, "kin_read"]
_REGISTRY = ["event_registry"]
_NO_GRAPH = {"use_graph": True, "graph_strategies": _REGISTRY, "use_regnal_card": False, "use_gen_card": False}
ARMS: dict[str, dict[str, Any]] = {
    "G": {"use_graph": True, "graph_strategies": _READ},
    "R": {"use_graph": True, "graph_strategies": _R14},
    "N": dict(_NO_GRAPH),
    "G2": {"use_graph": True, "graph_strategies": _READ},
    "R2": {"use_graph": True, "graph_strategies": _R14},
    "N2": dict(_NO_GRAPH),
    "S": {"semantic_only": True},
}
AVERAGES = {"Gbar": ("G", "G2"), "Rbar": ("R", "R2"), "Nbar": ("N", "N2")}
ROUNDS = (("G", "N"), ("G2", "N2"))        # each round of G beside the round of N it is averaged against
READING = ("G", "G2")                      # the arms with the reading step
_HALVES = {"covered": 2, "partial": 1, "missing": 0}
NO_JSON = "read_no_json"                   # the reading step answered, in no form the code reads: what G then does
TIMED_OUT = "read_timeout"                 # the reading step was asked and did not reply within its own time: the same
_UNREAD = {NO_JSON: "reply was no JSON", TIMED_OUT: "reply did not come within its time"}
_RAN = NOTHING_FOR_THE_CARD | set(_UNREAD)
PAIRS = (("Gbar", "Nbar"), ("Gbar", "Rbar"), ("Rbar", "Nbar"), ("Gbar", "S"), ("Nbar", "S"),
         ("G", "G2"), ("R", "R2"), ("N", "N2"))
CATEGORY = {"KIN": "親屬", "DIS": "消歧", "TO": "時序", "MH": "多跳"}
BOOTSTRAPS = 10_000
SEED = 20261206
REQUEST_TIMEOUT_S = 600.0
CONCURRENCY = 3


def load_questions() -> list[dict[str, Any]]:
    rows = []
    for q in json.loads(QUESTIONS.read_text())["questions"]:
        rows.append({"qid": q["id"], "question": q["question"], "points": q["key_points"], "hops": q["hop_slots"],
                     "category": CATEGORY[q["category"]], "unit": q["unit"], "cluster": q["cluster"],
                     "form": q["endpoint_form"], "n_hops": len(q["hop_slots"])})
    assert len({r["qid"] for r in rows}) == len(rows)
    bare = [r["qid"] for r in rows
            if not r["points"] or not all(isinstance(p, str) and p.strip() for p in r["points"])
            or not r["hops"] or not all(r["hops"])]
    if bare:
        raise SystemExit(f"{QUESTIONS}: {len(bare)} questions without key points or hop slots, first {bare[:3]}")
    return rows


def _slots(label: str, grid: Any) -> tuple[str, ...]:
    """The verse slots a hop label names: itself, or every verse of a merged unit written by its key
    (gen.24.29-30). None for a label the build's grid does not hold whole."""
    if label in grid.position:
        return (label,)
    try:
        unit = ids.parse(label)
    except ids.IdError:
        return ()
    if unit.kind != "unit" or (unit.book_id, unit.chapter) not in grid.chapters:
        return ()
    verses = grid.verses(unit.book_id, unit.chapter, unit.verse, unit.verse_end)
    return verses if len(verses) == unit.verse_end - unit.verse + 1 else ()


def _hops_on_the_grid(questions: list[dict[str, Any]], grid: Any) -> None:
    """Every hop is named by verses of the build: a label that names none (a half verse's, another
    versification's) would never be hit, and say so nowhere."""
    off = sorted({(q["qid"], label) for q in questions for hop in q["hops"] for label in hop
                  if not _slots(label, grid)})
    if off:
        raise SystemExit(f"{len(off)} hop labels are not verse slots of the build, first {off[:3]}")


def _rows_and_cut(path: Path) -> tuple[bytes, int]:
    """The rows on file, and how many bytes follow them. A row is written as its line and the newline: bytes
    after the last newline are of a row cut while it was written (the process killed, the disk full), which
    is no row."""
    data = path.read_bytes()
    whole = data.rfind(b"\n") + 1
    return data[:whole], len(data) - whole


def _done(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    rows = (json.loads(line) for line in _rows_and_cut(path)[0].decode("utf-8").split("\n") if line.strip())
    return {r["qid"]: r for r in rows}


def _drop_cut_row(path: Path) -> None:
    """Take a cut row off the end of the file before rows are added: the next would be written onto its line,
    and the line be no JSON. Its question has no row, so it is asked again."""
    if not path.exists():
        return
    rows, cut = _rows_and_cut(path)
    if cut:
        os.truncate(path, len(rows))
        print(f"{path.name}: {cut} bytes of a row cut while it was written are taken off", flush=True)


def _as_worded(questions: list[dict[str, Any]], rows: Mapping[str, dict]) -> dict[str, dict[str, Any]]:
    """The kept rows that answer their question as it is worded now. An answer is of the wording it was asked
    with: under an id whose question was edited since, it is the answer of another question, and not kept."""
    return {q["qid"]: rows[q["qid"]] for q in questions
            if q["qid"] in rows and rows[q["qid"]].get("question_sha256") == _sha(q["question"])}


def _void(row: Mapping[str, Any]) -> str | None:
    """Why a row is no answer of its arm: the generator failed, the pipeline did (``src.validity``), a
    strategy raised, or the graph side did not run. A retrieval that found nothing is an answer, and scores
    what it scores."""
    answer = row.get("answer")
    if not isinstance(answer, str) or not answer.strip() or answer.startswith(GENERATION_ERROR_PREFIX):
        return "generation_error"
    if infra_failed([source.get("strategy") for source in row.get("sources") or []], dict(row.get("errors") or {})):
        return "infra_failed"
    if row.get("errors"):
        return "strategy_error"
    return _graph_not_run(row)


def _graph_not_run(row: Mapping[str, Any]) -> str | None:
    """Why the graph side the arm asked for did not run: Neo4j did not answer the walk or the card, or the
    reading step's call failed. A card the question had nothing for did run, and so did a reading step whose
    reply was no JSON or did not come within the step's time: asking again until it does would give G its
    best draw."""
    walk, kin = row.get("walk") or {}, row.get("kin") or {}
    if walk.get("skip_reason"):
        return f"walk_{walk['skip_reason']}"
    if kin.get("skip_reason") and kin["skip_reason"] not in _RAN:
        return f"kin_{kin['skip_reason']}"
    return None


async def _ask(q: dict[str, Any], arm: str, client: httpx.AsyncClient) -> dict[str, Any]:
    resp = await query_rag(q["question"], client=client, **ARMS[arm])
    stats_ = resp.get("retrieval_stats") or {}
    ran, asked = stats_.get("graph_strategies"), ARMS[arm].get("graph_strategies")
    if asked is not None and sorted(ran or ()) != sorted(asked):
        raise RuntimeError(f"{arm} {q['qid']}: asked for {asked}, the backend ran {ran}")
    row = {"qid": q["qid"], "arm": arm, "question_sha256": _sha(q["question"]),
           "answer": resp.get("answer", ""), "sources": resp.get("sources", []),
           "graph_trace": resp.get("graph_trace"), "aux_card": resp.get("aux_card"), "graph_strategies": ran,
           "route": stats_.get("route_used"), "strategies": stats_.get("strategies_used"),
           "errors": stats_.get("strategy_errors"), "walk": stats_.get("graph_walk"),
           "kin": stats_.get("kin_card"), "intent": resp.get("intent"), "asked_at": now_iso()}
    if _void(row):
        raise RuntimeError(f"{arm} {q['qid']}: {_void(row)}, not kept")
    return row


def _unknown(record: Any) -> list[str]:
    """What the probes of a run record did not learn: each writes ``{"error": why}`` where its answer would be."""
    if not isinstance(record, Mapping):
        return []
    return [str(record["error"])] if "error" in record else [why for part in record.values() for why in _unknown(part)]


async def collect(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    questions = load_questions()
    runtime = backend_runtime()
    # the image, and what one image does differently from one start to the next: the switches of its
    # environment and the generator behind it. When it was started is left out: a restart is the same backend
    health = {"backend_url": settings.backend_url,
              **httpx.get(f"{settings.backend_url}/api/v1/health", timeout=30).json(),
              "image": runtime.get("image"), "image_id": runtime.get("image_id"),
              "env": runtime.get("env"), "generator": generator_info(runtime)}
    if health.get("status") != "ok" or (health.get("graph") or {}).get("state") != "ready":
        raise SystemExit(f"{settings.backend_url} is not ready to be measured: status {health.get('status')}, "
                         f"graph {(health.get('graph') or {}).get('state')}")
    if not health["image_id"]:
        raise SystemExit(f"which image answers at {settings.backend_url} is not known: {runtime.get('error')}")
    if _unknown(health["generator"]):
        raise SystemExit(f"which generator answers behind {settings.backend_url} is not known: "
                         f"{_unknown(health['generator'])}")
    _hops_on_the_grid(questions, load_verse_index(CONTRACTS / health["build_id"], health["build_id"]))
    kept = out / "health.json"
    if kept.exists() and json.loads(kept.read_text()) != health:
        raise SystemExit(f"{kept} is of another backend, image, environment, generator or build; "
                         f"this run would mix two")
    kept.write_text(json.dumps(health, ensure_ascii=False, indent=1))
    print(f"backend {health['backend_url']} image {health['image']} build {health.get('build_id')}", flush=True)
    gate = asyncio.Semaphore(CONCURRENCY)
    lock = asyncio.Lock()

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S, limits=NO_KEEPALIVE) as client:
        async def one(q: dict[str, Any], arm: str, path: Path) -> None:
            async with gate:
                row = await _ask(q, arm, client)
            async with lock:
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")

        for arm in ARMS:
            path = out / f"{arm}.jsonl"
            _drop_cut_row(path)
            have = {qid: row for qid, row in _as_worded(questions, _done(path)).items() if not _void(row)}
            todo = [q for q in questions if q["qid"] not in have]
            print(f"{arm}: {len(todo)} to ask, {len(have)} kept", flush=True)
            results = await asyncio.gather(*(one(q, arm, path) for q in todo), return_exceptions=True)
            failed = [(q["qid"], repr(r)) for q, r in zip(todo, results) if isinstance(r, Exception)]
            if failed:
                print(f"{arm}: {len(failed)} failed, run again to finish: {failed[:3]}", flush=True)


def _sample(q: dict[str, Any], row: dict[str, Any]) -> EvalSample:
    item = GroundTruthItem(question_id=q["qid"], question=q["question"], question_type=q["category"],
                           book_name="", expected_answer_points=q["points"])
    return EvalSample(question_id=q["qid"], question=q["question"], question_type=q["category"],
                      rag_answer=row["answer"], ground_truth=item)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _judged_other(questions: list[dict[str, Any]], rows: Mapping[str, dict], scores: Mapping[str, dict]) -> list[str]:
    """The questions whose kept verdicts are of another answer, of another wording of the question, or of other
    key points, than the ones on file."""
    return [q["qid"] for q in questions
            if q["qid"] not in scores or q["qid"] not in rows
            or scores[q["qid"]].get("answer_sha256") != _sha(rows[q["qid"]]["answer"])
            or scores[q["qid"]].get("question_sha256") != _sha(q["question"])
            or [point["point"] for point in scores[q["qid"]]["points"]] != q["points"]]


def _same_or_stop(arm: str, questions: list[dict[str, Any]], rows: Mapping[str, dict], scores: Mapping[str, dict]) -> None:
    other = _judged_other(questions, rows, scores)
    if other:
        raise SystemExit(f"{arm}: the kept scores are of other answers, wordings or key points for {len(other)} questions, "
                         f"first {other[:3]}; remove {arm}.scores.json and judge the arm again")


def judge(out: Path) -> None:
    questions = load_questions()
    for arm in ARMS:
        target = out / f"{arm}.scores.json"
        rows = _as_worded(questions, _done(out / f"{arm}.jsonl"))
        if target.exists():
            _same_or_stop(arm, questions, rows, json.loads(target.read_text()))
            print(f"{arm}: scores kept", flush=True)
            continue
        missing = [q["qid"] for q in questions if q["qid"] not in rows]
        if missing:
            raise SystemExit(f"{arm}: {len(missing)} questions not collected as they are worded now, first {missing[:3]}")
        void = [q["qid"] for q in questions if _void(rows[q["qid"]])]
        if void:
            raise SystemExit(f"{arm}: {len(void)} kept answers are failures, collect again; first {void[:3]}")
        served_models.reset()
        results, outcomes = compute_coverage([_sample(q, rows[q["qid"]]) for q in questions])
        judged_by = {"provider": settings.eval_llm_provider, "served_models": served_models.snapshot(),
                     "judged_at": now_iso(), "code": eval_code_state()}
        invalid = [qid for qid, r in results.items() if not r[0].valid]
        if invalid:
            raise SystemExit(f"{arm}: judge left {len(invalid)} invalid, first {invalid[:3]}; nothing saved")
        # the record first: an arm is judged when its scores are on file, so a judging cut between the two
        # files is done again and its record written over, and kept scores have the record of their judging
        (out / f"{arm}.judge.json").write_text(json.dumps(judged_by, ensure_ascii=False, indent=1))
        wording = {q["qid"]: _sha(q["question"]) for q in questions}
        target.write_text(json.dumps(
            {qid: {"coverage": r[0].value, "points": outcomes[qid].points, "question_sha256": wording[qid],
                   "answer_sha256": _sha(rows[qid]["answer"])} for qid, r in results.items()},
            ensure_ascii=False, indent=1, default=str))


def _hops_hit(q: dict[str, Any], row: dict[str, Any], grid: Any) -> list[bool]:
    held: set[str] = set()
    for source in parse_sources(row["sources"]):
        held |= keyed_slots(grid, source)
    return [bool(held.intersection(slot for label in hop for slot in _slots(label, grid))) for hop in q["hops"]]


def _whole(values: list[Fraction]) -> list[int]:
    """The values times their common denominator: whole numbers in the same order and with the same ties,
    which is all a rank test reads. A mean of three or seven questions is no binary fraction: as floats, two
    units that tie exactly are ranked one above the other by the residue (float(3/20) / 3 is not float(1/20))."""
    scale = math.lcm(*(value.denominator for value in values))
    return [int(value * scale) for value in values]


def _paired(members: list[dict[str, Any]], a: Mapping[str, float], b: Mapping[str, float],
            by: str = "unit") -> dict[str, Any]:
    """Mean of a - b over the questions, its interval from resampling units (or clusters, ``by``), the sign
    test over their means."""
    if not members:
        return {"n": 0}
    by_unit: dict[str, list[Fraction]] = {}
    for q in members:
        by_unit.setdefault(q[by], []).append(a[q["qid"]] - b[q["qid"]])
    exact = [sum(d, Fraction(0)) for d in by_unit.values()]       # a tie is a tie: no rounding, no float residue
    sums = np.asarray([float(total) for total in exact], float)
    counts = np.asarray([len(d) for d in by_unit.values()], float)
    rng = np.random.default_rng(SEED)
    pick = rng.integers(0, len(sums), (BOOTSTRAPS, len(sums)))
    means = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
    decided = [total / len(d) for total, d in zip(exact, by_unit.values()) if total != 0]
    wins, losses = sum(total > 0 for total in exact), sum(total < 0 for total in exact)
    sign_p = float(stats.binomtest(wins, wins + losses, 0.5).pvalue) if wins + losses else 1.0
    wilcoxon_p = float(stats.wilcoxon(_whole(decided)).pvalue) if wins + losses else 1.0
    return {"n": len(members), "units": len(sums), "mean_diff": round(float(sums.sum() / counts.sum()), 4),
            "ci95": [round(float(np.quantile(means, q)), 4) for q in (0.025, 0.975)],
            "unit_win": wins, "unit_loss": losses, "unit_tie": len(sums) - wins - losses,
            "sign_p": round(sign_p, 4), "wilcoxon_p": round(wilcoxon_p, 4)}


def _card(row: dict[str, Any]) -> str:
    """Which card the answer was generated with: kin by the rule, kin by the reading step, regnal, gen, none."""
    card = row.get("aux_card") or {}
    if not card:
        return "none"
    return f"kin/{card.get('seed_source')}" if card.get("kind") == "kin" else str(card.get("kind"))


def _ids(row: dict[str, Any]) -> list[str]:
    return [source["id"] for source in row["sources"]]


def _card_of_rounds(rows: Mapping[str, Mapping[str, dict]], qid: str) -> str:
    """The card of both of G's rounds, or ``mixed``: the reading step does not read a question the same twice."""
    cards = {_card(rows[g][qid]) for g, _ in ROUNDS}
    return cards.pop() if len(cards) == 1 else "mixed"


def _groups(questions: list[dict[str, Any]], rows: Mapping[str, Mapping[str, dict]]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict[str, Any]]] = {"all": questions}
    for field in ("category", "form", "n_hops"):
        for value in sorted({q[field] for q in questions}):
            groups[f"{field}={value}"] = [q for q in questions if q[field] == value]
    # the groups are compared on Gbar and Nbar, so they are made of both rounds
    card_of = {q["qid"]: _card_of_rounds(rows, q["qid"]) for q in questions}
    for value in sorted(set(card_of.values())):
        groups[f"G_card={value}"] = [q for q in questions if card_of[q["qid"]] == value]
    carded = [q for q in questions if card_of[q["qid"]] != "none"]
    changed = [q for q in questions if any(_ids(rows[g][q["qid"]]) != _ids(rows[n][q["qid"]]) for g, n in ROUNDS)]
    groups["G_any_card"] = carded
    groups["G_passages_differ_from_N"] = changed
    groups["G_untouched"] = [q for q in questions if q not in carded and q not in changed]
    return groups


def report(out: Path) -> None:
    questions = load_questions()
    health = json.loads((out / "health.json").read_text())
    build = health["build_id"]
    grid = load_verse_index(CONTRACTS / build, build)
    _hops_on_the_grid(questions, grid)
    rows = {arm: _as_worded(questions, _done(out / f"{arm}.jsonl")) for arm in ARMS}
    scores = {arm: json.loads((out / f"{arm}.scores.json").read_text()) for arm in ARMS}
    for arm in ARMS:
        _same_or_stop(arm, questions, rows[arm], scores[arm])
    cov = {arm: {qid: _coverage(s) for qid, s in scores[arm].items()} for arm in ARMS}
    hit = {arm: {q["qid"]: _hops_hit(q, rows[arm][q["qid"]], grid) for q in questions} for arm in ARMS}
    hop_recall = {arm: {qid: Fraction(sum(h), len(h)) for qid, h in hit[arm].items()} for arm in ARMS}
    groups = _groups(questions, rows)

    def table(by_arm: dict[str, dict[str, Fraction]]) -> dict[str, Any]:
        averaged = {name: {qid: (by_arm[a][qid] + by_arm[b][qid]) / 2 for qid in by_arm[a]}
                    for name, (a, b) in AVERAGES.items()}
        metric = {**by_arm, **averaged}
        result = {}
        for name, members in groups.items():
            means = {arm: round(float(sum(metric[arm][q["qid"]] for q in members) / len(members)), 4)
                     if members else None for arm in metric}
            result[name] = {
                "n": len(members), "means": means,
                "pairs": {f"{a}-{b}": _paired(members, metric[a], metric[b]) for a, b in PAIRS},
                "pairs_by_cluster": {f"{a}-{b}": _paired(members, metric[a], metric[b], by="cluster")
                                     for a, b in PAIRS[:4]}}
        return result

    usage = {arm: {"cards": _count(_card(rows[arm][q["qid"]]) for q in questions),
                   "kin": _count(_kin(rows[arm][q["qid"]]) for q in questions),
                   "walk": _count(_walk(rows[arm][q["qid"]]) for q in questions),
                   "routes": _count(rows[arm][q["qid"]]["route"] for q in questions)}
             for arm in ("G", "G2", "R", "R2", "N", "N2")}
    judges = {arm: json.loads(path.read_text()) if (path := out / f"{arm}.judge.json").exists() else None
              for arm in ARMS}
    warnings = [*_unread_warnings(usage), *_judge_warnings(judges)]
    doc = {"backend": health, "backend_build": build, "n": len(questions), "units": len({q["unit"] for q in questions}),
           "clusters": len({q["cluster"] for q in questions}), "warnings": warnings, "judges": judges,
           "usage": usage, "answer_coverage": table(cov), "hop_recall": table(hop_recall)}
    (out / "report.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    for warning in warnings:
        print(f"WARNING {warning}", flush=True)
    print(json.dumps({"usage": usage, "answer_coverage": {k: v for k, v in doc["answer_coverage"].items()
                                                         if k == "all" or k.startswith("category=")}},
                     ensure_ascii=False, indent=1))


def _coverage(score: Mapping[str, Any]) -> Fraction:
    """The coverage of a judged answer from its verdicts, exactly (the stored value is rounded)."""
    points = score["points"]
    return Fraction(sum(_HALVES[point["verdict"]] for point in points), 2 * len(points))


def _walk(row: dict[str, Any]) -> str:
    """What became of the graph walk: walked, or not asked (R1 and R2 routes, the arms without it). A walk
    that was skipped is no kept row (2026-11-03: 81 of 112 answers of a graph arm had not walked)."""
    walk = row.get("walk")
    return "not asked" if walk is None else str(walk.get("skip_reason") or "walked")


def _unread_warnings(usage: Mapping[str, Mapping[str, Mapping[str, int]]]) -> list[str]:
    """The questions an arm answered without its reading step, whose reply was no JSON or did not come in
    time: kept, and said."""
    unread = {(arm, how): sum(count for what, count in usage[arm]["kin"].items() if what.endswith(f":{reason}"))
              for arm in READING for reason, how in _UNREAD.items()}
    return [f"{arm}: the reading step's {how} for {count} questions; their answers are the arm's "
            f"without the card it would have made" for (arm, how), count in unread.items() if count]


def _judge_warnings(judges: Mapping[str, Mapping[str, Any] | None]) -> list[str]:
    """Said unless every arm names one model and all name the same: two models that both answered in every
    arm are two judges as much as two that scored an arm each."""
    models = {arm: sorted((judge or {}).get("served_models") or {}) for arm, judge in judges.items()}
    if len({tuple(served) for served in models.values()}) > 1 or any(len(served) != 1 for served in models.values()):
        counts = {arm: (judge or {}).get("served_models") for arm, judge in judges.items()}
        return [f"the arms were not all scored by one known judge model: {counts}"]
    return []


def _kin(row: dict[str, Any]) -> str:
    """What became of the kinship card: who read the people (the rule, the reading step), and the card or
    why there is none."""
    kin = row.get("kin")
    return f"{kin.get('read_by', 'rule')}:{kin.get('skip_reason') or 'card'}" if kin else "not asked"


def _count(values: Iterable[Any]) -> dict[str, int]:
    tally: dict[str, int] = {}
    for value in values:
        tally[str(value)] = tally.get(str(value), 0) + 1
    return tally


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("collect", "judge", "report"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.step == "collect":
        asyncio.run(collect(args.out))
    elif args.step == "judge":
        judge(args.out)
    else:
        report(args.out)


if __name__ == "__main__":
    main()
