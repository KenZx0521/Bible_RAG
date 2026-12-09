"""The kinship line's reading step in the graph stage and through /api/v1/query: when the model is asked
whom a question is about, what it is shown, and what becomes of its reply."""

import asyncio
from dataclasses import replace

import pytest

import graph_fakes as G
from database import neo4j_db
from router_fakes import LEXICON, cand, fake_dense
from routers import query
from serving import context
from test_graph_stage import (KIN_QUESTION, PATH, PERSON, WALKED, _ask, _forced, _full, _gen, _regnal,  # noqa: F401
                              http, served)
from utils import generator
from utils.kg import kin_card, kin_read
from utils.retrieval import graph_stage, keyword_slot


# --- the reading step ---------------------------------------------------------------------------

# no name, so the rule reads no one; the pool's first passage writes who is meant
DESCRIBED = "那個向門徒口吐威嚇的人，他的父親是誰"
THREATS = "掃羅仍然向主的門徒口吐威嚇兇殺的話"
SAUL_READ = {"kind": "relative", "relative_word": "父親", "people": [
    {"name": "掃羅", "in_question": False, "passage": 1, "verse": 1, "quote": THREATS}]}


def _described(monkeypatch, seen, reading=SAUL_READ, route="R3"):
    seen["reading"] = reading
    _forced(monkeypatch, route, [cand("ps:act.9.1", content=f"**1** {THREATS}。\n\n**2** 求文書。"),
                                 cand("ps:act.9.3b", content="**3** 將到大馬士革。")])
    return _full(monkeypatch)


def test_a_question_that_describes_its_person_gets_the_card_of_the_person_the_model_read(http, monkeypatch):
    client, seen = http
    graph = _described(monkeypatch, seen)

    body = _ask(client, DESCRIBED).json()

    card = body["aux_card"]
    assert card["kind"] == "kin" and card["seed_source"] == "gemma" and card["seeds"] == ["掃羅"]
    assert "基士 是 掃羅 的父母之一（撒母耳記上 9:2）" in card["text"]
    context_text = "\n\n".join(s["context"] for s in body["sources"])
    assert len(seen["reads"]) == 1
    assert seen["chats"] == [generator.build_messages(DESCRIBED, context_text, card["text"])]
    assert graph.names() == ["walk_round", "walk_round", "kin_persons", "kin_up"]
    stats = body["retrieval_stats"]["kin_card"]
    assert stats["read_by"] == "gemma" and stats["text"] == card["text"] and stats["passages"] == []
    assert stats["read"] == [["掃羅", "act.9.1"]] and stats["read_dropped"] == []
    ops = {op["op"]: op for op in body["graph_trace"]}
    assert ops["kin_card"]["injected"] == "prompt" and ops["kin_card"]["names"] == ["基士", "掃羅"]


def test_the_reading_step_reads_the_passages_the_generator_reads(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)

    body = _ask(client, DESCRIBED).json()

    user = seen["reads"][0][1]["content"]
    for source in body["sources"]:
        assert source["context"] in user
    assert DESCRIBED in user


@pytest.mark.parametrize("reading, reason", [
    ({"kind": "none", "relative_word": "", "people": []}, kin_read.NOT_KINSHIP),
    ({**SAUL_READ, "people": [{**SAUL_READ["people"][0], "name": "基士", "quote": "基士的兒子"}]}, kin_read.NOT_BORNE_OUT),
    (RuntimeError("timeout"), kin_read.ERROR), (TimeoutError("no reply within 45.0 s"), kin_read.TIMED_OUT)])
def test_a_reading_that_gives_no_one_leaves_the_ordinary_prompt(http, monkeypatch, reading, reason):
    client, seen = http
    graph = _described(monkeypatch, seen, reading)

    body = _ask(client, DESCRIBED).json()

    assert body["aux_card"] is None and len(seen["reads"]) == 1 and "kin_persons" not in graph.names()
    context_text = "\n\n".join(s["context"] for s in body["sources"])
    assert seen["chats"] == [generator.build_messages(DESCRIBED, context_text)]
    stats = body["retrieval_stats"]["kin_card"]
    assert stats["skip_reason"] == reason and stats["read_by"] == "gemma" and stats["text"] is None
    assert stats["read_dropped"] == (["基士"] if reason == kin_read.NOT_BORNE_OUT else [])


