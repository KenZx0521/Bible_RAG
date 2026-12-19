"""Recompute paired statistics from the portable table, or rebuild it from the private runs."""
from collections import Counter, defaultdict
import json
from statistics import mean
import sys

from pack import HERE, PREV, OUT, code, csvrows, read, runs, sha
from score import paired, write


def votes(folder):
    result = {}
    for p in sorted(folder.glob("grade_*.md")):
        fence = chr(96) * 3
        for line in p.read_text().split(fence + "tsv")[1].split(fence)[0].strip().splitlines():
            key, grade, note = line.split(maxsplit=2)
            assert len(key) == 12 and key not in result and grade in {"1S","1E","1N","0S","0E","0N"} and note
            result[key] = grade, note
    return result


def metadata(row):
    s = row["retrieval_stats"]
    audit = s.get("grounding", {})
    method = audit.get("method", "graph_or_list" if s.get("kin_calculation",{}).get("text") else "generated")
    return method, audit.get("proof", ""), s["route_used"]


def export():
    decisions = votes(HERE)
    used = set()
    for part in ("dev", "W", "T"):
        for run, k, info, left, right in runs(part):
            a, b = (read(path / (k + ".json")) for path in (left, right))
            is_backend = run == "backend"
            assert a["question"] == b["question"]
            ids = lambda r: [s["id"] for s in r["sources"]] if is_backend else r["ids"]
            assert ids(a) == ids(b)
            changed = a["answer"] != b["answer"]
            if not changed and is_backend:
                assert a["calls"] == b["calls"]
            if part == "dev":
                assert sha(a["answer"]) == info["answer_sha"] and code(k, a) == info["id"]
            for arm, r in [("old", a), ("new", b)]:
                key = code(k, r)
                if changed or part != "dev":
                    used.add(key)
                    grade = decisions[key][0]
                else:
                    grade = info["grade"]
                if is_backend:
                    method, proof, route = metadata(r)
                    for token in r["calls"]:
                        cached = read(OUT / "cache" / (token + ".json"))
                        assert sha(json.dumps([cached["kind"], cached["params"]], sort_keys=True)) == token
                        assert cached.get("finish") in ("stop", None)
                    calls = len(r["calls"])
                else:
                    method, proof, route, calls = r["method"], r.get("proof", ""), "", ""
                assert (method == "witness") == (changed and arm == "new")
                if method == "witness" and is_backend:
                    assert not calls and r["aux_card"]["evidence"]
                yield dict(run=run, group=info["group"], qid=k, cluster=info["cluster"],
                           eligible=info["eligible"], kind=info.get("kind",""), arm=arm, id=key,
                           answer_sha=sha(r["answer"]), prior=info.get("grade",""), grade=grade,
                           method=method, proof=proof, route=route, calls=calls,
                           evidence="|".join(r.get("aux_card",{}).get("evidence",[])))
    assert used == decisions.keys()


def summary(rows):
    previous = {(r["arm"],r["qid"]):r for r in csvrows(PREV / "results.csv")}
    decisions = votes(HERE)
    checks = set()
    for r in rows:
        k, run, group = r["qid"], r["run"], r["group"]
        if group not in ("W","T"):
            old = previous[("D1local" if run == "D1" else "base" if group == "H" else "local"), k]
            assert r["prior"] == old["grade"] and r["cluster"] == old["cluster"]
            if r["arm"] == "old":
                assert old["answer_sha"] == r["answer_sha"] and r["id"] == old["id"]
        assert r["grade"] == (decisions[r["id"]][0] if r["id"] in decisions else r["prior"])
        if r["id"] in decisions:
            checks.add(r["id"])
        r.update(right=int(r["grade"][0]), supported=int(r["grade"] == "1S"), error=int(r["grade"][1]=="E"))
    assert checks == decisions.keys()
    assert len(rows) == len({(r["qid"],r["run"],r["arm"]) for r in rows})
    baseline = {(r["run"],r["qid"]):r for r in rows if r["arm"] == "old"}
    for r in rows:
        if r["arm"] == "new":
            matched = baseline[r["run"],r["qid"]]
            assert (r["method"] == "witness") == (r["answer_sha"] != matched["answer_sha"])
            assert matched["route"] == r["route"]
            if r["run"] == "backend":
                assert r["calls"] == ("0" if r["method"]=="witness" else matched["calls"])
    data = {}
    def aggregate(batch):
        groups = defaultdict(list)
        for r in batch:
            groups[r["cluster"]].append(r["right"])
        accepted = [r for r in batch if r["method"] != "generated"]
        extra = [r for r in batch if r["method"] == "witness"]
        return dict(n=len(batch), right=sum(r["right"] for r in batch), S_right=sum(r["supported"] for r in batch),
                    E=sum(r["error"] for r in batch), N=sum(r["grade"].endswith("N") for r in batch),
                    prior=sum(int(r["prior"][0]) for r in batch) if batch[0]["prior"] else None,
                    cluster_mean=round(mean(mean(g) for g in groups.values()),5),
                    accepted=len(accepted), accepted_right=sum(r["right"] for r in accepted),
                    added=len(extra), extra_S_right=sum(r["supported"] for r in extra),
                    false_take=sum(r["eligible"] == "neither" for r in accepted),
                    calls=sum(int(r["calls"]) for r in batch) if batch[0]["calls"] else None)
    def pair(label, subset):
        a,b = ({r["qid"]:r for r in subset if r["arm"] == arm} for arm in ("old","new"))
        if not a:
            return
        data[label] = dict(old=aggregate(list(a.values())), new=aggregate(list(b.values())),
            delta={metric: paired(b, a, metric) for metric in ("right", "supported", "error")},
            gains=sorted(k for k in a if a[k]["right"] < b[k]["right"]),
            losses=sorted(k for k in a if a[k]["right"] > b[k]["right"]),
            changed=sorted(k for k in a if a[k]["id"] != b[k]["id"]),
            regraded=sorted(k for k in a if a[k]["prior"] and a[k]["prior"] != a[k]["grade"]))
    dev = [dict(r,cluster=("V3" if r["qid"].startswith("V3_") else r["group"]) + "/" + r["cluster"])
           for r in rows if r["run"]=="backend" and r["group"] not in ("W","T")]
    pair("backend/dev", dev)
    for run in ("backend","D1"):
        for g in ("V3", "KIN", "P", "H", "W", "T"):
            subset = [r for r in rows if r["run"]==run and (r["group"]==g or g=="V3" and r["qid"].startswith("V3_"))]
            label = run + "/" + g
            pair(label, subset)
            for e in ("checked","event","neither"):
                pair(label + "/" + e, [r for r in subset if r["eligible"] == e])
            if g == "T":
                for e in ("direct","paraphrase","control"):
                    pair(label + "/" + e, [r for r in subset if r["kind"] == e])
    for k, size in dict(dev=223, V3=154, KIN=35, P=34, H=35, W=42, T=18).items():
        assert data["backend/"+k]["new"]["n"] == size
    return data


if __name__ == "__main__":
    if "--export" in sys.argv:
        write(HERE/"results.csv", list(export()))
    result = summary(csvrows(HERE/"results.csv"))
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n")
    assert result == read(HERE/"report.json")
    for label,pair in result.items():
        if label.count("/") == 1 or label.startswith("backend/T"):
            print(label, *[(r["right"],r["S_right"],r["E"],r["accepted"],r["calls"])
                            for r in (pair["old"], pair["new"])], pair["regraded"])
