"""離線重算 pilot.json 的切分摘要。只讀題庫、舊排除材料與經文。"""

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PREVIOUS = HERE.parent / "2026-12-18_r3/generalization"
sys.path.insert(0, str(PREVIOUS))
import sample  # noqa: E402


# 每群追查的人名。包括作答需要的若干中間人，不包含所有背景人名。
NAMES = {
    "F01": "哈悉勒玻尼 伊得巴 伊施瑪",
    "F02": "賀得 沙哈連 洗比雅 亞比突 戶伸 瑪拉干",
    "F03": "雅希細拉 瑪賽 亞第業",
    "F04": "耶利拜 約沙未雅 伊利拿安",
    "F05": "以利雅薩 丟珥 拉伊勒",
    "F06": "何薩 申利",
    "F07": "米希她別 米‧薩合 瑪特列 巴勒‧哈南",
    "F08": "示羅密 底伯利",
    "F09": "希伊勒 西割",
    "F10": "曷拉 挪阿 西羅非哈",
    "F11": "亞希拉 以南",
    "F12": "利慕伊勒",
    "F13": "雅基 亞古珥 以鐵 烏甲",
    "F14": "阿荷拉 阿荷利巴",
    "F15": "巴拉迦 以利戶",
}


def main():
    if Path.cwd() != ROOT:
        raise SystemExit("請從專案根目錄執行。")
    pilot = HERE / "pilot.json"
    rows = json.loads(pilot.read_text())
    units = defaultdict(set)
    for row in rows:
        units[row["group"]].update(row["units"])
    assert set(units) == set(NAMES)
    assert len({r["qid"] for r in rows}) == len({r["question"] for r in rows}) == len(rows)
    assert all(r["answer"] and r["units"] for r in rows)
    verses = {}
    with (sample.TEXT / "verse_units.jsonl").open() as stream:
        for line in stream:
            v = json.loads(line)
            verses[v["unit_key"]] = v["text"]
    all_units = set.union(*units.values())
    assert all_units <= set(verses)
    assert len(all_units) == sum(map(len, units.values()))

    # 以先前腳本製作比對字串。僅輸出交集，不讀取本輪系統或作答資料。
    other = [
        PREVIOUS / "questions.json", PREVIOUS / "truth.json",
        HERE.parent / "2026-12-17_kin_auto/fresh_questions.json",
        HERE.parent / "2026-12-17_kin_evidence/questions.json",
        ROOT / "docs/reference/test_questions.md",
    ]
    old = "\n".join([sample.exclusions(), *(p.read_text() for p in other)])
    raw = re.findall(r"(?<![a-z0-9])([a-z0-9]{3}\.\d+)\.(\d+)(?:-(\d+))?(?!\d)", old)
    previous = {f"{chapter}.{v}" for chapter, a, b in raw for v in range(int(a), int(b or a) + 1)}
    previous |= {f"{chapter}.{a}-{b}" for chapter, a, b in raw if b}
    names = {n for s in NAMES.values() for n in s.split()}
    print("pilot.json", hashlib.sha256(pilot.read_bytes()).hexdigest())
    print(len(rows), "題", len(units), "群", len(all_units), "節", len(names), "個人名")
    print("適用性", dict(Counter(r["eligible"] for r in rows)))
    print("情節群", sorted({r["group"] for r in rows if r["eligible"] == "event"}))
    print("問題原文重複", [r["qid"] for r in rows if r["question"] in old])
    print("節號重複", sorted(previous & all_units))
    print("人名重複", sorted(n for n in names if n in old))
    print("新題人物字串出現在舊題所列經文，須另判同名、子字串和背景範圍")
    for key in sorted(previous & set(verses)):
        overlap = [f"{g} {n}" for g, s in NAMES.items() for n in s.split() if n in verses[key]]
        if overlap:
            print(key, ", ".join(overlap))

    # 只取 10 月歷史索引中的段落標題，和參考答案、模型回覆分開。
    table = ROOT / "docs/records/2026-10-04_kg_fix/batch1/inputs/bench/questions_table.json"
    touched = set()
    for item in json.loads(table.read_text()):
        for field in ("graph_top5", "nograph_top5"):
            for title in item[field]:
                m = re.match(r"([a-z0-9]{3}):\d+:[^|]+\|[^\d]+(\d+):(\d+)(?:-(\d+))?", title)
                if not m:
                    continue
                book, chapter, a, b = m.groups()
                part = {f"{book}.{chapter}.{v}" for v in range(int(a), int(b or a)+1)}
                touched.update(g for g, keys in units.items() if keys & part)
    print("舊檢索前五名標題涵蓋新題節號的群", sorted(touched))


if __name__ == "__main__":
    main()
