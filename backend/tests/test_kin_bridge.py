
"""Full query behavior for graph-first verification and gap reading."""
from test_kin_extract import ask, http, served, QUESTION, TEXT


def test_unique_verified_path_skips_the_reader(ask):
    query, seen = ask
    body = query(QUESTION, TEXT, TimeoutError(), use_kin_bridge=True, use_kin_extract=False)
    assert "家豪 → 志明 → 宏遠" in body["answer"]
    assert "相隔兩代" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert body["retrieval_stats"]["grounding"]["method"] == "direct"
    assert not seen["reads"] and not seen["chats"]



def test_direct_proof_must_answer_all_parts_and_keep_unknown_roles_unknown(ask):
    query, _ = ask
    for q in ("家豪和宏遠相隔幾代？請同時列出兩人的母親。",
              "家豪和宏遠相隔幾代？中間那人活到多大？",
              "家豪和宏遠相隔幾代，又有多少兄弟？",
              "家豪和宏遠相隔幾代，最後去了什麼地方？"):
        assert query(q, TEXT, None, use_kin_bridge=True)["answer"] == "答案：基士", q


def test_reader_can_supply_a_missing_link_in_a_narrative_with_a_literal_witness(ask):
    query, seen = ask
    lines = ["宏遠的兒子是志明。", "後來，志明的兒子家豪接續他作王。"]
    repair = {"links": [{"verse": 2, "parent": "志明", "child": "家豪"}]}
    body = query(QUESTION, lines, repair, use_kin_bridge=True)
    assert "家豪 → 志明 → 宏遠" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert "「後來，志明的兒子家豪接續他作王。」【創世記 1:2】" in body["answer"]
    stats = body["retrieval_stats"]
    assert stats["grounding"]["method"] == "bridge" and stats["kin_extraction"]["called"]
    assert {e["target"] for e in stats["grounding"]["edges"] if e["extracted"]} == {"家豪"}
    assert len(seen["reads"]) == 1 and not seen["chats"]


def test_false_attachment_or_conflicting_parent_outside_model_selection_cannot_pass(ask):
    query, _ = ask
    lines = [TEXT[0], "後來，志明的兒子家豪接續他作王。"]
    proposal = {"links": [{"verse": 2, "parent": "志明", "child": "家豪"}]}
    for bad in (TimeoutError(), {}, {"links": []}, dict(proposal, note="yes"),
                {"links": [{"verse": 1, "parent": "志明", "child": "家豪"}]},
                {"links": [{"verse": 2, "parent": "家豪", "child": "志明"}]}):
        assert query(QUESTION, lines, bad, use_kin_bridge=True)["answer"] == "答案：基士"
    for text in (lines + ["後來，文龍的兒子家豪離開了。"],
                 [lines[0], "據說，志明的兒子家豪或許只是傳聞。"],
                 [lines[0], "後來，志明的孫子家豪的兄弟文龍接續他作王。"],
                 [lines[0], "後來，志明的兒子家豪嗎？"]):
        assert query(QUESTION, text, proposal, use_kin_bridge=True)["answer"] == "答案：基士", text
    for flags in ({"use_graph": False}, {"graph_strategies": []}, {"retrieval_only": True}):
        body = query(QUESTION, lines, proposal, use_kin_bridge=True, **flags)
        assert not body["retrieval_stats"].get("kin_extraction")


def test_continued_census_requires_every_verse_back_to_the_named_owner(ask):
    query, _ = ask
    q = "按這裏的家譜，從家豪往上數幾代才到宏遠？"
    lines = ["宏遠的眾子：屬文龍的，有文龍族；", "屬德安的，有德安族；",
             "屬志明的，有志明族。", "志明的兒子是家豪。"]
    repair = {"links": [{"verse": 3, "parent": "宏遠", "child": "志明"}]}
    body = query(q, lines, repair, use_kin_bridge=True)
    assert "家豪 → 志明 → 宏遠" in body["answer"]
    assert body["aux_card"]["evidence"] == [f"gen.1.{n}" for n in range(1,5)]
    for invalid in (["宏遠的眾子：屬文龍的，有文龍族。", *lines[1:]],
                    [lines[0], "青山的眾子：屬德安的，有德安族；", *lines[2:]],
                    {f"gen.1.{n}": s for n, s in zip((1,3,4,5),lines)}):
        assert query(q, invalid, repair, use_kin_bridge=True)["answer"] == "答案：基士"


def test_continuous_identity_can_disambiguate_intermediate_names_only(ask):
    query, _ = ask
    lines = ["家豪是志明的兒子；志明是宏遠的兒子。", "有文龍的兒子志明在場。"]
    body = query(QUESTION, lines, None, use_kin_bridge=True)
    assert "相隔兩代" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    lines.append("又有文龍的兒子家豪在場。")
    assert query(QUESTION, lines, None, use_kin_bridge=True)["answer"] == "答案：基士"


