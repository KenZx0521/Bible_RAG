"""Check an isolated rebuild against the December 2026 thesis snapshot.

Run from the repository root with scripts/.venv/bin/python. Reads files only.
The release hash excludes vector attachments, so check those independently.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ragdata/src"), str(ROOT / "packages")]
from ragdata.store import attach, verify_layer  # noqa: E402

EXPERIMENT = ROOT / "evaluation/experiments/2026-12-17_kg_ablation"
BUILD = "b20261103_615c1ceb"
# SHA-256 of releases/{BUILD}.json, including the build date and release_sha.
RELEASE = "bbb4ed948bc098fdd6db65bebb841d145d00bb9163305512b7cf3ba38230fa0f"
VECTORS = {
    "vectors.npy": "870ca1fc695585a592fc3b31dbeee8fd90e1e14779e1937aa94b1f8c736e579c",
    "vector_index.jsonl": "433005ba2a8dc91842c2ca6934c79306db648f1bf55cd258134b83acf3022714",
    "probe_vectors.json": "7f0ac407c2abe5362d40d70648c293757db839ae122c1bbed3c3aea3e2d7c764",
}
# Raw retrieval archives are local. These hashes cover candidate order and scores.
RAW_RETRIEVAL = {
    "v3.jsonl": "e373a4cf5f676b90f45e1a14a1fdc5adf6b7a05094b32860cfb51bbee50bc74c",
    "gt.jsonl": "b052de46c6a2ae2d22a00ea8a51709685721f4d6bd223805e118481940ef3a98",
    "dev.jsonl": "9afab702b4a334d4ee4cb1a136a24db23ab0b3d6d952b5f440e8b7a42bb2b435",
}


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_build(store):
    report = read(store / "pipeline.json")
    require(report["pass"] is True, f"Pipeline stopped at {report.get('stopped')}")
    run = report["release"]
    require(run["build_id"] == BUILD, f"Got {run['build_id']}, expected {BUILD}. Use --date 20261103.")
    require(run["existed"] is False, "Release already existed")
    data = (store / "releases" / f"{BUILD}.json").read_bytes()
    require(hashlib.sha256(data).hexdigest() == RELEASE, "Release differs from thesis snapshot")
    release = json.loads(data)
    versions = {k: v for k, v in release["layers"].items() if v}
    require(run["release_sha"] == release["release_sha"] and run["layers"] == versions
            and report["layers"].keys() == versions.keys(), "Pipeline and release disagree")
    for name, version in versions.items():
        entry = report["layers"][name]
        require(entry["reused"] is False and entry["version"] == version, f"Reused or wrong {name}")
        manifest, _ = verify_layer(store / "layers" / name / version)
        require(manifest["digest"] == release["layer_digests"][name]
                and manifest["files"] == entry["files"], f"{version} does not match release and report")
    vector_dir = store / "layers/emb" / versions["emb"]
    attachment, _ = attach.read_attachment(vector_dir, "vectors")
    require(attachment.file_shas == report["layers"]["emb"]["vectors"] == VECTORS,
            "Vector bytes differ. Check numeric tolerances separately with G-ENC.")
    print(f"{BUILD} matches all {len(versions)} layers and vector files. No layers reused.")
    if not report["gt"]["gates"]["G-GT.locality"]:
        print("Warning: G-GT.locality flagged quotes outside gold verses. See ragdata gt gate.")
    return release


def check_projection(path, release):
    report = read(path)
    gates = {gate["name"]: gate for gate in report["gates"]}
    expected = {"G-SCHEMA.pg"} | {f"G-PROJ.C{i}" for i in (1, 2, 3, 4, 5, 6, 8)}
    require(report["build_id"] == BUILD and report["pass"] is True and gates.keys() == expected
            and len(report["gates"]) == len(expected) and all(g["pass"] is True for g in gates.values()),
            f"Incomplete or failed projection report {path}")
    require(gates["G-PROJ.C4"]["observed"]["points"] == release["counts"]["embedding_records"]
            and gates["G-PROJ.C8"]["observed"]["kg_sha256"] == release["contracts"]["kg_meta.json"],
            f"Vector count or graph hash mismatch in {path}")
    print(f"{path} matches all {len(expected)} projection checks.")


def scores(path):
    by_id = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["dataset"], row["qid"]
            require(key not in by_id, f"Duplicate {key} in {path}")
            # A fresh retrieval run has no answer judgments.
            by_id[key] = {k: v for k, v in row.items() if not k.endswith("_correct")}
    return by_id


def check_retrieval(folder):
    require(read(folder / "run.json") == read(EXPERIMENT / "run.json"), "Retrieval run settings differ")
    expected, actual = scores(EXPERIMENT / "scores.csv"), scores(folder / "scores.csv")
    require(expected.keys() == actual.keys(), "Retrieval question IDs differ")
    changed = [k for k in expected if expected[k] != actual[k]]
    require(not changed, f"Retrieval differences on {len(changed)} rows, first five {changed[:5]}")
    print(f"All {len(actual)} retrieval rows match by dataset and question ID. Answer grades excluded.")
    for name, expected_hash in RAW_RETRIEVAL.items():
        require(hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected_hash,
                f"Raw retrieval file differs despite matching metrics: {name}")
    print("All three raw retrieval files match the archived bytes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path, help="Directory with layers/, releases/ and pipeline.json")
    parser.add_argument("--projection", type=Path, action="append", default=[], help="ragdata verify report")
    parser.add_argument("--retrieval", type=Path, help="New ABLATION_DIR after metrics.py")
    args = parser.parse_args()
    try:
        release = check_build(args.store)
        for path in args.projection:
            check_projection(path, release)
        if args.retrieval:
            check_retrieval(args.retrieval)
    except (KeyError, OSError, ValueError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Check failed: {exc}\n")


if __name__ == "__main__":
    main()
