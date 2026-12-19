"""Audit the reader's actual input. Rejected text is not the final answer."""
import json

from review import HERE, OUT, pairs, read
from score import write


def decisions():
    for part in ("dev", "S", "F"):
        for k, meta, (question, ref), a,b in pairs(part):
            if b["selection"]=="skip":
                continue
            key = b["calls"][0]
            cached = read(OUT/"cache"/(key+".json"))
            payload = json.loads(cached["params"]["messages"][1]["content"])
            choices = payload["候選"]
            assert len(choices)==1
            option, = choices
            pick = json.loads(cached["answer"])["candidate"]
            if b["selection"]=="accept":
                assert pick==1 and b["answer"].endswith(option["結論"])
            else:
                assert pick!=1 and b["answer"]==a["answer"]
            yield dict(qid=k,choice=pick,selection=b["selection"],question_normalized=int(payload["問題"]!=question),
                       request=key,candidate=option["結論"],original_calls=len(a["calls"]),calls=len(b["calls"]))


if __name__=="__main__":
    write(HERE/"decisions.csv",list(decisions()))
