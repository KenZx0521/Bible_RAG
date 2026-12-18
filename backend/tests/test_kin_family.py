"""R3 kinship calculation through /query, using named people and descriptions."""

import pytest

from test_graph_stage import _ask, _family, http, served
from test_kin_card import _edge, _person


def _serve(monkeypatch, names, edges, verses, *, people=None, extra_names=()):
    nodes = [[f"e{i:06d}", name] for i, name in enumerate(names, 1)]
    if people is None:
        people = [_person(pid, label, units=tuple(verses)) for pid, label in nodes]
    path = dict(nodes=nodes, edges=edges, hops=len(edges))
    return _family(monkeypatch, [*names, *extra_names], {
        "kin_persons": people, "kin_path": [path],
    }, verses)


def _answer(client, question):
    return _ask(client, question, use_r3_evidence=True, graph_strategies=["kin_card"]).json()


def test_unproved_sibling_seniority_reminds_the_reader_not_to_infer_age_from_order(http, monkeypatch):
    client, seen = http
    _serve(monkeypatch, ["明德", "子平"], [], {"gen.1.1": "**1** 明德和子平在那裏。"})
    question = "明德和子平，誰是哥哥？為什麼？"
    body = _answer(client, question)
    assert body["retrieval_stats"]["kin_calculation"] is None
    prompt = seen["chats"][-1][0]["content"]
    assert "列名順序" in prompt and "出生順序" in prompt
    _ask(client, question, use_r3_evidence=False, graph_strategies=["kin_card"])
    assert "列名順序" not in seen["chats"][-1][0]["content"]


@pytest.mark.parametrize("problem", ["", "two_families", "daughter", "conflict", "mother", "wrong_chapter"])
def test_cousins_through_common_ancestor_require_two_verified_sons_and_their_sons(http, monkeypatch, problem):
    client, _ = http
    names = ["荷幔", "羅坍", "西珥", "朔巴", "亞勒文"]
    def child(i, p, units, witness):
        return _person(f"e{i:06d}", names[i-1], units=units, conflict=problem == "conflict" and i == 4,
                       parents=[(f"e{p:06d}", names[p-1], "P", [witness])])
    last = "1ch.2.40" if problem == "wrong_chapter" else "1ch.1.40"
    people = [child(1, 2, ["1ch.1.39"], "1ch.1.39"),
              child(2, 3, ["1ch.1.38", "1ch.1.39"], "1ch.1.38"),
              child(4, 3, ["1ch.1.38", last], "1ch.1.38"), child(5, 4, [last], last)]
    if problem == "two_families":
        people.append(dict(people[-1], id="e000006"))
    verses = {"1ch.1.38": "**38** 西珥的兒子是羅坍、朔巴。",
              "1ch.1.39": "**39** 羅坍的兒子是何利、荷幔。",
              last: "**40** 朔巴的兒子是亞勒文、瑪拿轄。"}
    if problem == "daughter":
        verses["1ch.1.38"] = "**38** 西珥的兒子是羅坍。西珥的女兒是朔巴。"
    _serve(monkeypatch, names, [
        _edge("e000002", "PARENT_OF", "e000001", "P", "1ch.1.39"),
        _edge("e000003", "PARENT_OF", "e000002", "P", "1ch.1.38"),
        _edge("e000003", "PARENT_OF", "e000004", "P", "1ch.1.38"),
        _edge("e000004", "PARENT_OF", "e000005", "M" if problem == "mother" else "P", last),
    ], verses, people=people)
    body = _answer(client, "荷幔和亞勒文是甚麼親屬關係？")
    if problem:
        _unverified(body)
    else:
        assert body["answer"].endswith("荷幔和亞勒文是堂兄弟。")
        assert "羅坍和朔巴" in body["answer"]
        calc = body["retrieval_stats"]["kin_calculation"]
        assert calc["hops"] == 4
        assert [e[-1] for e in calc["edges"]] == ["1ch.1.39", "1ch.1.38", "1ch.1.38", "1ch.1.40"]


