"""Structured reading through the public query endpoint, including literal evidence and abstention."""
import pytest

from test_graph_stage import _ask, _family, http, served
from utils import generator


@pytest.fixture
def ask(http, monkeypatch):
    client, seen = http
    monkeypatch.setattr("utils.llm.get_llm_client", generator.get_llm_client)
    monkeypatch.setattr("utils.kg.kin_semantic.get_llm_client", generator.get_llm_client)

    def query(q, lines, reading, **flags):
        names = ["宏遠", "志明", "以蘭", "小玲", "家豪", "德安", "文龍", "青山", "志豪"]
        units = lines if isinstance(lines, dict) else {f"gen.1.{i}": s for i, s in enumerate(lines, 1)}
        _family(monkeypatch, names, {"kin_persons": []},
                {k: f"**{k.split('.')[-1]}** {s}" for k, s in units.items()})
        seen["reading"] = reading
        opts = dict(use_kin_extract=True, use_keyword_slot=False, graph_strategies=["kin_card"])
        response = _ask(client, q, **(opts | flags))
        assert response.status_code == 200, response.text
        return response.json()

    return query, seen


def link(v, parent, child):
    return dict(verse=v, parent=parent, child=child)


QUESTION = "家豪往上追溯到宏遠，要走過幾代？請寫出中間的名字。"
TEXT = ["宏遠活到四十歲，生了志明。", "志明活到三十歲，生了家豪。"]
READING = dict(task="distance", first="家豪", second="宏遠",
               links=[link(1, "宏遠", "志明"), link(2, "志明", "家豪")])


