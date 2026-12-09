"""The V3 complex-question measurement (experiments/2026-12-06_complex_v3/v3_eval.py): what is kept as an
answer, how a tie is counted, and how the questions are grouped. Nothing here calls a backend or a judge."""

import sys
from fractions import Fraction
from pathlib import Path

import pytest

H = Path(__file__).resolve().parents[1] / "experiments" / "2026-12-06_complex_v3"
if str(H) not in sys.path:
    sys.path.insert(0, str(H))

import v3_eval as V  # noqa: E402

SEMANTIC = [{"id": "ps:a", "strategy": "semantic"}]


def _row(answer="答案", sources=SEMANTIC, errors=None, card=None, walk=None, kin=None):
    return {"answer": answer, "sources": sources, "errors": errors or {}, "aux_card": card, "walk": walk, "kin": kin}


# --- what is kept as an answer ----------------------------------------------------------------------

@pytest.mark.parametrize("row, why", [
    (_row("生成回答時發生錯誤：ReadTimeout('')"), "generation_error"), (_row(""), "generation_error"),
    (_row("找不到相關的經文內容來回答這個問題。", [], {"semantic": "ConnectTimeout"}), "infra_failed"),
    (_row("找不到相關的經文內容來回答這個問題。", []), None),        # a retrieval that found nothing is an answer
    (_row(errors={"rerank": "Timeout"}), "strategy_error"), (_row(), None)])
def test_a_failed_generation_or_pipeline_is_no_answer_of_the_arm(row, why):
    assert V._void(row) == why


@pytest.mark.parametrize("walk, kin, why", [
    ({"skip_reason": "timeout"}, None, "walk_timeout"), ({"skip_reason": "error"}, None, "walk_error"),
    ({"n_passages": 2}, {"skip_reason": "unavailable"}, "kin_unavailable"),
    (None, {"skip_reason": "read_error", "read_by": "gemma"}, "kin_read_error"),
    (None, {"skip_reason": "read_unsupported", "read_by": "gemma"}, "kin_read_unsupported"),
    (None, {"skip_reason": "a_reason_added_later"}, "kin_a_reason_added_later")])
def test_an_answer_made_while_the_graph_side_did_not_run_is_no_answer_of_the_arm(walk, kin, why):
    """2026-11-03: 81 of 112 answers of a graph arm were made with no walk, and were read as the graph's."""
    assert V._void(_row(walk=walk, kin=kin)) == why


@pytest.mark.parametrize("reason", [None, "no_cue", "no_person", "no_edge", "read_not_kinship", "read_not_borne_out",
                                    "read_no_word", "read_relation_not_asked", "read_verse_unheld", "read_no_json",
                                    "read_timeout"])
def test_a_card_the_question_had_nothing_for_or_the_model_did_not_word_is_the_arms_answer(reason):
    """A reply of the reading step that is no JSON is what G does with that question: asked again until it is
    one, G would be scored on its best draw."""
    assert V._void(_row(walk={"n_passages": 2}, kin={"skip_reason": reason, "read_by": "gemma"})) is None


# --- a tie is a tie ---------------------------------------------------------------------------------

def _score(*verdicts):
    return {"coverage": round(sum(V._HALVES[v] for v in verdicts) / (2 * len(verdicts)), 4),
            "points": [{"index": i, "verdict": v} for i, v in enumerate(verdicts, start=1)]}


def test_coverage_is_read_from_the_verdicts_exactly():
    assert V._coverage(_score("covered", "missing", "missing")) == Fraction(1, 3)
    assert V._coverage(_score("covered", "partial")) == Fraction(3, 4)


def test_two_arms_that_average_the_same_tie():
    """1/3 and 1 against 2/3 twice: the stored 0.3333 and 0.6667 would make it a loss by 5e-5."""
    third, whole, two_thirds = (V._coverage(_score(*v)) for v in (
        ("covered", "missing", "missing"), ("covered",) * 3, ("covered", "covered", "missing")))
    members = [{"qid": "q1", "unit": "u1", "cluster": "c1"}]

    paired = V._paired(members, {"q1": (third + whole) / 2}, {"q1": (two_thirds + two_thirds) / 2})

    assert (paired["unit_win"], paired["unit_loss"], paired["unit_tie"]) == (0, 0, 1) and paired["sign_p"] == 1.0


def test_a_units_questions_are_one_draw():
    members = [{"qid": "q1", "unit": "u1", "cluster": "c1"}, {"qid": "q2", "unit": "u1", "cluster": "c1"},
               {"qid": "q3", "unit": "u2", "cluster": "c1"}]
    a = {"q1": Fraction(1), "q2": Fraction(1, 2), "q3": Fraction(0)}
    b = {"q1": Fraction(1, 2), "q2": Fraction(1, 2), "q3": Fraction(1, 2)}

    by_unit, by_cluster = V._paired(members, a, b), V._paired(members, a, b, by="cluster")

    assert (by_unit["units"], by_unit["unit_win"], by_unit["unit_loss"]) == (2, 1, 1) and by_unit["mean_diff"] == 0.0
    assert (by_cluster["units"], by_cluster["unit_tie"]) == (1, 1)


