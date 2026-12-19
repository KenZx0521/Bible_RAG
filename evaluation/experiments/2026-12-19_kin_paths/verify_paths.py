"""Authenticate both program versions. Apply the reverse diff only to a temporary copy."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
from path_review import HERE, read


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__=="__main__":
    a,b=[read(HERE/name) for name in ("freeze.json","series_lock.json")]
    for lock,files in [(a,dict(holdout="holdout.md",plan="plan.md",replay="replay_paths.py")),
                       (b,dict(panel="transfer.md",plan="series_plan.md",first="freeze.json",
                               runner="series_replay.py",original="replay_paths.py",patch="series.patch"))]:
        for key,name in files.items():
            assert lock[key]==digest(HERE/name)
        assert lock["engine"]==digest(HERE.parent/"2026-12-19_grounding/run.py")
    files={str(p):digest(p) for folder in ("backend/routers","backend/utils","backend/models","packages/ragcommon")
           for p in Path(folder).rglob("*.py")}
    final=read(HERE/"final_lock.json")
    assert final["code"]==files
    assert final["series"]==digest(HERE/"series_lock.json")
    assert final["patch"]==digest(HERE/"audit.patch")
    assert final["runner"]==digest(HERE/"final_run.py")
    with tempfile.TemporaryDirectory() as d:
        target=Path("backend/utils/kg/kin_paths.py")
        copy=Path(d)/target
        copy.parent.mkdir(parents=True)
        shutil.copyfile(target,copy)
        other=Path("backend/utils/kg/kin_series.py")
        shutil.copyfile(other,Path(d)/other)
        subprocess.run(["patch","--batch","-R","-s","-p1","-i",str(HERE/"audit.patch")],cwd=d,check=True)
        files[str(target)]=digest(copy)
        files[str(other)]=digest(Path(d)/other)
        assert files==b["code"]
        subprocess.run(["patch","--batch","-R","-s","-p1","-i",str(HERE/"series.patch")],cwd=d,check=True)
        del files["backend/utils/kg/kin_series.py"]
        files[str(target)]=digest(copy)
        assert files==a["code"]
        before=read(HERE.parent/"2026-12-19_semantic/final_lock.json")["code"]
        del files[str(target)]
        changed=[n for n in before if before[n]!=files[n]]
        for name in changed:
            dst=Path(d)/name
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(name,dst)
        subprocess.run(["patch","--batch","-R","-s","-p1","-i",str(HERE/"integration.patch")],cwd=d,check=True)
        for name in changed:
            files[name]=digest(Path(d)/name)
        assert before==files
    print("Verified baseline/initial/series/final",len(before),len(a["code"]),len(b["code"]),len(final["code"]))
