"""Verify the second generation, including identical-answer carryover, and pair by item."""
import hashlib
from repeat import requests
from run import HERE, OUT, load
from score import read, write


def main():
    old = HERE.parent / "2026-12-17_kin_auto"
    grades = {r["prompt_sha256"]: r for f in [*old.glob("*judgments.tsv"), HERE / "judgments.tsv"]
              for r in read(f, "\t")}
    second = {r["prompt_sha256"]: r for r in read(HERE / "repeat_judgments.tsv", "\t")}
    rows = load(OUT / "repeat/answers.jsonl")
    jobs = requests()
    assert len(rows) == len(jobs) == len(second)
    assert jobs.keys() == second.keys() == {r["key"] for r in rows}
    assert len({k[:12] for k in second}) == len(second)
    scores, same = {}, set()
    for raw in rows:
        key = raw["key"]
        a, b = grades[key], second[key]
        assert raw["finish"] == "stop" and raw["qid"] == a["qid"] == b["qid"] == jobs[key][0]
        assert hashlib.sha256(raw["answer"].encode()).hexdigest() == b["answer_sha256"]
        if a["answer_sha256"] == b["answer_sha256"]:
            assert a["correct"] == b["correct"]
            same.add(key[:12])
        assert b["correct"] in ("0", "1")
        scores[key[:12]] = int(b["correct"])
    print(len(same), "unchanged answers of", len(scores))
    output = []
    for r in read(OUT / "scores.csv"):
        data = dict(dataset=r["dataset"], qid=r["qid"], group=r["group"])
        for arm in ("plain", "full"):
            key = r[arm + "_key"]
            data[arm] = int(r[arm])
            data[arm + "2"] = scores[key]
            data[arm + "_identical"] = int(key in same)
        output.append(data)
    write("repeat_scores.csv", output)
    for name in ("v3", "fresh", "challenge"):
        sub = [r for r in output if r["dataset"] == name]
        print(name, {arm: sum(r[arm] for r in sub) for arm in ("plain", "plain2", "full", "full2")})
        for arm in ("plain", "full"):
            print(arm, "grade changed", [r["qid"] for r in sub if r[arm] != r[arm + "2"]])
        print("second wins / losses", sum(r["full2"] > r["plain2"] for r in sub),
              sum(r["full2"] < r["plain2"] for r in sub))


if __name__ == "__main__":
    main()