def test_repeated_literal_in_adjacent_birth_records_preserves_an_unindexed_name(ask):
    query, seen = ask
    lines = ["宏遠生明耀；", "明耀生家豪。"]
    body = query(QUESTION, lines, None, use_kin_bridge=True)
    assert "家豪 → 明耀 → 宏遠" in body["answer"]
    assert body["retrieval_stats"]["grounding"]["method"] == "direct"
    assert not seen["reads"]
    for wrong in (["宏遠生明耀；", "明耀的哥哥生家豪。"],
                  ["宏遠生其子；", "其子生家豪。"],
                  ["宏遠生明耀；", "德安生明耀；", "明耀生家豪。"]):
        assert query(QUESTION, wrong, None, use_kin_bridge=True)["answer"] == "答案：基士"


def test_parallel_families_join_at_a_common_ancestor_and_not_a_common_child_name(ask):
    query, _ = ask
    q = "按照這家人的記錄，家豪和德安究竟算甚麼親戚？"
    lines = ["宏遠的兒子是志明、文龍、青山。",
             "志明的兒子是小玲、家豪。", "文龍的兒子是小玲、德安。",
             "青山的兒子是志豪；志豪的兒子是宏遠。"]
    body = query(q, lines, None, use_kin_bridge=True)
    assert "堂親" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    for extra in ("青山的兒子是家豪。", "志豪的兒子是文龍。", "家豪的兒子是宏遠。"):
        assert query(q, lines[:3]+[extra], None, use_kin_bridge=True)["answer"] == "答案：基士"


def test_complete_record_still_wins_when_other_intermediate_is_a_son_in_another_record(ask):
    query, _ = ask
    lines = ["家豪是志明的兒子；志明是宏遠的兒子。", "志明是文龍的兒子。"]
    body = query(QUESTION, lines, None, use_kin_bridge=True)
    assert "家豪 → 志明 → 宏遠" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1"]
    assert query(QUESTION, lines+["家豪是文龍的兒子。"], None, use_kin_bridge=True)["answer"] == "答案：基士"


def test_maternal_line_and_list_members_follow_the_explicit_same_clause_subject(ask):
    query, _ = ask
    q = "據這段家譜，宏遠是家豪的甚麼親人？"
    lines = ["青山的兒子是宏遠。", "後來又娶宏遠的女兒以蘭，從她生了文龍、家豪、德安。"]
    repair = {"links": [{"verse": 2, "parent": "以蘭", "child": "家豪"}]}
    body = query(q, lines, repair, use_kin_bridge=True)
    assert "宏遠是家豪的外祖父" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2"]
    assert body["retrieval_stats"]["grounding"]["method"] == "bridge"
    for bad in (lines[1].replace("從她生", "從別人生"), lines[1].replace("家豪", "家豪光"),
                lines[1].replace("從她生", "又娶小玲，從她生"), lines[1].replace("女兒","姊姊")):
        assert query(q, [lines[0], bad], repair, use_kin_bridge=True)["answer"] == "答案：基士"


def test_clan_heading_stops_at_a_new_birth_and_daughters_remain_in_the_family(ask):
    query, _ = ask
    q = "小玲是宏遠的第幾代後人？"
    lines = ["宏遠的眾子：屬文龍的，有文龍族；文龍生志明；屬志明的，有志明族。",
             "志明的眾子：屬青山的，有青山族；", "屬家豪的，有家豪族。",
             "家豪的兒子：德安沒兒子，只有女兒。德安女兒的名字就是以蘭、小玲。"]
    repair = {"links": [{"verse": 3, "parent": "志明", "child": "家豪"}]}
    answer = query(q, lines, repair, use_kin_bridge=True)["answer"]
    assert "小玲 → 德安 → 家豪 → 志明 → 文龍 → 宏遠" in answer
    assert "相隔五代" in answer
    other = [*lines[:3], lines[3].replace("德安女兒", "文龍女兒")]
    assert "相隔兩代" in query(q, other, repair, use_kin_bridge=True)["answer"]
    unrelated = [*lines[:3], lines[3].replace("德安女兒", "志豪女兒")]
    assert query(q, unrelated, repair, use_kin_bridge=True)["answer"] == "答案：基士"


def test_two_father_names_and_the_common_ancestor_are_all_required(ask):
    query, _ = ask
    q = "同一家族中，家豪和德安各自的父親叫甚麼？這兩支往上追，最近的共同祖先是誰？"
    lines = ["宏遠的兒子是志明、文龍。", "志明的兒子是家豪。", "文龍的兒子是德安。"]
    body = query(q, lines, None, use_kin_bridge=True)
    assert "家豪的父親是志明" in body["answer"] and "德安的父親是文龍" in body["answer"]
    assert "共同祖先是宏遠" in body["answer"]
    for other in (q+"他們是哪一族？", q.replace("父親","母親"), q+"他們後來去了哪裏？"):
        assert query(other, lines, None, use_kin_bridge=True)["answer"] == "答案：基士"
    assert query(q, [lines[0].replace("兒子","女兒"), *lines[1:]], None,
                 use_kin_bridge=True)["answer"] == "答案：基士"


