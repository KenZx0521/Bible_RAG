"""Read-only checks for pp. 8–17, supplementing paper/tools/december_tables.py.

Run from the repository root with evaluation/.venv/bin/python -B. --local
requires the original caches, V3 review logs and verse index. No inference.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

import numpy as np

EXP = Path(__file__).resolve().parents[1]
EV = EXP.parent
ROOT = EV.parent
WALK = EXP / "2026-12-17_kg_ablation"
KIN = EXP / "2026-12-17_kin_events"
R3 = EXP / "2026-12-18_r3"
FAMILY = R3 / "generalization"
REPRO = EV / "results_reproduction_20261218"

# Exploratory reference supplement v1, from reading the scoring points and
# text. Keep the source GT v2 and all frozen primary scores intact.
EXTRA = {
    "PERSON_QUESTION_056": "1ki.12.20",
    "PERSON_QUESTION_064": "2sa.8.16 2sa.18.5",
    "EVENT_QUESTION_058": "1sa.18.7 1sa.19.18 1sa.31.8",
    "GENERAL_BIBLE_QUESTION_076": "2ch.5.13 2ch.5.14",
    "GENERAL_BIBLE_QUESTION_088": "jhn.6.15 jhn.6.22 jhn.6.35",
    "GENERAL_BIBLE_QUESTION_095": "2ch.3.1 rev.21.3",
}
WARNINGS = set(EXTRA) | {"PERSON_QUESTION_070", "EVENT_QUESTION_066",
                         "GENERAL_BIBLE_QUESTION_061", "GENERAL_BIBLE_QUESTION_090"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def keyed(path, keys=("qid",)):
    with path.open(encoding="utf-8", newline="") as f:
        if path.suffix == ".jsonl":
            rows = list(map(json.loads, f))
        else:
            rows = list(csv.DictReader(f, delimiter="\t" if path.suffix == ".tsv" else ","))
    result = {r[keys[0]] if len(keys) == 1 else tuple(r[k] for k in keys): r for r in rows}
    assert len(rows) == len(result), path
    return result


def delta(rows, a, b):
    return 100 * mean(float(r[a]) - float(r[b]) for r in rows)


def report_gt(label, rows):
    x = np.array([[float(r[k + "_x"]) for k in ("N", "L0", "D1")]
                  for r in sorted(rows, key=lambda r: r["qid"])])
    n = len(x)
    w = np.random.default_rng(20261217).multinomial(n, [1 / n] * n, size=10000)
    diffs = x[:, 1:] - x[:, [0]]
    bounds = np.percentile((w @ diffs) * (100 / n), [2.5, 97.5], axis=0)
    print(label, n, "N/L0/D1", (x.mean(axis=0) * 100).round(4),
          "L0-N/D1-N [mean, low, high]", np.vstack([100 * diffs.mean(axis=0), bounds]).T.round(4))


def retrieval(scores):
    sets = {s: [r for (ds, _), r in scores.items() if ds == s] for s in ("v3", "gt", "dev")}
    assert list(map(len, sets.values())) == [154, 500, 113]
    for ds, group in sets.items():
        assert all(r["H_x"] == r["L0_x" if int(r["literal_count"]) else "A0_x"] for r in group)
        print(ds, "H-D1 pp", round(delta(group, "H_x", "D1_x"), 4))
    for name, rows in [("v3", sets["v3"]), ("nonkin", [r for r in sets["v3"] if r["category"] != "親屬"])]:
        for a, b in (("D1", "N"), ("L0", "N"), ("D1", "A1"), ("L0", "D1")):
            flips = [int(r[a + "_y"]) - int(r[b + "_y"]) for r in rows]
            print(name, a, "-", b, "step pp", round(delta(rows, a + "_x", b + "_x"), 4),
                  "complete + / -", flips.count(1), flips.count(-1))
    for name, subset in [
        ("recall up", [q for q in sets["v3"] if float(q["D1_x"]) > float(q["N_x"])]),
        ("recall down", [q for q in sets["v3"] if float(q["D1_x"]) < float(q["N_x"])]),
        ("other paired answers", [q for q in sets["v3"] if q["N_correct"] and q["D1_x"] == q["N_x"]]),
    ]:
        print(name, len(subset), "N/L0/D1 correct",
              [sum(int(q[a + "_correct"]) for q in subset) for a in ("N", "L0", "D1")],
              "N→D1", Counter(q["N_correct"] + q["D1_correct"] for q in subset))
    report_gt("GT v2", sets["gt"])
    report_gt("GT excluding flagged", [r for r in sets["gt"] if r["qid"] not in WARNINGS])


def answering():
    all_rows = keyed(KIN / "baseline.csv")
    repeats = keyed(ROOT / "docs/records/2026-12-18_reproduction_answers.csv")
    assert len(all_rows) == 55 and set(all_rows) <= repeats.keys()
    for q, r in all_rows.items():
        assert r["method"] == repeats[q]["archive_method"]
        assert all(r[f"event_{i}"] == repeats[q][f"archive_{i}"] for i in (1, 2))
    rows = [r for r in all_rows.values() if r["dataset"] == "v3"]
    for label, group in [("kin", rows), ("matched", [r for r in rows if r["method"] == "event"]),
                         ("multi-edge", [r for r in rows if len(r["path"]) > 1])]:
        print(label, len(group), "clusters", len({r["group"] for r in group}))
        for a in ("plain", "linked", "checked", "quotes", "steps", "full", "event"):
            print(a, [sum(int(r[f"{a}_{i}"]) for r in group) for i in (1, 2)])
    ids = [r["qid"] for r in rows]
    print("rerun", Counter(repeats[q]["rerun_method"] for q in ids),
          "incomplete", [q for q in ids if repeats[q]["round2_status"] == "incomplete"])
    for i in (1, 2):
        for new, old in (("linked", "plain"), ("checked", "linked"), ("event", "checked")):
            flips = {r["qid"]: int(r[f"{new}_{i}"]) - int(r[f"{old}_{i}"]) for r in rows}
            print(i, new, "-", old, Counter(flips.values()),
                  [k for k, v in flips.items() if v] if new == "checked" else "")
        print("rerun", i, sum(int(repeats[q][f"rerun_{i}"]) for q in ids),
              "flipped", [q for q in ids if repeats[q][f"rerun_{i}"] != repeats[q][f"archive_{i}"]])
    return all_rows, repeats


def follow_up(scores):
    revised = keyed(R3 / "retrieval_scores.csv", ("dataset", "qid"))
    changed = keyed(R3 / "answer_pairs.csv", ("dataset", "qid"))
    assert revised.keys() == scores.keys()
    assert changed.keys() == {k for k, r in revised.items() if int(r["changed"])}
    print("rerouted", Counter((scores[k]["route"], r["route"]) for k, r in revised.items()
                              if scores[k]["route"] != r["route"]))
    print("queried/added/changed", [sum(int(r[f]) > 0 for r in revised.values())
                                    for f in ("queried", "candidates", "changed")])
    print("co-mention OFF vs. D1 recall mismatch",
          [k for k, r in revised.items() if not np.isclose(float(r["recall_before"]), float(scores[k]["D1_x"]))])
    for k, r in changed.items():
        diff = float(revised[k]["recall_after"]) - float(revised[k]["recall_before"])
        assert abs(diff - float(r["recall_change"])) < 1e-6
    print("source changes", Counter(r["source_change"] for r in changed.values()))
    print("transitions", Counter((int(np.sign(float(r["recall_change"]))), r["before"], r["after"])
                                 for r in changed.values()))
    for arm in ("before", "after"):
        print(arm, "supported", Counter(r[arm + "_supported"] for r in changed.values()),
              "miscited", sum(int(r[arm + "_miscite"]) for r in changed.values()))
    families = keyed(FAMILY / "pairs.tsv")
    regression = keyed(FAMILY / "regression.tsv")
    assert len(families) == 68 and families.keys() == regression.keys()
    assert all(r["D_ok"] == r["B_ok"] == r["C_ok"] for r in families.values())
    print("families", len({q[:3] for q in families}), "A→D",
          Counter(r["A_ok"] + r["D_ok"] for r in families.values()))
    print("B takeovers, D scores",
          Counter(r["D_ok"] for r in families.values() if r["B_calc"] == "computed"))
    print("rephrased", Counter(r["B_calc"] for k, r in families.items() if k.endswith("b")))
    print("parser", Counter(tuple(r["parsed"]) for r in read(FAMILY / "diagnosis.json")["direct"].values()))
    for a in "BC":
        print("regression", a, Counter(r[a + "_hops"] for r in regression.values()))


def review_logs(folder):
    log = read(folder / "review_log.json")
    final = read(folder / "questions_v3.json")["questions"]
    assert {r["id"] for r in final} == {k for k, r in log.items() if "out" not in r}
    second = [r for f in sorted(folder.glob("recheck_*.json")) for r in read(f)["checked"]]
    requested = [q for group in read(folder / "requestioned.json").values() for q in group]
    assert sorted(requested) == sorted(r["id"] for r in second)
    print("drafts", Counter(r["status"] for r in log.values()), "second", len(second))
    print("excluded", Counter(r.get("out", "kept").split(" of ")[0] for r in log.values()))
    print("second exclusions", [(r["id"], r["reason"]) for r in second if r["verdict"] != "ok"])
    print("units", len({r["unit"] for r in final}), "clusters", len({r["cluster"] for r in final}),
          "step counts", Counter(len(r["hop_slots"]) for r in final))


def genealogy_names(metrics):
    auto = EXP / "2026-12-17_kin_auto"
    edits = (auto / "overlay.txt").read_text()
    graph = metrics.v.QUESTIONS.parents[3] / "layers/graph/graph@46c0eefacbf2/kg_nodes.jsonl"
    with graph.open() as stream:
        names = {n for r in map(json.loads, stream) if r["kind"] == "Person" and r["id"] in edits
                 for n in r["props"]["surfaces"]}
    names.update(line.split()[2] for line in edits.splitlines() if line.startswith("new "))
    print("manual edit exclusions", len(names), "、".join(sorted(names)))
    old = metrics.dev.load_questions()
    print("earlier sets", Counter(q["set"] for q in old))
    seen = [q["question"] + q["answer"] for q in read(metrics.v.QUESTIONS)["questions"]]
    seen += [q["question"] + "".join(q["points"]) for q in old]
    seen += [q["question"] for q in read(ROOT / "ground_truth.v2.json")["questions"]]
    first = read(auto / "fresh_truth.json")
    second = read(EXP / "2026-12-17_kin_evidence/truth.json")
    for chain in first.values():
        assert all(n not in names and not any(n in t for t in seen) for n in chain["names"][1:])
    seen.extend(names)
    seen.extend(n for chain in first.values() for n in chain["names"])
    for chain in second.values():
        assert all(not any(n in t for t in seen) for n in chain["names"][:3])
    print("target-name filters checked", len(first), len(second), "chains")


def episode_coverage(metrics, raw):
    grid = metrics.v.load_verse_index(metrics.v.CONTRACTS / metrics.BUILD, metrics.BUILD)
    entries = {r["qid"]: r for r in raw}
    for qid, episode in read(KIN / "role_paths.json").items():
        row = entries[qid]
        sources = metrics.v.parse_sources([row["sources"][i] for i in row["arms"]["D1"]["ids"]])
        seen = set().union(*(metrics.v.keyed_slots(grid, s) for s in sources))
        extra = set(episode["units"]) - seen
        assert extra == set(episode["outside"]), qid
        print("episode added / total", qid, len(extra), len(episode["units"]))


def verify_follow_up():
    folder = EV / "results_r3_pairs_20261218/single/generation"
    pairs = keyed(R3 / "answer_pairs.csv")
    grades = keyed(R3 / "answer_grades.tsv", ("prompt_sha256",))
    audit, jobs = read(folder / "audit.json"), read(folder / "prompts.json")
    raw = keyed(folder / "answers.jsonl", ("key",))
    assert raw.keys() == grades.keys() == jobs.keys()
    assert pairs.keys() == {k for k, r in audit.items() if r["before"]["key"] != r["after"]["key"]}
    for qid, r in pairs.items():
        for arm in ("before", "after"):
            key = audit[qid][arm]["key"]
            assert r[arm + "_key"] == key[:12] and raw[key]["finish"] == "stop"
            assert jobs[key]["qid"] == raw[key]["qid"] == grades[key]["qid"] == qid
            assert hashlib.sha256(json.dumps(jobs[key]["payload"], sort_keys=True).encode()).hexdigest() == key
            assert hashlib.sha256(raw[key]["answer"].encode()).hexdigest() == grades[key]["answer_sha256"]
            assert all(r[arm + suffix] == grades[key][name] for suffix, name in
                       [("", "grade"), ("_supported", "supported"), ("_miscite", "miscite")])
    print("co-mention verified", len(audit), "inputs", len(raw), "generated answers")
    marks = keyed(FAMILY / "grades.tsv", ("qid", "sha256"))
    observed = set()
    for qid, pair in keyed(FAMILY / "pairs.tsv").items():
        data = read(EV / f"results_r3_pairs_20261218/generalization/{qid}.json")
        for arm in "ADBC":
            answer = data.get(arm, data["B"])["answer"]
            digest = hashlib.sha256((qid + "\n" + answer).encode()).hexdigest()
            assert pair[arm] == digest[:8] and pair[arm + "_ok"] == marks[qid, digest]["right"]
            observed.add((qid, digest))
    assert observed == marks.keys()
    print("families verified", len(marks), "distinct question/answer pairs")


def local_retrieval(scores):
    # Read and score the arrays in memory. Never call metrics.main(), which updates caches.
    sys.path[:0] = [str(p) for p in (WALK, R3, ROOT / "packages", ROOT / "backend", EV)]
    import metrics
    import score_pairs
    review_logs(metrics.v.QUESTIONS.parent)
    genealogy_names(metrics)
    local = next(g for g in read(REPRO / "gt.log")["gates"] if g["name"] == "G-GT.locality")
    assert WARNINGS == {s.split()[0] for s in local["details"]}
    print("GT locality", local["observed"])
    grades = metrics.answer_scores()[1]
    follow = keyed(R3 / "retrieval_scores.csv", ("dataset", "qid"))
    for ds in ("v3", "gt", "dev"):
        raw = metrics.read(ds)
        if ds == "v3":
            episode_coverage(metrics, raw)
        measured = metrics.measure(ds, raw)
        for r in metrics.export(ds, raw, measured, grades):
            assert {k: str(v) for k, v in r.items()} == scores[ds, r["qid"]], r["qid"]
        print("raw lists and grades verified", ds, len(raw))
        original = {r["qid"]: r["arms"]["D1"]["ids"] for r in raw}
        later = keyed(EV / f"results_r3_pairs_20261218/single/{ds}.jsonl")
        assert original.keys() == later.keys()
        records = score_pairs.score_group(ds, score_pairs.OUT / "single")
        for r in records:
            assert {k: str(v) for k, v in r.items()} == follow[ds, r["qid"]], r["qid"]
        print("OFF vs D1 list mismatches", [q for q, ids in original.items() if ids != [s["id"] for s in later[q]["before"]]])
        if ds != "gt":
            continue
        gt = metrics.load_ground_truth_v2()
        ruler = metrics.build_ruler(gt.slot_universe, metrics.BUILD, metrics.v.CONTRACTS / metrics.BUILD)
        questions = {q.question_id: q for q in gt.items}
        revised = []
        for row in raw:
            qid = row["qid"]
            item = dict(scores[ds, qid])
            if qid in EXTRA:
                old = set(questions[qid].gold_slots)
                add = set(EXTRA[qid].split())
                assert add.isdisjoint(old)
                for slot in add:
                    book, ch, verse = slot.split(".")
                    assert slot in ruler.universe.verses(book, int(ch), int(verse), int(verse))
                for arm in ("N", "L0", "D1"):
                    src = [row["sources"][i] for i in row["arms"][arm]["ids"]]
                    got = ruler.source_slots(metrics.v.parse_sources(src))
                    item[arm + "_x"] = round(len(got & (old | add)) / len(old | add), 4)
                print("GT supplement N/L0/D1", qid, [item[arm + "_x"] for arm in ("N", "L0", "D1")])
            revised.append(item)
        report_gt("GT reference supplement v1", revised)


def local_answers(baseline, repeats):
    auto = EV / "results_kin_auto_20261217"
    evidence = EV / "results_kin_evidence_20261217_r2"
    checked = EV / "results_kin_checked_20261217_r2"
    event = EV / "results_kin_events_20261217_r2"
    manifests = [read(f) for folder in (auto, evidence, checked, event)
                 for f in folder.glob("*/generation.json")]
    assert all(m == manifests[0] for m in manifests)
    print(len(manifests), "compatible generation settings", manifests[0])
    cards = read(checked / "records.json")
    proofs = read(checked / "checked.json")
    live = keyed(REPRO / "live.jsonl")
    second = keyed(REPRO / "live2.jsonl")
    assert cards.keys() == proofs.keys() == baseline.keys()
    print("kin card status", Counter(r["card"]["status"] for k, r in cards.items() if k.startswith("V3_")))
    changed = {k for k, r in cards.items() if r["key"] != r["base_key"]}
    for i in (1, 2):
        jobs = keyed(checked / f"round{i}/answers.jsonl")
        assert jobs.keys() == changed
        assert all(jobs[k]["key"] == cards[k]["key"] and jobs[k]["finish"] == "stop" for k in jobs)
    print("changed prompts", len(changed))
    print("kin status, path length, derivation", Counter(
        (c["status"], len(c["kinds"]), "沿上述路徑推得" in c["full"])
        for q, r in cards.items() if q.startswith("V3_") and (c := r["card"])["full"]))
    for q, event_info in read(KIN / "role_paths.json").items():
        assert live[q]["answer"] == event_info["answer"] and live[q]["units"] == event_info["units"]
    print("first V3 readings", Counter(r["finish"] for r in keyed(auto / "v3_readings.jsonl").values()))
    seen = set()
    print("second readings", Counter(r["finish"] for r in keyed(checked / "readings.jsonl", ("key",)).values()))
    for name, folder, stem in [("v3", auto, "v3"), ("fresh", auto, "fresh"),
                               ("challenge", evidence / "challenge_input", "fresh")]:
        raw = EV / "results_kg_ablation_20261217" if name == "v3" else folder
        readings = keyed(folder / f"{stem}_readings.jsonl")
        for k, row in keyed(raw / f"{stem}.jsonl").items():
            if k not in baseline:
                continue
            assert row["arms"].get("D1", row["arms"]["N"])["ids"] == live[k]["passages"]
            assert readings[k]["key"] == live[k]["keys"][0]
            seen.add(k)
    assert seen == baseline.keys()
    for k, r in cards.items():
        assert repeats[k]["rerun_method"] == live[k]["method"]
        for i, entry in [(1, live[k]), (2, live[k] if repeats[k]["round2_status"] == "shared" else second.get(k))]:
            digest = hashlib.sha256(entry["answer"].encode()).hexdigest() if entry else ""
            assert repeats[k][f"answer{i}_sha256"] == digest
        if k.startswith("V3_") and proofs[k]["answer"]:
            card = r["card"]
            units = set(card["units"]) | set(card.get("anchor_units", []))
            print(k, "changed" if k in changed else "reused", card["status"],
                  "derivation", "沿上述路徑推得" in card["full"], "cited", len(proofs[k]["units"]),
                  "outside card units", sorted(set(proofs[k]["units"]) - units))
    print("status changes", [k for k, r in cards.items() if live[k]["prior_status"] != r["card"]["status"]])
    print("non-episode full text changes", [k for k, r in cards.items()
                                             if live[k]["method"] != "event" and live[k]["full"] != r["card"]["full"]])
    print("verified outputs changed", [k for k, r in proofs.items()
                                       if live[k]["method"] == "checked" and live[k]["answer"] != r["answer"]])
    first = {r["prompt_sha256"]: r for folder in ("auto", "evidence")
             for path in (EXP / f"2026-12-17_kin_{folder}").glob("*judgments.tsv")
             if path.name != "repeat_judgments.tsv" for r in keyed(path, ("prompt_sha256",)).values()}
    repeat = keyed(EXP / "2026-12-17_kin_evidence/repeat_judgments.tsv", ("prompt_sha256",))
    print("earlier identical answers",
          sum(first[k]["answer_sha256"] == r["answer_sha256"] for k, r in repeat.items()), "/", len(repeat))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="check raw records and score reference supplement")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to enable checks")
    scores = keyed(WALK / "scores.csv", ("dataset", "qid"))
    retrieval(scores)
    baseline, rerun = answering()
    follow_up(scores)
    if args.local:
        local_retrieval(scores)
        local_answers(baseline, rerun)
        verify_follow_up()
