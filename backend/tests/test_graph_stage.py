"""The graph side of a request: when it runs, what it joins to the pool, what it sends to Neo4j.

The walk and the kinship card run on R3-R6 and fallback, after the pool is gathered and before it
is ranked. R1, R2, semantic_only, use_graph=false, a strategy left out and a build without a graph
send no Cypher at all; Neo4j being down is a skip_reason and the answer goes on.
"""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import gen_fakes as F
import graph_fakes as G
import main
from ragcommon import routing
from ragcommon.tests.lexicon_doc import document, name
from config import settings
from database import neo4j_db, postgres
from router_fakes import BOOK_TERMS, LEXICON, cand, fake_dense, no_supplement, passage
from routers import query
from serving import context
from test_regnal_card import _layer_doc
from utils import gen_card, generator
from utils.kg import kin_read
from utils.regnal.layer import parse_layer
from utils.retrieval import graph_stage, graph_walk, router, routes
from utils.signal_detector import QuerySignals

# 掃羅 and 巴拿巴 are persons of router_fakes' lexicon: a kinship question over one or two of them
KIN_QUESTION = "掃羅的父親是誰"
PERSON = {"surface": "掃羅", "id": "e000001", "label": "掃羅", "mentions": 3, "kin_conflict": False,
          "units": ["act.9.1"], "parents": [], "children": 0, "spouses": 0, "siblings": 0}
PATH = {"nodes": [["e000001", "掃羅"], ["e000002", "基士"]],
        "edges": [["e000002", "PARENT_OF", "e000001", "P", ["1sa.9.2"]]], "hops": 1}
WALKED = {"names": [["nm:5a0000000001", "掃羅", 3.0]], "hits": [["ps:act.9.1", 9.0], ["ps:walked", 3.0]], "parallel": []}


@pytest.fixture
def served(scores, monkeypatch):
    G.serve(LEXICON)
    no_supplement(monkeypatch)

    async def fetch_sources(passage_ids, chunk_ids=()):
        return {p: cand(p, "x", 0.0) for p in passage_ids}
    monkeypatch.setattr(postgres, "fetch_sources", fetch_sources)
    yield
    context.reset()


def _forced(monkeypatch, route, pool=None):
    pool = pool if pool is not None else [cand("ps:act.9.1"), cand("ps:act.9.3b")]
    signals = QuerySignals(route=route)

    async def handler(inp):
        return [dict(c) for c in pool], ["semantic"], {}
    monkeypatch.setattr(router, "detect_signals", lambda **kw: signals)
    monkeypatch.setitem(routes.ROUTES, route, handler)


def _run(**kwargs):
    defaults = {"query": KIN_QUESTION, "verse_refs": [], "top_k": 5}
    return asyncio.run(router.retrieve_and_rerank(**{**defaults, **kwargs}))


def _full(monkeypatch) -> G.FakeGraph:
    return G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON], "kin_up": [PATH],
                                           "unit_passages": [{"unit": "1sa.9.2", "passage": "ps:1sa.9.1"}]}))


# --- when it runs -------------------------------------------------------------------------------

@pytest.mark.parametrize("route", ["R3", "R4", "R5", "R6", "fallback"])
def test_these_routes_walk_and_take_the_card(served, monkeypatch, route):
    graph = _full(monkeypatch)
    _forced(monkeypatch, route)

    ranked, stats = _run()

    assert "walk_round" in graph.names() and "kin_persons" in graph.names()
    assert stats["graph_walk"]["n_cypher"] == 2 and stats["kin_card"]["text"]
    assert "ps:walked" in [c["id"] for c in ranked]


@pytest.mark.parametrize("route", ["R1", "R2"])
def test_a_written_reference_sends_no_cypher(served, monkeypatch, route):
    graph = _full(monkeypatch)
    _forced(monkeypatch, route)

    _, stats = _run()

    assert graph.calls == [] and stats["graph_walk"] is None and stats["kin_card"] is None


def test_semantic_only_sends_no_cypher(served, monkeypatch):
    graph = _full(monkeypatch)
    fake_dense(monkeypatch, hits=[cand("ps:a", "semantic")])

    _, stats = _run(semantic_only=True)

    assert graph.calls == [] and stats["graph_walk"] is None and stats["kin_card"] is None


def test_the_graph_off_sends_no_cypher(served, monkeypatch):
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run(use_graph=False)

    assert graph.calls == [] and stats["graph_walk"] is None and stats["kin_card"] is None


@pytest.mark.parametrize("strategies, walks, carded", [
    ([], False, False), (["event_registry"], False, False), (["graph_walk"], True, False),
    (["kin_card"], False, True), (["graph_walk", "kin_card"], True, True)])
def test_each_strategy_is_its_own_switch(served, monkeypatch, strategies, walks, carded):
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run(graph_strategies=strategies)

    assert ("walk_round" in graph.names()) is walks and ("kin_persons" in graph.names()) is carded
    assert (stats["graph_walk"] is not None) is walks and (stats["kin_card"] is not None) is carded


def test_a_build_without_a_graph_sends_no_cypher(monkeypatch, scores):
    G.serve(LEXICON, kg=None)
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run()
    context.reset()

    assert graph.calls == [] and stats["graph_walk"] is None and stats["kin_card"] is None


