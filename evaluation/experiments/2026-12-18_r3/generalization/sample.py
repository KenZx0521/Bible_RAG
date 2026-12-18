"""Build a text-only set without interrogating the candidate router or graph."""
import hashlib
import itertools
import json
from collections import defaultdict
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
STORE = Path("/mnt/ollama-data/bible_rag_store")
TEXT = STORE / "layers/text/text@247eafe44b02"
BOOKS = {"gen": "創世記", "exo": "出埃及記", "1ch": "歷代志上", "1sa": "撒母耳記上"}
LIST = re.compile(r"(?:^|[，。；：])([一-鿿‧]{2,7})的兒子是([^，。；：]+)")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(path, data):
    value = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text() != value:
            raise ValueError(f"Frozen content changed: {path}")
    else:
        path.write_text(value)


def exclusions():
    old = EXP / "2026-11-03_kg_walk_eval"
    loader = (f"import json,sys;sys.path.insert(0,{str(old)!r});from complex_eval import load_questions;"
              "print(json.dumps(load_questions()))")
    dev = json.loads(subprocess.check_output(["evaluation/.venv/bin/python", "-B", "-c", loader]))
    assert len(dev) == 113
    auto = EXP / "2026-12-17_kin_auto"
    files = [Path("ground_truth.json"), Path("ground_truth.v2.json"),
             STORE / "reports/complex_v3_20261206/final/questions_v3.json",
             auto / "fresh_truth.json", EXP / "2026-12-17_kin_evidence/truth.json",
             EXP / "2026-12-17_kin_events/role_paths.json", EXP / "2026-12-17_kin_checked/extra_links.json",
             EXP / "2026-12-17_kin_checked/transfer_scores.json"]
    seen = [json.dumps(obj, ensure_ascii=False, sort_keys=True)
            for obj in [dev] + [json.loads(f.read_text()) for f in files]]
    seen.extend(f.read_text() for f in sorted(Path("backend/tests").rglob("test_*.py")))
    seen.append((EXP / "2026-12-17_kin_events/variations.tsv").read_text())
    overlay = (auto / "overlay.txt").read_text()
    seen.append(overlay)
    with (STORE / "layers/graph/graph@46c0eefacbf2/kg_nodes.jsonl").open() as stream:
        for line in stream:
            r = json.loads(line)
            if r["kind"] == "Person" and r["id"] in overlay:
                seen.extend(r["props"]["surfaces"])
    return "\n".join(seen)


def families():
    spans = defaultdict(set)
    with (TEXT / "name_spans.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["region"] == "body":
                spans[row["container_id"]].add(row["surface"])
    with (TEXT / "verse_units.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            key = row["unit_key"]
            for m in LIST.finditer(row["text"]):
                names = re.split("[、和與]", m[2])
                all_names = [m[1], *names]
                if (len(set(all_names)) == len(all_names)
                        and all(len(n) > 1 and n in spans[key] for n in all_names)):
                    yield key, m[1], names


def sample(rows, seen):
    questions, truth, used = {}, {}, set()
    n = 0
    for unit, p, names in rows:
        for a, b in itertools.pairwise(names):
            group = {p, a, b}
            if used & group or any(x in seen for x in group):
                continue
            used.update(group)
            n += 1
            key = f"S{n:02}"
            book = BOOKS[unit.split(".")[0]]
            questions[key + "a"] = f"{a}和{b}是甚麼親屬關係？"
            questions[key + "b"] = f"{b}跟{a}之間有什麼親屬關係？"
            questions[key + "c"] = f"在{book}記載的{p}的兒子名單中，緊接在{a}之後的是誰？他和{a}是什麼關係？"
            questions[key + "d"] = (f"單憑{a}和{b}都是{p}的兒子，能斷定他們的母親是同一人嗎？" if n % 2
                                    else f"家譜把{a}列在{b}之前，光憑這個順序就能確定{a}是哥哥嗎？")
            truth[key] = dict(names=[p, a, b], units=[unit], relation="兄弟", next=b,
                              insufficient="同母" if n % 2 else "長幼")
            break
    by_chapter = defaultdict(list)
    parents = defaultdict(set)
    for unit, p, names in rows:
        chapter = unit.rsplit(".", 1)[0]
        by_chapter[chapter].append((unit, p, names))
        for child in names:
            parents[chapter, child].add(p)
    taken = set()
    for unit, g, names in rows:
        chapter = unit.rsplit(".", 1)[0]
        candidates = [(u, p, x) for u, p, kids in by_chapter[chapter] if p in names
                      for x in kids if x not in seen and x not in used and len(parents[chapter, x]) == 1]
        for (u, p, a), (v, q, b) in itertools.combinations(candidates, 2):
            if (g in taken or len({g, p, q, a, b}) != 5
                    or any(len(parents[chapter, x]) != 1 for x in (p, q))):
                continue
            used.update((a, b))
            taken.add(g)
            key = f"C{len(taken):02}"
            questions[key + "a"] = f"{a}和{b}是甚麼親屬關係？"
            questions[key + "b"] = f"{b}跟{a}之間有什麼親屬關係？"
            truth[key] = dict(names=[g, p, q, a, b], units=[unit, u, v], relation="堂兄弟")
            break
    assert len(set(questions.values())) == len(questions) and not any(q in seen for q in questions.values())
    return questions, truth


def manifest():
    src = sorted(Path("backend").rglob("*.py"))
    files = [p for p in src if not set(p.parts) & {"tests", ".venv", "__pycache__"}]
    files += sorted(Path("packages/ragcommon").rglob("*.py"))
    return dict(backend=hashlib.sha256("".join(f"{p}:{sha(p)}\n" for p in files).encode()).hexdigest(),
                **{p.name: sha(p) for p in (Path(__file__), HERE / "design.md", HERE / "questions.json",
                                             HERE / "truth.json", TEXT / "verse_units.jsonl", TEXT / "name_spans.jsonl",
                                             HERE.parent / "pairs.py")})


if __name__ == "__main__":
    seen = exclusions()
    qs, refs = sample(list(families()), seen)
    for name, data in (("questions", qs), ("truth", refs)):
        freeze(HERE / f"{name}.json", data)
    freeze(HERE / "freeze.json", manifest())
    print(len(qs), "questions", len(refs), "groups")
