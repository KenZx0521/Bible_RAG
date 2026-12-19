"""Display only discordant anonymised grades, before consulting condition labels."""
from blind import HERE, OUT


def judgments(name):
    rows = (HERE / f"review_{name}.tsv").read_text().splitlines()
    return dict(line.split(maxsplit=1) for line in rows)


if __name__=="__main__":
    a,b=judgments("A"),judgments("B")
    assert len(a)==len(b)==275 and a.keys()==b.keys()
    for q in (OUT / "archive/A.txt").read_text().split("\n\n"):
        printed=False
        question,ref,*body=q.splitlines()
        for line in body:
            k=line[:12]
            if k in a and a[k][:2]!=b[k][:2]:
                if not printed:
                    print(question)
                    printed=True
                print(k, a[k], "/", b[k])
                print(line[13:])