def test_a_question_with_no_kinship_cue_walks_and_takes_no_card(served, monkeypatch):
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R6")

    _, stats = _run(query="掃羅去過哪些地方")

    assert "walk_round" in graph.names() and "kin_persons" not in graph.names()
    assert stats["kin_card"] is None


# --- what it joins to the pool ------------------------------------------------------------------

def test_the_walk_runs_on_the_gathered_pool_before_ranking(served, monkeypatch, scores):
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3", [cand("ps:act.9.1"), cand("ps:other", "sql_supplement")])
    scores["ps:walked"] = 0.99

    ranked, stats = _run(query="掃羅去過哪些地方", top_k=2)

    assert graph.calls[0][1]["seeds"] == [{"id": "ps:act.9.1", "w": 1.0}]
    assert graph.calls[0][1]["names"] == [{"id": "nm:5a0000000001", "w": 1.0}]
    assert ranked[0]["id"] == "ps:walked" and ranked[0]["source_strategy"] == "graph_walk"
    assert ranked[0]["weight"] == pytest.approx(settings.walk_weight)
    assert "graph_walk" in stats["strategies_used"]


def test_the_walk_leaves_a_pool_passages_weight_alone(served, monkeypatch, scores):
    _full(monkeypatch)
    _forced(monkeypatch, "R3", [cand("ps:act.9.1", weight=0.65), cand("ps:act.9.3b")])

    ranked, _ = _run(query="掃羅去過哪些地方")

    held = next(c for c in ranked if c["id"] == "ps:act.9.1")
    assert held["weight"] == 0.65 and "graph_walk" in held["found_by"]
    assert held["source_strategy"] == "hybrid_hybrid"


def test_the_cards_evidence_joins_the_pool_at_its_weight(served, monkeypatch, scores):
    _full(monkeypatch)
    _forced(monkeypatch, "R3")

    ranked, stats = _run()

    added = next(c for c in ranked if c["id"] == "ps:1sa.9.1")
    assert added["source_strategy"] == "kin_evidence" and added["weight"] == 0.75
    assert "kin_evidence" in stats["strategies_used"]


def test_a_card_with_no_edge_adds_no_passage(served, monkeypatch):
    G.use(monkeypatch, G.FakeGraph({"walk_round": [{"names": [], "hits": [], "parallel": []}],
                                    "kin_persons": [PERSON], "kin_up": []}))
    _forced(monkeypatch, "R3")

    ranked, stats = _run()

    assert {c["id"] for c in ranked} == {"ps:act.9.1", "ps:act.9.3b"}
    assert stats["kin_card"]["text"] is None and stats["kin_card"]["skip_reason"] == "no_edge"
    assert "kin_evidence" not in stats["strategies_used"]


# --- the other two cards ------------------------------------------------------------------------

def _regnal():
    return parse_layer(json.dumps(_layer_doc(), ensure_ascii=False, indent=1).encode("utf-8"))


def _gen():
    return gen_card.parse_files(*F.files())


def test_a_question_the_regnal_trigger_fires_on_takes_no_kin_card(monkeypatch, scores):
    """暗利 ... 第二位王: the trigger fires, whether or not the card then comes."""
    G.serve(LEXICON, regnal=_regnal())
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run(query="暗利之後第二位王的父親是誰")
    context.reset()

    assert "walk_round" in graph.names() and "kin_persons" not in graph.names()
    assert stats["kin_card"] is None


def test_the_kin_card_takes_a_question_the_regnal_trigger_does_not_fire_on(monkeypatch, scores):
    G.serve(LEXICON, regnal=_regnal())
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _run()
    context.reset()

    assert "kin_persons" in graph.names()


def test_a_question_the_gen_rule_takes_takes_no_kin_card(monkeypatch, scores):
    G.serve(LEXICON, gen=_gen())
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run(query="安東幾歲時他的孫子卡爾出生")
    context.reset()

    assert "kin_persons" not in graph.names() and stats["kin_card"] is None


def test_a_question_on_a_gen_chain_pair_the_rule_abstains_on_takes_no_kin_card(monkeypatch, scores):
    """Two chain persons and no age asked: the rule found its pair and abstained at its shape."""
    G.serve(LEXICON, gen=_gen())
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _, stats = _run(query="安東是卡爾的祖父嗎")
    context.reset()

    assert "kin_persons" not in graph.names() and stats["kin_card"] is None


def test_a_gen_layer_does_not_stop_a_question_that_is_not_its_own(monkeypatch, scores):
    G.serve(LEXICON, gen=_gen())
    graph = _full(monkeypatch)
    _forced(monkeypatch, "R3")

    _run()
    context.reset()

    assert "kin_persons" in graph.names()


# --- Neo4j does not answer ----------------------------------------------------------------------

@pytest.mark.parametrize("reason", [neo4j_db.UNAVAILABLE, neo4j_db.TIMEOUT, neo4j_db.SKIPPING, neo4j_db.AUTH])
def test_neo4j_down_is_a_skip_reason_and_the_ranking_as_without_the_graph(served, monkeypatch, reason):
    G.use(monkeypatch, G.FakeGraph({"walk_round": neo4j_db.Skipped(reason)}))
    _forced(monkeypatch, "R3")

    ranked, stats = _run()
    plain, _ = _run(graph_strategies=[])

    assert stats["graph_walk"]["skip_reason"] == reason and stats["graph_walk"]["passages"] == []
    assert [c["id"] for c in ranked] == [c["id"] for c in plain]
    assert stats["strategy_errors"] == {}


