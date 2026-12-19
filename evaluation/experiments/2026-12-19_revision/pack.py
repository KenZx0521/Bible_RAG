"""Anonymise new runs, avoiding a second judgment on the same answer to the same question."""
from blind import OUT, packet, read
import sys


def combined(group, sources, exclude):
    exclude_ids = {row["id"] for name in exclude for row in read(OUT / name / "key.json")}
    todo = {}
    for name, file in sources:
        answers = read(OUT / name / file)
        mapping = read(OUT / name / "key.json")
        index = {(r["qid"],r["arm"]):r["id"] for r in mapping}
        assert len(index) == len(answers)
        for r in answers:
            code = index[r["qid"],r["arm"]]
            if code not in exclude_ids:
                todo[code] = dict(qid=r["qid"],answer=r["answer"])
    packet(group, list(todo.values()), {"read":1910})


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "kin":
        combined("kin", [("cards","answers.json"),("graphs","answers.json")], ["archive"])
    elif mode == "v3":
        packet("v3", read(OUT / "v3/answers.json"), {"read":1911})
        combined("main", [("v3","answers.json")], ["archive","kin"])
    elif mode=="remaining":
        combined("other", [("components","extended.json")], ["archive","kin","v3"])
    else:
        raise ValueError(mode)
