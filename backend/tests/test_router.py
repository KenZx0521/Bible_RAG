"""Routing, ranking, pins and the event-registry lane, on fake retrievers.

Only Neo4j-free strategies remain (R1): dense, verse/chapter SQL, book anchors,
SQL supplement, rerank + fusion, the chapter and book-anchor pins, and the event
registry appended after the finished top-k on R3/R4/R5.
"""

import asyncio
import os
import subprocess
import sys

import pytest

from config import settings
from router_fakes import BACKEND
from router_fakes import cand as _c
from router_fakes import fake_dense as _dense
from router_fakes import no_supplement as _no_supplement
from router_fakes import run as _run
from serving import context
from utils import reranker
from utils.retrieval import candidates as cands
from utils.retrieval import pins, router, routes
from utils.verse_parser import VerseRef


# --- pool bookkeeping ------------------------------------------------------------------

def test_dedup_keeps_the_heaviest_copy_and_records_every_strategy():
    out = cands.dedup([_c("ps:a.1.1", "semantic", 0.7), _c("ps:a.1.1", "sql_chapter", 0.85),
                       _c("ps:a.2.1", "semantic", 0.7), _c("ps:a.1.1", "book_anchor", 0.85)])

    assert [(c["id"], c["source_strategy"], c["found_by"]) for c in out] == [
        ("ps:a.1.1", "sql_chapter", ["semantic", "sql_chapter", "book_anchor"]),
        ("ps:a.2.1", "semantic", ["semantic"])]


def test_book_chapters_follow_first_appearance():
    pool = [_c("1", book="act", chapter=26), _c("2", book="gal", chapter=1),
            _c("3", book="act", chapter=26), _c("4", book="act", chapter=22)]

    assert cands.book_chapters(pool) == [("act", 26), ("gal", 1), ("act", 22)]


def test_chapter_pins_follow_verse_ref_order_across_hash_seeds():
    code = (
        "from utils.retrieval import pins\n"
        "from utils.verse_parser import VerseRef\n"
        "refs = [VerseRef('jhn', '約翰福音', 1), VerseRef('gen', '創世記', 1)]\n"
        "ranked = [{'id': f'ps:rom.{i}.1', 'book_id': 'rom', 'chapter_num': i, 'rerank_score': 0.5}"
        " for i in range(1, 6)]\n"
        "pool = ranked + [{'id': f'ps:{b}.1.{j}', 'book_id': b, 'chapter_num': 1, 'weight': 0.9,\n"
        "                  'start_key': f'{b}.1.{j}'}\n"
        "                 for b in ('gen', 'jhn') for j in range(1, 4)]\n"
        "print([c['id'] for c in pins.pin_chapter_candidates(ranked, pool, refs, top_k=5)])\n"
    )
    path = os.pathsep.join([str(BACKEND), str(BACKEND.parent / "packages")])
    outputs = {subprocess.run([sys.executable, "-c", code], cwd=BACKEND, check=True, text=True,
                              capture_output=True,
                              env={**os.environ, "PYTHONHASHSEED": s, "PYTHONPATH": path}).stdout
               for s in ("1", "2", "3", "4")}
    assert len(outputs) == 1
    assert outputs.pop().startswith("['ps:jhn.1.1', 'ps:jhn.1.2', 'ps:gen.1.1', 'ps:gen.1.2'")


def test_book_anchor_pin_only_absent_books_on_multi_book_questions():
    ranked = [_c("ps:heb.8.1", book="heb", chapter=8, rerank_score=0.9)]
    pool = ranked + [_c("ps:jer.31.1", "book_anchor", 0.9, book="jer", chapter=31,
                        semantic_score=0.8),
                     _c("ps:heb.9.1", "book_anchor", 0.9, book="heb", chapter=9, semantic_score=0.9)]

    out = pins.pin_book_anchor_candidates(ranked, pool, top_k=5, book_gate=True)

    assert [c["id"] for c in out] == ["ps:jer.31.1", "ps:heb.8.1"]


def test_cap_keeps_one_book_anchor_per_book():
    ranked = [_c("1", "book_anchor", book="rev"), _c("2", "book_anchor", book="rev"),
              _c("3", "semantic", book="eph")]

    assert [c["id"] for c in pins.cap_book_anchor_entries(ranked)] == ["1", "3", "2"]


