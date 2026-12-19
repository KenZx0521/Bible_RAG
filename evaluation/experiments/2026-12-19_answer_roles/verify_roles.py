"""Verify both versions by reverting only temporary copies of the changed modules."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
from roles_review import HERE, PREV, read


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    lock = read(HERE/"freeze.json")
    for field, path in (("panel", HERE/"holdout.md"), ("plan", HERE/"plan.md"),
                        ("driver", HERE/"roles_run.py"), ("previous", PREV/"freeze.json"),
                        ("engine", HERE.parent/"2026-12-19_grounding/run.py")):
        assert lock[field] == digest(path), field
    assert read(PREV/"freeze.json")["previous"] == digest(PREV.parent/"2026-12-19_answer_verify/transfer_lock.json")
    for name, value in read(HERE/"rephrase_lock.json").items():
        assert digest(HERE/name)==value, name
    files = {str(p):digest(p) for folder in ("backend/routers","backend/utils","backend/models","packages/ragcommon")
             for p in Path(folder).rglob("*.py")}
    assert files == lock["code"]
    previous = read(PREV/"freeze.json")["code"]
    del files["backend/utils/answer_roles.py"]
    changed = [p for p in previous if files[p] != previous[p]]
    with tempfile.TemporaryDirectory() as tmp:
        for name in changed:
            dest = Path(tmp)/name
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(name, dest)
        subprocess.run(["patch","--batch","-R","-s","-p1","-i",str(HERE/"integration.patch")],cwd=tmp,check=True)
        for name in changed:
            files[name] = digest(Path(tmp)/name)
        assert files == previous
    print("Verified",len(previous),"baseline files and",len(lock["code"]),"experimental files")


if __name__ == "__main__":
    main()
