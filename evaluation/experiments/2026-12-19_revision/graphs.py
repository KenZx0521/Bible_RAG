"""Hold readings, retry anchors, question, sources and verifier fixed across graph versions."""
import asyncio

from anchors import MISS, data, digest, request
from blind import CHECK, lines, read, packet
from evidence import EvidenceGraph, inputs, witnesses
from family import Family
from links import LinkedGraph
from resolve import Resolver
from run_revision import OUT, Session, freeze, generate, verify_method
from verified import verify


class Stored(EvidenceGraph):
    def __init__(self, corpus):
        Family.__init__(self, "original")
        self.changes = []
        self.index = witnesses(self.people)
        self.corpus = corpus


def prepare():
    verify_method()
    corpus, rulers = inputs()
    graphs = {"stored":Stored(corpus), "revised":EvidenceGraph(corpus, rulers),
              "extended":LinkedGraph(corpus, rulers)}
    inputs_by_id = {k:(q, src, first, base) for k,q,src,first,base in data("v3") if base["keys"]}
    assert len(inputs_by_id) == 35
    anchors = {r["key"]:r for r in lines(CHECK / "readings.jsonl")}
    full = read(CHECK / "records.json")
    checked = read(CHECK / "checked.json")
    prepared = []
    for (arm, g), size in zip(graphs.items(), [(1888,1572),(1886,1579),(1890,1586)], strict=True):
        assert (len(g.people),len(g.edges)) == size
        if arm != "extended":
            g.corpus, g.fathers = corpus, {}
        solver = Resolver(g)
        for k,(q,src,first,base) in inputs_by_id.items():
            extra = None
            if base["cards"]["full"]["status"] in MISS:
                extra = anchors[digest(request(q,src))]["reading"]
            card, used = solver.attach(q,src,first,extra)
            result = verify(solver,q,src,used,card)
            if arm == "extended":
                assert card["full"] == full[k]["card"]["full"] and result["answer"] == checked[k]["answer"]
            prepared.append((k,arm,card,result))
    return inputs_by_id, prepared


async def main():
    inputs_by_id, prepared = prepare()
    directory = OUT / "graphs"
    async with Session(directory) as session:
        # Share exact fallback prompts with the controlled card experiment.
        cached = {r["key"]:r for r in lines(OUT / "cards/calls.jsonl")}
        assert not session.cache.keys() & cached.keys()
        session.cache.update(cached)

        async def one(k, arm, card, result):
            key, answer = None, result["answer"]
            if not answer:
                q,src,_,_ = inputs_by_id[k]
                key, answer = await generate(session, q, src, card["full"])
            return dict(qid=k, arm=arm, key=key, answer=answer, verified=int(key is None),
                        status=card["status"], reason=result["reason"], has_card=int(bool(card["full"])))
        rows = await asyncio.gather(*(one(*x) for x in prepared))
        freeze(directory / "answers.json", rows)
        packet("graphs", rows, {"read":1905})


if __name__ == "__main__":
    asyncio.run(main())