def test_two_clusters_whose_means_tie_exactly_share_their_rank():
    """One question at +1/20 against three at -1/20 each: as floats the three's mean is 0.049999999999999996, the
    smaller of the two, and the test said 0.125. Midranks 1.5 1.5 3 4 5 with 1.5 on the losing side: 2 * 3/32."""
    wins = {"a": Fraction(1, 20), "c": Fraction(1, 10), "d": Fraction(3, 20), "e": Fraction(1, 5)}
    members = [*({"qid": qid, "unit": qid, "cluster": qid} for qid in wins),
               *({"qid": f"b{i}", "unit": f"b{i}", "cluster": "b"} for i in range(3))]
    a = {**wins, **{f"b{i}": Fraction(0) for i in range(3)}}
    b = {**{qid: Fraction(0) for qid in wins}, **{f"b{i}": Fraction(1, 20) for i in range(3)}}

    by_cluster = V._paired(members, a, b, by="cluster")

    assert (by_cluster["unit_win"], by_cluster["unit_loss"]) == (4, 1) and by_cluster["wilcoxon_p"] == 0.1875


def test_the_rank_test_reads_whole_numbers_in_the_order_and_with_the_ties_of_the_means():
    assert V._whole([Fraction(1, 20), Fraction(-1, 20), Fraction(1, 6), Fraction(3, 4)]) == [3, -3, 10, 45]


# --- the groups are of both rounds ------------------------------------------------------------------

KIN = {"kind": "kin", "seed_source": "gemma"}


def _rounds(g, g2, n=None, n2=None):
    plain = _row()
    return {"G": {"q": g}, "G2": {"q": g2}, "N": {"q": n or plain}, "N2": {"q": n2 or plain}}


@pytest.mark.parametrize("g, g2, card, untouched", [
    (_row(card=KIN), _row(card=KIN), "kin/gemma", False), (_row(card=KIN), _row(), "mixed", False),
    (_row(), _row(card=KIN), "mixed", False), (_row(), _row(), "none", True),
    (_row(), _row(sources=[*SEMANTIC, {"id": "ps:b", "strategy": "graph_walk"}]), "none", False)])
def test_a_question_is_grouped_by_what_both_rounds_of_g_did(g, g2, card, untouched):
    question = {"qid": "q", "category": "親屬", "form": "described", "n_hops": 2}

    groups = V._groups([question], _rounds(g, g2))

    assert groups[f"G_card={card}"] == [question] and (groups["G_untouched"] == [question]) is untouched


# --- a walk that was skipped is seen ----------------------------------------------------------------

def test_what_became_of_the_walk_is_counted_apart_from_a_route_that_does_not_walk():
    assert V._walk(_row(walk={"n_passages": 3})) == "walked" and V._walk(_row()) == "not asked"


def test_what_became_of_the_card_says_who_read_the_people():
    assert V._kin(_row(kin={"skip_reason": None, "read_by": "gemma"})) == "gemma:card"
    assert V._kin(_row(kin={"skip_reason": "no_cue"})) == "rule:no_cue" and V._kin(_row()) == "not asked"


@pytest.mark.parametrize("arm", V.READING)
def test_a_reading_step_that_answered_no_json_is_kept_and_said(arm):
    fine = {"kin": {"gemma:card": 30, "rule:no_cue": 70}}
    usage = {**{name: fine for name in V.READING}, arm: {"kin": {"gemma:card": 28, "gemma:read_no_json": 2, "rule:no_cue": 70}}}

    warnings = V._unread_warnings(usage)

    assert len(warnings) == 1 and warnings[0].startswith(f"{arm}: the reading step's reply was no JSON for 2 questions")
    assert V._unread_warnings({name: fine for name in V.READING}) == []


def test_a_reading_step_that_ran_out_of_its_time_is_kept_and_said_as_one_cut_at_its_tokens_is():
    usage = {"G": {"kin": {"gemma:card": 27, "gemma:read_no_json": 2, "gemma:read_timeout": 1}},
             "G2": {"kin": {"gemma:card": 30}}}

    warnings = V._unread_warnings(usage)

    assert [warning.partition(" questions")[0] for warning in warnings] == [
        "G: the reading step's reply was no JSON for 2", "G: the reading step's reply did not come within its time for 1"]


@pytest.mark.parametrize("judges, warned", [
    ({"G": {"served_models": {"claude-haiku-5-5": 154}}, "N": {"served_models": {"claude-haiku-5-5": 154}}}, False),
    ({"G": {"served_models": {"claude-haiku-5-5": 154}}, "N": {"served_models": {"gemma": 154}}}, True),
    ({"G": {"served_models": {"claude-haiku-5-5": 154}}, "N": {"served_models": {}}}, True),
    ({"G": {"served_models": {"claude-haiku-5-5": 154}}, "N": None}, True),
    ({"G": {"served_models": {"claude-haiku-5-5": 150, "claude-opus-4-8": 4}},
      "N": {"served_models": {"claude-haiku-5-5": 150, "claude-opus-4-8": 4}}}, True),
    ({"G": {"served_models": {"claude-haiku-5-5": 154}}, "N": {"served_models": {"claude-haiku-5-5": 150}}}, False)])
def test_arms_not_all_scored_by_one_known_judge_are_warned_of(judges, warned):
    assert bool(V._judge_warnings(judges)) is warned
