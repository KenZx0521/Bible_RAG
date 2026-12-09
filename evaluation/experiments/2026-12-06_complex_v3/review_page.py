"""A page of sampled questions for a person to check: each question, its reference answer, and what the arms said.

usage: review_page.py OUT_DIR [--per-type N] [--ids ID ...]
  reads   the question file v3_eval reads, and OUT_DIR's <arm>.jsonl and <arm>.scores.json
  writes  OUT_DIR/review.html, one self-contained file

Without --ids it draws N questions of each type (default 3), one per unit, with a fixed seed. Run it only after
the measurement: the page shows the questions and their answers.
"""

from __future__ import annotations

import argparse
import html
import json
import random
import sys
from itertools import groupby
from pathlib import Path
from typing import Any, Mapping, Sequence

import v3_eval

sys.path.insert(0, str(v3_eval.EVAL_ROOT.parent / "packages"))

from ragcommon import books, ids  # noqa: E402

SHOWN = ("G", "R", "N", "S")
ARM_NAME = {"G": "G 主架構＋親屬題讀題", "R": "R r14 的行為", "N": "N 同流程不用圖譜", "S": "S 純語意檢索"}
FORM = {"named": "寫出名字", "mixed": "一端用描述", "described": "兩端都用描述"}
MARK = {"covered": "●", "partial": "◐", "missing": "○"}
SEED = 20261207
STYLE = """
:root{--ink:#1d1a16;--soft:#6b6257;--rule:#d9d0c1;--paper:#f7f3ea;--card:#fffdf8;--hit:#2f6b4f;--half:#a8741a;
--miss:#a33a2c;--serif:"Noto Serif TC","Source Han Serif TC",serif;--sans:"Noto Sans TC","PingFang TC",sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.75 var(--sans)}
main{max-width:60rem;margin:0 auto;padding:3rem 1.25rem 6rem}
h1{font:700 2.1rem/1.25 var(--serif);margin:0 0 .5rem}p.lede{color:var(--soft);margin:0 0 2.5rem;max-width:44rem}
article{background:var(--card);border:1px solid var(--rule);border-left:.4rem solid var(--ink);
padding:1.5rem 1.6rem;margin:0 0 2rem}
article header{display:flex;gap:.9rem;align-items:baseline;flex-wrap:wrap;color:var(--soft);font-size:.86rem}
article header b{font:700 1.05rem var(--serif);color:var(--ink);letter-spacing:.02em}
h2{font:600 1.3rem/1.6 var(--serif);margin:.6rem 0 1rem}h3{font:600 .82rem var(--sans);letter-spacing:.14em;
color:var(--soft);margin:1.4rem 0 .4rem}
.ref{border-left:2px solid var(--rule);padding-left:1rem;margin:0}.note{color:var(--soft);font-size:.92rem}
table{border-collapse:collapse;width:100%;font-size:.93rem}td,th{border-top:1px solid var(--rule);padding:.45rem .5rem;
vertical-align:top;text-align:left}th{font-weight:600;color:var(--soft);white-space:nowrap}
td.m{text-align:center;font-size:1.05rem;width:3.2rem}.covered{color:var(--hit)}.partial{color:var(--half)}
.missing{color:var(--miss)}tr.sum td{font-variant-numeric:tabular-nums;font-weight:600}
details{border-top:1px solid var(--rule);padding:.5rem 0}summary{cursor:pointer;font-weight:600}
summary:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
pre{white-space:pre-wrap;font:inherit;margin:.5rem 0 0;padding:.8rem 1rem;background:var(--paper)}
pre.card{border-left:3px solid var(--hit)}ul{margin:.2rem 0;padding-left:1.2rem}
"""


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _ref(unit: str) -> str:
    parsed = ids.parse(unit)
    verse = "" if parsed.verse is None else f":{parsed.verse}"
    return f"{books.get_book(parsed.book_id).name} {parsed.chapter}{verse}"


def _hop(units: Sequence[str]) -> str:
    """創世記 11:27、11:29；出埃及記 6:18: one hop's verses, a book's name written once."""
    by_book = groupby((_ref(unit).rsplit(" ", 1) for unit in units), key=lambda pair: pair[0])
    return "；".join(f"{book} {'、'.join(verse for _, verse in pairs)}" for book, pairs in by_book)


def pick(questions: Sequence[Mapping[str, Any]], per_type: int, wanted: Sequence[str]) -> list[Mapping[str, Any]]:
    """The questions the page shows: the ones named, or ``per_type`` of each type from different units."""
    if wanted:
        by_id = {q["id"]: q for q in questions}
        missing = [qid for qid in wanted if qid not in by_id]
        if missing:
            raise SystemExit(f"no such question: {missing}")
        return [by_id[qid] for qid in wanted]
    rng = random.Random(SEED)
    picked: list[Mapping[str, Any]] = []
    for category in v3_eval.CATEGORY:
        one_per_unit = {q["unit"]: q for q in sorted(questions, key=lambda q: q["id"]) if q["category"] == category}
        pool = sorted(one_per_unit.values(), key=lambda q: q["id"])
        picked.extend(sorted(rng.sample(pool, min(per_type, len(pool))), key=lambda q: q["id"]))
    return picked