def test_a_timeout_in_the_walk_skips_the_card_of_that_question_without_asking_again(served, monkeypatch):
    graph = G.use(monkeypatch, G.FakeGraph({"walk_round": neo4j_db.Skipped(neo4j_db.TIMEOUT)}))
    _forced(monkeypatch, "R3")

    _, stats = _run()

    assert graph.names() == ["walk_round"]
    assert stats["kin_card"]["skip_reason"] == neo4j_db.TIMEOUT and stats["kin_card"]["text"] is None


def test_a_card_that_fails_midway_gives_no_card(served, monkeypatch):
    G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED], "kin_persons": [PERSON],
                                    "kin_up": neo4j_db.Skipped(neo4j_db.TIMEOUT)}))
    _forced(monkeypatch, "R3")

    ranked, stats = _run()

    assert stats["kin_card"]["text"] is None and stats["kin_card"]["skip_reason"] == neo4j_db.TIMEOUT
    assert not [c for c in ranked if c["source_strategy"] == "kin_evidence"]


def test_a_bug_in_the_walk_does_not_fail_the_request(served, monkeypatch):
    G.use(monkeypatch, G.FakeGraph({"walk_round": [{"unexpected": 1}], "kin_persons": [PERSON], "kin_up": [PATH]}))
    _forced(monkeypatch, "R3")

    ranked, stats = _run()

    assert stats["graph_walk"]["skip_reason"] == "error" and ranked


def test_a_bug_before_the_walk_does_not_fail_the_request(served, monkeypatch):
    def broken(*args):
        raise KeyError("a bug")
    monkeypatch.setattr(graph_stage.kin_card, "wants", broken)
    G.use(monkeypatch, G.FakeGraph())
    _forced(monkeypatch, "R3")

    ranked, stats = _run()

    assert ranked and stats["graph_walk"]["skip_reason"] == "error" and stats["kin_card"]["skip_reason"] == "error"


@pytest.mark.parametrize("state, reason", [("unavailable", "unavailable"), ("mismatch", "mismatch")])
def test_a_graph_that_is_not_ready_is_not_walked(served, monkeypatch, state, reason):
    graph = G.use(monkeypatch, G.FakeGraph({"walk_round": [WALKED]}),
                  status=G.serving_graph.GraphStatus(state, "why"))
    _forced(monkeypatch, "R3")

    _, stats = _run()

    assert graph.calls == []
    assert stats["graph_walk"]["skip_reason"] == reason and stats["kin_card"]["skip_reason"] == reason


# --- /api/v1/query ------------------------------------------------------------------------------

@pytest.fixture
def http(served, monkeypatch):
    """``seen["reading"]``: what the model answers the reading step (a dict, or an exception to raise)."""
    seen = {"chats": [], "reads": [], "reading": {"kind": "none", "relative_word": "", "people": []},
            "ordering": {"order": [1, 1], "answer": "答案：基士"}}

    def intent(question):
        return {"type": "person", "verse_refs": [], "rejected_refs": []}

    class FakeLlm:
        async def chat(self, messages, temperature, max_tokens):
            seen["chats"].append(messages)
            return "答案：基士"

        async def chat_json(self, messages, schema, max_tokens, thinking, timeout):
            if "order" in schema["properties"]:
                seen["chats"].append(messages)
                if isinstance(seen["ordering"], Exception):
                    raise seen["ordering"]
                return json.dumps(seen["ordering"])
            seen["reads"].append(messages)
            if isinstance(seen["reading"], Exception):
                raise seen["reading"]
            return json.dumps(seen["reading"], ensure_ascii=False)

    monkeypatch.setattr(query, "classify_intent", intent)
    monkeypatch.setattr(generator, "get_llm_client", lambda: FakeLlm())
    monkeypatch.setattr(kin_read, "get_llm_client", lambda: FakeLlm())
    _forced(monkeypatch, "R3")
    return TestClient(main.app), seen


def _ask(client, question=KIN_QUESTION, **payload):
    return client.post("/api/v1/query", json={"question": question, "include_context": True, **payload})


MATERNAL = "從母親那一邊算，彼土利是雅各的兒子約瑟的甚麼人？"


def _family(monkeypatch, people, graph, verses):
    lex = routing.parse_lexicon(document(
        names=[name(n, f"nm:5a{i:010d}", "Person") for i, n in enumerate(people)],
        books=BOOK_TERMS))
    G.serve(lex)
    _forced(monkeypatch, "R3", [passage(unit, content=content) for unit, content in verses.items()])
    return G.use(monkeypatch, G.FakeGraph({"walk_round": [{"hits": [], "names": [], "parallel": []}], **graph}))


