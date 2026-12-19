"""Generate blinded packets only for changed development answers, and every new pair."""
import json
import sys

from path_review import HERE, OUT, read, sha, matched, pack

ROOT=OUT/"series"


def revision(part):
    if part=="J":
        raw=(HERE/"transfer.md").read_text()
        assert sha(raw)==read(HERE/"series_lock.json")["panel"]
        for item in json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0]):
            k=item["qid"]
            ref=(item["question"],item["answer"]+" "+" ".join(item["units"]))
            a,b=[read(ROOT/side/(k+".json")) for side in ("base","candidate")]
            assert ref[0]==a["question"]==b["question"]
            assert [s["id"] for s in a["sources"]]==[s["id"] for s in b["sources"]]
            yield k,dict(item,cluster=item["group"]),ref,a,b
    else:
        for p in ("dev","N"):
            for k,item,ref,_,a in matched(p):
                b=read(ROOT/"candidate"/(k+".json"))
                assert ref[0]==a["question"]==b["question"]
                assert [s["id"] for s in a["sources"]]==[s["id"] for s in b["sources"]]
                yield k,item,ref,a,b


if __name__=="__main__":
    part=sys.argv[1]
    assert part in ("changed","J")
    pack(part,revision,ROOT,part=="changed")
