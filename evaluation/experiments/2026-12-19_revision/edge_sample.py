"""Anonymised graph review sample. No question scores enter the sampling frame."""
import itertools
import random
from collections import defaultdict
from blind import OUT, save, sha
from evidence import inputs
from links import LinkedGraph
from family import Family


def main():
    seed=random.Random(20261219)
    old=Family("original")
    new=LinkedGraph(*inputs())
    before=set(old.edges.values())
    after=set(new.edges.values())
    picked=[]
    def take(group, graph, edges):
        for e in edges:
            picked.append((group, graph, e.a,e.b, e.op, list(e.units)))
    added=sorted(after-before, key=repr)
    stable=sorted(before & after, key=repr)
    take("new",new,added)
    take("old",old,sorted(before-after, key=repr))
    take("stable",new,seed.sample(stable, len(added)))
    for change in new.changes:
        if change["rule"] in ("parallel_sons","royal_alias","royal_fragment"):
            picked.append(("merged",old,change["a"],change["b"],"I",list(change["units"])))
    pairs=set()
    for name, group in new.by_name.items():
        for a,b in itertools.combinations(sorted(group),2):
            if new.people[a]["mention_units"] and new.people[b]["mention_units"]:
                pairs.add((a,b))
    for a,b in seed.sample(sorted(pairs), 24):
        picked.append(("separate",new,a,b,"I",[]))
    seed.shuffle(picked)
    mapping, blocks=[], []
    for group, graph, x,y,kind,units in picked:
        op={"I":"同一人？","P":"甲是乙的親代？","B":"手足？","S":"配偶？"}[kind]
        # Show two other mentions per endpoint as identity context, whenever available.
        def examples(pid):
            return list(dict.fromkeys(graph.people[pid]["mention_units"]))[:2]
        a,b=examples(x),examples(y)
        code=sha(str((group,x,y,kind,units)))[:10]
        mapping.append(dict(id=code, group=group, a=x,b=y, type=kind,units=units))
        blocks.append(f'{code} {op} 甲{graph.name(x)} {",".join(a)} 乙{graph.name(y)} {",".join(b)}\n'
                      +"\n".join(f"{u} {graph.verses[u]}" for u in dict.fromkeys(a+b+units)))
    assert len({m["id"] for m in mapping}) == len(mapping)
    save(OUT/"edge/key.json",mapping)
    (OUT/"edge/read.txt").write_text("\n\n".join(blocks)+"\n")
    print("Edges added/changed, removed/changed, unchanged, same-name pairs, reviews",len(added),
          len(before-after),len(stable),len(pairs),len(mapping))


if __name__=="__main__":
    main()