def test_a_person_the_graph_has_nothing_on_is_no_card(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)
    G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON]}))

    body = _ask(client, DESCRIBED).json()

    assert body["aux_card"] is None and body["retrieval_stats"]["kin_card"]["skip_reason"] == "no_edge"
    assert body["answer"] == "答案：基士"


def test_a_question_the_rule_made_a_card_for_is_not_read_again(http, monkeypatch):
    client, seen = http
    _full(monkeypatch)

    body = _ask(client).json()

    assert seen["reads"] == [] and body["aux_card"]["seed_source"] == "rule"


@pytest.mark.parametrize("payload", [
    {"retrieval_only": True}, {"graph_strategies": ["event_registry", "graph_walk", "kin_card"]},
    {"use_graph": False}, {"semantic_only": True}])
def test_these_requests_do_not_ask_the_model_to_read(http, monkeypatch, payload):
    client, seen = http
    _described(monkeypatch, seen)
    fake_dense(monkeypatch, hits=[cand("ps:a", "semantic")])

    body = _ask(client, DESCRIBED, **payload).json()

    assert seen["reads"] == [] and body["aux_card"] is None


def test_the_reading_strategy_alone_reads_and_walks_no_one_else(http, monkeypatch):
    client, seen = http
    graph = _described(monkeypatch, seen)

    body = _ask(client, DESCRIBED, graph_strategies=["kin_read"]).json()

    assert body["aux_card"]["seed_source"] == "gemma" and graph.names() == ["kin_persons", "kin_up"]


def test_a_question_with_no_kinship_word_is_not_read(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)

    _ask(client, "那個向門徒口吐威嚇的人後來去了哪裡")

    assert seen["reads"] == []


@pytest.mark.parametrize("route", ["R1", "R2"])
def test_a_route_with_a_written_reference_is_not_read(http, monkeypatch, route):
    client, seen = http
    _described(monkeypatch, seen, route=route)

    _ask(client, DESCRIBED)

    assert seen["reads"] == []


def test_a_graph_that_is_not_ready_is_not_read_for(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)
    G.use(monkeypatch, G.FakeGraph(), status=G.serving_graph.GraphStatus("unavailable", "why"))

    body = _ask(client, DESCRIBED).json()

    assert seen["reads"] == [] and body["aux_card"] is None
    assert body["retrieval_stats"]["graph_walk"]["skip_reason"] == "unavailable"
    assert body["retrieval_stats"]["kin_card"] is None


def test_a_bug_in_the_reading_step_does_not_fail_the_request(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)

    async def broken(*args):
        raise KeyError("a bug")
    monkeypatch.setattr(graph_stage.kin_card, "build_read", broken)

    response = _ask(client, DESCRIBED)

    assert response.status_code == 200 and response.json()["aux_card"] is None
    assert response.json()["retrieval_stats"]["kin_card"]["skip_reason"] == "error"


PAIR_QUESTION = "掃羅和巴拿巴是什麼關係"
BARNABAS = {**PERSON, "surface": "巴拿巴", "id": "e000003", "label": "巴拿巴"}
PAIR_PATH = {"nodes": [["e000001", "掃羅"], ["e000003", "巴拿巴"]],
             "edges": [["e000001", "SIBLING_OF", "e000003", "", ["act.9.27"]]], "hops": 1}


def _pair_graph(monkeypatch, paths):
    return G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON, BARNABAS],
                                           "kin_path": paths, "unit_passages": []}))


def test_two_written_names_the_rule_found_no_path_for_are_not_read_again(http, monkeypatch):
    """The model could only name the same two, and the graph was already asked about them."""
    client, seen = http
    graph = _pair_graph(monkeypatch, [])

    body = _ask(client, PAIR_QUESTION).json()

    stats = body["retrieval_stats"]["kin_card"]
    assert seen["reads"] == [] and body["aux_card"] is None
    assert stats["skip_reason"] == "no_edge" and stats["read_by"] == "rule"
    assert graph.names().count("kin_path") == 1


def test_a_kinship_word_the_rule_found_no_edge_for_is_still_read(http, monkeypatch):
    """掃羅的岳母: the rule's 掃羅 may not be the one the passages mean, and the verse can tell."""
    client, seen = http
    G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON], "kin_near": []}))

    body = _ask(client, "掃羅的岳母是誰").json()

    assert len(seen["reads"]) == 1 and body["retrieval_stats"]["kin_card"]["read_by"] == "gemma"


@pytest.mark.parametrize("strategies, concluded", [
    (None, True), (["event_registry", "graph_walk", "kin_card", "kin_read"], True),
    (["event_registry", "graph_walk", "kin_card"], False)])