def _maternal(monkeypatch):
    names = ["約瑟", "拉結", "拉班", "彼土利", "雅各"]
    path = {"nodes": [[f"e{i:06d}", n] for i, n in enumerate(names[:4], 1)], "hops": 3,
            "edges": [["e000002", "PARENT_OF", "e000001", "P", ["gen.35.24"]],
                      ["e000003", "PARENT_OF", "e000002", "P", ["gen.29.10"]],
                      ["e000004", "PARENT_OF", "e000003", "P", ["gen.28.5"]]]}
    child = dict(PERSON, surface="約瑟", label="約瑟", units=["gen.35.24"],
                 parents=[["e000005", "雅各", "P", ["gen.46.19"]], ["e000002", "拉結", "P", ["gen.35.24"]]])
    ancestor = dict(PERSON, id="e000004", surface="彼土利", label="彼土利", units=["gen.28.5"])
    return _family(monkeypatch, names, {"kin_persons": [child, ancestor], "kin_up": [path]}, {
        "gen.35.24": "**24** 拉結所生的是約瑟、便雅憫。",
        "gen.29.10": "**10** 雅各看見母舅拉班的女兒拉結和母舅拉班的羊群。",
        "gen.28.2": "**2** 到你外祖彼土利家裏，在你母舅拉班的女兒中娶一女為妻。\n\n"
                    "**5** 到亞蘭人彼土利的兒子拉班那裏。拉班是雅各、以掃的母舅。",
        "gen.46.19": "**19** 雅各之妻拉結的兒子是約瑟和便雅憫。",
    })


def test_r3_uses_verified_maternal_chain_even_if_model_gives_the_wrong_term(http, monkeypatch):
    client, seen = http
    _maternal(monkeypatch)
    body = _ask(client, MATERNAL, use_r3_evidence=True).json()
    assert body["answer"].endswith("彼土利是約瑟的外曾祖父。")
    assert "基士" not in body["answer"] and "拉結" in body["answer"] and "拉班" in body["answer"]
    assert "創世記 29:10" in body["answer"] and "創世記 28:5" in body["answer"]
    assert body["aux_card"]["seed_source"] == "calculated"
    assert body["aux_card"]["text"] in seen["chats"][0][1]["content"]
    assert "外曾祖父" in body["aux_card"]["text"]
    assert not seen["reads"]
    op = next(op for op in body["graph_trace"] if op["op"] == "kin_calculation")
    assert op["hops"] == 3 and op["injected"] == "prompt"


def test_r3_two_children_with_the_same_fathers_name_need_one_supported_line(http, monkeypatch):
    client, _ = http
    graph = _maternal(monkeypatch)
    other = dict(graph.answers["kin_persons"][0], id="e000010", units=["mat.1.16"],
                 parents=[["e000009", "雅各", "P", ["mat.1.16"]]])
    graph.answers["kin_persons"].append(other)
    paths = graph.answers["kin_up"]
    graph.answers["kin_up"] = lambda p: paths if p["x"] == "e000001" else []
    body = _ask(client, MATERNAL, use_r3_evidence=True).json()
    assert body["answer"].endswith("彼土利是約瑟的外曾祖父。")
    assert "馬太福音" not in body["answer"]


def test_r3_records_the_exact_verse_used_for_each_verified_edge(http, monkeypatch):
    client, _ = http
    graph = _maternal(monkeypatch)
    # The household verse identifies the child but is not the witness for
    # the mother edge selected from the retrieved passages.
    graph.answers["kin_up"][0]["edges"][0][-1] = ["gen.46.19", "gen.35.24"]
    _forced(monkeypatch, "R3", [passage("gen.35.24", content="**24** 拉結所生的是約瑟。"),
                                 passage("gen.28.2", content="**2** 你外祖彼土利家裏，你母舅拉班。\n\n"
                                         "**5** 彼土利的兒子拉班。")])
    requests = []

    async def lookup(slots):
        from database.content import VersePiece
        requests.append(slots)
        return [VersePiece("gen.46.19", "19", 19, 19, "ok", "雅各之妻拉結的兒子是約瑟和便雅憫。"),
                VersePiece("gen.29.10", "10", 10, 10, "ok", "拉班的女兒拉結。")]

    monkeypatch.setattr(postgres, "verse_slots", lookup)
    body = _ask(client, MATERNAL, use_r3_evidence=True).json()
    assert len(requests) == 1 and set(requests[0]) == {"gen.46.19", "gen.29.10"}
    calc = body["retrieval_stats"]["kin_calculation"]
    assert [e[3] for e in calc["edges"]] == ["gen.35.24", "gen.29.10", "gen.28.5"]
    assert "gen.46.19" in body["aux_card"]["evidence"]
    assert body["answer"].endswith("彼土利是約瑟的外曾祖父。")


def test_r3_model_orders_facts_but_cannot_edit_the_citations_or_conclusion(http, monkeypatch):
    client, seen = http
    _maternal(monkeypatch)
    seen["ordering"] = {"order": [1, 5, 4, 3, 2]}
    body = _ask(client, MATERNAL, use_r3_evidence=True).json()
    *facts, conclusion = body["aux_card"]["text"].splitlines()
    assert body["answer"].splitlines() == [facts[0], facts[4], facts[3], facts[2], facts[1], "", conclusion]
    for failure in (TimeoutError(), NotImplementedError(), {"order": [True, 5, 4, 3, 2]},
                    {"order": [2, 5, 4, 3, 2]}, {"order": [0, 3, 4, 5, 6]}):
        seen["ordering"] = failure
        body = _ask(client, MATERNAL, use_r3_evidence=True).json()
        assert body["answer"].splitlines() == [*facts, "", conclusion]