def test_fusion_blends_rerank_and_weight():
    out = pins.fuse_and_rank([_c("lo", weight=0.9, rerank_score=0.5),
                              _c("hi", weight=0.5, rerank_score=0.62)], top_k=2, alpha=0.3)

    assert [c["id"] for c in out] == ["lo", "hi"]


def test_graph_strategies_keep_the_four_defaults_and_allow_person_pair():
    assert router.resolve_graph_strategies(None) == frozenset(settings.rag_graph_strategies)
    assert frozenset(settings.rag_graph_strategies) == {"event_registry", "graph_walk", "kin_card", "kin_read"}
    assert router.resolve_graph_strategies(["kin_read"]) == {"kin_read"}
    assert router.resolve_graph_strategies(["person_pair"]) == {"person_pair"}
    assert router.resolve_graph_strategies([]) == frozenset()
    assert router.resolve_graph_strategies(["kin_card"]) == {"kin_card"}
    with pytest.raises(ValueError, match="graph_event"):
        router.resolve_graph_strategies(["graph_event"])


# --- routes ----------------------------------------------------------------------------

JHN_3_16 = VerseRef("jhn", "約翰福音", 3, 16, 16)


def _verse_lookup(monkeypatch, verses, owners):
    async def lookup(refs):
        return [dict(c) for c in verses]

    async def owner_candidates(found):
        return [dict(c) for c in owners]
    monkeypatch.setattr(routes, "retrieve_by_verse_refs", lookup)
    monkeypatch.setattr(routes, "owner_candidates", owner_candidates)


def _verse(cid, book="jhn", chapter=3, start=16, end=16, passage="ps:jhn.3.16"):
    return _c(cid, "verse_direct", 1.0, book=book, chapter=chapter, kind="verse",
              start_key=f"{book}.{chapter}.{start}", end_key=f"{book}.{chapter}.{end}",
              passage_id=passage, split_passage_ids=[])


def _owner(cid, book="jhn", chapter=3, start=16, end=21):
    return _c(cid, "verse_owner", 1.0, book=book, chapter=chapter,
              start_key=f"{book}.{chapter}.{start}", end_key=f"{book}.{chapter}.{end}")


def test_r1_leads_with_the_verse_and_its_passage_and_ranks_dense_for_the_rest(
        active, monkeypatch, scores):
    _verse_lookup(monkeypatch, [_verse("vs:jhn.3.16")], [_owner("ps:jhn.3.16")])
    calls = _dense(monkeypatch, hits=[
        _c("ps:jhn.3.16", book="jhn", chapter=3, start_key="jhn.3.16", end_key="jhn.3.21"),
        _c("ck:jhn.3.18~jhn.3.21", book="jhn", chapter=3, start_key="jhn.3.18",
           end_key="jhn.3.21", passage_id="ps:jhn.3.16"),
        *[_c(f"ps:rom.{i}.1", book="rom", chapter=i, start_key=f"rom.{i}.1",
             end_key=f"rom.{i}.9") for i in range(1, 6)]])
    scores.update({"ck:jhn.3.18~jhn.3.21": 0.99, "ps:jhn.3.16": 0.0,
                   **{f"ps:rom.{i}.1": 0.1 * i for i in range(1, 6)}})

    ranked, stats = _run(query="約翰福音3:16", verse_refs=[JHN_3_16], top_k=5)

    assert [c["id"] for c in ranked] == ["vs:jhn.3.16", "ps:jhn.3.16", "ps:rom.5.1",
                                         "ps:rom.4.1", "ps:rom.3.1"]
    assert [c["source_strategy"] for c in ranked[:2]] == ["verse_direct", "verse_owner"]
    assert "rerank_score" not in ranked[0] and "rerank_score" not in ranked[1]
    assert ranked[1]["found_by"] == ["verse_owner", "hybrid_hybrid"]
    assert calls == [("hybrid_hybrid", None, None)]  # the route's dense arm, no book anchor
    assert stats["route_used"] == "R1" and stats["fusion_alpha"] == settings.rag_rank_fusion_alpha
    assert stats["strategies_used"] == ["verse_direct", "verse_owner", "semantic"]


