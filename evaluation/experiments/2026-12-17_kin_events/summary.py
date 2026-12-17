"""Reconcile portable results with the prior run, answer hashes and derived paths."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "2026-12-17_kin_checked"
ARMS = ("prior", "quotes", "steps", "full", "event")


def read(file):
    with file.open() as f:
        return list(csv.DictReader(f, delimiter="\t" if file.suffix == ".tsv" else ","))


def main():
    old = {r["qid"]: r for r in read(PREV / "scores.csv")}
    rows = read(HERE / "scores.csv")
    paths = json.loads((HERE / "role_paths.json").read_text())
    grades = {}
    for r in read(HERE / "judgments.tsv") + read(HERE / "steps_judgments.tsv"):
        key = r["qid"], r["answer_sha256"][:12]
        assert grades.setdefault(key, r["correct"]) == r["correct"] and grades[key] in ("0", "1")
    assert {r["qid"] for r in rows} == old.keys() and len(old) == len(rows)
    changed = [r for r in rows if r["kind"]]
    assert {r["qid"] for r in changed} == paths.keys()
    used = set()
    for r in rows:
        k = r["qid"]
        assert old[k]["after"] == r["before"] and old[k]["dataset"] == r["dataset"]
        if k in paths:
            item = paths[k]
            assert hashlib.sha256(item["answer"].encode()).hexdigest()[:12] == r["event_sha"]
            assert r["path"] == "".join(link["role"] for link in item["path"])
            assert r["outside"] == "|".join(item["outside"]) and r["units"] == "|".join(item["units"])
        for s in ("", "2"):
            assert old[k]["checked"+s] == r["prior"+s]
            for a in ARMS[1:]:
                h = r["event_sha"] if a == "event" else r[a+s+"_sha"]
                if k in paths:
                    used.add((k, h))
                    assert r[a+s] == grades[k, h]
                else:
                    assert not h and r[a+s] == r["prior"+s]
    assert used == grades.keys()
    for name in ("v3", "fresh", "challenge", "changed"):
        group = changed if name == "changed" else [r for r in rows if r["dataset"] == name]
        print(name, len(group), "clusters", len({r["group"] for r in group}))
        for a in ARMS:
            print(a, [sum(int(r[a+s]) for r in group) for s in ("", "2")])
    for a in ARMS[1:-1]:
        print(a, "mean prompt tokens", round(mean(int(r[a+"_tokens"]) for r in changed), 1))
    for s in ("", "2"):
        print("V3 remaining", [r["qid"] for r in rows if r["dataset"] == "v3" and r["event"+s] == "0"])
    print("Extra probes", sum(int(r["correct"]) for r in read(HERE / "probe_scores.tsv")),
          "/", len(read(HERE / "probe_scores.tsv")))


if __name__ == "__main__":
    main()
