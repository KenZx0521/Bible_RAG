"""The semantic reader can select a fully cited answer, never author a relationship."""
import pytest

from test_graph_stage import _ask, _family, http, served
from utils import generator


@pytest.fixture
def ask(http, monkeypatch):
    client, seen = http
    monkeypatch.setattr("utils.kg.kin_semantic.get_llm_client", generator.get_llm_client)

    def query(question, lines, *, select=1, **kwargs):
        names = ["宏遠", "志明", "子昂", "以蘭", "小玲", "德安", "家豪", "青山"]
        _family(monkeypatch, names, {"kin_persons": []},
                {f"gen.1.{i}": f"**{i}** {s}" for i,s in enumerate(lines,1)})
        seen["reading"] = select if isinstance(select,Exception) else {"candidate":select}
        flags = dict(use_kin_semantics=True, graph_strategies=["kin_card"], use_keyword_slot=False)
        res = _ask(client, question, **(flags | kwargs))
        assert res.status_code == 200, res.text
        return res.json()

    return query, seen


def test_same_birth_order_question_can_be_asked_in_both_directions(ask):
    query, seen = ask
    lines = ["他給長女起名叫以蘭，", "次女叫小玲，三女叫子昂。"]
    for q in ("以蘭和小玲，哪位年紀較大？", "《創世記》提到的小玲，是以蘭的姊姊還是妹妹？"):
        result = query(q, lines)
        assert result["answer"].endswith("以蘭是小玲的姊姊，小玲是以蘭的妹妹。")
        assert result["aux_card"]["evidence"] == ["gen.1.1","gen.1.2"]
        assert "【創世記 1:2】" in result["answer"]
    assert len(seen["reads"]) == 2 and not seen["chats"]


def test_generations_are_edges_not_the_number_of_names(ask):
    query, _ = ask
    lines = ["有宏遠的孫子、志明的兒子德安，在城內建造。"]
    for q in ("德安和宏遠相隔幾代？中間的那一代是誰？", "宏遠與志明，哪位是德安的父親？另一位是他的誰？"):
        body = query(q, lines)
        assert "德安是宏遠的孫子" in body["answer"]
        assert "相隔兩代" in body["answer"]
        expected = "德安的父親是志明" if "父親" in q else "中間一代是志明"
        assert expected in body["answer"]
    for select in (0, 2, True, "1", TimeoutError()):
        assert query(q, lines, select=select)["answer"] == "答案：基士"
    assert query(q, lines + ["宏遠的孫子、子昂的兒子德安進了城。"])["answer"] == "答案：基士"


def test_action_identifies_a_relative_without_allowing_unrelated_claims(ask):
    query, _ = ask
    q = "進入東門後鳴角召集全城百姓的那個人是誰？他和宏遠有什麼關係？"
    text = "宏遠的兒子志明走進東門，在城內鳴角召集百姓。"
    res = query(q, [text])
    assert res["answer"].endswith("志明是宏遠的兒子。")
    assert res["aux_card"]["evidence"] == ["gen.1.1"]
    for wrong in ("志明請德安", "志明看見德安", "志明的弟弟", "志明沒有", "志明聽見有人"):
        assert query(q, [text.replace("志明", wrong)])["answer"] == "答案：基士"
    assert query(q + "他後來做了甚麼？", [text])["answer"] == "答案：基士"
    assert query(q.replace("鳴角召集全城百姓","射箭擊殺猛獸"), [text])["answer"] == "答案：基士"