def test_only_the_open_gap_and_its_context_are_shown_to_the_reader(ask):
    query, seen = ask
    lines = ["宏遠的兒子是志明。", "德安的女兒是小玲。",
             "列出的家族中，志明的兒子家豪也在其中。", "青山生志豪。"]
    proposal = {"links": [{"verse": 3, "parent": "志明", "child": "家豪"}]}
    result = query(QUESTION, lines, proposal, use_kin_bridge=True)
    assert "相隔兩代" in result["answer"]
    assert "志明" in str(seen["reads"]) and "小玲" not in str(seen["reads"])
    assert "青山" not in str(seen["reads"])
    calls = len(seen["reads"])
    query(QUESTION, [lines[0], "文龍的兒子是家豪。"], proposal, use_kin_bridge=True)
    assert len(seen["reads"]) == calls


def test_pronouns_in_regnal_records_keep_the_actor_and_both_generations(ask):
    query, _ = ask
    q = "照這一章的記錄，以蘭是家豪的甚麼人？"
    lines = ["宏遠的兒子志明登基作了王。", "志明登基的時候年三十歲。他母親名叫以蘭，乃文龍的女兒。",
             "志明與列祖同睡。葬在城裏。他兒子家豪接續他作王。"]
    repair = {"links": [{"verse": 2, "parent": "以蘭", "child": "志明"}]}
    result = query(q, lines, repair, use_kin_bridge=True)
    assert "以蘭是家豪的祖母" in result["answer"]
    # The separate accession statement establishes that the intermediate is male.
    assert result["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    assert result["retrieval_stats"]["grounding"]["method"] == "bridge"
    for invalid in (lines[1].replace("志明", "德安"), lines[1].replace("母親", "妻子"),
                    lines[1].replace("。他母親", "。後來青山來了。他母親")):
        assert query(q, [lines[0],invalid,lines[2]], repair, use_kin_bridge=True)["answer"] == "答案：基士"


def test_location_in_length_of_reign_does_not_change_the_subject(ask):
    query, _ = ask
    lines = ["宏遠的兒子志明登基作了王。", "志明登基的時候年三十歲，在青山作王二十年。他母親名叫以蘭，乃文龍的女兒。",
             "志明與列祖同睡。他兒子家豪接續他作王。"]
    q = "以蘭和家豪論起來有甚麼親屬關係？"
    repair = {"links": [{"verse": 2, "parent": "以蘭", "child": "志明"}]}
    assert "以蘭是家豪的祖母" in query(q, lines, repair, use_kin_bridge=True)["answer"]
    assert query(q, [lines[0],lines[1].replace("在青山","在青山。德安"),lines[2]],
                 repair, use_kin_bridge=True)["answer"] == "答案：基士"


def test_related_people_do_not_imply_relative_age_or_a_literal_birthplace(ask):
    query, _ = ask
    lines = ["宏遠的兒子是家豪、德安。"]
    for q in ("家豪和德安甚麼親戚，誰是哥哥？", "家豪和德安是甚麼親戚，誰先出生？",
              "家豪和德安有甚麼關係，兩人有何事蹟？"):
        assert query(q, lines, None, use_kin_bridge=True)["answer"] == "答案：基士", q


def test_two_independent_lines_can_share_an_unindexed_middle_name(ask):
    query, _ = ask
    lines = ["宏遠有一個兒子，名叫明耀。", "青山生志豪。", "明耀生了家豪。"]
    proposal = {"links": [{"verse": 1, "parent": "宏遠", "child": "明耀"},
                          {"verse": 3, "parent": "明耀", "child": "家豪"}]}
    body = query(QUESTION, lines, proposal, use_kin_bridge=True)
    assert "家豪 → 明耀 → 宏遠" in body["answer"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.3"]
    assert body["retrieval_stats"]["grounding"]["method"] == "bridge"
    for wrong in (lines+["文龍生明耀。"], [*lines[:2], "大明耀生了家豪。"],
                  [lines[0], lines[1], "明耀生了家豪嗎？"]):
        assert query(QUESTION, wrong, proposal, use_kin_bridge=True)["answer"] == "答案：基士"


def test_a_continuous_unambiguous_census_needs_no_model_guess(ask):
    query, seen = ask
    lines = ["宏遠的眾子：屬青山的，有青山族；", "屬志明的，有志明族。", "志明生家豪。"]
    body = query(QUESTION, lines, TimeoutError(), use_kin_bridge=True)
    assert "相隔兩代" in body["answer"]
    assert body["retrieval_stats"]["grounding"]["method"] == "direct"
    assert not seen["reads"]
    assert body["aux_card"]["evidence"] == ["gen.1.1", "gen.1.2", "gen.1.3"]
    broken = ["宏遠的眾子：屬青山的，有青山族。屬文龍的，有文龍族；", *lines[1:]]
    assert query(QUESTION, broken, None, use_kin_bridge=True)["answer"] == "答案：基士"
