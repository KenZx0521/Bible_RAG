"""R3 co-mention candidates, including their boundaries with the existing graph strategies."""

import pytest

import graph_fakes as G
from database import neo4j_db, postgres
from router_fakes import EVENT, LEXICON, fake_dense, no_supplement, passage, run
from utils import graph_trace
from utils.retrieval import graph_stage, person_pair

QUESTION = "掃羅和巴拿巴在耶路撒冷遇到什麼事？掃羅如何回應？"
NAMES = ["nm:5a0000000001", "nm:5a0000000002"]
MATCH = {"passage": "ps:act.9.26", "names": NAMES, "shared_verses": 1}


@pytest.fixture
def graph(active, monkeypatch, scores):
    G.serve(LEXICON, registry=(EVENT,))
    fake_dense(monkeypatch, hits=[passage("act.9.1")])
    no_supplement(monkeypatch)

    async def fetch(passage_ids):
        return {pid: passage(pid.removeprefix("ps:")) for pid in passage_ids}

    monkeypatch.setattr(postgres, "fetch_sources", fetch)
    return G.use(monkeypatch, G.FakeGraph({"person_pair": [MATCH]}))


def test_only_distinct_people_seed_the_search_and_held_chunks_are_excluded(graph, monkeypatch, scores):
    chunk = {**passage("act.9.1"), "id": "ck:act.9.1~act.9.2", "kind": "chunk"}
    fake_dense(monkeypatch, hits=[chunk])
    scores[MATCH["passage"]] = 0.95
    results, stats = run(query=QUESTION, graph_strategies=["person_pair"], top_k=1)

    assert stats["route_used"] == "R3"
    assert graph.calls == [("person_pair", dict(b=G.GRAPH_BUILD.build_id, names=NAMES, held=["ps:act.9.1"],
                                                limit=person_pair.MAX_PASSAGES))]
    assert [c["id"] for c in results] == [MATCH["passage"]]
    assert results[0]["found_by"] == ["person_pair"]
    op, = graph_trace.of(stats, results, None)
    assert op.op == "person_pair" and op.hops == 2 and op.n_cypher == 1
    assert op.edges == [[MATCH["passage"], "MENTIONS", name] for name in NAMES]
    assert op.injected == "context" and op.passages == [MATCH["passage"]]


def test_a_match_is_never_guaranteed_a_slot(graph, scores):
    scores[MATCH["passage"]] = 0.01
    results, stats = run(query=QUESTION, graph_strategies=["person_pair"], top_k=1)
    assert [c["id"] for c in results] == ["ps:act.9.1"]
    op, = graph_trace.of(stats, results, None)
    assert op.injected == "none" and not op.passages and op.hops == 2


def test_top_pair_competes_between_other_sources_and_extras_only_fill_a_short_list(graph, scores):
    graph.answers["person_pair"] = [MATCH, {**MATCH, "passage": "ps:act.9.10"}]
    scores.update({"ps:act.9.26": 0.8, "ps:act.9.10": 0.9})
    for k in (2, 3):
        results, _ = run(query=QUESTION, graph_strategies=["person_pair"], top_k=k)
        assert [c["id"] for c in results] == ["ps:act.9.10", "ps:act.9.1", "ps:act.9.26"][:k]


@pytest.mark.parametrize("query, options", [
    (QUESTION, {"use_graph": False}), (QUESTION, {"semantic_only": True}),
    (QUESTION, {"graph_strategies": []}), (QUESTION, {"graph_strategies": None}),
    ("掃羅和掃羅", {}), ("巴拿巴在耶路撒冷", {}), ("保羅歸主", {}),
    ("使徒行傳和創世記中掃羅和巴拿巴", {}),
])
def test_no_pair_read_unless_explicitly_enabled_on_r3(graph, query, options):
    _, stats = run(query=query, **{"graph_strategies": ["person_pair"], **options})
    assert "person_pair" not in graph.names() and stats["person_pair"] is None


def test_kinship_and_walk_are_retained_on_pair_failure(graph):
    graph.answers.update(walk_round=[{"names": [], "hits": [], "parallel": []}],
                         person_pair=neo4j_db.Skipped(neo4j_db.TIMEOUT))
    question = "掃羅和巴拿巴是什麼關係？"
    results, stats = run(query=question, graph_strategies=["graph_walk", "kin_card", "person_pair"])
    assert graph.names()[0] == "walk_round" and graph.names()[-1] == "person_pair"
    assert stats["graph_walk"]["skip_reason"] is None and stats["kin_card"] is not None
    assert stats["person_pair"]["skip_reason"] == neo4j_db.TIMEOUT
    assert [c["id"] for c in results] == ["ps:act.9.1"]
    assert graph_trace.of(stats, results, None)[-1].hops == 0


def test_walk_timeout_prevents_pair_read(graph):
    graph.answers["walk_round"] = neo4j_db.Skipped(neo4j_db.TIMEOUT)
    _, stats = run(query=QUESTION, graph_strategies=["graph_walk", "person_pair"])
    assert graph.names() == ["walk_round"]
    assert stats["person_pair"]["skip_reason"] == neo4j_db.TIMEOUT
    assert stats["person_pair"]["n_cypher"] == 0


def test_empty_result_leaves_dense_alone_and_creates_no_edges(graph):
    graph.answers["person_pair"] = []
    results, stats = run(query=QUESTION, graph_strategies=["person_pair"])
    assert [c["id"] for c in results] == ["ps:act.9.1"]
    assert graph_stage.PAIR not in stats["strategies_used"]
    op, = graph_trace.of(stats, results, None)
    assert not op.edges and op.hops == 0 and op.skip_reason is None


def test_event_anchor_is_appended_after_the_pair_has_competed_for_top_k(graph, monkeypatch, scores):
    async def fetch(pid):
        return passage(pid.removeprefix("ps:"))

    monkeypatch.setattr(postgres, "get_content_by_id", fetch)
    scores[MATCH["passage"]] = 0.95
    results, stats = run(query="保羅歸主後" + QUESTION, graph_strategies=["person_pair", "event_registry"],
                         top_k=1)
    assert stats["route_used"] == "R3" and stats["event_registry_events"] == [EVENT.id]
    assert [r["source_strategy"] for r in results] == ["person_pair", "event_registry"]
    assert graph_trace.of(stats, results, None)[-1].passages == [MATCH["passage"]]


def test_pair_uses_no_cypher_without_graph_data(graph):
    G.serve(LEXICON, kg=None)
    results, stats = run(query=QUESTION, graph_strategies=["person_pair"])
    assert not graph.calls and stats["person_pair"] is None
    assert [c["id"] for c in results] == ["ps:act.9.1"]


def test_missing_content_keeps_other_candidates_and_records_the_error(graph, monkeypatch):
    async def fail(passage_ids):
        raise RuntimeError("content unavailable")

    monkeypatch.setattr(postgres, "fetch_sources", fail)
    results, stats = run(query=QUESTION, graph_strategies=["person_pair"])
    assert "person_pair" in stats["strategy_errors"]
    assert [c["id"] for c in results] == ["ps:act.9.1"]
    assert graph_trace.of(stats, results, None)[0].injected == "none"