def test_royal_synonyms_preserve_the_requested_side_and_all_subquestions(http,monkeypatch):
    from test_kin_witness import _royal
    from dataclasses import replace
    from serving import context

    client,seen = http
    monkeypatch.setattr("utils.kg.kin_semantic.get_llm_client", generator.get_llm_client)
    _family(monkeypatch, ["暗利","亞哈","亞哈謝","小玲","宏遠"], {"kin_persons":[]}, {
        "gen.1.1":"**1** 亞哈的兒子亞哈謝接續他作王。",
        "gen.1.2":"**2** 暗利的兒子亞哈登基。",
        "gen.1.3":"**3** 他母親名叫小玲，是宏遠的女兒。"})
    context.install(replace(context.active(),regnal=_royal()),context.handshake())
    seen["reading"]={"candidate":1}
    def run(q,enabled=True):
        return _ask(client,q,use_kin_semantics=True,use_regnal_card=enabled,
                    graph_strategies=["kin_card"],use_keyword_slot=False).json()["answer"]
    for q in ("誰是以色列王亞哈謝的奶奶？", "亞哈謝作以色列王。他父親的母親叫什麼名字？"):
        assert "祖母是小玲" in run(q)
        assert run(q,False) == "答案：基士"
    for q in ("誰是以色列王亞哈謝的外祖母？","誰是以色列王亞哈謝的奶奶？她做了甚麼？",
              "誰是猶大王亞哈謝的奶奶？","誰是以色列王亞哈謝的奶奶？他登基時幾歲？"):
        assert run(q) == "答案：基士"


def test_selection_alone_cannot_drop_an_unanswered_clause(ask):
    query, seen = ask
    lines = ["宏遠的兒子志明到城門。"]
    for q in ("宏遠和志明是什麼關係？他在哪兩座城之間居住？",
              "志明是不是那個同名的人？宏遠又是誰的父親？",
              "志明和宏遠是甚麼關係，他們屬哪個支派？",
              "德安和志明各是誰的兒子？宏遠是不是那個德安？",
              "志明的母親叫什麼名字？她與宏遠是甚麼關係？",
              "志明和宏遠是甚麼關係？那時天氣好嗎？"):
        assert query(q, lines)["answer"] == "答案：基士", q
    assert not seen["reads"]


def test_generations_follow_only_a_contiguous_chain_in_the_same_record(ask):
    query,_ = ask
    vv = ["德安的兒子志明。德安是子昂的兒子；子昂是宏遠的兒子；宏遠是家豪的兒子。"]
    q = "宏遠是志明的祖父還是曾祖父？"
    assert "宏遠是志明的曾祖父" in query(q,vv)["answer"]
    assert "相隔兩代" in query("志明和子昂相隔幾代？中間是誰？",vv)["answer"]
    assert query(q,[vv[0].replace("子昂是宏遠", "青山是宏遠")])["answer"] == "答案：基士"
    assert query(q,["德安的兒子志明。","德安是子昂的兒子；子昂是宏遠的兒子。"])["answer"] == "答案：基士"


def test_uncle_depends_on_which_brother_is_the_father(ask):
    query,_ = ask
    q = "志明應該叫子昂伯父還是叔父？"
    vv = ["宏遠的長子是德安，次子是子昂。", "德安的兒子是志明、家豪。"]
    assert "子昂是志明的叔父" in query(q,vv)["answer"]
    assert "子昂是志明的伯父" in query(q,["宏遠的長子是子昂，次子是德安。",vv[1]])["answer"]
    assert query(q,["宏遠的兒子是子昂、德安。",vv[1]])["answer"] == "答案：基士"
    assert query(q,[vv[0],"德安的兒子是家豪。志明跟他一起出發。"])["answer"] == "答案：基士"


def test_match_the_requested_pair_not_a_fact_from_the_background(ask):
    query,seen = ask
    lines = ["宏遠的兒子志明拿著長矛。"]
    for q in ("德安提到宏遠的兒子志明。志明和青山是甚麼親屬關係？",
              "宏遠的兒子志明遇見青山，青山和志明有什麼關係？",
              "跟宏遠交談的志明和家豪，彼此是什麼關係？"):
        assert query(q,lines)["answer"] == "答案：基士",q
    assert not seen["reads"]


def test_evidence_for_an_unnamed_actor_can_supply_the_relative_as_well(ask):
    query,_ = ask
    q = "拿著銅錘修補城牆又搭建城門的人是誰？他是誰的兒子？"
    lines = ["宏遠的兒子志明拿着銅錘修補城牆，又搭建城門。"]
    assert query(q,lines)["answer"].endswith("志明是宏遠的兒子。")
    assert query(q,lines+["德安的兒子青山拿着銅錘修補城牆，又搭建城門。"])["answer"] == "答案：基士"
    assert query(q.replace("兒子","女兒"),lines)["answer"] == "答案：基士"
    assert query(q.replace("他是誰的兒子","他的妻子是誰"),lines)["answer"] == "答案：基士"


