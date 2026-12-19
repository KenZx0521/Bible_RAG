"""Post-freeze diagnostic. Never pass reference units to retrieval or inference."""
import re
from collections import Counter
from pack import HERE, OUT, Verses, panel, read
from utils.kg import kin_witness as rules
from utils.retrieval import graph_stage
from score import write


def plain(text):
    return re.sub(r"[^一-鿿0-9]", "", text)


def main():
    grid = Verses()
    rows = []
    for item in panel(HERE):
        k = item["qid"]
        row = read(OUT / "candidate" / (k + ".json"))
        s = row["retrieval_stats"]
        q = item["question"]
        bare = re.sub(r"^《([^》]+)》[中裡裏]?[，,]?", "", q)
        passed = (s["route_used"] in graph_stage.ROUTES and "kin_card" in s["graph_strategies"]
                  and s["use_graph"] and bool(row["sources"])
                  and row.get("aux_card", {}).get("kind", "kin") == "kin")
        matches = [n for n in ("_ORDER","_GRAND","_AUNT","_SIBLINGS","_ADDRESS","_WIFE","_IN_LAW","_LOSS")
                   if getattr(rules, n).fullmatch(bare)]
        if rules._request(bare):
            matches.append("direct")
        if rules._EVENT.fullmatch(q):
            matches.append("event")
        if rules._MOTHER.fullmatch(q):
            matches.append("royal")
        found = []
        for u in item["units"]:
            book = u.split(".")[0]
            texts = [plain(t["context"]) for t in row["sources"]
                     if t.get("start_key","").split(".")[0] == book]
            found.append(plain(grid.text[u]) in " ".join(texts))
        stage = "route" if not passed else ("evidence" if matches else "question")
        rows.append(dict(qid=k,eligible=item["eligible"],route=s["route_used"],checks="|".join(matches),
                         stage=stage,units="|".join(item["units"]),hits="".join(str(int(b)) for b in found)))
    write(HERE/"diagnosis.csv", rows)
    print(Counter((r["eligible"],r["stage"],"0" not in r["hits"]) for r in rows))


if __name__ == "__main__":
    main()
