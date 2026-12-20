"""Check the reference text in the actual model requests for each new error."""
import csv
import json
from pathlib import Path

from utils.kg.kin_card import verse_ref

from scores import HERE, OUT, digest, indexed, read

TEXT = Path("/mnt/ollama-data/bible_rag_store/layers/text/text@247eafe44b02/verse_units.jsonl")


def trace():
    results = indexed(HERE / "results.csv")
    with TEXT.open() as f:
        corpus = {r["unit_key"]: r["text"] for r in map(json.loads, f)}
    for key, kind, _, _, ids in read(HERE / "panel.json"):
        row = results[key]
        if row["after"][0] != "0":
            continue
        record = read(OUT / "candidate" / (key + ".json"))
        assert digest(record["answer"]) == row["after_sha"]
        audit = record["retrieval_stats"]["evidence_review"]
        requests = []
        for h in record["calls"]:
            item = read(OUT / "cache" / (h + ".json"))
            params = item["params"]
            assert digest(json.dumps([item["kind"], params], sort_keys=True)) == h
            if params.get("schema", {}).get("title") == "Proposal":
                evidence = json.loads(params["messages"][-1]["content"])["經文"]
                assert all(corpus[u] in evidence[verse_ref(u)] for u in ids.split())
                requests.append(("proposal", h))
            elif item["kind"] == "final" and audit["calls"] == 0:
                messages = params["messages"]
                assert all(any(corpus[u] in m["content"] for m in messages) for u in ids.split())
                requests.append(("generation", h))
        [(stage, request)] = requests
        yield dict(qid=key, kind=kind, stage=stage, reference_text_present=ids, status=audit["status"],
                   draft_verdict=audit.get("verdict", {}).get("draft", ""), request_sha=request)


if __name__ == "__main__":
    rows = list(trace())
    assert len(rows) == 7
    with (HERE / "errors.csv").open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    print(f"Verified reference text in {len(rows)} model inputs.")
