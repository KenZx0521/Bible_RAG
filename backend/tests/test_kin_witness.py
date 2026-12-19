"""End-to-end kinship proofs using invented families, through the query endpoint."""
from dataclasses import replace
import json

import pytest

from serving import context
from test_graph_stage import _ask, _family, http, served
from test_regnal_card import _layer_doc
from utils.regnal.layer import parse_layer


@pytest.fixture
def ask_witness(http, monkeypatch):
    client, seen = http

    def ask(question, verses, *, royal=None, **options):
        names = ["志明", "子昂", "以蘭", "小玲", "宏遠", "德安", "亞哈", "暗利", "亞哈謝", "約蘭"]
        _family(monkeypatch, names, {"kin_persons": []}, {
            f"gen.1.{i}": f"**{i}** {text}" for i, text in enumerate(verses, 1)})
        if royal is not None:
            context.install(replace(context.active(), regnal=royal), context.handshake())
        flags = dict(use_kin_witness=True, graph_strategies=["kin_card"], use_keyword_slot=False)
        res = _ask(client, question, **(flags | options))
        assert res.status_code == 200, res.text
        return res.json()

    return ask, seen


def test_rank_uses_written_ordinals_not_the_order_of_mentions(ask_witness):
    ask, seen = ask_witness
    body = ask("宏遠家裏，志明是子昂的哥哥還是弟弟？", ["宏遠的長子是子昂，次子以蘭，三子是志明。"])
    assert "志明是子昂的弟弟" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    assert not seen["chats"]


@pytest.mark.parametrize("question,verses", [
    ("志明是子昂的哥哥還是弟弟？", ["宏遠的兒子是志明、子昂。"]),
    ("志明是子昂的哥哥還是弟弟？", ["宏遠的長子志明，次子子昂。", "以蘭的長子子昂，次子志明。"]),
    ("志明是子昂的哥哥還是弟弟？", ["宏遠的長子志明，次子子昂。", "以蘭的長子志明，次子子昂。"]),
    ("德安家裏，志明是子昂的哥哥還是弟弟？", ["宏遠的長子志明，次子子昂。"]),
    ("志明是子昂的哥哥還是弟弟？", ["宏遠的長子志明，長子子昂。"]),
    ("志明是子昂的哥哥還是弟弟？他住在哪裏？", ["宏遠的長子志明，次子子昂。"]),
])
def test_unproved_rank_or_conflicting_households_fall_back(ask_witness, question, verses):
    ask, seen = ask_witness
    assert ask(question, verses)["answer"] == "答案：基士"


def test_affinity_uses_both_named_branches_and_the_speakers_perspective(ask_witness):
    ask, _ = ask_witness
    text = "志明的妻是子昂的妹子。"
    assert "志明是子昂的妹夫" in ask("子昂該怎麼稱呼志明？", [text])["answer"]
    assert "子昂是志明妻子的哥哥" in ask("從志明這邊看，子昂是妻子的哥哥還是弟弟？", [text])["answer"]
    assert "子昂是志明的女婿" in ask("子昂成了志明的哪一位姻親？", ["志明將女兒給了子昂為妻。"])["answer"]


def _royal(edge="son"):
    doc = _layer_doc()
    doc["nodes"][2]["fields"]["father"] = ["亞哈", "gen.1.1", "succ"]
    doc["nodes"][1]["fields"].update(mother=["小玲", "gen.1.3", "ki"],
                                     mother_desc=["宏遠的女兒", "gen.1.3", "ki"])
    doc["edges"][1][2] = edge
    return parse_layer(json.dumps(doc).encode())


def test_grandmother_is_the_fathers_mother_and_every_link_is_cited(ask_witness):
    ask, seen = ask_witness
    body = ask("以色列王亞哈謝的祖母是誰？是誰的女兒？",
               ["亞哈的兒子亞哈謝接續他作王。", "暗利的兒子亞哈登基。", "他母親名叫小玲，是宏遠的女兒。"],
               royal=_royal(), use_regnal_card=True)
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    assert "祖母是小玲" in body["answer"] and "宏遠的女兒" in body["answer"]
    assert not seen["chats"]


