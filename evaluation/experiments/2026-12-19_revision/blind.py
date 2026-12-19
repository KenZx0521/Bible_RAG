"""Reconstruct all 55 x 8 x 2 archived cells before removing condition labels."""
import csv
import hashlib
import json
import os
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("REVISION_DIR", "evaluation/results_revision_20261219"))
BASE = Path("evaluation")
STORE = Path(os.environ.get("RAG_STORE", "/mnt/ollama-data/bible_rag_store"))
TEXT = STORE / "layers/text/text@247eafe44b02"
V3 = STORE / "reports/complex_v3_20261206/final/questions_v3.json"
AUTO = BASE / "results_kin_auto_20261217"
EVID = BASE / "results_kin_evidence_20261217_r2"
CHECK = BASE / "results_kin_checked_20261217_r2"
EVENT = BASE / "results_kin_events_20261217_r2"
EXP = HERE.parent / "2026-12-17_kin_events"


def read(p):
    return json.loads(p.read_text())


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines()]


def csvrows(p, delimiter=","):
    with p.open() as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def save(p, data):
    p.parent.mkdir(exist_ok=True, parents=True)
    packed = json.dumps(data, ensure_ascii=False, indent=1)
    if p.exists() and p.read_text() != packed:
        raise ValueError(f"Refusing to overwrite different results at {p}")
    p.write_text(packed)


def cache(*folders):
    result = {}
    for d in folders:
        for row in lines(d / "answers.jsonl"):
            assert row["finish"] == "stop"
            assert result.setdefault(row["key"], row)["answer"] == row["answer"]
    return result


def history():
    before = [cache(*(AUTO / d for d in ("v3_generation", "fresh_generation", "direction", "replay")),
                    *(EVID / d for d in ("v3", "fresh", "challenge") if (EVID / d / "answers.jsonl").exists())),
              cache(EVID / "repeat")]
    base = {d: read(EVID / d / "details.json") for d in ("v3", "fresh", "challenge")}
    checked = read(CHECK / "checked.json")
    card = read(CHECK / "records.json")
    event = read(EVENT / "records.json")
    steps = read(EVENT / "steps.json")
    gold = {}
    for name in ("auto", "evidence", "checked", "events"):
        for file in (HERE.parent / f"2026-12-17_kin_{name}").glob("*judgments.tsv"):
            for r in csvrows(file, "\t"):
                gold.setdefault((r["qid"], r["answer_sha256"]), set()).add(int(r["correct"]))
    refs = csvrows(EXP / "baseline.csv")
    assert len(refs) == len(card) == 55
    for i in (1, 2):
        after = cache(CHECK / f"round{i}", EVENT / f"round{i}", EVENT / f"steps{i}")
        for r in refs:
            k = r["qid"]
            keys = base[r["dataset"]][k]["keys"]
            e = event[k]
            assert card[k]["base_key"] == keys["full"] and e["prior_key"] == card[k]["key"]
            def get(key):
                row = after[key] if key in after else before[i-1][key]
                assert row["qid"] == k
                return row["answer"]
            out = dict(plain=get(keys["plain"]), evidence=get(keys["full"]), linked=get(card[k]["key"]))
            out["checked"] = checked[k]["answer"] or out["linked"]
            for a in ("quotes", "steps", "full"):
                out[a] = get(steps[k]["key"] if a == "steps" else e["prompts"][a]) if e["event"] else out["checked"]
            out["event"] = e["event"]["answer"] if e["event"] else out["checked"]
            for arm, answer in out.items():
                grade = int(r[f"{arm}_{i}"])
                assert grade in gold[k, sha(answer)], (k, arm, i)
                yield dict(qid=k, arm=arm, round=i, answer=answer, original=grade, group=r["group"])


def truth():
    result = {r["id"]: (r["question"], r["answer"]) for r in read(V3)["questions"]}
    for name, qfile, tfile in [("auto", "fresh_questions", "fresh_truth"), ("evidence", "questions", "truth")]:
        directory = HERE.parent / ("2026-12-17_kin_" + name)
        for k, question in read(directory / (qfile + ".json")).items():
            t = read(directory / (tfile + ".json"))[k[:-1]]
            names = t["names"] if name == "evidence" else t["names"][::-1]
            ref = f'{names[0]}→父{names[1]}→祖父{names[2]}。' + ",".join(t["units"])
            if k == "F02a":
                ref += " 未指家系，代上8:8–12另有沙麥→以利巴力→沙哈連，接受有據的歧義說明。"
            result[k] = question, ref
    if (HERE / "pilot.json").exists():
        for r in read(HERE / "pilot.json"):
            result[r["qid"]] = r["question"], r["answer"] + " " + " ".join(r["units"])
    return result


class Verses:
    def __init__(self):
        self.books = {n: r["book_id"] for r in lines(TEXT / "books.jsonl") for n in [r["name"], *r["short_names"]]}
        self.text = {f'{r["book_id"]}.{r["chapter"]}.{v}':r["text"] for r in lines(TEXT / "verse_units.jsonl")
                     for v in range(r["v_start"], r["v_end"]+1)}
        names = "|".join(sorted(self.books, key=len, reverse=True))
        self.pattern = re.compile(rf'({names})\s*第?\s*(\d+)\s*(?:[章篇]\s*第?\s*[:：]?|[:：])\s*'
                                  r'(\d+(?:\s*(?:[-~至–—～、,，])\s*\d+(?!\d|[:：章]))*)')

    def find(self, answer):
        result = {}
        for book, chapter, nums in self.pattern.findall(answer.replace("*", "")):
            for part in re.split("[、，,]", nums):
                values = list(map(int, re.findall(r"\d+", part)))
                for n in range(values[0], min(values[-1], values[0] + 200)+1):
                    key = f"{self.books[book]}.{chapter}.{n}"
                    result[key] = self.text.get(key, "查無")
        return result


def packet(name, rows, seeds):
    target = OUT / name
    questions = truth()
    grid = Verses()
    batches, mapping = {}, []
    for r in rows:
        k, answer = r["qid"], r["answer"]
        code = sha(k + "\0" + answer)[:12]
        mapping.append({**{f:v for f,v in r.items() if f != "answer"}, "id":code, "sha":sha(answer)})
        assert batches.setdefault(k, {}).setdefault(code, answer) == answer
    save(target / "key.json", mapping)
    assert len({r["id"] for r in mapping}) == sum(map(len, batches.values()))
    for label, seed in seeds.items():
        rng = random.Random(seed)
        order = sorted(batches)
        rng.shuffle(order)
        chunks = []
        for k in order:
            q, ref = questions[k]
            group = list(batches[k].items())
            rng.shuffle(group)
            verses = {}
            for _, answer in group:
                verses.update(grid.find(answer))
            body = [f"問 {q}", "參考 " + ref] + [i + " " + a.replace("\n", " ").replace("*","") for i,a in group]
            body.extend(f"{u} {s}" for u,s in verses.items())
            chunks.append("\n".join(body))
        (target / f"{label}.txt").write_text("\n\n".join(chunks) + "\n")
    print(name, len(batches), "questions", len(mapping), "cells", sum(map(len,batches.values())), "to grade")


if __name__ == "__main__":
    packet("archive", list(history()), {"A":1901, "B":1902})