def test_extract_two_links_and_walk_backwards_from_the_requested_person(ask):
    query, seen = ask
    row = query(QUESTION, TEXT, READING)
    assert "相隔兩代" in row["answer"]
    assert "家豪 → 志明 → 宏遠" in row["answer"]
    assert "「宏遠活到四十歲，生了志明。」【創世記 1:1】" in row["answer"]
    assert row["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    proof = row["retrieval_stats"]["grounding"]
    assert proof["method"] == "extract" and len(proof["edges"]) == 2
    assert len(seen["reads"]) == 1 and not seen["chats"]


def test_untrusted_output_cannot_replace_the_question_or_a_missing_edge(ask):
    query, _ = ask
    for bad in (dict(READING, first="志明", links=READING["links"][:1]),
                dict(READING, first="宏遠", second="家豪"), dict(READING, task="skip"),
                dict(READING, answer="我另有答案"), dict(READING, links=[]),
                dict(READING, links=[link(True, "宏遠", "志明"), READING["links"][1]]),
                dict(READING, links=[link(2, "宏遠", "志明"), READING["links"][1]]),
                dict(READING, links=[link(1, "宏遠", "家豪")]), dict(READING, links=[link(1, "志明", "宏遠")]),
                dict(READING, links=READING["links"]*2), {}, None, TimeoutError()):
        assert query(QUESTION, TEXT, bad)["answer"] == "答案：基士", bad
    for lines in (TEXT+["德安的兒子是志明。"], TEXT+["家豪的兒子是宏遠。"],
                  { "gen.1.1": TEXT[0], "gen.2.1": TEXT[1] }, ["宏遠從未生了志明。", TEXT[1]]):
        assert query(QUESTION, lines, READING)["answer"] == "答案：基士"
    for q in (QUESTION+"他在哪裏居住？", QUESTION+"他幾歲去世？", QUESTION.replace("往上", "往下")):
        assert query(q, TEXT, READING)["answer"] == "答案：基士"


def test_compose_two_branches_from_a_shared_list_instead_of_guessing_their_kinship(ask):
    query, _ = ask
    q = "照家譜的記載，家豪跟德安兩人論起來算什麼親戚？"
    text = ["家豪的父親志明，德安的父親文龍，都是宏遠的兒子。"]
    reading = dict(task="relation", first="家豪", second="德安", links=[
        link(1, "宏遠", "文龍"), link(1, "宏遠", "志明"), link(1, "文龍", "德安"), link(1, "志明", "家豪")])
    body = query(q, text, reading)
    assert "家豪和德安是堂親" in body["answer"]
    assert "家豪的父親是志明" in body["answer"] and "德安的父親是文龍" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    assert len(body["retrieval_stats"]["grounding"]["edges"]) == 4
    for wrong in (text[0].replace("都是", "都不是"), text[0].replace("志明", "志豪"),
                  text[0].replace("家豪的父親", "家豪的僕人")):
        assert query(q, [wrong], reading)["answer"] == "答案：基士"
    assert query(q+"誰比較年長？", text, reading)["answer"] == "答案：基士"


def test_keep_the_request_bounded_and_inside_the_chosen_book(ask):
    query, seen = ask
    q = "按《創世記》，從家豪回溯到宏遠隔了幾代？"
    lines = {"gen.1.1": TEXT[0], "gen.1.2": TEXT[1]+"\n\n【下一家】",
             "gen.1.3": "明天早晨，我們就前往那城。", "exo.1.1": "志明的兒子是家豪。"}
    result = query(q, lines, READING)
    assert "相隔兩代" in result["answer"]
    assert "下一家" not in result["answer"]
    assert "明天早晨" not in str(seen["reads"]) and "下一家" not in str(seen["reads"])
    assert "志明的兒子是家豪" not in str(seen["reads"])
    count = len(seen["reads"])
    for flags in (dict(use_graph=False), dict(use_kin_extract=False), dict(graph_strategies=[]),
                  dict(semantic_only=True), dict(retrieval_only=True)):
        assert "相隔兩代" not in (query(q, lines, READING, **flags).get("answer") or "")
    assert len(seen["reads"]) == count
    assert query(q, {"gen.1.1": TEXT[0], "exo.1.1": TEXT[1]}, READING)["answer"] == "答案：基士"
    assert len(seen["reads"]) == count


def test_genealogy_and_family_lists_admit_only_names_that_own_the_clause(ask):
    query, _ = ask
    q = "按族譜所列，家豪與宏遠中間有哪一輩？祖孫總共相隔幾代？"
    lines = ["按着家族，宏遠的眾子：屬志明的，有志明族；屬文龍的，有文龍族。",
             "志明的眾子：屬家豪的，有家豪族。"]
    result = query(q, lines, READING)
    assert "相隔兩代" in result["answer"] and "家豪 → 志明 → 宏遠" in result["answer"]
    for wrong in (lines[0].replace("志明族", "文龍族"), lines[0].replace("眾子", "族人"),
                  lines[0].replace("屬志明的", "屬青山的")):
        assert query(q, [wrong, lines[1]], READING)["answer"] == "答案：基士"
    assert query(q, [lines[0], "志明是家豪的父親。"], READING)["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]


def test_two_verified_anchor_edges_can_be_joined_by_a_unique_common_parent(ask):
    query, _ = ask
    q = "按照家譜的說法，家豪和德安兩人到底有怎樣的親戚關係？"
    lines = ["宏遠的兒子是志明、文龍。", "青山生了志豪。", "志明的兒子是家豪。", "文龍的兒子是德安。"]
    anchors = dict(task="relation", first="家豪", second="德安",
                   links=[link(3, "志明", "家豪"), link(4, "文龍", "德安")])
    result = query(q, lines, anchors)
    assert "堂親" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.1", "gen.1.3", "gen.1.4"]
    assert result["retrieval_stats"]["grounding"]["inferred_links"] == 2
    for invalid in (lines+["青山的兒子是文龍。"], ["宏遠的兒子是志明。", *lines[1:]]):
        assert query(q, invalid, anchors)["answer"] == "答案：基士"
    assert query(q, lines, dict(anchors, links=anchors["links"][:1]))["answer"] == "答案：基士"
    assert query(q+"他們在哪一座城出生？", lines, anchors)["answer"] == "答案：基士"


def test_generation_math_uses_the_path_between_the_names_only(ask):
    query, _ = ask
    lines = ["青山生宏遠；宏遠生志明；", "志明生文龍；文龍生家豪。"]
    anchors = dict(READING, links=[link(1, "青山", "宏遠"), link(1, "宏遠", "志明"), link(2, "文龍", "家豪")])
    result = query(QUESTION, lines, anchors)
    assert "相隔三代" in result["answer"]
    assert "家豪 → 文龍 → 志明 → 宏遠" in result["answer"]
    audit = result["retrieval_stats"]["grounding"]
    assert len(audit["edges"]) == 3 and audit["inferred_links"] == 1
    assert "青山" not in result["answer"].split("答案：")[-1]
    q = "從宏遠往下到家豪，中間有哪幾代人？請依次說出來。"
    reading = dict(anchors, first="宏遠", second="家豪")
    answer = query(q, lines, reading)["answer"]
    assert "中間有兩代" in answer and "宏遠 → 志明 → 文龍 → 家豪" in answer
    for bad in (q+"家豪是誰取的名字？", q+"他作了幾年王？", q+"這是哪一族？"):
        assert query(bad, lines, reading)["answer"] == "答案：基士"
    assert query(QUESTION, lines+["文龍生德安。"], dict(anchors, links=[*anchors["links"], link(3, "文龍", "德安")]))["answer"] == "答案：基士"


def test_complete_same_record_beats_an_unrelated_homonym_in_another_family(ask):
    query, _ = ask
    lines = ["志明是青山的兒子；青山是文龍的兒子。", "家豪是志明的兒子；志明是宏遠的兒子。"]
    reading = dict(READING, links=[link(2, "宏遠", "志明"), link(2, "志明", "家豪")])
    result = query(QUESTION, lines, reading)
    assert "相隔兩代" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.2"]
    assert query(QUESTION, lines+["家豪是文龍的兒子；文龍是宏遠的兒子。"], reading)["answer"] == "答案：基士"
    assert query(QUESTION, lines, dict(reading, links=[link(1, "青山", "志明"), link(2, "志明", "家豪")]))["answer"] == "答案：基士"


def test_explicit_roles_and_qualified_names_must_match_the_whole_request(ask):
    query, _ = ask
    lines = ["青山的兒子是宏遠。", "宏遠的兒子是志明。", "家豪是志明的兒子。"]
    q = "照這段家譜推算，宏遠對家豪來說是什麼親屬？"
    reading = dict(task="relation", first="宏遠", second="家豪",
                   links=[link(2, "宏遠", "志明"), link(3, "志明", "家豪")])
    body = query(q, lines, reading)
    assert "宏遠是家豪的祖父" in body["answer"] and "家豪是宏遠的孫子" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    for wrong in (q+"誰為他命名？", q+"他們曾經做過什麼？", q.replace("宏遠對", "宏遠的父親對"),
                  q+"這個家族住在何處？", q+"他們有幾個兄弟？", q+"他們是哪個支派的？"):
        assert query(wrong, lines, reading)["answer"] == "答案：基士"
    assert query(q, lines, dict(reading, task="distance"))["answer"] == "答案：基士"
    assert query(q, ["青山生了宏遠。", *lines[1:]], reading)["answer"] == "答案：基士"


def test_an_ancestor_description_can_confirm_two_steps_but_not_skip_a_generation(ask):
    query, _ = ask
    q = "從家豪往上數幾代會到宏遠？中間經過哪個人？"
    lines = ["族長中，有宏遠的孫子、志明的兒子家豪在場。"]
    two = dict(READING, links=[link(1, "宏遠", "志明"), link(1, "志明", "家豪")])
    r = query(q, lines, two)
    assert "相隔兩代" in r["answer"]
    assert "家豪 → 志明 → 宏遠" in r["answer"]
    for wrong in ("曾孫", "兄弟", "不是孫子", "孫女"):
        assert query(q, [lines[0].replace("孫子", wrong)], two)["answer"] == "答案：基士"
    assert query(q, lines, dict(two, links=[link(1, "宏遠", "家豪")]))["answer"] == "答案：基士"


def test_do_not_spend_a_read_on_an_unconnected_graph_and_keep_verse_numbers_stable(ask):
    query, seen = ask
    lines = ["德安的兒子是青山。", "志明的兒子是家豪。", "宏遠生文龍。"]
    assert query(QUESTION, lines, READING)["answer"] == "答案：基士"
    assert not seen["reads"]
    lines.append("文龍生志明。")
    lines.extend(["以蘭生小玲。"]*8)
    two = dict(READING, links=[link(2, "志明", "家豪"), link(3, "宏遠", "文龍")])
    result = query(QUESTION, lines, two)
    assert "相隔三代" in result["answer"]
    assert result["aux_card"]["evidence"] == ["gen.1.2", "gen.1.3", "gen.1.4"]
    assert len(seen["reads"]) == 1 and "以蘭" not in str(seen["reads"])


def test_proposals_can_introduce_a_literal_bridge_absent_from_the_name_index(ask):
    query, seen = ask
    lines = ["後來，宏遠有一個兒子，名叫明耀。", "明耀生家豪。"]
    proposal = dict(READING, links=[link(1, "宏遠", "明耀"), link(2, "明耀", "家豪")])
    body = query(QUESTION, lines, proposal)
    assert "家豪 → 明耀 → 宏遠" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert len(seen["reads"]) == 1
    for wrong in (["宏遠收留一個孩子，名叫明耀。", lines[1]], [lines[0], "是明耀生家豪嗎？"],
                  [lines[0].replace("明耀", "明耀光"), lines[1]],
                  [lines[0].replace("宏遠", "大宏遠"), lines[1]], [lines[0], "明耀生家豪的哥哥。"]):
        assert query(QUESTION, wrong, proposal)["answer"] == "答案：基士"


def test_direction_and_subquestions_must_remain_supported_by_the_path(ask):
    query, _ = ask
    q = "家豪比宏遠低了幾輩？請從家豪的父親起，列出中間各代。"
    lines = ["宏遠的兒子是志明。", TEXT[1]]
    body = query(q, lines, READING)
    assert "家豪 → 志明 → 宏遠" in body["answer"]
    for wrong in (q.replace("低了", "高了"), q.replace("家豪的父親", "宏遠的父親"),
                  "家豪與宏遠幾代之隔？他們分別是誰的兒子？",
                  "家豪比宏遠低了幾輩？二人住在同一地嗎？"):
        assert query(wrong, lines, READING)["answer"] == "答案：基士"
    inverse = dict(READING, first="宏遠", second="家豪")
    assert query("宏遠是家豪的第幾代後人？", TEXT, inverse)["answer"] == "答案：基士"
    assert query("宏遠比家豪高幾輩？", TEXT, inverse)["answer"].endswith("宏遠 → 志明 → 家豪。")


def test_trace_explains_a_refusal_without_overwriting_the_ordinary_read(ask):
    query, _ = ask
    for answer, reason in [(dict(READING, task="skip"), "abstain"),
                          (dict(READING, links=[link(1, "宏遠", "家豪")]), "unverified"),
                          (TimeoutError(), "unavailable")]:
        body = query(QUESTION, TEXT, answer)
        assert body["answer"] == "答案：基士"
        info = body["retrieval_stats"]["kin_extraction"]
        assert info["status"] == reason and info["called"]
        assert not body["retrieval_stats"].get("grounding")
    success = query(QUESTION, TEXT, READING)["retrieval_stats"]["kin_extraction"]
    assert success["status"] == "verified" and success["links"] == 2
    disabled = query(QUESTION, TEXT, READING, use_kin_extract=False)
    assert not disabled["retrieval_stats"].get("kin_extraction")


def test_unasked_roles_and_extra_tasks_cannot_be_hidden_by_a_valid_distance(ask):
    query, _ = ask
    for q in ("家豪的兒子與宏遠相隔幾代？", "家豪和宏遠相隔幾代？列出家豪的事蹟。",
              "家豪和宏遠相隔幾代，且分別住在哪裡？", "家豪和宏遠相隔幾代？《歷代志上》還記載什麼？",
              "家豪和宏遠相隔幾代？又是什麼親戚？"):
        assert query(q, TEXT, READING)["answer"] == "答案：基士", q


def test_conflicting_unindexed_parent_also_blocks_automatic_completion(ask):
    query, _ = ask
    lines = [TEXT[0], "志明生家豪。", "家豪生小玲。", "明耀生家豪。"]
    q = "小玲比宏遠低幾輩？"
    anchors = dict(READING, first="小玲", links=[link(1, "宏遠", "志明"), link(3, "家豪", "小玲")])
    assert "相隔三代" in query(q, lines[:3], anchors)["answer"]
    assert query(q, lines, anchors)["answer"] == "答案：基士"
