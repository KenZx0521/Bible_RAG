"""Verify the frozen versions without modifying the workspace or storing duplicate backend sources."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

from review import HERE, read


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(stage, work=None):
    lock=read(HERE/(stage+".json"))
    for name,expected in lock["code"].items():
        path=Path(name)
        if work and (work/name).exists():
            path=work/name
        assert digest(path)==expected, (stage,name)
    print(stage,len(lock["code"]),"source hashes OK")


if __name__=="__main__":
    check("final_lock")
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for name in ("backend/utils/kg/kin_semantic.py","backend/routers/query.py","backend/utils/grounding.py"):
            (root/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy(name,root/name)
        for patch,version,stage in [("direction","final_lock","chapter_lock"),("chapter","chapter_lock","freeze")]:
            path=HERE/(patch+".patch")
            assert digest(path)==read(HERE/(version+".json"))["patch"]
            subprocess.run(["patch","--batch","-R","-s","-p1","-i",str(path)],cwd=root,check=True)
            check(stage,root)
