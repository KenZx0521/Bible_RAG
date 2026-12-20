"""Verify both historical manifests in a temporary copy, leaving the working tree intact."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from subprocess import run
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
P0 = HERE.parent / "2026-12-20_evidence_review"


def manifest(path):
    entries = [line.split("  ", 1) for line in path.read_text().splitlines()]
    return {Path(name): digest for digest, name in entries}


def verify(name, root, files):
    for path, digest in files.items():
        if sha256((root / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} mismatch in {path}")
    print(f"{name} verified ({len(files)} files)")


def main():
    first, second = manifest(P0 / "freeze.sha256"), manifest(HERE / "freeze.sha256")
    verify("Final", ROOT, manifest(HERE / "release.sha256"))
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for path in first.keys() | second.keys():
            (folder / path).parent.mkdir(exist_ok=True, parents=True)
            copyfile(ROOT / path, folder / path)
        for label, patch, files in [("Selective", "restore_screen.patch", second), ("P0", "restore_p0.patch", first)]:
            run(["patch", "-p1", "--batch", "--silent", "--fuzz=0", "-i", str(HERE / patch)],
                cwd=folder, check=True)
            verify(label, folder, files)


if __name__ == "__main__":
    main()
