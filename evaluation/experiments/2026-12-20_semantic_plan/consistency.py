"""Join blind intent judgements to the matched kinship questions, separate from scoring."""
from collections import Counter

from plan_review import HERE, csvrows
from score import write


def intent_review():
    fence = chr(96)*3
    votes = (HERE/"intent_review.md").read_text().split(fence+"tsv")[1].split(fence)[0].strip().splitlines()
    judged = {}
    for line in votes:
        qid, grade, reason = line.split(maxsplit=2)
        assert qid not in judged and grade in ("0", "1") and reason
        judged[qid] = (int(grade), reason)
    return judged


def proposals(rows):
    judged = {q: vote for q, (vote, _) in intent_review().items()}
    assert set(judged) == {q for q, r in rows.items() if int(r["called"])}
    for panel in ("M", "MZ"):
        print(panel, "intent and outcome", Counter((vote, rows[q]["status"])
              for q, vote in judged.items() if rows[q]["panel"] == panel))
    return judged


def main():
    records = [r for r in csvrows(HERE/"results.csv") if r["panel"] in ("M","MZ")]
    old, new = [{r["qid"]: r for r in records if r["arm"] == arm} for arm in ("old","new")]
    assert len(old) == len(new) == 48
    judged = proposals(new)
    pairs = []
    for variant, row in new.items():
        if row["panel"] != "MZ":
            continue
        original = row["source"]
        anchor = new[original]
        assert anchor["eligible"] == "kin" and anchor["cluster"] == row["cluster"]
        item = dict(cluster=row["cluster"], original=original, variant=variant)
        for form, qid in (("original", original), ("variant", variant)):
            item[form+"_old"] = old[qid]["grade"]
            item[form+"_new"] = new[qid]["grade"]
            item[form+"_intent"] = judged.get(qid, "")
            for key in ("status", "tasks", "subject", "target", "direction"):
                item[form+"_"+key] = new[qid][key]
        if original in judged and variant in judged:
            fields = ["tasks","subject","target"]
            if "distance" in anchor["tasks"] or "middle" in anchor["tasks"]:
                fields.append("direction")
            item["same_roles_and_tasks"] = int(all(anchor[k] == row[k] for k in fields))
        else:
            item["same_roles_and_tasks"] = ""
        pairs.append(item)
    assert len({p["cluster"] for p in pairs}) == len(pairs) == 12
    for arm in ("old","new"):
        for name, score in (("right", lambda g: g[0]=="1"), ("supported", lambda g: g=="1S")):
            print(arm, name, "original and variant", Counter(
                (score(p["original_"+arm]), score(p["variant_"+arm])) for p in pairs))
    print("same roles and tasks", Counter(p["same_roles_and_tasks"] for p in pairs))
    write(HERE/"consistency.csv",pairs)


if __name__=="__main__":
    main()