def _points(q: Mapping[str, Any], scores: Mapping[str, Mapping[str, Any]]) -> str:
    head = "".join(f"<th>{arm}</th>" for arm in SHOWN)
    rows = []
    for index, point in enumerate(q["key_points"], start=1):
        cells = []
        for arm in SHOWN:
            said = next((p for p in scores[arm][q["id"]]["points"] if p["index"] == index), None)
            verdict = said["verdict"] if said else "missing"
            cells.append(f'<td class="m {_esc(verdict)}" title="{_esc(said["reason"] if said else "")}">'
                         f"{MARK.get(verdict, '？')}</td>")
        rows.append(f"<tr><td>{_esc(point)}</td>{''.join(cells)}</tr>")
    total = "".join(f'<td class="m">{scores[arm][q["id"]]["coverage"]:.2f}</td>' for arm in SHOWN)
    return (f"<table><thead><tr><th>答案要點</th>{head}</tr></thead><tbody>{''.join(rows)}"
            f'<tr class="sum"><td>涵蓋率</td>{total}</tr></tbody></table>')


def _said(q: Mapping[str, Any], rows: Mapping[str, Mapping[str, dict]]) -> str:
    blocks = []
    for arm in SHOWN:
        row = rows[arm][q["id"]]
        card = (row.get("aux_card") or {}).get("text")
        shown = f'<pre class="card">{_esc(card)}</pre>' if card else ""
        blocks.append(f"<details><summary>{_esc(ARM_NAME[arm])}{'（有卡）' if card else ''}</summary>"
                      f"{shown}<pre>{_esc(row['answer'])}</pre></details>")
    return "".join(blocks)


def _article(q: Mapping[str, Any], rows: Mapping[str, Mapping[str, dict]],
             scores: Mapping[str, Mapping[str, Any]]) -> str:
    hops = "".join(f"<li>{_esc(_hop(hop))}</li>" for hop in q["hop_slots"])
    reference = f'<h3>參考答案</h3><p class="ref">{_esc(q["answer"])}</p>' if q.get("answer") else ""
    why = f'<h3>為什麼要多步</h3><p class="note">{_esc(q["why_multihop"])}</p>' if q.get("why_multihop") else ""
    return (f'<article><header><b>{_esc(q["id"])}</b><span>{_esc(v3_eval.CATEGORY[q["category"]])}</span>'
            f'<span>{_esc(FORM.get(q["endpoint_form"], q["endpoint_form"]))}</span>'
            f'<span>{len(q["hop_slots"])} 跳</span></header><h2>{_esc(q["question"])}</h2>{reference}'
            f"<h3>每一跳要用到的經文</h3><ul>{hops}</ul>{why}<h3>判分</h3>{_points(q, scores)}"
            f"<h3>各臂的回答</h3>{_said(q, rows)}</article>")


def page(picked: Sequence[Mapping[str, Any]], rows: Mapping[str, Mapping[str, dict]],
         scores: Mapping[str, Mapping[str, Any]]) -> str:
    lede = ("每題列出題目、參考答案、出題時認定要用到的經文，以及四個臂的判分與回答。"
            "● 答到、◐ 答到一部分、○ 沒答到；滑鼠停在記號上可看判分理由。請看題目問得對不對、參考答案對不對、判分合不合理。")
    body = "".join(_article(q, rows, scores) for q in picked)
    return (f'<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>複雜關係題 V3 抽查</title>'
            f"<style>{STYLE}</style></head><body><main><h1>複雜關係題 V3 抽查（{len(picked)} 題）</h1>"
            f'<p class="lede">{_esc(lede)}</p>{body}</main></body></html>')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--per-type", type=int, default=3)
    parser.add_argument("--ids", nargs="*", default=[])
    args = parser.parse_args()
    questions = json.loads(v3_eval.QUESTIONS.read_text(encoding="utf-8"))["questions"]
    picked = pick(questions, args.per_type, args.ids)
    asked = [{"qid": q["id"], "question": q["question"], "points": q["key_points"]} for q in questions]
    rows = {arm: v3_eval._as_worded(asked, v3_eval._done(args.out / f"{arm}.jsonl")) for arm in SHOWN}
    scores = {arm: json.loads((args.out / f"{arm}.scores.json").read_text(encoding="utf-8")) for arm in SHOWN}
    for arm in SHOWN:
        v3_eval._same_or_stop(arm, asked, rows[arm], scores[arm])
    target = args.out / "review.html"
    target.write_text(page(picked, rows, scores), encoding="utf-8")
    sys.stdout.write(f"{target}: {len(picked)} questions {[q['id'] for q in picked]}\n")


if __name__ == "__main__":
    main()
