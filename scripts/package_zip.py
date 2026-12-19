"""Package the clean Card 02 PoC ZIP archive into submissions/02_PoC_Repository.zip."""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_ZIP = ROOT / "submissions" / "02_PoC_Repository.zip"
OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)

EXCLUDE_DIRS = {"node_modules", "__pycache__", ".pytest_cache", ".git", "submissions"}
EXCLUDE_SUFFIXES = {".db", ".pyc", ".log"}


def build_zip() -> Path:
    count = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(ROOT)
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if path.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            zf.write(path, arcname=f"lifelane/{rel.as_posix()}")
            count += 1
    size_mb = OUT_ZIP.stat().st_size / (1024 * 1024)
    print(f"Packaged {count} files -> {OUT_ZIP} ({size_mb:.2f} MB)")
    return OUT_ZIP


if __name__ == "__main__":
    build_zip()