@pytest.mark.parametrize("edge,enabled,king,desc", [
    ("other", True, "亞哈", "宏遠"), ("son", False, "亞哈", "宏遠"),
    ("son", True, "約蘭", "宏遠"), ("son", True, "亞哈", "德安"),
])
def test_royal_proof_needs_permission_kinship_referent_and_detail(ask_witness, edge, enabled, king, desc):
    ask, _ = ask_witness
    body = ask("以色列王亞哈謝的祖母是誰？是誰的女兒？",
               ["亞哈的兒子亞哈謝接續他作王。", f"暗利的兒子{king}登基。", f"他母親名叫小玲，是{desc}的女兒。"],
               royal=_royal(edge), use_regnal_card=enabled)
    assert body["answer"] == "答案：基士"


def test_described_actor_must_perform_the_action(ask_witness):
    ask, seen = ask_witness
    body = ask("拿著銅錘修補城牆的那位，他叫甚麼名字？他跟宏遠有甚麼關係？",
               ["宏遠的兒子志明，他拿著銅錘修補城牆。"])
    assert "志明是宏遠的兒子" in body["answer"]
    assert not seen["chats"]
    other = ask("拿著銅錘修補城牆的那位，他叫甚麼名字？他跟宏遠有甚麼關係？",
                ["宏遠的兒子志明看見德安拿著銅錘修補城牆。"])
    assert other["answer"] == "答案：基士"


def test_continuation_requires_a_contiguous_record_and_unambiguous_subject(ask_witness):
    ask, _ = ask_witness
    q = "《創世記》說有一家人騎了十二匹白馬。那位士師是誰？他是宏遠的甚麼人？"
    first = "宏遠的兒子志明作以色列的士師。"
    second = "他有四個兒子，騎着十二匹白馬。志明作以色列的士師三年。"
    body = ask(q, [first, second])
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert "志明是宏遠的兒子" in body["answer"]
    for vv in [[first, "眾人散去。", second], [first, second.replace("志明", "以蘭")],
               [first, second.replace("十二", "二十")], [first, second.replace("他有", "德安有")]]:
        assert ask(q, vv)["answer"] == "答案：基士"
    assert ask(q.replace("創世記", "民數記"), [first, second])["answer"] == "答案：基士"


