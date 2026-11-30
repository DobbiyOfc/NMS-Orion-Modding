"""Reproducible SDK release packager for OrionCore v5.0 (`dist/OrionCore-v5.0.0-win64.zip`)."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DIST_DIR = ROOT / "dist"
_VERSION_FILE = ROOT / "VERSION"
VERSION = _VERSION_FILE.read_text(encoding="utf-8").strip() if _VERSION_FILE.exists() else "5.0.0"

INCLUDE_PATHS = (
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "CMakeLists.txt",
    "runtime/OrionCore.dll",
    "runtime/winmm.dll",
    "runtime/OrionInjector.exe",
    "sdk",
    "toolchain",
    "docs",
)

SKIP_PARTS = {"__pycache__", ".pytest_cache", ".venv", "archive_v3", "dist", ".build"}


def package_release() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    out_zip = DIST_DIR / f"OrionCore-v{VERSION}-win64.zip"
    missing = [rel for rel in INCLUDE_PATHS if not (ROOT / rel).exists()]
    if missing:
        raise FileNotFoundError(
            f"[package_release] Missing required release path(s): {', '.join(missing)}"
        )

    file_count = 0
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in INCLUDE_PATHS:
            src = ROOT / rel
            if src.is_file():
                zf.write(src, arcname=rel)
                file_count += 1
            else:
                for item in sorted(src.rglob("*")):
                    if item.is_file() and not (SKIP_PARTS & set(item.parts)):
                        zf.write(item, arcname=str(item.relative_to(ROOT)).replace("\\", "/"))
                        file_count += 1

    sha = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    (DIST_DIR / f"OrionCore-v{VERSION}-win64.sha256").write_text(f"{sha}  {out_zip.name}\n", encoding="utf-8")
    print(f"[package_release] Created {out_zip} ({file_count} files, sha256={sha[:16]}...)")
    return out_zip


if __name__ == "__main__":
    package_release()
