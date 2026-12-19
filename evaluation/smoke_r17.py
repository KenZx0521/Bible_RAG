"""Check the deployed r17 API with four requests against a known genealogy."""
import json
import sys
from urllib.request import Request, urlopen

FLAGS = (
    "use_local_kin", "use_grounded_answer", "use_kin_witness", "use_kin_semantics",
    "use_kin_paths", "use_kin_extract", "use_kin_bridge", "use_answer_verify",
    "use_answer_parts", "use_answer_roles", "use_semantic_plan", "use_bidirectional_kin",
)
BUILD = "b20261218_cea0f690"
FORWARD = "按《歷代志上》第七章，亞米忽該怎麼稱呼拉但？"
REVERSE = "按《歷代志上》第七章，亞米忽是拉但的什麼人？"


def check(base):
    def call(path, **body):
        data = json.dumps(body).encode() if body else None
        req = Request(base + path, data, {"Content-Type": "application/json"})
        with urlopen(req, timeout=180) as response:
            return json.load(response)

    health = call("/api/v1/health")
    assert health["status"] == "ok" and all(health["services"][k] for k in ("postgres", "qdrant", "llm"))
    handshake, graph = health["handshake"], health["graph"]
    assert handshake["strict"] and handshake["ok"] and not handshake["mismatches"]
    assert health["build_id"] == graph["build_id"] == handshake["build_id"] == BUILD
    assert graph["state"] == "ready" and graph["complete"]
    schema = call("/openapi.json")["components"]["schemas"]["QueryRequest"]
    for flag in FLAGS:
        assert schema["properties"][flag]["default"] is False, flag
    print(base, BUILD, "ready, 12 flags off by default")
    for retrieval in (True, False):
        result = call("/api/v1/query", question=FORWARD, **({"retrieval_only": True} if retrieval else {}))
        assert result["sources"] and not result["retrieval_stats"].get("bidirectional_kin")
        assert bool(result.get("answer")) != retrieval
        assert "生成回答時發生錯誤" not in (result.get("answer") or "")
        print("retrieval_only" if retrieval else "default", "ok")
    for question, conclusion, title in (
        (FORWARD, "拉但是亞米忽的父親", "父親"),
        (REVERSE, "亞米忽是拉但的兒子", "兒子"),
    ):
        result = call("/api/v1/query", question=question, use_bidirectional_kin=True)
        trace = result["retrieval_stats"]["bidirectional_kin"]
        assert trace["status"] in ("kept", "corrected") and trace["title"] == title, trace
        assert trace["conclusion"] == conclusion and "1ch.7.26" in trace["units"]
        assert conclusion in result["answer"] and "7:26" in result["answer"], result["answer"]
        print(trace["status"], title, "1ch.7.26")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O for release checks.")
    check(sys.argv[1].rstrip("/"))
