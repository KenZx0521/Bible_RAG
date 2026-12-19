"""Match rewordings to their originals using only the anonymous packet number."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = Path("evaluation/results_answer_roles_20261219")


def items():
    raw = (ROOT / "rephrase.md").read_text()
    assert hashlib.sha256(raw.encode()).hexdigest() == json.loads(
        (ROOT / "rephrase_lock.json").read_text())["rephrase.md"]
    packets = json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(packets) == 7 and {r["packet"] for r in packets} == set(range(1,8))
    result = {}
    for row in sorted(packets, key=lambda r:r["packet"]):
        n = row["packet"]
        text = (OUT / "anon"/"dev"/f"{n:02d}.txt").read_text()
        q, ref = text.split("\n\n")[:2]
        for style in ("near","free"):
            assert row[style] != q[2:]
            result[f"L{len(result)+1:02d}"] = dict(original=q[2:], question=row[style], ref=ref[3:],
                eligible=style, cluster=f"LG{n:02d}", kind="paraphrase")
    return result