def test_namesakes_require_a_unique_family_in_the_retrieved_lists(http, monkeypatch):
    client, _ = http
    parent = [("e000002", "希拉", "P", ["1ch.4.7"])]
    people = [_person("e000001", "洗列", units=["1ch.4.7"], parents=parent),
              _person("e000003", "瑣轄", units=["1ch.4.7"], parents=parent),
              _person("e000004", "瑣轄", mentions=200, units=["gen.46.10"],
                      parents=[("e000005", "西緬", "P", ["gen.46.10"])])]
    graph = _serve(monkeypatch, ["洗列", "希拉", "瑣轄"], [
        _edge("e000002", "PARENT_OF", "e000001", "P", "1ch.4.7"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.4.7"),
    ], {"gen.46.10": "**10** 西緬的兒子是耶母利、瑣轄。",
        "1ch.4.7": "**7** 希拉的兒子是洗列、瑣轄、伊提南。"}, people=people, extra_names=["西緬"])
    question = "洗列和瑣轄是甚麼親屬關係？"
    body = _answer(client, question)
    assert body["answer"].endswith("洗列和瑣轄是兄弟。")
    assert "父親" not in body["answer"]
    assert body["aux_card"]["kings"] == ["e000001", "e000003"]
    graph.answers["kin_persons"].append(_person("e000006", "瑣轄", units=["1ch.4.7"], parents=parent))
    _unverified(_answer(client, question))


@pytest.mark.parametrize("question", [
    "雅明跟以蘭之間有什麼親屬關係？", "雅明與以蘭的血緣關係為何？", "雅明和以蘭是什麼關係？",
])
def test_rephrased_relation_requires_the_whole_question(http, monkeypatch, question):
    client, _ = http
    _serve(monkeypatch, ["雅明", "子安", "以蘭"], [
        _edge("e000002", "PARENT_OF", "e000001", "P", "gen.1.1"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "gen.1.1"),
    ], {"gen.1.1": "**1** 子安的兒子是雅明、以蘭。"})
    assert _answer(client, question)["answer"].endswith("雅明和以蘭是兄弟。")
    assert _answer(client, question + "誰比較年長？")["retrieval_stats"]["kin_calculation"] is None


def test_family_list_lookup_is_scoped_to_the_book_parent_and_item_order(http, monkeypatch):
    client, _ = http
    _serve(monkeypatch, ["雅明", "子安", "以蘭"], [], {
        "gen.1.1": "**1** 子安的兒子是雅明、以蘭。安平的兒子是志遠、文安。",
        "exo.1.1": "**1** 子安的兒子是雅明、志遠。"
    }, extra_names=["安平", "志遠", "文安"])
    question = "在創世記記載的子安的兒子名單中，緊接在雅明之後的是誰？他和雅明是什麼關係？"
    body = _answer(client, question)
    assert body["answer"].endswith("緊接在雅明之後的是以蘭，兩人是兄弟。")
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    assert "志遠" in _answer(client, question.replace("創世記", "出埃及記"))["answer"]
    _unverified(_answer(client, question.replace("雅明", "以蘭")))
    _unverified(_answer(client, question.replace("子安", "安平")))


def test_one_parent_does_not_settle_the_other_and_names_cannot_bleed_across_lists(http, monkeypatch):
    client, _ = http
    _serve(monkeypatch, ["雅明", "子安", "以蘭"], [], {
        "gen.1.1": "**1** 子安的兒子是雅明、以蘭。安平的兒子是志遠、文安。"
    }, extra_names=["安平", "志遠", "文安"])
    question = "單憑雅明和以蘭都是子安的兒子，能斷定他們的母親是同一人嗎？"
    body = _answer(client, question)
    assert "不能" in body["answer"] and "同母" in body["answer"]
    assert body["retrieval_stats"]["kin_calculation"]["hops"] == 0
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    _unverified(_answer(client, question.replace("以蘭", "志遠")))
    assert _answer(client, question + "母親叫什麼？")["retrieval_stats"]["kin_calculation"] is None


def test_order_alone_cannot_prove_age(http, monkeypatch):
    client, seen = http
    _serve(monkeypatch, ["亞實基拿", "歌篾", "低法"], [
        _edge("e000002", "PARENT_OF", "e000001", "P", "1ch.1.6"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.1.6"),
    ], {"1ch.1.6": "**6** 歌篾的兒子是亞實基拿、低法、陀迦瑪。"})
    body = _answer(client, "家譜把亞實基拿列在低法之前，光憑這個順序就能確定亞實基拿是哥哥嗎？")
    assert "不能" in body["answer"] and "長幼" in body["answer"]
    assert body["aux_card"]["evidence"] == ["1ch.1.6"]
    assert not seen["chats"] and not seen["reads"]
    trace = next(op for op in body["graph_trace"] if op["op"] == "kin_calculation")
    assert trace["injected"] == "answer" and not trace["edges"]


def test_shared_parent_establishes_siblings_without_assuming_age_or_a_shared_mother(http, monkeypatch):
    client, _ = http
    _serve(monkeypatch, ["革舜", "摩西", "以利以謝"], [
        _edge("e000002", "PARENT_OF", "e000001", "P", "1ch.23.15"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.23.15"),
    ], {"1ch.23.15": "**15** 摩西的兒子是革舜和以利以謝。"})
    body = _answer(client, "革舜和以利以謝是什麼親屬關係？")
    assert body["answer"].endswith("革舜和以利以謝是兄弟。")
    assert not any(w in body["answer"] for w in ("哥哥", "弟弟", "同母"))
    assert body["aux_card"]["evidence"] == ["1ch.23.15"]
    assert body["retrieval_stats"]["kin_calculation"]["hops"] == 2


@pytest.mark.parametrize("question", ["雅明和以蘭是什麼關係？", "雅明是以蘭的甚麼人？"])
def test_explicit_sister_without_assuming_the_other_siblings_sex(http, monkeypatch, question):
    client, _ = http
    graph = _serve(monkeypatch, ["雅明", "以蘭"], [
        _edge("e000002", "SIBLING_OF", "e000001", "-", "gen.1.1"),
    ], {"gen.1.1": "**1** 以蘭的姊姊雅明。"})
    body = _answer(client, question)
    assert body["answer"].endswith("雅明是以蘭的姊姊。")
    assert "姊妹" not in body["answer"]
    graph.answers["kin_path"][0]["nodes"].reverse()
    _unverified(_answer(client, "以蘭是雅明的甚麼人？"))


def test_contradictory_sibling_age_and_unrelated_namesakes_are_not_proof(http, monkeypatch):
    client, _ = http
    _serve(monkeypatch, ["雅明", "以蘭"], [
        _edge("e000002", "SIBLING_OF", "e000001", "-", "gen.1.1", "gen.1.2"),
    ], {"gen.1.1": "**1** 以蘭的妹妹雅明。", "gen.1.2": "**2** 以蘭的姊姊雅明。"})
    _unverified(_answer(client, "雅明和以蘭是甚麼關係？"))
    graph = _brothers(monkeypatch, "摩西的哥哥亞倫。")
    graph.answers["kin_persons"].append(_person("e000009", "約拿單"))
    _unverified(_answer(client, "亞倫和約拿單是甚麼親屬關係？"))
    body = _answer(client, "亞倫和約拿單是甚麼親屬關係？他住哪裡？")
    assert body["retrieval_stats"]["kin_calculation"] is None


def test_collateral_abstains_if_a_second_verse_disagrees_about_the_child(http, monkeypatch):
    client, _ = http
    _serve(monkeypatch, ["亞倫", "摩西", "革舜", "約拿單"], [
        _edge("e000002", "SIBLING_OF", "e000001", "-", "exo.7.1"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.23.15", "gen.1.1"),
        _edge("e000003", "PARENT_OF", "e000004", "P", "jdg.18.30"),
    ], {"exo.7.1": "**1** 摩西的哥哥亞倫。",
        "1ch.23.13": "**13** 暗蘭的兒子是亞倫、摩西。\n**15** 摩西的兒子是革舜和以利以謝。",
        "gen.1.1": "**1** 摩西的女兒是革舜。",
        "jdg.18.30": "**30** 革舜的兒子約拿單。"})
    _unverified(_answer(client, "亞倫和約拿單是甚麼親屬關係？"))


def _unverified(body):
    assert body["retrieval_stats"]["kin_calculation"]["skip_reason"] == "unverified"
    assert not body["aux_card"] or body["aux_card"]["seed_source"] != "calculated"


@pytest.mark.parametrize("clause,term", [
    ("耶末的女兒是雅明、以蘭。", "姊妹"),
    ("耶末的女兒是雅明。安中的女兒是以蘭。", None),
    ("耶末的女兒是雅明和約以蘭。", None),
])
def test_sibling_list_has_to_name_both_children_of_this_parent(http, monkeypatch, clause, term):
    client, _ = http
    _serve(monkeypatch, ["雅明", "耶末", "以蘭"], [
        _edge("e000002", "PARENT_OF", "e000001", "M", "gen.1.1"),
        _edge("e000002", "PARENT_OF", "e000003", "M", "gen.1.1"),
    ], {"gen.1.1": "**1** " + clause}, extra_names=["約以蘭"])
    body = _answer(client, "雅明與以蘭有甚麼血緣關係？")
    if term:
        assert body["answer"].endswith(f"雅明和以蘭是{term}。")
    else:
        _unverified(body)


GENEALOGY = "路加福音所記耶穌的家譜，是經由大衛的哪一個兒子往上接到大衛？這個兒子和所羅門是什麼關係？是不是同一個母親所生？"


def test_genealogy_pins_namesakes_to_the_same_family_and_requires_a_mother_witness(http, monkeypatch):
    client, _ = http
    parent = [("e000002", "大衛", "P", ["1ch.3.5"])]
    people = [_person("e000001", "拿單", units=["1ch.3.5"], parents=parent),
              _person("e000004", "拿單", units=["luk.3.31"], parents=parent),
              _person("e000003", "所羅門", units=["1ch.3.5"], parents=parent)]
    verses = {"luk.3.23": "**23** 耶穌開頭傳道，他是約瑟的兒子；\n**31** 拿單是大衛的兒子；",
              "1ch.3.5": "**5** 大衛在耶路撒冷所生的兒子是示米亞、朔罷、拿單、所羅門。這四人是亞米利的女兒拔‧書亞生的。"}
    edges = [_edge("e000002", "PARENT_OF", "e000001", "P", "1ch.3.5"),
             _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.3.5")]
    for count in ("四", "三"):
        _serve(monkeypatch, ["拿單", "大衛", "所羅門"], edges,
               {u: v.replace("四人", count + "人") for u, v in verses.items()}, people=people,
               extra_names=["耶穌", "拔‧書亞"])
        body = _answer(client, GENEALOGY)
        if count == "四":
            assert "路加福音的家譜經由拿單接到大衛" in body["answer"]
            assert "拔‧書亞" in body["answer"]
            assert body["answer"].endswith("拿單和所羅門是同父同母的兄弟。")
            assert set(body["aux_card"]["evidence"]) == {"luk.3.23", "luk.3.31", "1ch.3.5"}
            _unverified(_answer(client, GENEALOGY.replace("路加福音", "馬太福音")))
        else:
            _unverified(body)


@pytest.mark.parametrize("role,kin,expected", [
    ("P", "兄弟", "堂兄弟"),
    ("M", "兄弟", None),
    ("P", "同族", None),
])
def test_cousins_require_two_paternal_links_and_a_brother_witness(http, monkeypatch, role, kin, expected):
    client, _ = http
    _serve(monkeypatch, ["俄陀聶", "基納斯", "迦勒", "以路"], [
        _edge("e000002", "PARENT_OF", "e000001", role, "jdg.3.9"),
        _edge("e000003", "SIBLING_OF", "e000002", "-", "jdg.3.9"),
        _edge("e000003", "PARENT_OF", "e000004", "P", "1ch.4.15"),
    ], {"jdg.3.9": f"**9** 就是迦勒{kin}基納斯的兒子俄陀聶。",
        "1ch.4.15": "**15** 耶孚尼的兒子是迦勒；迦勒的兒子是以路、以拉、拿安。"})
    body = _answer(client, "俄陀聶和以路在血緣上是甚麼親屬關係？")
    if expected:
        assert body["answer"].endswith("俄陀聶和以路是堂兄弟。")
        assert set(body["aux_card"]["evidence"]) == {"jdg.3.9", "1ch.4.15"}
    else:
        _unverified(body)


def _brothers(monkeypatch, speech):
    return _serve(monkeypatch, ["亞倫", "摩西", "革舜", "約拿單"], [
        _edge("e000002", "SIBLING_OF", "e000001", "-", "exo.7.1"),
        _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.23.15"),
        _edge("e000003", "PARENT_OF", "e000004", "P", "jdg.18.30"),
    ], {"exo.7.1": "**1** " + speech,
        "1ch.23.13": "**13** 暗蘭的兒子是亞倫、摩西。\n**15** 摩西的兒子是革舜和以利以謝。",
        "jdg.18.30": "**30** 摩西的孫子、革舜的兒子約拿單，和他的子孫作祭司。"})


@pytest.mark.parametrize("speech,term", [
    ("耶和華對摩西說：「你的哥哥亞倫是替你說話的。", "伯祖父"),
    ("摩西的弟弟亞倫。", "叔祖父"),
    ("摩西的兄弟亞倫。", "祖父的兄弟，長幼未明"),
    ("耶和華對別人說：「你的哥哥亞倫是替摩西說話的。", None),
])
def test_brothers_age_and_direction_follow_the_verse(http, monkeypatch, speech, term):
    client, _ = http
    _brothers(monkeypatch, speech)
    body = _answer(client, "亞倫和約拿單是甚麼親屬關係？")
    if term:
        assert body["answer"].endswith(f"亞倫是約拿單的{term}。")
    else:
        _unverified(body)


def test_described_priest_must_be_identified_in_the_same_story(http, monkeypatch):
    client, _ = http
    question = ("以法蓮山地的米迦用每年十舍客勒銀子、一套衣服和度日的食物，"
                "請了一個從猶大的伯利恆來的利未少年人作他家的祭司。論親屬關係，亞倫是這個少年人的甚麼人？")
    names = ["亞倫", "摩西", "革舜", "約拿單"]
    edges = [_edge("e000002", "SIBLING_OF", "e000001", "-", "exo.7.1"),
             _edge("e000002", "PARENT_OF", "e000003", "P", "1ch.23.15"),
             _edge("e000003", "PARENT_OF", "e000004", "P", "jdg.18.30")]
    verses = {"exo.7.1": "**1** 耶和華對摩西說：「你的哥哥亞倫是替你說話的。",
              "1ch.23.13": "**13** 暗蘭的兒子是亞倫、摩西。\n**15** 摩西的兒子是革舜和以利以謝。",
              "jdg.17.1": "**1** 以法蓮山地有一個人名叫米迦。\n**7** 猶大的伯利恆有一個少年人，是猶大族的利未人。\n"
                          "**10** 米迦說：「我每年給你十舍客勒銀子，一套衣服和度日的食物。」\n"
                          "**12** 米迦分派這少年的利未人作祭司。",
              "jdg.18.27": "**27** 但人將米迦所做的神像和他的祭司都帶到拉億，",
              "jdg.18.30": "**30** 摩西的孫子、革舜的兒子約拿單，和他的子孫作但支派的祭司，直到那地遭擄掠的日子。"}
    people = [_person("e000001", "亞倫"), _person("e000002", "摩西"),
              _person("e000004", "約拿單", units=["jdg.18.30"]),
              _person("e000005", "約拿單", units=["1sa.20.1"])]
    _serve(monkeypatch, names, edges, verses, people=people, extra_names=["米迦"])
    body = _answer(client, question)
    assert "推定" in body["answer"]
    assert body["answer"].endswith("亞倫是約拿單的伯祖父。")
    assert {"jdg.17.12", "jdg.18.27", "jdg.18.30", "exo.7.1"} <= set(body["aux_card"]["evidence"])
    _unverified(_answer(client, question.replace("十舍", "五舍")))
    _unverified(_answer(client, question.replace("伯利恆", "拉億")))
    del verses["jdg.18.27"]
    _serve(monkeypatch, names, edges, verses, people=people, extra_names=["米迦"])
    _unverified(_answer(client, question))


def test_judge_and_family_qualifiers_must_match_the_verses(http, monkeypatch):
    client, _ = http
    question = "士師俄陀聶，和歷代志上猶大家譜裏的以路，在血緣上是甚麼親屬關係？"
    graph = _serve(monkeypatch, ["俄陀聶", "基納斯", "迦勒", "以路"], [
        _edge("e000002", "PARENT_OF", "e000001", "P", "jdg.3.9"),
        _edge("e000003", "SIBLING_OF", "e000002", "-", "jos.15.17", "jdg.3.9"),
        _edge("e000003", "PARENT_OF", "e000004", "P", "1ch.4.15"),
    ], {"jdg.3.9": "**9** 就是迦勒兄弟基納斯的兒子俄陀聶。\n**10** 他就作了以色列的士師。",
        "jos.15.13": "**13** 分給耶孚尼的兒子迦勒。",
        "jos.15.17": "**17** 迦勒兄弟基納斯的兒子俄陀聶奪取了那城。",
        "1ch.4.1": "**1** 猶大的兒子是法勒斯、希斯崙。",
        "1ch.4.15": "**15** 耶孚尼的兒子是迦勒；迦勒的兒子是以路、以拉。"}, extra_names=["耶孚尼"])
    graph.answers["kin_persons"].append(_person("e000005", "迦勒", units=["1ch.2.18"]))
    body = _answer(client, question)
    assert body["answer"].endswith("俄陀聶和以路是堂兄弟。")
    assert "耶孚尼的兒子迦勒" in body["answer"]
    assert {"1ch.4.1", "jdg.3.10", "jos.15.13"} <= set(body["aux_card"]["evidence"])
    _unverified(_answer(client, question.replace("猶大", "以掃")))
    graph.answers["kin_persons"][-1]["units"].append("jos.15.13")
    _unverified(_answer(client, question))


def test_both_visiting_children_need_the_same_parent_id_and_witness(http, monkeypatch):
    client, _ = http
    question = "葉忒羅到上帝的山見摩西的時候，帶來了兩個孩子。這兩個孩子和祭司以利亞撒是甚麼親屬關係？"
    family = [("e000002", "摩西", "P", ["1ch.23.15"])]
    people = [_person("e000001", "革舜", parents=family),
              _person("e000002", "摩西"), _person("e000003", "亞倫"),
              _person("e000005", "以利以謝", parents=family),
              _person("e000006", "以利以謝"),
              _person("e000004", "以利亞撒", units=["num.3.4"],
                      parents=[("e000003", "亞倫", "P", ["num.26.1"])])]
    edges = [_edge("e000002", "PARENT_OF", "e000001", "P", "1ch.23.15"),
             _edge("e000002", "SIBLING_OF", "e000003", "-", "exo.7.1"),
             _edge("e000003", "PARENT_OF", "e000004", "P", "num.26.1")]
    verses = {"exo.18.2": "**2** 便帶着摩西的妻子西坡拉，\n**3** 又帶着西坡拉的兩個兒子，一個名叫革舜，\n"
                          "**4** 一個名叫以利以謝，\n**5** 摩西的岳父葉忒羅帶着摩西的妻子和兩個兒子來到上帝的山，",
              "num.3.4": "**4** 以利亞撒、以他瑪在他們的父親亞倫面前供祭司的職分。",
              "num.26.1": "**1** 耶和華曉諭摩西和祭司亞倫的兒子以利亞撒說：",
              "exo.7.1": "**1** 耶和華對摩西說：「你的哥哥亞倫是替你說話的。",
              "1ch.23.15": "**15** 摩西的兒子是革舜和以利以謝。"}
    _serve(monkeypatch, ["革舜", "摩西", "亞倫", "以利亞撒"], edges, verses,
           people=people, extra_names=["葉忒羅", "以利以謝", "西坡拉"])
    body = _answer(client, question)
    assert body["answer"].endswith("革舜和以利以謝兩兄弟都是以利亞撒的堂兄弟。")
    assert set(body["aux_card"]["seeds"]) == {"革舜", "以利以謝", "以利亞撒"}
    trace = next(op for op in body["graph_trace"] if op["op"] == "kin_calculation")
    assert trace["hops"] == 3 and len(trace["edges"]) == 4
    assert ["e000002", "PARENT_OF", "e000005", "1ch.23.15"] in trace["edges"]
    _unverified(_answer(client, question.replace("上帝的山", "伯利恆")))
    next(p for p in people if p["id"] == "e000005")["parents"][0][0] = "e000007"
    _unverified(_answer(client, question))
