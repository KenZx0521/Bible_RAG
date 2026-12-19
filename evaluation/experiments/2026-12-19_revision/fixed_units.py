"""Trace frozen source and evidence conditions offline, with no model requests."""
from blind import CHECK, EVID, EVENT, OUT, read
from cards import expression, split
from graphs import prepare
from run_revision import OPTIONS, build_messages, build_context, digest, freeze


def units(card, proof):
    ids = [*card.get("units", []), *card.get("anchor_units", []), *proof.get("units", [])]
    return list(dict.fromkeys(ids))


def main():
    inputs, prepared = prepare()
    first = read(EVID / "v3/details.json")
    archived = read(CHECK / "records.json")
    checked = read(CHECK / "checked.json")
    events = read(EVENT / "records.json")
    graph = {(q, arm):(card, proof) for q,arm,card,proof in prepared}
    result = {}
    for name in ("cards", "graphs"):
        for row in read(OUT / name / "answers.json"):
            k, arm = row["qid"], row["arm"]
            q, src, _, _ = inputs[k]
            card, proof, direct = {}, {}, False
            if name == "graphs":
                card, proof = graph[k,arm]
                direct = bool(proof["answer"])
                block = card["full"]
            elif arm in ("verbalize", "direct"):
                proof = events[k]["event"] or checked[k]
                direct = arm == "direct"
                block = expression(proof)
            else:
                if arm == "sources":
                    assert row["key"] == first[k]["keys"]["plain"]
                    block = ""
                else:
                    card = archived[k]["card"]
                    block = split(card)[("sources","verses","relations","conclusion").index(arm)]
                    if arm == "conclusion":
                        assert row["key"] == archived[k]["key"]
            if direct:
                assert not row["key"] and row["answer"] == proof["answer"]
            else:
                request = dict(OPTIONS, messages=build_messages(q, build_context(src), block))
                assert row["key"] == digest(request), (name,k,arm)
            result[f"{name}/{k}/{arm}"] = units(card,proof)
    assert len(result) == 188 + 105
    freeze(OUT / "fixed_units.json", result)
    print(len(result), "card and graph records verified")


if __name__ == "__main__":
    main()