BETWEEN = "亞倫妻子的兄弟和大衛王有血緣關係嗎？如果有，從他往下到大衛，中間依序隔了哪幾代人？"


def _genealogy(monkeypatch):
    names = ["拿順", "撒門", "波阿斯", "俄備得", "耶西", "大衛"]
    nodes = [[f"e{i:06d}", n] for i, n in enumerate(names, 1)]
    units = ["mat.1.4", "mat.1.5", "mat.1.5", "mat.1.5", "mat.1.6"]
    edges = [[a[0], "PARENT_OF", b[0], "P", [unit]] for a, b, unit in zip(nodes, nodes[1:], units)]
    people = [dict(PERSON, id="e000001", surface="拿順", label="拿順", units=["mat.1.4"],
                   parents=[["e000012", "亞米拿達", "P", ["mat.1.4"]]]),
              dict(PERSON, id="e000006", surface="大衛", label="大衛", units=["mat.1.6"])]
    return _family(monkeypatch, [*names, "亞倫", "以利沙巴", "亞米拿達"], {
        "kin_persons": people, "kin_path": [{"nodes": nodes, "edges": edges, "hops": 5}]}, {
        "exo.6.23": "**23** 亞倫娶了亞米拿達的女兒，拿順的妹妹，以利沙巴為妻。",
        "mat.1.4": "**4** 亞米拿達生拿順；拿順生撒門；\n\n"
                   "**5** 撒門從喇合氏生波阿斯；波阿斯從路得氏生俄備得；俄備得生耶西；\n\n**6** 耶西生大衛王。",
    })


def test_r3_counts_only_people_between_the_two_ends_of_a_genealogy(http, monkeypatch):
    client, _ = http
    _genealogy(monkeypatch)
    for question in (BETWEEN, "從拿順往下到大衛，中間有哪幾代人？"):
        body = _ask(client, question, use_r3_evidence=True).json()
        assert "中間共 4 人，依序是撒門、波阿斯、俄備得、耶西。" in body["answer"]
        assert "拿順" in body["answer"] and "大衛" in body["answer"]
        assert ("出埃及記 6:23" in body["answer"]) == (question == BETWEEN)
        assert "馬太福音 1:5" in body["answer"]
        assert body["retrieval_stats"]["kin_calculation"]["hops"] == 5


@pytest.mark.parametrize("word, term", [("叔叔", "叔祖父"), ("伯父", "伯祖父")])
def test_r3_uses_the_named_office_and_fathers_relative_without_joining_a_namesake(http, monkeypatch, word, term):
    client, _ = http
    child = dict(PERSON, surface="以特念", label="以特念", units=["1ch.3.3"],
                 parents=[["e000002", "大衛", "P", ["2sa.3.5"]]])
    path = {"nodes": [["e000001", "以特念"], ["e000002", "大衛"]], "hops": 1,
            "edges": [["e000002", "PARENT_OF", "e000001", "P", ["2sa.3.5", "1ch.3.3"]]]}
    _family(monkeypatch, ["大衛", "以特念", "約拿單", "掃羅"], {"kin_persons": [child], "kin_up": [path]}, {
        "1ch.27.32": f"**32** 大衛的{word}約拿單作謀士；這人有智慧，又作書記。",
        "1sa.18.1": "**1** 掃羅的兒子約拿單。",
        "1ch.3.3": "**3** 六子以特念是大衛的妻以格拉生的。",
    })
    q = "在大衛朝中作謀士、又作書記的那位約拿單，論親屬關係是以特念的甚麼人？"
    body = _ask(client, q, use_r3_evidence=True).json()
    assert body["answer"].endswith(f"約拿單是以特念的{term}。")
    assert "掃羅" not in body["answer"]
    assert set(body["aux_card"]["evidence"]) == {"1ch.27.32", "1ch.3.3"}
    # Only the parent edge came from the graph.
    assert body["retrieval_stats"]["kin_calculation"]["hops"] == 1
    wrong = _ask(client, q.replace("書記", "祭司"), use_r3_evidence=True).json()
    assert wrong["answer"] == "答案：基士"


@pytest.mark.parametrize("change", ["branch", "ambiguous", "conflict", "missing_parent", "wrong_child",
                                    "extra_question", "unproved_sex", "timeout"])
