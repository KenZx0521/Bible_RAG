"""Local paired rag_query replay. Preserve exact inputs/outputs privately, never send answer keys."""
import asyncio
import fcntl
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import httpx
import collect
import generate
from serving import startup, context, graph
from models.request import QueryRequest
from routers.query import rag_query
from utils.llm import get_llm_client

HERE = Path(__file__).resolve().parent
OUT = Path(os.getenv('GROUNDING_DIR', 'evaluation/results_grounding_20261219'))
CURRENT = ContextVar('calls')
STRATEGIES = ['event_registry','graph_walk','kin_card','kin_read']


def read(p):
    return json.loads(p.read_text())


def save(p, obj):
    s = json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2)
    if p.exists() and p.read_text()!=s:
        raise ValueError(f'Frozen result changed: {p}')
    p.write_text(s)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def version():
    return {str(f):hashlib.sha256(f.read_bytes()).hexdigest()
            for d in ('backend/routers','backend/utils','backend/models','packages/ragcommon')
            for f in sorted(Path(d).rglob('*.py'))}


def questions(part):
    if part=='holdout':
        assert read(OUT/'candidate.json')['code']==version()
        rows=json.loads((HERE/'holdout.md').read_text().split('```json')[1].split('```')[0])
        return {r['qid']:r['question'] for r in rows}
    data={r['id']:r['question'] for r in read(collect.QUESTIONS)['questions']}
    data.update({r['qid']:r['question'] for r in read(HERE.parent/'2026-12-19_revision/pilot.json')})
    assert len(data)==188
    return data


async def run(http, part, arms, replay_one=None):
    folder=OUT/'cache'
    folder.mkdir(exist_ok=True,parents=True)
    client=get_llm_client()
    original=client.chat_json
    jobs={}
    async def once(kind, params):
        key=digest(json.dumps([kind,params],sort_keys=True))
        CURRENT.get().append(key)
        async def call():
            # Multiple replay processes can discover the same prompt at once.
            with (folder/(key+'.lock')).open("a") as lock:
                while True:
                    try:
                        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        await asyncio.sleep(.25)
                    else:
                        break
                return await load_or_generate()

        async def load_or_generate():
            dst=folder/(key+'.json')
            if dst.exists():
                cached=read(dst)
                assert digest(json.dumps([cached["kind"],cached["params"]],sort_keys=True))==key
                return cached['answer']
            if arms==["local"]:
                raise RuntimeError("Local-only comparison must reuse a frozen prompt")
            if kind=='final':
                res=await http.post(generate.URL+'/chat/completions',json=params)
                obj=res.raise_for_status().json()
                item=obj['choices'][0]
                text=item['message']['content'] or ''
                usage=obj['usage']
                finish=item['finish_reason']
            else:
                text=await original(**params)
                usage=None
                finish=None
            save(dst,dict(params=params,answer=text,kind=kind,usage=usage,finish=finish))
            return text
        if key not in jobs:
            jobs[key]=asyncio.create_task(call())
        return await jobs[key]

    async def final(messages, **kwargs):
        return await once('final',dict(generate.OPTIONS,messages=messages))

    async def structured(messages,schema,**kwargs):
        kwargs.update(messages=messages,schema=schema)
        return await once('read_or_order',kwargs)

    gate=asyncio.Semaphore(18 if "base" not in arms else 8)
    qs=questions(part)
    done=0
    async def one(k,q):
        nonlocal done
        async with gate:
            for arm in arms:
                dst=OUT/arm/(k+'.json')
                if dst.exists():
                    assert read(dst)['question']==q
                    continue
                calls=[]
                CURRENT.set(calls)
                if replay_one is not None:
                    save(dst,await replay_one(k,q))
                    continue
                extra={"base":{}, "candidate":{"use_grounded_answer":True},
                       "local":{"use_local_kin":True}}[arm]
                req=QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=STRATEGIES,
                    use_keyword_slot=True,fusion_alpha=0.3,include_context=True,use_r3_evidence=True,**extra)
                assert all(getattr(req,name)==value for name,value in extra.items())
                response=await rag_query(req)
                s=response.retrieval_stats
                assert response.sources and '生成回答時發生錯誤' not in response.answer, k
                assert not s.strategy_errors, (k,s.strategy_errors)
                save(dst,dict(qid=k,question=q,calls=calls,**response.model_dump(exclude_none=True)))
            done+=1
            if done%10==0 or done==len(qs):
                print(part,arms,done,'/',len(qs),flush=True)
    with patch.object(client,'chat',final),patch.object(client,'chat_json',structured):
        await asyncio.gather(*(one(k,q) for k,q in qs.items()))


async def main(part,arms):
    cfg=collect.settings
    assert cfg.rag_env=='staging' and cfg.rag_build_id=='b20261218_cea0f690'
    assert cfg.llm_provider=='vllm' and cfg.vllm_base_url+'/v1'==generate.URL and cfg.vllm_model==generate.MODEL
    assert cfg.rag_gen_card and cfg.rag_regnal_card
    async with httpx.AsyncClient(timeout=240,trust_env=False) as http:
        models=(await http.get(generate.URL+'/models')).raise_for_status().json()['data']
        model=next(m['root'] for m in models if m['id']==cfg.vllm_model)
        assert model.endswith('ee0ef6023621cff504d758262d4e04895a5af4a2')
        collect.embedder.init_model()
        collect.reranker.init_reranker()
        fp=dict(bge_m3=collect.embedder.get_fingerprint(),reranker=collect.reranker.get_fingerprint())
        assert fp==read(HERE.parent/'2026-12-17_kg_ablation/run.json')['encoders']
        for arm in arms:
            assert arm in ('base','candidate','local')
            (OUT/arm).mkdir(parents=True,exist_ok=True)
            if part=='dev':
                save(OUT/(arm+'.json'),dict(code=version(),model=model,encoders=fp,options=generate.OPTIONS,
                                            build=cfg.rag_build_id,plan=collect.sha(HERE/'plan.md')))
        try:
            await startup.run(fp)
            assert context.active().build.build_id==cfg.rag_build_id and (await graph.usable()).ready
            if part=="conservative":
                from conservative import replay
                await replay()
            elif part=="paired":
                from paired import replay
                await replay()
            else:
                await run(http,part,arms)
        finally:
            await startup.stop()


if __name__=='__main__':
    asyncio.run(main(sys.argv[1],sys.argv[2:]))
