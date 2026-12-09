"""collect, judge and report of the V3 measurement on files, with the backend, the judge and the question file
replaced: what is asked again, what stops a run, and what a score is tied to."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_complex_v3_eval import SEMANTIC, V, _row

import review_page as P
from src.models import SourceInfo
from src.slot_coverage import grid_from_verse_index

FAILED = "生成回答時發生錯誤：ReadTimeout('')"
READY = {"status": "ok", "graph": {"state": "ready"}, "build_id": "b1"}
IMAGE = {"image": "bible_rag-backend:r15", "image_id": "sha256:aa"}
ENV = {"LLM_PROVIDER": "vllm", "VLLM_MODEL": "gemma", "RAG_KEYWORD_SLOT": "true"}
RUNTIME = {**IMAGE, "started_at": "2026-12-06T18:59:32Z", "env": ENV}
GENERATOR = {"provider": "vllm", "model": "gemma", "root": "/weights/1", "container": {"image_id": "sha256:cc"}}
GRID = grid_from_verse_index([{"slot_key": f"gen.1.{verse}", "unit_key": "gen.1.2-3" if verse > 1 else None}
                             for verse in (1, 2, 3)])


def _question(qid="q1", points=("甲",), hops=(("gen.1.1",),), text="問"):
    return {"qid": qid, "question": text, "points": list(points), "hops": [list(hop) for hop in hops], "category": "親屬",
            "unit": "u1", "cluster": "c1", "form": "described", "n_hops": len(hops)}


def _backend(monkeypatch, answer="答案", health=READY, runtime=RUNTIME, generator=GENERATOR, questions=None, **stats):
    asked = []

    async def query_rag(question, client=None, **arm):
        asked.append(arm)
        return {"answer": answer, "sources": SEMANTIC,
                "retrieval_stats": {"graph_strategies": arm.get("graph_strategies"), **stats}}

    monkeypatch.setattr(V, "query_rag", query_rag)
    monkeypatch.setattr(V, "load_questions", lambda: questions or [_question()])
    monkeypatch.setattr(V, "load_verse_index", lambda root, build: GRID)
    monkeypatch.setattr(V, "backend_runtime", lambda: dict(runtime))
    monkeypatch.setattr(V, "generator_info", lambda runtime: dict(generator))
    monkeypatch.setattr(V.httpx, "get", lambda url, timeout: SimpleNamespace(json=lambda: dict(health)))
    return asked


def _kept(out, arm, *rows, text="問"):
    (out / f"{arm}.jsonl").write_text(
        "".join(json.dumps({"qid": "q1", "question_sha256": V._sha(text), **row}, ensure_ascii=False) + "\n"
                for row in rows), encoding="utf-8")


# --- collect ----------------------------------------------------------------------------------------

def test_a_good_answer_is_a_row_with_when_it_was_asked(monkeypatch):
    _backend(monkeypatch)

    row = asyncio.run(V._ask(_question(), "G", None))

    assert row["answer"] == "答案" and row["asked_at"] and row["question_sha256"] == V._sha("問")


@pytest.mark.parametrize("answer, stats, why", [
    (FAILED, {}, "generation_error"), ("答案", {"strategy_errors": {"rerank": "Timeout"}}, "strategy_error"),
    ("答案", {"graph_walk": {"skip_reason": "timeout"}}, "walk_timeout"),
    ("答案", {"kin_card": {"skip_reason": "read_error", "read_by": "gemma"}}, "kin_read_error")])
def test_an_answer_made_while_something_did_not_answer_is_not_a_row(monkeypatch, answer, stats, why):
    _backend(monkeypatch, answer, **stats)

    with pytest.raises(RuntimeError, match=why):
        asyncio.run(V._ask(_question(), "G", None))


def test_an_answer_of_other_strategies_than_the_arm_asked_for_is_not_a_row(monkeypatch):
    async def query_rag(question, client=None, **arm):
        return {"answer": "答案", "sources": SEMANTIC, "retrieval_stats": {"graph_strategies": list(V._R14)}}

    monkeypatch.setattr(V, "query_rag", query_rag)

    with pytest.raises(RuntimeError, match="the backend ran"):
        asyncio.run(V._ask(_question(), "G", None))


def test_a_kept_failure_is_asked_again_and_a_kept_answer_is_not(monkeypatch, tmp_path):
    asked = _backend(monkeypatch)
    _kept(tmp_path, "G", _row(FAILED))
    _kept(tmp_path, "G2", _row(walk={"skip_reason": "timeout"}))
    _kept(tmp_path, "R", _row())

    asyncio.run(V.collect(tmp_path))

    assert V._done(tmp_path / "G.jsonl")["q1"]["answer"] == "答案" and len(asked) == len(V.ARMS) - 1
    assert V._void(V._done(tmp_path / "G2.jsonl")["q1"]) is None
    health = json.loads((tmp_path / "health.json").read_text(encoding="utf-8"))
    assert health["image_id"] == "sha256:aa" and health["env"] == ENV and health["generator"] == GENERATOR
    assert "started_at" not in health


def test_a_kept_answer_of_another_wording_of_the_question_is_asked_again(monkeypatch, tmp_path):
    """The question file edited under the same id: the answer on file is of the question as it was."""
    asked = _backend(monkeypatch, "新問法的答案", questions=[_question(text="新問法")])
    for arm in V.ARMS:
        _kept(tmp_path, arm, _row("舊問法的答案"), text="舊問法" if arm in ("G", "S") else "新問法")
    (tmp_path / "N2.jsonl").write_text(json.dumps({"qid": "q1", **_row("不知道是哪個問法的答案")}) + "\n", encoding="utf-8")

    asyncio.run(V.collect(tmp_path))

    assert len(asked) == 3
    assert {arm: V._done(tmp_path / f"{arm}.jsonl")["q1"]["answer"] for arm in ("G", "S", "N2", "R")} == {
        "G": "新問法的答案", "S": "新問法的答案", "N2": "新問法的答案", "R": "舊問法的答案"}


@pytest.mark.parametrize("health", [
    {**READY, "status": "degraded"}, {**READY, "graph": {"state": "unavailable"}}, {"status": "ok", "build_id": "b1"}])
def test_a_backend_not_ready_is_not_measured(monkeypatch, tmp_path, health):
    asked = _backend(monkeypatch, health=health)

    with pytest.raises(SystemExit, match="not ready"):
        asyncio.run(V.collect(tmp_path))

    assert asked == [] and not list(tmp_path.glob("*.jsonl"))


def test_a_backend_whose_image_is_not_known_is_not_measured(monkeypatch, tmp_path):
    asked = _backend(monkeypatch, runtime={"container": None, "error": "docker: not found"})

    with pytest.raises(SystemExit, match="which image answers"):
        asyncio.run(V.collect(tmp_path))

    assert asked == []


def _health_kept(out, **other):
    (out / "health.json").write_text(json.dumps(
        {"backend_url": V.settings.backend_url, **READY, **IMAGE, "env": ENV, "generator": GENERATOR, **other}),
        encoding="utf-8")


@pytest.mark.parametrize("other", [
    {"build_id": "b0"}, {"image_id": "sha256:bb"}, {"backend_url": "http://elsewhere"},
    {"env": {**ENV, "RAG_KEYWORD_SLOT": "false"}}, {"env": {**ENV, "VLLM_MODEL": "another"}},
    {"generator": {**GENERATOR, "root": "/weights/2"}},
    {"generator": {**GENERATOR, "container": {"image_id": "sha256:dd"}}}])
def test_answers_of_another_backend_image_environment_generator_or_build_are_not_added_to(monkeypatch, tmp_path, other):
    """One image started with another switch, or calling another generator, answers as another backend."""
    asked = _backend(monkeypatch)
    _health_kept(tmp_path, **other)

    with pytest.raises(SystemExit, match="another backend, image, environment, generator or build"):
        asyncio.run(V.collect(tmp_path))

    assert asked == []


def test_answers_of_the_same_backend_started_again_are_added_to(monkeypatch, tmp_path):
    asked = _backend(monkeypatch, runtime={**RUNTIME, "started_at": "2026-12-07T05:00:00Z"})
    _health_kept(tmp_path)

    asyncio.run(V.collect(tmp_path))

    assert len(asked) == len(V.ARMS)


@pytest.mark.parametrize("generator", [
    {"error": "backend runtime unknown (no env)"}, {"provider": "vllm", "model": "gemma", "error": "ConnectTimeout"},
    {**GENERATOR, "container": {"error": "0 running containers publish port 8010"}},
    {**GENERATOR, "server_version": {"error": "ReadTimeout"}}])
def test_a_backend_whose_generator_is_not_known_is_not_measured(monkeypatch, tmp_path, generator):
    """A probe that failed once would be kept, and every later run with its answer refused."""
    asked = _backend(monkeypatch, generator=generator)

    with pytest.raises(SystemExit, match="which generator answers"):
        asyncio.run(V.collect(tmp_path))

    assert asked == [] and not (tmp_path / "health.json").exists()


@pytest.mark.parametrize("label", ["gen.1.4", "gen.2.1", "gen.1.3-4", "gen.1.2a", "創世記 1:1", "ps:gen.1.1"])
def test_a_hop_that_names_no_verse_of_the_build_stops_the_run_before_anything_is_asked(monkeypatch, tmp_path, label):
    """Such a hop would never be hit, and say so nowhere."""
    asked = _backend(monkeypatch, questions=[_question(hops=(("gen.1.1",), (label,)))])

    with pytest.raises(SystemExit, match="1 hop labels are not verse slots"):
        asyncio.run(V.collect(tmp_path))

    assert asked == []


@pytest.mark.parametrize("start, end, hit", [("gen.1.1", "gen.1.1", [True, False]), ("gen.1.3", "gen.1.3", [False, True]),
                                             ("gen.1.1", "gen.1.2", [True, True])])
def test_a_hop_written_by_the_key_of_a_merged_unit_is_hit_by_any_verse_of_the_unit(start, end, hit):
    question = _question(hops=(("gen.1.1",), ("gen.1.2-3",)))
    row = {"sources": [{"id": f"ps:{start}", "start_key": start, "end_key": end}]}
    V._hops_on_the_grid([question], GRID)

    assert V._hops_hit(question, row, GRID) == hit


@pytest.mark.parametrize("field, value", [("key_points", []), ("key_points", ["甲", " "]), ("key_points", ["甲", None]),
                                          ("hop_slots", []), ("hop_slots", [["gen.1.1"], []])])
def test_a_question_without_key_points_or_hop_slots_stops_the_run(monkeypatch, tmp_path, field, value):
    question = {"id": "KIN-01", "question": "問", "key_points": ["甲"], "hop_slots": [["gen.1.1"]], "category": "KIN",
                "unit": "u1", "cluster": "c1", "endpoint_form": "named", field: value}
    path = tmp_path / "questions.json"
    path.write_text(json.dumps({"questions": [question]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(V, "QUESTIONS", path)

    with pytest.raises(SystemExit, match="1 questions without key points or hop slots"):
        V.load_questions()


def test_a_row_is_read_back_by_the_newline_it_was_written_with(tmp_path):
    """U+2028 and U+0085 inside an answer are line ends to str.splitlines, and the row was no JSON."""
    answer = "第一行 第二行\x85第三行\x0c第四行"
    _kept(tmp_path, "G", _row(answer))

    assert V._done(tmp_path / "G.jsonl")["q1"]["answer"] == answer


def _cut(out, arm, whole, tail):
    """``whole`` rows on file, then the bytes ``tail(row)`` of one more that was cut while it was written."""
    asked = {"question_sha256": V._sha("問")}
    lines = [json.dumps({"qid": qid, **asked, **row}, ensure_ascii=False).encode("utf-8") + b"\n" for qid, row in whole]
    (out / f"{arm}.jsonl").write_bytes(b"".join(lines) + tail(json.dumps({"qid": "q9", **asked, **_row("被切斷的答案")},
                                                                        ensure_ascii=False).encode("utf-8")))


CUTS = {"inside a character": lambda row: row[:row.index("被".encode("utf-8")) + 1],
        "between characters": lambda row: row[:row.index("被".encode("utf-8"))],
        "before its newline": lambda row: row, "nul bytes": lambda row: b"\x00" * 64}


@pytest.mark.parametrize("tail", CUTS.values(), ids=CUTS.keys())
def test_a_row_cut_while_it_was_written_is_no_row(tmp_path, tail):
    """A process killed inside the write leaves the head of a row and no newline; so does a full disk."""
    _cut(tmp_path, "G", [("q1", _row("甲")), ("q2", _row("乙"))], tail)

    assert {qid: row["answer"] for qid, row in V._done(tmp_path / "G.jsonl").items()} == {"q1": "甲", "q2": "乙"}


@pytest.mark.parametrize("tail", CUTS.values(), ids=CUTS.keys())
def test_a_cut_row_is_taken_off_and_its_question_asked_again(monkeypatch, tmp_path, tail):
    """The rows asked after it are not written onto its line: the file is read again by every later step."""
    questions = [_question("q1"), _question("q9"), _question("q2")]
    asked = _backend(monkeypatch, "再問一次的答案", questions=questions)
    for arm in V.ARMS:
        _cut(tmp_path, arm, [("q1", _row("甲"))], tail if arm == "G" else lambda row: row + b"\n")

    asyncio.run(V.collect(tmp_path))
    asyncio.run(V.collect(tmp_path))

    kept = V._done(tmp_path / "G.jsonl")
    assert {qid: row["answer"] for qid, row in kept.items()} == {"q1": "甲", "q9": "再問一次的答案", "q2": "再問一次的答案"}
    assert len(asked) == 2 + (len(V.ARMS) - 1)                       # G: q9 again and q2; the other arms: q2
    assert (tmp_path / "G.jsonl").read_bytes().count(b"\n") == 3 and V._done(tmp_path / "R.jsonl")["q9"]["answer"] == "被切斷的答案"


def test_whole_rows_are_not_touched_by_a_run_that_has_nothing_to_ask(monkeypatch, tmp_path):
    asked = _backend(monkeypatch)
    for arm in V.ARMS:
        _kept(tmp_path, arm, _row("甲"))
    before = (tmp_path / "G.jsonl").read_bytes()

    asyncio.run(V.collect(tmp_path))

    assert asked == [] and (tmp_path / "G.jsonl").read_bytes() == before


# --- judge ------------------------------------------------------------------------------------------

def _judge_says(monkeypatch, verdict="covered", valid=True, model="claude-haiku-5-5"):
    judged = []

    def compute_coverage(samples):
        judged.append([sample.rag_answer for sample in samples])
        V.served_models.add(model)
        points = {s.question_id: tuple({"index": i, "point": point, "verdict": verdict, "reason": "理由"}
                                       for i, point in enumerate(s.ground_truth.expected_answer_points, start=1))
                  for s in samples}
        return ({qid: [SimpleNamespace(value=1.0, valid=valid)] for qid in points},
                {qid: SimpleNamespace(points=found) for qid, found in points.items()})

    monkeypatch.setattr(V, "compute_coverage", compute_coverage)
    monkeypatch.setattr(V, "eval_code_state", lambda: {"git_head": "abc"})
    return judged


def _collected(monkeypatch, out, questions=None, **rows):
    questions = questions or [_question()]
    monkeypatch.setattr(V, "load_questions", lambda: questions)
    monkeypatch.setattr(V, "load_verse_index", lambda root, build: GRID)
    monkeypatch.setattr(V, "_hops_hit", lambda q, row, grid: [True] * len(q["hops"]))
    (out / "health.json").write_text(json.dumps({**READY, **IMAGE}), encoding="utf-8")
    for arm in V.ARMS:
        _kept(out, arm, {**rows.get(arm, _row(walk={"n_passages": 2})), "route": "R3"})


def test_judge_keeps_each_score_with_the_answer_it_is_of_and_the_judge_that_gave_it(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch)

    V.judge(tmp_path)

    score = json.loads((tmp_path / "G.scores.json").read_text(encoding="utf-8"))["q1"]
    judge = json.loads((tmp_path / "G.judge.json").read_text(encoding="utf-8"))
    assert score["answer_sha256"] == V._sha("答案") and [p["point"] for p in score["points"]] == ["甲"]
    assert score["question_sha256"] == V._sha("問")
    assert judge["served_models"] == {"claude-haiku-5-5": 1} and judge["code"] == {"git_head": "abc"} and judge["judged_at"]


def test_a_kept_failure_is_not_judged(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path, G=_row(FAILED))
    monkeypatch.setattr(V, "compute_coverage", lambda samples: pytest.fail("a failure went to the judge"))

    with pytest.raises(SystemExit, match="kept answers are failures"):
        V.judge(tmp_path)


def test_an_answer_of_another_wording_is_not_judged(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path, questions=[_question(text="新問法")])
    monkeypatch.setattr(V, "compute_coverage", lambda samples: pytest.fail("the answer of another question went to the judge"))

    with pytest.raises(SystemExit, match="G: 1 questions not collected as they are worded now"):
        V.judge(tmp_path)


def test_a_question_not_collected_is_not_judged(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path, questions=[_question(), _question("q2")])
    monkeypatch.setattr(V, "compute_coverage", lambda samples: pytest.fail("an arm with a question missing went to the judge"))

    with pytest.raises(SystemExit, match="1 questions not collected"):
        V.judge(tmp_path)


def test_a_question_whose_row_was_cut_is_not_collected(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path, questions=[_question(), _question("q9")])
    _cut(tmp_path, "G", [("q1", {**_row(walk={"n_passages": 2}), "route": "R3"})], CUTS["inside a character"])
    monkeypatch.setattr(V, "compute_coverage", lambda samples: pytest.fail("an arm with a question missing went to the judge"))

    with pytest.raises(SystemExit, match="G: 1 questions not collected as they are worded now, first \\['q9'\\]"):
        V.judge(tmp_path)


def test_an_invalid_verdict_saves_nothing(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch, valid=False)

    with pytest.raises(SystemExit, match="judge left 1 invalid"):
        V.judge(tmp_path)

    assert not list(tmp_path.glob("*.scores.json")) and not list(tmp_path.glob("*.judge.json"))


def test_a_judging_cut_between_its_two_files_is_done_again_and_kept_with_its_own_record(monkeypatch, tmp_path):
    """Kept scores beside no record, or beside the record of an earlier judging by another model, would be
    reported as scored by nobody, or by that model."""
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch, model="the-judge-before")
    V.judge(tmp_path)
    (tmp_path / "R.scores.json").unlink()                 # R is to be judged again
    judged = _judge_says(monkeypatch, model="the-judge-now")
    write_text, written = Path.write_text, []

    def killed_after_the_first(self, *args, **kwargs):
        write_text(self, *args, **kwargs)
        written.append(self.name)
        if len(written) == 1:
            raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_text", killed_after_the_first)
    with pytest.raises(KeyboardInterrupt):
        V.judge(tmp_path)
    monkeypatch.setattr(Path, "write_text", write_text)

    V.judge(tmp_path)

    assert json.loads((tmp_path / "R.judge.json").read_text(encoding="utf-8"))["served_models"] == {"the-judge-now": 1}
    assert (tmp_path / "R.scores.json").exists() and len(judged) == 2


def test_kept_scores_are_not_judged_again(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path)
    judged = _judge_says(monkeypatch)
    V.judge(tmp_path)

    V.judge(tmp_path)

    assert len(judged) == len(V.ARMS)


@pytest.mark.parametrize("change", ["answer", "points", "old_file", "wording", "wording_same_answer"])
def test_kept_scores_of_another_answer_or_other_key_points_stop_judge_and_report(monkeypatch, tmp_path, change):
    """Answers collected again after a judging, or a question file edited since (its key points, or its
    wording, whether or not it was asked again and answered in the same words): the old verdicts are of
    something else."""
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch)
    V.judge(tmp_path)
    if change == "answer":
        _kept(tmp_path, "R", {**_row("另一個答案", walk={"n_passages": 2}), "route": "R3"})
    elif change == "points":
        monkeypatch.setattr(V, "load_questions", lambda: [_question(points=("甲", "乙"))])
    elif change.startswith("wording"):
        monkeypatch.setattr(V, "load_questions", lambda: [_question(text="新問法")])
        if change == "wording_same_answer":
            for arm in V.ARMS:
                _kept(tmp_path, arm, {**_row(walk={"n_passages": 2}), "route": "R3"}, text="新問法")
    else:
        path = tmp_path / "R.scores.json"
        scores = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({qid: {k: v for k, v in s.items() if k != "answer_sha256"} for qid, s in scores.items()}),
                        encoding="utf-8")

    first = "R" if change in ("answer", "old_file") else "G"     # an edited question is another for every arm
    for step in (V.judge, V.report):
        with pytest.raises(SystemExit, match=f"{first}: the kept scores are of other answers, wordings or key points for 1 questions"):
            step(tmp_path)


# --- report -----------------------------------------------------------------------------------------

def _reported(monkeypatch, out, capsys, **rows):
    _collected(monkeypatch, out, **rows)
    _judge_says(monkeypatch)
    V.judge(out)
    V.report(out)
    return json.loads((out / "report.json").read_text(encoding="utf-8")), capsys.readouterr().out


def test_report_says_which_image_answered_and_which_judge_scored(monkeypatch, tmp_path, capsys):
    report, printed = _reported(monkeypatch, tmp_path, capsys)

    assert report["backend"]["image"] == "bible_rag-backend:r15" and report["backend_build"] == "b1"
    assert report["judges"]["S"]["served_models"] == {"claude-haiku-5-5": 1}
    assert report["warnings"] == [] and "WARNING" not in printed
    assert report["usage"]["G"]["walk"] == {"walked": 1}
    assert report["answer_coverage"]["all"]["pairs"]["Gbar-Nbar"]["unit_tie"] == 1


ONE, TWO = {"claude-haiku-5-5-20261001": 154}, {"claude-haiku-5-5-20261001": 150, "claude-haiku-4-5-20251001": 4}


@pytest.mark.parametrize("judges, said", [
    ({arm: {"served_models": ONE} for arm in V.ARMS}, False),
    ({arm: {"served_models": {"claude-haiku-5-5-20261001": 154 + n}} for n, arm in enumerate(V.ARMS)}, False),   # a reply asked twice
    ({arm: {"served_models": TWO} for arm in V.ARMS}, True),             # another model answered some replies of every arm
    ({**{arm: {"served_models": ONE} for arm in V.ARMS}, "S": {"served_models": TWO}}, True),
    ({**{arm: {"served_models": ONE} for arm in V.ARMS}, "S": {"served_models": {"another": 154}}}, True),
    ({**{arm: {"served_models": ONE} for arm in V.ARMS}, "S": {"served_models": {}}}, True),
    ({**{arm: {"served_models": ONE} for arm in V.ARMS}, "S": None}, True)])
def test_report_warns_unless_every_arm_was_scored_by_the_same_one_model(judges, said):
    warnings = V._judge_warnings(judges)

    assert bool(warnings) is said and all("not all scored by one known judge model" in w for w in warnings)


def test_report_says_of_a_reading_step_that_answered_no_json(monkeypatch, tmp_path, capsys):
    unread = _row(walk={"n_passages": 2}, kin={"skip_reason": "read_no_json", "read_by": "gemma"})

    report, printed = _reported(monkeypatch, tmp_path, capsys, G2=unread)

    assert len(report["warnings"]) == 1 and report["warnings"][0].startswith("G2")
    assert "WARNING G2: the reading step's reply was no JSON for 1 questions" in printed
    assert report["usage"]["G2"]["kin"] == {"gemma:read_no_json": 1}


def test_report_stops_on_a_hop_that_is_no_verse_slot_of_the_build(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path, questions=[_question(hops=(("gen.1.1", "gen.1.4"),))])

    with pytest.raises(SystemExit, match="hop labels are not verse slots"):
        V.report(tmp_path)


# --- the review page --------------------------------------------------------------------------------

def _judged(*verdicts):
    return {"q1": {"coverage": 0.5, "points": [{"index": i, "verdict": v, "reason": f"理由{i}"} for i, v in verdicts]}}


def test_the_review_page_shows_each_points_own_verdict_and_no_verdict_is_not_covered():
    question = {"id": "q1", "key_points": ["要點甲", "要點乙", "要點丙"]}
    scores = {arm: _judged((1, "covered"), (3, "partial")) for arm in P.SHOWN}

    first, second, third = P._points(question, scores).split("<tr><td>")[1:4]

    assert first.startswith("要點甲") and first.count('class="m covered" title="理由1">●') == len(P.SHOWN)
    assert second.startswith("要點乙") and second.count('class="m missing" title="">○') == len(P.SHOWN)
    assert third.startswith("要點丙") and third.count('class="m partial" title="理由3">◐') == len(P.SHOWN)


def test_the_review_page_draws_one_question_of_a_unit():
    questions = [{"id": f"KIN-{i:02d}", "category": "KIN", "unit": "u0" if i < 9 else f"u{i}"} for i in range(12)]

    picked = P.pick(questions, 4, [])

    assert len(picked) == 4 and len({q["unit"] for q in picked}) == 4


def test_the_review_page_is_not_made_of_scores_of_other_answers(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch)
    V.judge(tmp_path)
    _kept(tmp_path, "N", {**_row("另一個答案", walk=None), "route": "R3"})
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps({"questions": [{
        "id": "q1", "question": "問", "key_points": ["甲"], "hop_slots": [["gen.1.1"]], "category": "KIN", "unit": "u1",
        "endpoint_form": "named"}]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(V, "QUESTIONS", questions)
    monkeypatch.setattr("sys.argv", ["review_page.py", str(tmp_path)])

    with pytest.raises(SystemExit, match="N: the kept scores are of other answers"):
        P.main()

    assert not (tmp_path / "review.html").exists()


def test_the_review_page_is_not_made_of_answers_to_another_wording(monkeypatch, tmp_path):
    _collected(monkeypatch, tmp_path)
    _judge_says(monkeypatch)
    V.judge(tmp_path)
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps({"questions": [{
        "id": "q1", "question": "新問法", "key_points": ["甲"], "hop_slots": [["gen.1.1"]], "category": "KIN", "unit": "u1",
        "endpoint_form": "named"}]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(V, "QUESTIONS", questions)
    monkeypatch.setattr("sys.argv", ["review_page.py", str(tmp_path)])

    with pytest.raises(SystemExit, match="G: the kept scores are of other answers, wordings or key points"):
        P.main()

    assert not (tmp_path / "review.html").exists()