def test_r3_withholds_a_claim_if_the_proof_is_incomplete(http, monkeypatch, change):
    client, seen = http
    graph = _maternal(monkeypatch)
    path = graph.answers["kin_up"][0]
    question = MATERNAL
    if change == "branch":
        question = question.replace("母親", "父親")
    elif change == "ambiguous":
        graph.answers["kin_up"].append(path)
    elif change == "conflict":
        graph.answers["kin_persons"][0]["kin_conflict"] = True
    elif change == "missing_parent":
        path["edges"][1][1] = "SPOUSE_OF"
    elif change == "wrong_child":
        question = question.replace("兒子", "女兒")
    elif change == "extra_question":
        question += "他住在哪裡？"
    elif change == "unproved_sex":
        _forced(monkeypatch, "R3", [passage("gen.35.24", content="**24** 拉結所生的是約瑟。"),
                                     passage("gen.29.10", content="**10** 拉班的女兒拉結。"),
                                     passage("gen.46.19", content="**19** 雅各之妻拉結的兒子是約瑟。"),
                                     passage("gen.28.5", content="**5** 彼土利的兒子拉班。")])
    elif change == "timeout":
        graph.answers["kin_up"] = neo4j_db.Skipped(neo4j_db.TIMEOUT)
    body = _ask(client, question, use_r3_evidence=True).json()
    assert body["answer"] == "答案：基士"
    assert not (body["retrieval_stats"]["kin_calculation"] or {}).get("text")
    if change == "unproved_sex":
        assert body["retrieval_stats"]["kin_calculation"]["skip_reason"] == "unverified"
    if change == "timeout":
        assert not seen["reads"]


@pytest.mark.parametrize("override", [{"use_r3_evidence": False}, {"use_graph": False},
                                      {"graph_strategies": []}, {"retrieval_only": True}])
def test_r3_calculation_obeys_graph_and_generation_controls(http, monkeypatch, override):
    client, _ = http
    graph = _maternal(monkeypatch)
    body = _ask(client, MATERNAL, **{"use_r3_evidence": True, **override}).json()
    assert "kin_up" not in graph.names()
    assert body["retrieval_stats"]["kin_calculation"] is None


@pytest.mark.parametrize("side, old, term", [
    ("父", "父", "祖父"), ("母", "父", "外祖父"), ("母", "母", "外祖母"), ("父", "母", "祖母"),
])
def test_r3_resolves_both_sides_by_explicit_roles_without_inferring_father_from_p(http, monkeypatch, side, old, term):
    client, _ = http
    people = ["子安", "中平", "長明"]
    nodes = [[f"e{i:06d}", n] for i, n in enumerate(people, 1)]
    graph = {"kin_persons": [dict(PERSON, id=pid, surface=n, label=n) for pid, n in nodes],
             "kin_up": [{"nodes": nodes, "hops": 2,
                         "edges": [["e000002", "PARENT_OF", "e000001", "P", ["gen.1.1"]],
                                   ["e000003", "PARENT_OF", "e000002", "P", ["gen.1.2"]]]}]}
    _family(monkeypatch, people, graph, {
        "gen.1.1": f"**1** 子安的{side}親是中平。\n\n**2** 長明是中平的{old}親。",
    })
    body = _ask(client, "長明是子安的誰？", use_r3_evidence=True).json()
    assert body["answer"].endswith(f"長明是子安的{term}。")


def test_r3_uses_the_same_verse_citations_in_the_prompt_and_response(http, monkeypatch):
    client, seen = http
    _forced(monkeypatch, "R3", [{**cand("ps:act.9.1"), "book_name": "使徒行傳",
                                 "content": "**1** 第一節。\n\n**2-3** 合併節。\n續行。"}])
    body = _ask(client, "掃羅和巴拿巴如何相識？", graph_strategies=[], use_r3_evidence=True).json()
    block = body["sources"][0]["context"]
    assert "【使徒行傳 9:1】第一節。" in block
    assert "【使徒行傳 9:2-3】合併節。\n續行。" in block
    assert block in seen["chats"][0][-1]["content"]
    assert body["retrieval_stats"]["r3_evidence_used"]


def test_r3_distinguishes_lineal_generations_from_intervening_people(http, monkeypatch):
    client, seen = http
    _full(monkeypatch)
    body = _ask(client, use_r3_evidence=True).json()
    system, user = seen["chats"][0]
    assert body["aux_card"]["text"] in user["content"]
    assert "3 代，曾祖父母輩，中間 2 人" in system["content"]
    assert "5 代，直系祖先，中間 4 人" in system["content"]
    assert "母系" in system["content"]


@pytest.mark.parametrize("question, kin", [
    ("從母系算，甲是乙的誰？", True),
    ("甲與乙有血緣關係嗎？中間隔幾代？", True),
    ("論親屬關係，甲是乙的誰？", True),
    ("甲和乙何時見面？", False),
])
def test_r3_only_adds_kinship_rules_for_relevant_questions(http, monkeypatch, question, kin):
    client, seen = http
    _forced(monkeypatch, "R3", [{**cand("ps:act.9.1"), "content": "**1** 丙的叔叔甲。"}])
    _ask(client, question, graph_strategies=[], use_r3_evidence=True)
    system = seen["chats"][0][0]["content"]
    assert ("中間人數" in system) is kin


def test_r3_keeps_the_genesis_card_prompt(http, monkeypatch):
    client, seen = http
    G.serve(LEXICON, gen=_gen())
    body = _ask(client, F.FIRES, graph_strategies=[], use_r3_evidence=True).json()
    assert body["aux_card"]["kind"] == "gen"
    assert not body["retrieval_stats"]["r3_evidence_used"]
    assert seen["chats"][0][0]["content"] == generator.SYSTEM_PROMPT_AUX