def test_the_rules_card_concludes_when_the_reading_strategy_is_on(http, monkeypatch, strategies, concluded):
    client, seen = http
    _pair_graph(monkeypatch, [PAIR_PATH])
    payload = {} if strategies is None else {"graph_strategies": strategies}

    card = _ask(client, PAIR_QUESTION, **payload).json()["aux_card"]

    assert card["seed_source"] == "rule" and "路徑：掃羅 與 巴拿巴 是兄弟姊妹" in card["text"]
    assert ("結論：依上列關係，掃羅 與 巴拿巴 是兄弟姊妹" in card["text"]) is concluded
    assert seen["reads"] == []


def test_the_reading_step_reads_the_keyword_slots_passage_too(http, monkeypatch):
    """It comes after the slot: the passages it reads are the ones the answer is generated from."""
    client, seen = http
    _described(monkeypatch, seen)
    slot = cand("ps:act.22.3", content="**3** 留一格帶進來的段落。", start_key="act.22.3")

    async def pick(question, results, index):
        return keyword_slot.Slot(candidate=slot)
    monkeypatch.setattr(query.keyword_slot, "pick", pick)

    body = _ask(client, DESCRIBED, use_keyword_slot=True).json()

    assert body["sources"][-1]["id"] == "ps:act.22.3"
    assert "留一格帶進來的段落" in seen["reads"][0][1]["content"]
    assert "留一格帶進來的段落" in seen["chats"][0][1]["content"]


def test_a_walk_that_timed_out_is_not_followed_by_a_reading(http, monkeypatch):
    """One timeout skips the whole question: the model is not asked, the graph not asked again."""
    client, seen = http
    _described(monkeypatch, seen)
    graph = G.use(monkeypatch, G.FakeGraph({"walk_round": neo4j_db.Skipped(neo4j_db.TIMEOUT), "kin_persons": [PERSON]}))

    body = _ask(client, DESCRIBED).json()

    assert seen["reads"] == [] and body["aux_card"] is None and "kin_persons" not in graph.names()


def test_a_build_without_a_graph_is_not_read_for(monkeypatch, scores):
    G.serve(LEXICON, kg=None)
    stats = {"graph_strategies": ["kin_read"], "route_used": "R3", "kin_card": None}

    reads = graph_stage.reads_kin(DESCRIBED, stats, context.active())
    context.reset()

    assert not reads


def test_a_bug_in_the_check_before_the_reading_step_does_not_fail_the_request(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)

    def broken(*args):
        raise KeyError("a bug")
    monkeypatch.setattr(graph_stage.kin_read, "wants", broken)

    response = _ask(client, DESCRIBED)

    assert response.status_code == 200 and seen["reads"] == [] and response.json()["aux_card"] is None


def test_a_question_another_cards_rule_claims_is_not_read(monkeypatch, scores):
    G.serve(LEXICON, regnal=_regnal())
    stats = {"graph_strategies": ["kin_read"], "route_used": "R3", "kin_card": None}

    claimed = graph_stage.reads_kin("暗利之後第二位王的父親是誰", stats, context.active())
    free = graph_stage.reads_kin(DESCRIBED, stats, context.active())
    context.reset()

    assert not claimed and free


# --- what the rule's card leaves to the reading step ------------------------------------------------

THEY = "那個向門徒口吐威嚇的人和那位安慰之子，他們是什麼關係"
IN_LAW_QUESTION = "掃羅的岳母是誰"


def _stats(**kin):
    return {"graph_strategies": ["kin_read"], "route_used": "R3", "kin_card": kin or None}


def test_a_rules_card_with_text_is_not_read_again_whatever_the_caller_holds(served):
    assert graph_stage.reads_kin(DESCRIBED, _stats(), context.active())
    assert not graph_stage.reads_kin(DESCRIBED, _stats(text="卡", skip_reason=None), context.active())


def test_two_described_people_asked_about_as_they_are_read(served):
    """他們…關係 reads as 關係 alone; the rule made no card (no names), so nothing was asked of the graph yet."""
    assert graph_stage.reads_kin(THEY, _stats(), context.active())


def test_a_relation_with_a_kinship_word_the_rule_found_nothing_for_is_still_read(served):
    found_nothing = _stats(skip_reason="no_edge", text=None)

    assert graph_stage.reads_kin("掃羅和巴拿巴的父親是什麼關係", found_nothing, context.active())
    assert not graph_stage.reads_kin("掃羅和巴拿巴是什麼關係", found_nothing, context.active())


