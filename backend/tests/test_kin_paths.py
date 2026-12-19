"""Public answer, evidence and abstention behavior for passage-local kinship graphs."""
import pytest

from test_graph_stage import _ask, _family, http, served
from utils import generator


@pytest.fixture
def ask(http, monkeypatch):
    client, seen = http
    monkeypatch.setattr("utils.kg.kin_semantic.get_llm_client", generator.get_llm_client)

    def query(question, lines, choice=0, **kwargs):
        names = ["宏遠", "志明", "子昂", "以蘭", "小玲", "德安", "家豪", "青山", "文龍"]
        units = lines if isinstance(lines, dict) else {f"gen.1.{i}": s for i, s in enumerate(lines, 1)}
        _family(monkeypatch, names, {"kin_persons": []},
                {k: f"**{k.split('.')[-1]}** {s}" for k, s in units.items()})
        seen["reading"] = {"candidate": choice}
        flags = dict(use_kin_paths=True, graph_strategies=["kin_card"], use_keyword_slot=False)
        res = _ask(client, question, **(flags | kwargs))
        assert res.status_code == 200, res.text
        return res.json()

    return query, seen


def test_count_generations_in_both_directions_with_only_the_required_verses(ask):
    query, seen = ask
    lines = ["宏遠的兒子是志明；志明的兒子是子昂；", "子昂的兒子是德安；", "家豪是德安的兒子。",
             "小玲是青山的女兒。"]
    for q in ("家豪往上數幾代到志明？誰是誰的曾祖父？", "志明與家豪之間隔了幾代？請列出中間的人。"):
        body = query(q, lines)
        assert "志明是家豪的曾祖父" in body["answer"]
        assert "相隔三代" in body["answer"]
        assert "志明 → 子昂 → 德安 → 家豪" in body["answer"]
        assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
        audit = body["retrieval_stats"]["grounding"]
        assert audit["method"] == "paths"
        assert {u for edge in audit["edges"] for u in edge["units"]} == set(body["aux_card"]["evidence"])
    assert not seen["chats"]