def test_rank_and_actor_must_belong_to_the_family_named_in_the_question(ask):
    query,_ = ask
    lines = ["宏遠的長子志明，次子子昂。"]
    q = "德安家裡，志明和子昂哪個年紀較大？"
    assert query(q,lines)["answer"] == "答案：基士"
    assert query(q.replace("德安","宏遠"),lines)["answer"].endswith("志明是子昂的哥哥，子昂是志明的弟弟。")
    q = "拿著銅錘修補城牆的人是誰？他是宏遠的甚麼人？"
    assert query(q,["宏遠的兒子志明到了城門。德安拿著銅錘修補城牆。"])["answer"] == "答案：基士"


def test_explicit_lookup_allows_titles_but_cannot_invent_a_parents_sex(ask):
    query,_ = ask
    vv = ["有一位女先知名叫小玲，是宏遠的妻。"]
    assert "宏遠是小玲的丈夫" in query("那位名叫小玲的女先知，她的丈夫是哪一位？",vv)["answer"]
    assert "小玲是宏遠的妻子" in query("書裏稱小玲為誰的妻子？",vv)["answer"]
    assert query("女先知小玲的父親是誰？",["宏遠的女兒小玲來了。"])["answer"] == "答案：基士"
    assert query("那位名叫小玲的女先知，她的丈夫是哪一位？",vv+["小玲是德安的妻。"])["answer"] == "答案：基士"


def test_chapter_lookup_limits_proof_to_one_requested_chapter(http,monkeypatch):
    from test_graph_stage import _forced,passage
    from utils.verse_parser import VerseRef
    from routers import query

    client,seen = http
    _family(monkeypatch,["小玲","以蘭"],{"kin_persons":[]},{})
    monkeypatch.setattr("utils.kg.kin_semantic.get_llm_client", generator.get_llm_client)
    seen["reading"]={"candidate":1}
    def run(ch=1,route="R2",**flags):
        monkeypatch.setattr(query,"classify_intent",lambda question:dict(type="verse_lookup",
            verse_refs=[VerseRef("gen","創世記",ch)],rejected_refs=[]))
        _forced(monkeypatch,route,[
            passage("gen.1.1",content="**1** 他給長女起名叫以蘭，次女叫小玲。"),
            passage("gen.2.1",content="**1** 他給長女起名叫小玲，次女叫以蘭。")])
        opts=dict(use_graph=True,use_kin_semantics=True,graph_strategies=["kin_card"],use_keyword_slot=False)
        return _ask(client,f"《創世記》第{ch}章裡，以蘭和小玲誰年長？",**(opts|flags)).json()
    assert "以蘭是小玲的姊姊" in run()["answer"]
    assert run(2)["aux_card"]["evidence"]==["gen.2.1"]
    assert "小玲是以蘭的姊姊" in run(2)["answer"]
    for bad in (run(3),run(route="R1"),run(use_kin_semantics=False),run(use_graph=False),run(graph_strategies=[])):
        assert bad["answer"]=="答案：基士"


def test_inverse_question_requires_a_verified_inverse_term(ask):
    query,seen = ask
    vv = ["宏遠的兒子志明來到城門。"]
    for q in ("按《創世記》的家譜，宏遠是志明的誰？", "在這份記載裏，宏遠是志明的甚麼人？",
              "從志明這邊算，宏遠是他的什麼人？"):
        assert query(q,vv)["answer"] == "答案：基士"
    assert not seen["reads"]
    assert "志明是宏遠的兒子" in query("按《創世記》的家譜，志明是宏遠的誰？",vv)["answer"]
    assert "宏遠是小玲的丈夫" in query("按《創世記》的家譜，宏遠是小玲的誰？",["宏遠娶了小玲為妻。"])["answer"]


def test_a_perspective_clause_still_has_a_named_subject(ask):
    query,_ = ask
    lines = ["宏遠的兒子志明來了。"]
    q = "記載中的志明，從宏遠這邊看是他的甚麼人？"
    assert "志明是宏遠的兒子" in query(q,lines)["answer"]
    assert query("記載中的宏遠，從志明這邊看是他的甚麼人？",lines)["answer"] == "答案：基士"