def test_r1_with_a_chapter_and_a_verse_puts_the_verse_before_the_chapter_passages(
        active, monkeypatch, scores):
    chapter = [_c(f"ps:mat.5.{i}", "verse_direct", 1.0, book="mat", chapter=5, start_key=f"mat.5.{i}",
                  end_key=f"mat.5.{i}") for i in range(1, 7)]
    _verse_lookup(monkeypatch, [*chapter, _verse("vs:jhn.3.16")], [_owner("ps:jhn.3.16")])
    _dense(monkeypatch, hits=[])

    ranked, _ = _run(query="馬太福音5章與約翰福音3:16的關係", verse_refs=[JHN_3_16], top_k=5)

    assert [c["id"] for c in ranked] == ["vs:jhn.3.16", "ps:jhn.3.16", "ps:mat.5.1", "ps:mat.5.2",
                                         "ps:mat.5.3"]


def test_r1_with_a_chapter_and_a_verse_in_it_puts_the_verses_passage_next(active, monkeypatch, scores):
    chapter = [_c(f"ps:mat.5.{i}", "verse_direct", 1.0, book="mat", chapter=5, start_key=f"mat.5.{i}",
                  end_key=f"mat.5.{i}") for i in range(1, 7)]
    _verse_lookup(monkeypatch, [*chapter, _verse("vs:mat.5.5", book="mat", chapter=5, start=5, end=5,
                                                 passage="ps:mat.5.5")], [])
    _dense(monkeypatch, hits=[])

    ranked, _ = _run(query="馬太福音5章和5:5", verse_refs=[JHN_3_16], top_k=3)

    assert [c["id"] for c in ranked] == ["vs:mat.5.5", "ps:mat.5.5", "ps:mat.5.1"]


def test_r1_with_k_verse_records_returns_just_those(active, monkeypatch, scores):
    verses = [_verse(f"vs:jhn.3.{v}", start=v, end=v) for v in range(14, 18)]
    _verse_lookup(monkeypatch, verses, [_owner("ps:jhn.3.14", start=14)])
    _dense(monkeypatch, hits=[_c("ps:rom.1.1", book="rom", chapter=1)])

    ranked, _ = _run(query="約翰福音3:14-17", verse_refs=[JHN_3_16], top_k=3)

    assert [c["id"] for c in ranked] == ["vs:jhn.3.14", "vs:jhn.3.15", "vs:jhn.3.16"]


def test_r1_keeps_its_verse_and_passage_when_dense_fails(active, monkeypatch, scores):
    _verse_lookup(monkeypatch, [_verse("vs:jhn.3.16")], [_owner("ps:jhn.3.16")])

    async def broken(query, arm, top_k=None, book_ids=None):
        raise ConnectionError("qdrant down")
    monkeypatch.setattr(routes, "retrieve_dense", broken)

    ranked, stats = _run(query="約翰福音3:16", verse_refs=[JHN_3_16])

    assert [c["id"] for c in ranked] == ["vs:jhn.3.16", "ps:jhn.3.16"]
    assert stats["strategies_used"] == ["verse_direct", "verse_owner"]
    assert set(stats["strategy_errors"]) == {"semantic"}


@pytest.mark.parametrize("owners", [
    pytest.param([], id="an omitted verse: no owner"),
    pytest.param(None, id="the owner lookup failed")])
def test_r1_without_an_owner_keeps_the_passage_dense_found(active, monkeypatch, scores, owners):
    """Only passages in the lead exclude; a bare verse record does not."""
    _verse_lookup(monkeypatch, [_verse("vr:jhn.3.16~jhn.3.16", passage=None)], owners or [])
    if owners is None:
        async def broken(found):
            raise LookupError("no passage")
        monkeypatch.setattr(routes, "owner_candidates", broken)
    _dense(monkeypatch, hits=[
        _c("ps:jhn.3.16", book="jhn", chapter=3, start_key="jhn.3.16", end_key="jhn.3.21"),
        _c("ps:rom.1.1", book="rom", chapter=1, start_key="rom.1.1", end_key="rom.1.9")])
    scores.update({"ps:jhn.3.16": 0.99, "ps:rom.1.1": 0.1})

    ranked, stats = _run(query="約翰福音3:16", verse_refs=[JHN_3_16], top_k=3)

    assert [c["id"] for c in ranked] == ["vr:jhn.3.16~jhn.3.16", "ps:jhn.3.16", "ps:rom.1.1"]
    assert ranked[1]["source_strategy"] == "hybrid_hybrid" and "rerank_score" in ranked[1]
    assert set(stats["strategy_errors"]) == (set() if owners == [] else {"verse_owner"})