def test_decline_partial_answers_and_unresolved_people(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明。", "志明的兒子是子昂。", "子昂的兒子是德安。"]
    question = "志明與德安相隔幾代？"
    for q in (question + "他們都住在哪座城？", question + "哪位後來作王？",
              "志明的母親和德安差幾代？", "《出埃及記》志明和德安相隔幾代？",
              "在青山這一支的家譜裏，志明與德安相隔幾代？"):
        assert query(q, lines)["answer"] == "答案：基士", q
    for extra in (["家豪的兒子是德安。"], ["家豪的兒子是志明。"], ["德安的兒子是志明。"]):
        assert query(question, lines + extra)["answer"] == "答案：基士"
    for flags in (dict(use_graph=False), dict(graph_strategies=[]), dict(use_kin_paths=False)):
        assert query(question, lines, **flags)["answer"] == "答案：基士"
    for key in ("gen.2.1", "gen.1.9"):
        assert query(question, {"gen.1.1": lines[0]+lines[1], key: lines[2]})["answer"] == "答案：基士"


def test_collateral_kin_from_two_branches_requires_proof_of_both_parent_roles(ask):
    query, _ = ask
    question = "《創世記》提到的德安和家豪是堂親還是表親？他們的父親各是誰？"
    lines = ["宏遠的兒子是志明、子昂、文龍。", "志明生德安。子昂生家豪。"]
    body = query(question, lines)
    assert "德安的父親是志明" in body["answer"] and "家豪的父親是子昂" in body["answer"]
    assert "堂親" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    other = ["宏遠的女兒是以蘭。宏遠的兒子是子昂。", "以蘭生了德安。子昂生家豪。"]
    assert "表親" in query("家豪和德安是堂親還是表親？", other)["answer"]
    for bad in (other, lines[1:], ["宏遠的兒子是志明、文龍。", lines[1]], lines + ["文龍生家豪。"]):
        assert query(question, bad)["answer"] == "答案：基士"


def test_only_join_a_qualifying_branch_when_the_name_is_connected(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明；志明的兒子是子昂；子昂的兒子是德安；",
             "德安的兒子是家豪；家豪的兒子是文龍。"]
    q = "在文龍這一支的家譜裏，家豪得往上數幾代才到志明？誰是誰的曾祖父？"
    body = query(q, lines)
    assert "志明是家豪的曾祖父" in body["answer"]
    assert query(q.replace("文龍", "青山"), lines+["青山的兒子是小玲。"])["answer"] == "答案：基士"
    q = "從志明往下數到文龍，每傳一次算一代。文龍是他的第幾代後人？請按順序列出中間的人。"
    assert "相隔四代" in query(q, lines)["answer"]


def test_chapter_and_role_boundaries_for_an_uncle(ask, monkeypatch):
    from routers import query as router
    from utils.verse_parser import VerseRef
    from test_graph_stage import _forced, passage

    client, seen = ask
    # The chapter comes from the request parser, never from the top result.
    monkeypatch.setattr(router, "classify_intent", lambda question: dict(type="verse_lookup",
                        verse_refs=[VerseRef("gen","創世記",1)], rejected_refs=[]))
    original = _forced

    def force_chapter(patch, route, rows):
        original(patch, "R2", rows)

    monkeypatch.setattr("test_graph_stage._forced", force_chapter)
    q = "《創世記》第一章中，子昂與家豪有什麼親屬關係？"
    lines = {"gen.1.1": "宏遠的兒子是志明和子昂。", "gen.1.2": "志明的兒子是家豪。",
             "gen.2.1": "以蘭的兒子是子昂和家豪。"}
    body = client(q, lines, use_graph=True)
    assert "子昂是家豪的伯父或叔父" in body["answer"]
    assert "家豪是子昂的姪子" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert client(q, lines, use_graph=False)["answer"] == "答案：基士"
    assert client(q.replace("有什麼親屬關係", "誰是哥哥"), lines, use_graph=True)["answer"] == "答案：基士"


def test_described_person_needs_an_event_and_each_generation_verified(ask):
    query, seen = ask
    lines = ["青山的兒子是宏遠；宏遠的兒子是志明；", "志明的兒子是子昂。這子昂作全城的首領，被家豪擄去。"]
    q = "家豪擄走的全城首領叫甚麼名字？他的父親和祖父分別是誰？"
    result = query(q, lines, choice=1)
    assert "子昂的父親是志明" in result["answer"] and "祖父是宏遠" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert not seen["chats"]
    assert query(q, lines, choice=0)["answer"] == "答案：基士"
    for bad in (q.replace("家豪", "以蘭"), q + "他後來住在哪裏？", q.replace("父親", "母親")):
        assert query(bad, lines, choice=1)["answer"] == "答案：基士"
    for bad in (lines[1:], [lines[0], lines[1].replace("這子昂", "這小玲")],
                [lines[0], lines[1].replace("被", "沒有被")]):
        assert query(q, bad, choice=1)["answer"] == "答案：基士"


def test_marriage_extends_a_blood_path_in_the_verified_direction(ask):
    query, _ = ask
    q = "小玲從宏遠這邊算是他的什麼人？"
    lines = ["宏遠的兒子是志明、家豪。", "志明娶子昂的女兒小玲為妻。"]
    result = query(q, lines)
    assert "小玲是宏遠的兒媳" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.1","gen.1.2"]
    assert query(q, [lines[0], "德安娶小玲為妻。"])["answer"] == "答案：基士"
    assert query(q, [lines[0], "小玲是志明的女兒。"])["answer"] == "答案：基士"
    assert query("宏遠是小玲的誰？", lines)["answer"] == "答案：基士"


def test_a_plural_target_needs_both_nephews_in_one_branch(ask):
    query, _ = ask
    question = "德安、家豪這兩人是志明的誰？"
    first = "志明的兄弟名叫子昂。"
    last = "子昂的兒子是德安和家豪。"
    result = query(question, [first, last])
    assert "德安和家豪都是志明的姪子" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    for bad in ("子昂的兒子是德安。", "青山的兒子是德安和家豪。", "子昂的兒子是德安和家豪的哥哥。"):
        assert query(question, [first, bad])["answer"] == "答案：基士"
    assert query("德安是志明的誰？", [first, last])["answer"].endswith("德安是志明的姪子。")


def test_unrelated_names_and_reversed_requests_do_not_inherit_a_path(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明、子昂。", "志明的兒子是家豪。"]
    for q in ("子昂的父親與家豪是什麼關係？", "家豪的父親與子昂是什麼關係？",
              "子昂與家豪是什麼關係？子昂的父親是誰？"):
        assert query(q, lines)["answer"] == "答案：基士", q
    question = "家豪和宏遠相隔幾代？"
    assert query(question, [lines[0], "德安的兒子是文龍。", lines[1]])["answer"] == "答案：基士"
    assert query(question, [lines[0], lines[1], "家豪的兒子是宏遠。"])["answer"] == "答案：基士"
    assert query("家豪和志明是堂親還是表親？", lines)["answer"] == "答案：基士"
    assert query("志明和子昂是什麼關係？家豪又是誰？", lines)["answer"] == "答案：基士"


def test_a_maternal_path_is_not_a_paternal_path_and_the_intermediate_is_named(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明。", "志明的女兒是以蘭。", "以蘭的女兒是小玲。"]
    for q in ("志明跟小玲究竟是甚麼關係？", "小玲要怎麼稱呼志明？", "志明是小玲的誰？"):
        body = query(q, lines)
        assert "志明是小玲的外祖父" in body["answer"]
        assert "小玲是志明的外孫女" in body["answer"]
        assert "志明 → 以蘭 → 小玲" in body["answer"]
    assert query("志明是小玲的祖父嗎？", lines)["answer"] == "答案：基士"
    assert query("志明是小玲的誰？", lines[1:])["answer"] == "答案：基士"
    assert query("志明跟小玲是什麼關係？", lines+["德安的女兒是以蘭。"])["answer"] == "答案：基士"


def test_follow_requested_number_of_links_without_being_given_the_other_name(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明。志明的兒子是子昂。", "子昂的女兒是以蘭。", "以蘭的兒子是德安。"]
    for q in ("德安的外祖父是誰？", "誰是德安的外公？"):
        result = query(q, lines)
        assert "子昂是德安的外祖父" in result["answer"]
        assert result["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    for q in ("德安的祖父是誰？", "德安的外祖母是誰？", "德安的外祖父是誰？他是哪裏人？"):
        assert query(q, lines)["answer"] == "答案：基士"
    assert "志明是以蘭的祖父" in query("以蘭的爺爺叫甚麼名字？", lines)["answer"]
    assert query("以蘭的爺爺是誰？", lines + ["青山的兒子是子昂。"])["answer"] == "答案：基士"


def test_one_name_lookup_cannot_choose_the_only_complete_record_of_two_people(ask):
    query, _ = ask
    records = {"gen.1.1":"宏遠的兒子是志明。志明的兒子是子昂。子昂的女兒是小玲。",
               "gen.2.1":"青山的女兒是小玲。"}
    assert query("小玲的祖父是誰？", records)["answer"] == "答案：基士"
    assert query("小玲的父親叫什麼名字？", records)["answer"] == "答案：基士"
    assert query("子昂是小玲的誰？", {"gen.1.1": "子昂的女兒是小玲。"})["answer"] == "答案：基士"


def test_repeated_intermediate_occurrences_have_distinct_positions_in_a_record(ask):
    query, _ = ask
    lines = ["宏遠的兒子是志明；志明的兒子是子昂；子昂的兒子是志明；", "志明的兒子是德安。"]
    q = "從宏遠往下數到德安，要傳幾代？請按順序說出中間每一代的名字。"
    result = query(q, lines)
    assert "相隔四代" in result["answer"]
    assert "宏遠 → 志明 → 子昂 → 志明 → 德安" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.1","gen.1.2"]
    assert len(result["retrieval_stats"]["grounding"]["edges"]) == 4
    assert query("從志明往下到德安有幾代？", lines)["answer"] == "答案：基士"
    assert query(q, [lines[0], "子昂的兒子是德安。"])["answer"] == "答案：基士"


def test_a_single_character_bridge_needs_a_full_kinship_clause(ask):
    query, _ = ask
    q = "沿着《創世記》的家譜，從德安往上數到宏遠要走幾代？請由近到遠列出兩人之間的人。"
    lines = ["德安是安的兒子；安是子昂的兒子；", "子昂是志明的兒子；志明是宏遠的兒子。"]
    result = query(q, lines)
    assert "相隔四代" in result["answer"]
    assert "德安 → 安 → 子昂 → 志明 → 宏遠" in result["answer"]
    for wrong in ("他","我","王","誰","父","某","神","主","他們"):
        assert query(q,[lines[0].replace("是安","是"+wrong).replace("；安","；"+wrong),lines[1]])["answer"] == "答案：基士"
    assert query(q.replace("往上", "往下"), lines)["answer"] == "答案：基士"
    assert query(q + "哪一位作過王？", lines)["answer"] == "答案：基士"


def test_order_a_birth_register_from_the_requested_end_and_require_each_link(ask):
    query, _ = ask
    lines = ["宏遠生志明；志明生子昂；", "子昂生德安；德安生家豪。"]
    q = "家豪是宏遠的第幾代後人？請從宏遠的兒子起，逐一列出中間各代。"
    body = query(q, lines)
    assert "相隔四代" in body["answer"] and "宏遠 → 志明 → 子昂 → 德安 → 家豪" in body["answer"]
    assert "志明" in body["answer"].split("答案：")[-1]
    for bad in (q.replace("宏遠的兒子", "德安的兒子"), q.replace("後人", "後人，都是兒子嗎"),
                "宏遠是家豪的第幾代後人？請列出中間各代。"):
        assert query(bad, lines)["answer"] == "答案：基士"
    assert query(q, [lines[0].replace("；志明", "；德安"), lines[1]])["answer"] == "答案：基士"
    assert query(q, lines + ["宏遠生青山；青山生家豪。"])["answer"] == "答案：基士"


def test_section_titles_are_not_part_of_a_verse_quote(ask):
    query, _ = ask
    lines = ["志明的兒子是子昂；子昂的兒子是家豪。\n\n【另一支的子孫】", "以蘭的兒子是青山。"]
    body = query("志明和家豪相隔幾代？", lines)
    assert "「志明的兒子是子昂；子昂的兒子是家豪。」【創世記 1:1】" in body["answer"]
    assert "另一支的子孫" not in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1"]


def test_listing_separator_has_no_effect_on_a_generation_count(ask):
    query, _ = ask
    lines = ["宏遠是安的兒子；安是德安的兒子。"]
    for conjunction in ("、", "和", "與", "跟"):
        body = query(f"宏遠{conjunction}德安相隔幾代？", lines)
        assert "相隔兩代" in body["answer"] and "宏遠 → 安 → 德安" in body["answer"]
    assert query("宏遠和德安相隔幾代？青山是誰？", lines)["answer"] == "答案：基士"