@pytest.mark.parametrize("route, options, used", [
    ("R3", {}, True), ("R3", {"use_r3_evidence": False}, False),
    ("R3", {"retrieval_only": True}, False), ("R6", {"use_r3_evidence": True}, False),
])
def test_r3_evidence_scope_and_override(http, monkeypatch, route, options, used):
    client, seen = http
    monkeypatch.setattr(settings, "rag_r3_evidence", True)
    _forced(monkeypatch, route)
    body = _ask(client, graph_strategies=[], **options).json()
    assert body["retrieval_stats"]["r3_evidence_used"] is used
    if options.get("retrieval_only"):
        assert not seen["chats"]
    elif not used:
        assert seen["chats"][0][0]["content"] == generator.SYSTEM_PROMPT


def test_the_card_reaches_the_prompt_the_response_and_the_trace(http, monkeypatch):
    client, seen = http
    _full(monkeypatch)

    body = _ask(client).json()

    card = body["aux_card"]
    assert card["kind"] == "kin" and "基士 是 掃羅 的父母之一（撒母耳記上 9:2）" in card["text"]
    assert card["evidence"] == ["1sa.9.2"] and card["kings"] == ["e000001"] and card["seeds"] == ["掃羅"]
    assert card["layer_sha256"] == G.KG.sha256 and card["seed_source"] == "rule"
    context_text = "\n\n".join(s["context"] for s in body["sources"])
    assert seen["chats"] == [generator.build_messages(KIN_QUESTION, context_text, card["text"])]
    ops = {op["op"]: op for op in body["graph_trace"]}
    assert ops["kin_card"]["injected"] == "prompt" and ops["kin_card"]["hops"] == 1
    assert ops["kin_card"]["edges"] == [["e000002", "PARENT_OF", "e000001", "1sa.9.2"]]
    assert ops["kin_card"]["names"] == ["基士", "掃羅"]
    assert "ps:1sa.9.1" in ops["kin_card"]["passages"]
    assert ops["graph_walk"]["seeds"][0] == "ps:act.9.1" and ops["graph_walk"]["names"] == ["掃羅"]
    assert ops["graph_walk"]["n_cypher"] == 2 and ops["graph_walk"]["injected"] == "context"
    assert "ps:walked" in ops["graph_walk"]["walked"]
    assert body["retrieval_stats"]["kin_card"]["text"] == card["text"]


def test_no_edge_leaves_the_prompt_exactly_as_it_is_without_a_graph(http, monkeypatch):
    client, seen = http
    G.use(monkeypatch, G.FakeGraph({"walk_round": [{"names": [], "hits": [], "parallel": []}],
                                    "kin_persons": [PERSON]}))

    body = _ask(client).json()

    assert body["aux_card"] is None
    context_text = "\n\n".join(s["context"] for s in body["sources"])
    assert seen["chats"] == [generator.build_messages(KIN_QUESTION, context_text)]
    assert seen["chats"][0][0]["content"] == generator.SYSTEM_PROMPT


def test_retrieval_only_builds_the_card_for_the_stats_and_no_prompt_holds_it(http, monkeypatch):
    client, seen = http
    _full(monkeypatch)

    body = _ask(client, retrieval_only=True).json()

    assert body["answer"] == "" and seen["chats"] == []
    assert body["aux_card"] is None and body["retrieval_stats"]["kin_card"]["text"]
    ops = {op["op"]: op for op in body["graph_trace"]}
    assert ops["kin_card"]["injected"] == "none" and ops["kin_card"]["hops"] == 1


@pytest.mark.parametrize("payload", [{"use_graph": False}, {"semantic_only": True}, {"graph_strategies": []}])
def test_the_ablation_arms_send_no_cypher_through_the_api(http, monkeypatch, payload):
    client, _ = http
    graph = _full(monkeypatch)
    fake_dense(monkeypatch, hits=[cand("ps:a", "semantic")])

    response = _ask(client, **payload)

    body = response.json()
    assert response.status_code == 200 and graph.calls == []
    assert body["aux_card"] is None and body["graph_trace"] == []


def test_neo4j_down_answers_200_with_the_ordinary_prompt(http, monkeypatch):
    client, seen = http
    G.use(monkeypatch, G.FakeGraph({"walk_round": neo4j_db.Skipped(neo4j_db.UNAVAILABLE),
                                    "kin_persons": neo4j_db.Skipped(neo4j_db.SKIPPING)}))

    response = _ask(client)

    body = response.json()
    assert response.status_code == 200 and body["answer"] == "答案：基士" and body["aux_card"] is None
    context_text = "\n\n".join(s["context"] for s in body["sources"])
    assert seen["chats"] == [generator.build_messages(KIN_QUESTION, context_text)]
    ops = {op["op"]: op for op in body["graph_trace"]}
    assert ops["graph_walk"]["skip_reason"] == neo4j_db.UNAVAILABLE and ops["graph_walk"]["injected"] == "none"
    assert ops["kin_card"]["skip_reason"] == neo4j_db.SKIPPING and ops["kin_card"]["injected"] == "none"
    assert seen["reads"] == []        # a graph that did not answer the rule is not asked again


