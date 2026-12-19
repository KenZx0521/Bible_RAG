"""Post-hoc component diagnostic. Never feed judgements to the serving or evaluation runner."""
import asyncio
import json
import os
from pathlib import Path
import re
from unittest.mock import patch

from plan_review import HERE, OUT, csvrows, read
from score import write
from ragcommon import routing
from utils import semantic_plan as planner


def restore(source):
    raw = source["context"].partition("\n")[2]
    content = re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】", r"**\1** ", raw)
    return dict(content=content, start_key=source["start_key"])


async def main():
    build = read(OUT/"candidate.json")["build"]
    lexicon = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/build/"routing_lexicon.json"))
    flips = {}
    for pair in csvrows(HERE/"consistency.csv"):
        for left, right in (("original","variant"), ("variant","original")):
            if (pair[left+"_intent"],pair[right+"_intent"]) != ("0","1"):
                continue
            if pair[left+"_tasks"] != "title" or pair[right+"_tasks"] != "title":
                continue
            target, subject = pair[left+"_subject"], pair[left+"_target"]
            if (subject,target) == (pair[right+"_subject"],pair[right+"_target"]):
                flips[pair[left]] = (subject,target)
    output = []
    for proposal in read(OUT/"readings.json"):
        k = proposal["qid"]
        a, b = [read(OUT/arm/(k+".json")) for arm in ("base","candidate")]
        cache = read(OUT/"cache"/(b["calls"][-1]+".json"))
        args = json.loads(cache["params"]["messages"][-1]["content"])
        sources = [restore(s) for s in b["sources"]]
        question, draft = a["question"], a["answer"]
        original = planner.Plan.model_validate_json(cache["answer"])
        assert all(proposal[key] == val for key,val in original.model_dump().items())
        async def replay(plan):
            with patch.object(planner, "_read", return_value=plan) as reader:
                answer, trace = await planner.check(question, draft, sources, lexicon)
                reader.assert_awaited_once_with(question, args["人物"])
                return answer, json.loads(json.dumps(trace))
        answer, trace = await replay(original)
        assert answer == b["answer"] and trace == b["retrieval_stats"]["semantic_plan"], k
        if k not in flips:
            continue
        subject, target = flips[k]
        corrected = original.model_copy(update=dict(subject=subject, target=target))
        after, info = await replay(corrected)
        # Check whether even the underlying title rules can supply a proof with known roles.
        available = planner.kin_paths.verses_for(sources, set(), None)
        scope = planner.parts._scope(question, available)
        supporting = scope if re.search("只|僅|單|限|不得|不可", question) else available
        binding = planner.roles.Binding(subject,target,("affinity",),side=planner._side(question))
        proofs = (planner.roles._title(binding, scope, supporting, draft, lexicon)
                  or planner._sister_path(binding, scope, draft, lexicon)
                  or planner._marriage(binding, scope, draft))
        output.append(dict(qid=k,subject=subject,target=target,before=trace["status"],after=info["status"],
                           changed=int(after != answer),underlying_proof=int(bool(proofs))))
    assert len(output)==len(flips)>0
    write(HERE/"direction_probe.csv",output)
    print("Matched all original traces. Direction-only probe:",output)


if __name__ == "__main__":
    asyncio.run(main())
