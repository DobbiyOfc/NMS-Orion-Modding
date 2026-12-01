"""Reproducible SDK release packager for OrionCore (`dist/OrionCore-v<VERSION>-win64.zip`).

Uses a strict allowlist/exclusion filter so personal saves, Steam IDs, local
`.orionproj` developer paths, SQLite runtime DBs, debug symbols, and GPL-2.0
third-party binaries (`wav2wem.exe`) are never bundled into release archives.
"""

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
    "VERSION",
    "requirements.txt",
    "CMakeLists.txt",
    "build.bat",
    "orion.bat",
    "third_party_licenses",
    "runtime/OrionCore.dll",
    "runtime/winmm.dll",
    "runtime/OrionInjector.exe",
    "sdk",
    "toolchain",
    "docs",
)

SKIP_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "archive_v3",
    "dist",
    ".build",
    "saves",
    "backups",
    "live_telemetry",
    "orion_saves",
    "ActiveProbeMod",
    "LiveFuzzerMod",
    "orion_core",
    "orion_reflect",
}

SKIP_SUFFIXES = {".orionproj", ".pdb", ".lib", ".exp", ".obj", ".db", ".bak", ".tmp", ".log", ".pyc"}
SKIP_EXACT_NAMES = {"wav2wem.exe"}


def _should_skip(item: Path) -> bool:
    if SKIP_PARTS & set(item.parts):
        return True
    if item.suffix.lower() in SKIP_SUFFIXES:
        return True
    if item.name.lower() in SKIP_EXACT_NAMES:
        return True
    return False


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
                    if item.is_file() and not _should_skip(item):
                        zf.write(item, arcname=str(item.relative_to(ROOT)).replace("\\", "/"))
                        file_count += 1

    sha = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    (DIST_DIR / f"OrionCore-v{VERSION}-win64.sha256").write_text(f"{sha}  {out_zip.name}\n", encoding="utf-8")
    print(f"[package_release] Created {out_zip} ({file_count} files, sha256={sha[:16]}...)")
    return out_zip


if __name__ == "__main__":
    package_release()