def test_a_real_driver_on_a_closed_port_answers_200(http, monkeypatch):
    """The whole way down: the real neo4j_db and the real driver, a port nobody listens on."""
    client, seen = http
    monkeypatch.setattr(neo4j_db.settings, "neo4j_uri", "bolt://127.0.0.1:1")
    monkeypatch.setattr(neo4j_db.settings, "neo4j_user", "neo4j")
    monkeypatch.setattr(neo4j_db.settings, "neo4j_password", "not-a-password")
    monkeypatch.setattr(neo4j_db, "_driver", None)

    response = _ask(client)

    body = response.json()
    assert response.status_code == 200 and body["aux_card"] is None
    assert [op["skip_reason"] for op in body["graph_trace"] if op["op"] == "graph_walk"] == ["unavailable"]


# --- the walk's place in the top-k --------------------------------------------------------------

TWO_WALKED = {"names": [["nm:5a0000000001", "掃羅", 3.0]], "parallel": [],
              "hits": [["ps:act.9.1", 9.0], ["ps:walked", 3.0], ["ps:walked2", 2.0]]}


def _walks_two(monkeypatch) -> G.FakeGraph:
    return G.use(monkeypatch, G.FakeGraph({"walk_round": [TWO_WALKED]}))


def _spans(monkeypatch, **spans):
    """What postgres returns for a walked passage, with the verses it holds."""
    async def fetch_sources(passage_ids, chunk_ids=()):
        return {p: {**cand(p, "x", 0.0), "start_key": spans.get(p.replace("ps:", ""), ("act.9.90", "act.9.90"))[0],
                    "end_key": spans.get(p.replace("ps:", ""), ("act.9.90", "act.9.90"))[1]} for p in passage_ids}
    monkeypatch.setattr(postgres, "fetch_sources", fetch_sources)


def _dense_pair():
    return [cand("ps:act.9.1", start_key="act.9.1", end_key="act.9.2"),
            cand("ps:act.9.3b", start_key="act.9.3b", end_key="act.9.4")]


def test_the_last_of_a_full_top_k_gives_way_to_the_walk(served, monkeypatch, scores):
    """A second hop looks nothing like the question, so the reranker alone never lets it in."""
    _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.8, "ps:walked": 0.1, "ps:walked2": 0.2})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=2)

    assert [c["id"] for c in ranked] == ["ps:act.9.1", "ps:walked2"]


def test_the_reranker_picks_among_the_walk_not_the_walks_own_score(served, monkeypatch, scores):
    _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.8, "ps:walked": 0.3, "ps:walked2": 0.2})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=2)

    assert ranked[-1]["id"] == "ps:walked"


def test_a_passage_only_the_walk_found_already_in_the_top_k_is_its_one_place(served, monkeypatch, scores):
    _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.1, "ps:walked": 0.95, "ps:walked2": 0.2})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=2)

    assert {c["id"] for c in ranked} == {"ps:walked", "ps:act.9.1"}


def test_the_walk_takes_no_place_with_verses_the_rest_already_holds(served, monkeypatch, scores):
    _walks_two(monkeypatch)
    _spans(monkeypatch, walked=("act.9.1", "act.9.2"), walked2=("act.9.1", "act.9.1"))
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.8, "ps:walked": 0.3, "ps:walked2": 0.2})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=2)

    assert [c["id"] for c in ranked] == ["ps:act.9.1", "ps:act.9.3b"]


def test_a_top_k_with_room_needs_no_place_given_up(served, monkeypatch, scores):
    _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.8, "ps:walked": 0.3, "ps:walked2": 0.2})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=5)

    assert {c["id"] for c in ranked} == {"ps:act.9.1", "ps:act.9.3b", "ps:walked", "ps:walked2"}


@pytest.mark.parametrize("strategy", ["chapter_block", "book_anchor", "sql_chapter"])
def test_a_place_a_route_decided_is_not_given_up(strategy):
    ranked = [{"id": "ps:a", "source_strategy": "hybrid_hybrid"}, {"id": "ps:b", "source_strategy": strategy}]
    pool = [*ranked, {"id": "ps:w", "source_strategy": "graph_walk", "found_by": ["graph_walk"], "rerank_score": 0.9}]

    assert graph_walk.with_slot(ranked, pool, 2) == ranked


def test_a_failed_reranker_leaves_the_top_k_as_it_fell_back_to(served, monkeypatch):
    _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())

    def broken(*args, **kwargs):
        raise RuntimeError("cuda")
    monkeypatch.setattr("utils.reranker.rerank", broken)

    ranked, stats = _run(query="掃羅去過哪些地方", top_k=2)

    assert "rerank" in stats["strategy_errors"] and {c["id"] for c in ranked} == {"ps:act.9.1", "ps:act.9.3b"}


def test_the_arm_without_the_walk_keeps_its_top_k(served, monkeypatch, scores):
    graph = _walks_two(monkeypatch)
    _spans(monkeypatch)
    _forced(monkeypatch, "R3", _dense_pair())
    scores.update({"ps:act.9.1": 0.9, "ps:act.9.3b": 0.8})

    ranked, _ = _run(query="掃羅去過哪些地方", top_k=2, graph_strategies=["event_registry"])

    assert graph.calls == [] and [c["id"] for c in ranked] == ["ps:act.9.1", "ps:act.9.3b"]