def test_r1_falls_back_to_r2_ranked_like_r2(active, monkeypatch, scores):
    async def failing(refs):
        raise LookupError("no slot")
    monkeypatch.setattr(routes, "retrieve_by_verse_refs", failing)
    _dense(monkeypatch, hits=[_c("ps:jhn.3.1", book="jhn", chapter=3),
                              _c("ps:rom.1.1", book="rom", chapter=1)])
    scores.update({"ps:jhn.3.1": 0.1, "ps:rom.1.1": 0.9})

    ranked, stats = _run(query="約翰福音3:16", verse_refs=[JHN_3_16])

    assert stats["route_used"] == "R1"
    assert [c["id"] for c in ranked] == ["ps:rom.1.1", "ps:jhn.3.1"]  # reranked, not cut
    assert all("fused_score" in c for c in ranked)


def test_r1_falls_back_to_r2_and_keeps_both_errors(active, monkeypatch, scores):
    async def failing(refs):
        raise LookupError("no slot")
    monkeypatch.setattr(routes, "retrieve_by_verse_refs", failing)
    _dense(monkeypatch, hits=[_c("ps:jhn.3.1")])

    ranked, stats = _run(query="約翰福音3:16", verse_refs=[VerseRef("jhn", "約翰福音", 3, 16, 16)])

    assert [c["id"] for c in ranked] == ["ps:jhn.3.1"]
    assert stats["strategies_used"] == ["semantic"]
    assert set(stats["strategy_errors"]) == {"verse_direct", "sql_chapter"}


def test_r2_pins_the_named_chapter(active, monkeypatch, scores):
    async def chapter(refs):
        return [_c(f"ps:mat.6.{i}", weight=1.0, book="mat", chapter=6) for i in (1, 5)]

    async def chapter_passages(book_id, chapter):  # the chapter-block check: both are in
        return [_c(f"ps:mat.6.{i}", "x", 0.0, book="mat", chapter=6) for i in (1, 5)]
    monkeypatch.setattr(routes, "retrieve_by_verse_refs", chapter)
    monkeypatch.setattr(routes.postgres, "chapter_passages", chapter_passages)
    _dense(monkeypatch, hits=[_c(f"ps:luk.{i}.1", book="luk", chapter=i) for i in range(1, 8)])
    scores.update({f"ps:luk.{i}.1": 0.99 for i in range(1, 8)})
    scores.update({"ps:mat.6.1": 0.0, "ps:mat.6.5": 0.0})

    ranked, stats = _run(query="馬太福音第6章的禱告", verse_refs=[VerseRef("mat", "馬太福音", 6)],
                         top_k=5)

    assert stats["route_used"] == "R2" and stats["strategies_used"] == ["sql_chapter", "semantic"]
    assert stats["strategy_errors"] == {}
    assert {c["id"] for c in ranked[:2]} == {"ps:mat.6.1", "ps:mat.6.5"}
    assert all(c["source_strategy"] == "sql_chapter" for c in ranked[:2])


def test_dense_routes_add_book_anchors_and_a_sql_supplement(active, monkeypatch, scores):
    calls = _dense(monkeypatch, hits=[_c("ps:act.9.1")],
                   hits_by_book={"act": [_c("ps:act.9.1"), _c("ps:act.10.1", chapter=10)]})

    async def chapter_passages(book_id, chapter):
        return [_c(f"ps:{book_id}.{chapter}.{v}", "x", 0.0, book=book_id, chapter=chapter)
                for v in (1, 20)]
    monkeypatch.setattr(routes.postgres, "chapter_passages", chapter_passages)

    ranked, stats = _run(query="使徒行傳裡掃羅與巴拿巴", top_k=3)

    assert stats["route_used"] == "R3"
    assert stats["strategies_used"] == ["semantic", "book_anchor", "sql_supplement"]
    assert calls[1] == ("semantic", 10, ["act"])
    pool_ids = {c["id"] for c in ranked}
    assert "ps:act.10.1" in pool_ids  # the book anchor is pinned (single book)