def test_a_kinship_word_the_rule_found_no_person_for_is_still_read(http, monkeypatch):
    client, seen = http
    G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": []}))

    body = _ask(client, IN_LAW_QUESTION).json()

    assert len(seen["reads"]) == 1 and body["retrieval_stats"]["kin_card"]["read_by"] == "gemma"


def test_a_rules_card_that_timed_out_is_not_followed_by_a_reading(http, monkeypatch):
    client, seen = http
    G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": neo4j_db.Skipped(neo4j_db.TIMEOUT)}))

    body = _ask(client, IN_LAW_QUESTION).json()

    assert seen["reads"] == [] and body["retrieval_stats"]["kin_card"]["skip_reason"] == neo4j_db.TIMEOUT


@pytest.mark.parametrize("reason", [neo4j_db.UNAVAILABLE, neo4j_db.SKIPPING, neo4j_db.AUTH, neo4j_db.ERROR])
def test_a_walk_neo4j_did_not_answer_is_not_followed_by_a_reading(http, monkeypatch, reason):
    """A graph that did not answer the walk is not asked again, and the model is not asked for nothing."""
    client, seen = http
    _described(monkeypatch, seen)
    G.use(monkeypatch, G.FakeGraph({"walk_round": neo4j_db.Skipped(reason)}))

    body = _ask(client, DESCRIBED).json()

    assert body["aux_card"] is None and seen["reads"] == []


def test_the_reading_steps_stats_count_what_the_rules_card_had_asked(http, monkeypatch):
    client, seen = http
    seen["reading"] = {"kind": "relative", "relative_word": "岳母", "people": [
        {"name": "掃羅", "in_question": True, "passage": 0, "verse": 0, "quote": ""}]}
    graph = G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON], "kin_near": []}))

    stats = _ask(client, IN_LAW_QUESTION).json()["retrieval_stats"]["kin_card"]

    asked = [called for called in graph.names() if called.startswith("kin_")]
    assert asked == ["kin_persons", "kin_near"] * 2
    assert stats["read_by"] == "gemma" and stats["skip_reason"] == "no_edge" and stats["n_cypher"] == len(asked)


def test_no_passages_is_nothing_to_read(http, monkeypatch):
    client, seen = http
    _described(monkeypatch, seen)
    _forced(monkeypatch, "R3", [])

    body = _ask(client, DESCRIBED).json()

    assert body["sources"] == [] and seen["reads"] == []


def test_a_card_already_made_is_not_read_over(served, monkeypatch):
    def never(*args):
        raise AssertionError("the reading step was asked about")
    monkeypatch.setattr(query.graph_stage, "reads_kin", never)
    made = kin_card.KinCard(text="卡")
    request = query.QueryRequest(question=DESCRIBED)

    card, stats = asyncio.run(query._with_kin_read(request, [{"id": "ps:a"}], {"kin_card": None}, made))

    assert card is made and stats == {"kin_card": None}


@pytest.mark.parametrize("state", ["mismatch", "off"])
def test_a_graph_that_is_another_builds_or_off_is_not_read_for(http, monkeypatch, state):
    client, seen = http
    _described(monkeypatch, seen)
    graph = G.use(monkeypatch, G.FakeGraph({"kin_persons": [PERSON], "kin_up": [PATH]}),
                  status=G.serving_graph.GraphStatus(state, "why"))

    body = _ask(client, DESCRIBED).json()

    assert seen["reads"] == [] and body["aux_card"] is None and graph.names() == []
    assert body["retrieval_stats"]["kin_card"]["skip_reason"] == state


def test_the_reading_steps_stats_add_its_time_to_the_rules_cards(served, monkeypatch):
    async def read_kin(question, results, active):
        return replace(kin_card.skipped("no_edge"), read_by=kin_card.MODEL, n_cypher=3, ms=7.5)
    monkeypatch.setattr(graph_stage, "reads_kin", lambda *args: True)
    monkeypatch.setattr(graph_stage, "read_kin", read_kin)
    stats = {"kin_card": {"skip_reason": "no_person", "n_cypher": 2, "ms": 5.25}}

    card, said = asyncio.run(query._with_kin_read(query.QueryRequest(question=DESCRIBED), [cand("ps:act.9.1")], stats, None))

    assert card is None and (said["kin_card"]["n_cypher"], said["kin_card"]["ms"]) == (5, 12.75)