def test_birth_register_keeps_mothers_separate_and_cites_the_continuation(ask_witness):
    ask, _ = ask_witness
    vv = ["他與妻小玲同房，生了子昂、以蘭、", "志明。他這些兒子都是族長。", "他的妻以蘭給他生的兒子有德安、宏遠。"]
    a = ask("志明和子昂有甚麼親屬關係？", vv)
    assert "志明和子昂是同母兄弟" in a["answer"]
    assert a["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    b = ask("子昂和德安是甚麼親屬關係？他們的生母各是誰？", vv)
    assert "同父異母" in b["answer"] and "子昂的生母是小玲" in b["answer"] and "德安的生母是以蘭" in b["answer"]
    assert ask("志明和子昂有甚麼親屬關係？", vv[:1])["answer"] == "答案：基士"


def test_mothers_sister_needs_both_the_relationship_and_birth(ask_witness):
    ask, _ = ask_witness
    q = "小玲跟志明的生母是甚麼關係？志明應該怎麼稱呼小玲？"
    vv = ["小玲的妹子給德安生了一個兒子，名叫志明。"]
    assert "小玲是志明生母的姊姊" in ask(q, vv)["answer"]
    assert "姨母" in ask(q, vv)["answer"]
    assert ask(q, ["小玲的妹子給德安生了一個兒子，名叫宏遠。志明來了。"])["answer"] == "答案：基士"


def test_grandparent_direction_needs_the_qualified_person_and_the_daughter(ask_witness):
    ask, _ = ask_witness
    q = "宏遠的兒子志明，對子昂來說是爺爺還是外公？"
    vv = ["宏遠的兒子是志明。", "志明將女兒給了僕人德安為妻，給他生了子昂。"]
    body = ask(q, vv)
    assert "志明是子昂的外祖父" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert ask(q, [vv[1]])["answer"] == "答案：基士"
    assert ask(q.replace("宏遠", "亞哈"), vv)["answer"] == "答案：基士"
    assert ask(q, [vv[0], vv[1].replace("女兒", "妹子")])["answer"] == "答案：基士"


def test_different_phrasings_use_the_same_explicit_role_and_direction(ask_witness):
    ask, _ = ask_witness
    vv = ["志明娶了小玲為妻。"]
    for q in ("小玲與志明是甚麼關係？", "志明的妻子叫甚麼名字？", "小玲是誰的妻子？",
              "《創世記》中，小玲是志明的甚麼人？", "志明該怎麼稱呼小玲？"):
        assert "小玲是志明的妻子" in ask(q, vv)["answer"], q
    assert "志明是小玲的丈夫" in ask("志明是小玲的誰？", vv)["answer"]
    for q in ("志明的妻子叫甚麼？她的父親是誰？", "《民數記》中，小玲是志明的誰？",
              "志明的母親是誰？", "小玲的丈夫是哪裏人？"):
        assert ask(q, vv)["answer"] == "答案：基士"
    assert ask("小玲的丈夫是誰？", vv + ["德安娶了小玲為妻。"])["answer"] == "答案：基士"
    assert ask("子昂的父親是誰？", ["小玲的兒子子昂來了。"])["answer"] == "答案：基士"


@pytest.mark.parametrize("actor", ["他的弟弟", "他沒有", "他並不", "他請別人", "他命令僕人", "眾人", "他看見有人"])
def test_no_event_inference_from_quoted_negated_or_other_actions(ask_witness, actor):
    ask, _ = ask_witness
    q = "拿著銅錘修補城牆的那位，他叫甚麼名字？他跟宏遠有甚麼關係？"
    assert ask(q, [f"宏遠的兒子志明，{actor}拿著銅錘修補城牆。"])["answer"] == "答案：基士"


def test_named_object_of_service_does_not_become_the_actor(ask_witness):
    ask, _ = ask_witness
    q = "有位寡婦在聖殿晝夜事奉德安。她叫甚麼，是宏遠的誰？"
    vv = ["有一人名叫小玲，是宏遠的女兒，早已寡居了，", "現在她在聖殿晝夜事奉德安。"]
    assert "小玲是宏遠的女兒" in ask(q, vv)["answer"]
    assert ask(q, [vv[0], "現在志明在聖殿晝夜事奉德安。"])["answer"] == "答案：基士"


def test_two_events_need_the_same_owner_explicit_ranks_and_matching_action(ask_witness):
    ask, _ = ask_witness
    q = "志明建造會幕時，拆帳時失去的那個人，是子昂的甚麼親屬？"
    vv = ["志明建造會幕；拆帳的時候，喪了長子德安；搬運的時候，喪了幼子子昂。"]
    assert "德安是子昂的哥哥" in ask(q, vv)["answer"]
    for bad in ("小玲建造會幕", "志明修補城牆", "志明沒有建造會幕"):
        assert ask(q, [vv[0].replace("志明建造會幕", bad)])["answer"] == "答案：基士"
    assert ask(q, [vv[0].replace("長子", "兒子")])["answer"] == "答案：基士"
    assert ask(q.replace("拆帳", "搭帳"), vv)["answer"] == "答案：基士"


@pytest.mark.parametrize("options", [
    {"use_kin_witness": False}, {"use_graph": False}, {"graph_strategies": []},
    {"graph_strategies": ["graph_walk"]}, {"semantic_only": True}, {"retrieval_only": True},
])
def test_witness_permissions_and_retrieval_only(ask_witness, options):
    ask, _ = ask_witness
    body = ask("志明是子昂的哥哥還是弟弟？", ["宏遠的長子志明，次子子昂。"], **options)
    assert not body["retrieval_stats"].get("grounding")
    assert "志明是子昂的哥哥" not in (body.get("answer") or "")


def test_two_actors_with_matching_event_are_ambiguous(ask_witness):
    ask, _ = ask_witness
    q = "拿著銅錘修補城牆的那位，他叫甚麼名字？他跟宏遠有甚麼關係？"
    vv = [f"宏遠的兒子{x}，他拿著銅錘修補城牆。" for x in ("子昂", "志明")]
    assert ask(q, vv)["answer"] == "答案：基士"