def test_fallback_reports_the_dense_arm_as_hybrid(active, monkeypatch, scores):
    _dense(monkeypatch, hits=[_c("ps:psa.23.1", book="psa", chapter=23)])

    ranked, stats = _run(query="平安是什麼")

    assert stats["route_used"] == "fallback" and stats["strategies_used"] == ["hybrid"]
    assert ranked[0]["found_by"] == ["hybrid_hybrid"]


def test_a_failed_reranker_falls_back_to_weights(active, monkeypatch):
    _dense(monkeypatch, hits=[_c("ps:a.1.1", weight=0.6), _c("ps:a.2.1", weight=0.7)])

    def broken(*args, **kwargs):
        raise RuntimeError("cuda")
    monkeypatch.setattr(reranker, "rerank", broken)

    ranked, stats = _run(query="平安是什麼")

    assert [c["id"] for c in ranked] == ["ps:a.2.1", "ps:a.1.1"]
    assert "rerank" in stats["strategy_errors"]


def test_semantic_only_skips_routing(active, monkeypatch, scores):
    calls = _dense(monkeypatch, hits=[_c("ps:a.1.1")])

    ranked, stats = _run(query="約翰福音3:16", semantic_only=True,
                         verse_refs=[VerseRef("jhn", "約翰福音", 3, 16, 16)])

    assert stats["route_used"] == "semantic_only" and stats["graph_strategies"] == []
    assert calls == [("semantic", None, None)]


def test_no_active_build_refuses(monkeypatch):
    context.reset()
    with pytest.raises(context.NoActiveBuild):
        _run(query="q")


# --- event registry lane -------------------------------------------------------------

@pytest.fixture
def event_question(active, monkeypatch, scores):
    _dense(monkeypatch, hits=[_c(f"ps:rom.{i}.1", book="rom", chapter=i) for i in range(1, 7)])
    _no_supplement(monkeypatch)
    fetched = []

    async def content(record_id):
        fetched.append(record_id)
        return _c(record_id, "x", 0.0)
    monkeypatch.setattr(router.postgres, "get_content_by_id", content)
    return fetched


@pytest.mark.parametrize("question, route", [
    ("保羅歸主的經過", "R4"), ("保羅歸主之後，掃羅和巴拿巴去了哪裡？", "R3")])
def test_an_event_with_or_without_multiple_people_keeps_its_anchor(event_question, question, route):
    ranked, stats = _run(query=question, top_k=5)

    assert stats["route_used"] == route and stats["reranked_top_k"] == 5
    assert [c["id"] for c in ranked[5:]] == ["ps:act.9.1"]
    assert ranked[5]["source_strategy"] == "event_registry"
    assert ranked[5]["found_by"] == ["event_registry"] and ranked[5]["via_event_id"] == "ev0002"
    assert stats["event_registry_events"] == ["ev0002"]
    assert stats["strategies_used"][-1] == "event_registry"


@pytest.mark.parametrize("override", [{"use_graph": False}, {"graph_strategies": []}])
def test_the_lane_is_off_without_graph_or_without_the_strategy(event_question, override):
    ranked, stats = _run(query="保羅歸主的經過", top_k=5, **override)

    assert len(ranked) == 5 and stats["event_registry_events"] == []
    assert event_question == []


def test_an_anchor_already_in_the_top_k_through_a_chunk_counts_as_covered(event_question,
                                                                          monkeypatch, scores):
    _dense(monkeypatch, hits=[_c("ck:act.9.1~act.9.2", passage_id="ps:act.9.1"),
                              *[_c(f"ps:rom.{i}.1", book="rom", chapter=i) for i in range(1, 6)]])
    scores["ck:act.9.1~act.9.2"] = 0.99

    ranked, _ = _run(query="保羅歸主的經過", top_k=5)

    assert [c["id"] for c in ranked[5:]] == ["ps:act.9.3b"]


