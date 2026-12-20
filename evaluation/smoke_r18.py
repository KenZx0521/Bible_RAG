"""Exercise the deployed r18 query options with a lineage and a compound question."""
import json
import sys
from urllib.request import Request, urlopen

from smoke_r17 import BUILD, FLAGS

REVIEW = ("use_entity_resolution", "use_subquestion_check", "use_selective_review")
FAMILY = "《歷代志上》第六章說到一位負責歌唱的希幔。按他的家譜，撒母耳是他的哪位長輩？"
PARTS = "根據《提摩太後書》第四章，底馬去了哪裏？革勒士又去了哪裏？提多又去了哪裏？"


def check(base):
    def call(path, **body):
        payload = json.dumps(body).encode() if body else None
        req = Request(base + path, payload, {"Content-Type": "application/json"})
        with urlopen(req, timeout=180) as response:
            return json.load(response)

    health = call("/api/v1/health")
    assert health["status"] == "ok" and all(health["services"][k] for k in ("postgres", "qdrant", "llm"))
    graph, handshake = health["graph"], health["handshake"]
    assert health["build_id"] == graph["build_id"] == handshake["build_id"] == BUILD
    assert graph["complete"] and graph["state"] == "ready"
    assert handshake["ok"] and handshake["strict"] and not handshake["mismatches"]
    props = call("/openapi.json")["components"]["schemas"]["QueryRequest"]["properties"]
    assert all(props[key]["default"] is False for key in FLAGS + REVIEW)
    print(base, BUILD, "ready, 15 flags off by default")

    def query(q, **options):
        row = call("/api/v1/query", question=q, **options)
        assert row["sources"] and all(s["build_id"] == BUILD for s in row["sources"])
        answer = row.get("answer") or ""
        assert bool(answer) != options.get("retrieval_only", False) and "生成回答時發生錯誤" not in answer
        return answer, row["retrieval_stats"].get("evidence_review")

    enabled = dict.fromkeys(REVIEW, True)
    assert not query(FAMILY, retrieval_only=True, **enabled)[1]
    assert not query(FAMILY)[1]
    print("retrieval only and default ok")
    text, audit = query(FAMILY, **enabled)
    assert audit["method"] == "lineage" and audit["calls"] == 0, audit
    assert "祖父" in text and audit["units"] == ["1ch.6.33", "1ch.6.34"], (text, audit)
    print("lineage", text)
    text, audit = query(PARTS, use_subquestion_check=True)
    assert audit["method"] == "parts" and len(audit["questions"]) == 3, audit
    assert audit["calls"] in (1, 2) and audit["status"] not in ("invalid", "unavailable"), audit
    assert all(name in text for name in ("帖撒羅尼迦", "加拉太", "撻馬太")), text
    print("three destinations", audit["status"], audit["calls"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O for release checks.")
    check(sys.argv[1].rstrip("/"))