def test_a_missing_anchor_is_an_error_not_a_silent_skip(event_question, monkeypatch):
    async def gone(record_id):
        return None
    monkeypatch.setattr(router.postgres, "get_content_by_id", gone)

    ranked, stats = _run(query="保羅歸主的經過", top_k=5)

    assert len(ranked) == 5 and "ps:act.9.1" in stats["strategy_errors"]["event_registry"]


def test_r5_pulls_chapter_passages_and_anchors_every_named_book(active, monkeypatch, scores):
    async def chapter(refs):
        return [_c("ps:1co.15.1", weight=1.0, book="1co", chapter=15),
                _c("ps:gen.1.1", weight=1.0, book="gen", chapter=1)]
    monkeypatch.setattr(routes, "retrieve_by_verse_refs", chapter)
    calls = _dense(monkeypatch, hits=[_c("ps:1co.15.1", book="1co", chapter=15)],
                   hits_by_book={"1co": [_c("ps:1co.15.35", book="1co", chapter=15)],
                                 "gen": [_c("ps:gen.3.1", book="gen", chapter=3)]})
    _no_supplement(monkeypatch)

    ranked, stats = _run(query="哥林多前書15章如何回應創世記關於死亡的敘述？", top_k=4,
                         verse_refs=[VerseRef("1co", "哥林多前書", 15)])

    assert stats["route_used"] == "R5"
    assert stats["strategies_used"] == ["semantic", "sql_chapter", "book_anchor"]
    by_id = {c["id"]: c for c in ranked}
    assert by_id["ps:1co.15.1"]["source_strategy"] == "sql_chapter"  # wins the dedup tie
    assert by_id["ps:1co.15.1"]["found_by"] == ["hybrid_hybrid", "sql_chapter"]
    assert [c[1:] for c in calls[1:]] == [(5, ["1co"]), (5, ["gen"])]


def test_fusion_off_ranks_by_rerank_score_alone(active, monkeypatch, scores):
    monkeypatch.setattr(settings, "rag_rank_fusion_enabled", False)
    _dense(monkeypatch, hits=[_c("ps:a.1.1", weight=0.9), _c("ps:a.2.1", weight=0.1)])
    scores.update({"ps:a.1.1": 0.2, "ps:a.2.1": 0.3})

    ranked, stats = _run(query="平安是什麼")

    assert [c["id"] for c in ranked] == ["ps:a.2.1", "ps:a.1.1"]
    assert stats["fusion_alpha"] is None and "fused_score" not in ranked[0]


def test_failing_strategies_are_recorded_and_the_route_goes_on(active, monkeypatch, scores):
    async def broken(query, arm, top_k=None, book_ids=None):
        raise ConnectionError("qdrant down")
    monkeypatch.setattr(routes, "retrieve_dense", broken)
    monkeypatch.setattr(router, "retrieve_dense", broken)

    async def supplement_fails(book_id, chapter):
        raise ConnectionError("pg down")
    monkeypatch.setattr(routes.postgres, "chapter_passages", supplement_fails)

    ranked, stats = _run(query="以弗所書與使徒行傳的保羅")
    assert ranked == [] and stats["route_used"] == "R5"
    assert set(stats["strategy_errors"]) == {"semantic", "book_anchor:以弗所書",
                                             "book_anchor:使徒行傳"}

    ranked, stats = _run(query="q", semantic_only=True)
    assert ranked == [] and set(stats["strategy_errors"]) == {"semantic"}


def test_a_failing_supplement_is_recorded(active, monkeypatch):
    async def supplement_fails(book_id, chapter):
        raise ConnectionError("pg down")
    monkeypatch.setattr(routes.postgres, "chapter_passages", supplement_fails)
    errors: dict[str, str] = {}

    pool = asyncio.run(routes._supplement([_c("ps:act.9.1")], "R3", 0.5, [], errors))

    assert [c["id"] for c in pool] == ["ps:act.9.1"] and "pg down" in errors["sql_supplement"]


def test_an_anchor_fetch_that_raises_is_recorded(event_question, monkeypatch):
    async def broken(record_id):
        raise ConnectionError("pg down")
    monkeypatch.setattr(router.postgres, "get_content_by_id", broken)

    ranked, stats = _run(query="保羅歸主的經過", top_k=5)

    assert len(ranked) == 5 and "pg down" in stats["strategy_errors"]["event_registry"]
