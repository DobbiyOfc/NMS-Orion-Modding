"""Reproducible release packager for OrionCore, Orion Studio, and Unified Bundle.

Targets:
  - ``core``     -> ``dist/OrionCore-v<VERSION>-win64.zip`` + ``.sha256``
  - ``studio``   -> ``dist/Orion-Studio-v<VERSION>-win64.zip`` + ``.sha256``
  - ``complete`` -> ``dist/NMS-Orion-Complete-v<VERSION>-win64.zip`` + ``.sha256``
  - ``all``      -> builds all three targets

Uses a strict allowlist/exclusion filter so personal saves, Steam IDs, local
`.orionproj` developer paths, SQLite runtime DBs, debug symbols, and GPL-2.0
third-party binaries (`wav2wem.exe`) are never bundled into release archives.
"""

from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path
from typing import Optional, Sequence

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


def _should_skip(item: Path, base_root: Path = ROOT) -> bool:
    try:
        rel_parts = item.relative_to(base_root).parts
    except ValueError:
        rel_parts = item.parts
    if SKIP_PARTS & set(rel_parts):
        return True
    if item.suffix.lower() in SKIP_SUFFIXES:
        return True
    if item.name.lower() in SKIP_EXACT_NAMES:
        return True
    return False


def _write_sha256(out_zip: Path) -> tuple[str, Path]:
    sha = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    sha_path = out_zip.with_suffix(".sha256")
    sha_path.write_text(f"{sha}  {out_zip.name}\n", encoding="utf-8")
    return sha, sha_path


def _iter_core_entries() -> list[tuple[Path, str]]:
    missing = [rel for rel in INCLUDE_PATHS if not (ROOT / rel).exists()]
    if missing:
        raise FileNotFoundError(
            f"[package_release] Missing required release path(s): {', '.join(missing)}"
        )
    entries: list[tuple[Path, str]] = []
    for rel in INCLUDE_PATHS:
        src = ROOT / rel
        if src.is_file():
            entries.append((src, rel))
        else:
            for item in sorted(src.rglob("*")):
                if item.is_file() and not _should_skip(item, base_root=ROOT):
                    entries.append((item, str(item.relative_to(ROOT)).replace("\\", "/")))
    return entries


def _iter_studio_entries(s_dist: Path) -> list[tuple[Path, str]]:
    exe_path = s_dist / "OrionStudio.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(
            f"[package_release] Missing Orion Studio executable at {exe_path}. "
            "Publish Orion Studio before packaging."
        )

    entries: list[tuple[Path, str]] = []
    added_arcnames: set[str] = set()

    for item in sorted(s_dist.rglob("*")):
        if item.is_file() and not _should_skip(item, base_root=s_dist):
            arcname = item.relative_to(s_dist).as_posix()
            entries.append((item, arcname))
            added_arcnames.add(arcname)

    if "LICENSE.txt" not in added_arcnames:
        license_src = s_dist / "LICENSE.txt"
        if not license_src.is_file():
            license_src = ROOT / "studio" / "LICENSE"
        if not license_src.is_file():
            raise FileNotFoundError("[package_release] Missing studio/LICENSE for Orion Studio package.")
        entries.append((license_src, "LICENSE.txt"))
        added_arcnames.add("LICENSE.txt")

    if "THIRD_PARTY_NOTICES.md" not in added_arcnames:
        notices_src = s_dist / "THIRD_PARTY_NOTICES.md"
        if not notices_src.is_file():
            notices_src = ROOT / "THIRD_PARTY_NOTICES.md"
        if notices_src.is_file():
            entries.append((notices_src, "THIRD_PARTY_NOTICES.md"))
            added_arcnames.add("THIRD_PARTY_NOTICES.md")

    if not any(name.startswith("third_party_licenses/") for name in added_arcnames):
        tpl_dir = s_dist / "third_party_licenses"
        if not tpl_dir.is_dir():
            tpl_dir = ROOT / "third_party_licenses"
        if tpl_dir.is_dir():
            for item in sorted(tpl_dir.rglob("*")):
                if item.is_file() and not _should_skip(item, base_root=tpl_dir):
                    arcname = f"third_party_licenses/{item.relative_to(tpl_dir).as_posix()}"
                    if arcname not in added_arcnames:
                        entries.append((item, arcname))
                        added_arcnames.add(arcname)

    return entries


def package_release(dist_dir: Optional[Path] = None) -> Path:
    out_dir = dist_dir or DIST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_zip = out_dir / f"OrionCore-v{VERSION}-win64.zip"
    entries = _iter_core_entries()

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            zf.write(src, arcname=arcname)

    sha, _ = _write_sha256(out_zip)
    print(f"[package_release] Created {out_zip} ({len(entries)} files, sha256={sha[:16]}...)")
    return out_zip


def package_studio(studio_dist: Optional[Path] = None, dist_dir: Optional[Path] = None) -> Path:
    s_dist = studio_dist or (ROOT / "studio" / "dist")
    out_dir = dist_dir or DIST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_zip = out_dir / f"Orion-Studio-v{VERSION}-win64.zip"
    entries = _iter_studio_entries(s_dist)

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            zf.write(src, arcname=arcname)

    sha, _ = _write_sha256(out_zip)
    print(f"[package_release] Created {out_zip} ({len(entries)} files, sha256={sha[:16]}...)")
    return out_zip


def package_complete(
    core_zip: Optional[Path] = None,
    studio_zip: Optional[Path] = None,
    studio_dist: Optional[Path] = None,
    dist_dir: Optional[Path] = None,
) -> Path:
    out_dir = dist_dir or DIST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_zip = out_dir / f"NMS-Orion-Complete-v{VERSION}-win64.zip"

    default_core_zip = out_dir / f"OrionCore-v{VERSION}-win64.zip"
    default_studio_zip = out_dir / f"Orion-Studio-v{VERSION}-win64.zip"
    s_dist = studio_dist or (ROOT / "studio" / "dist")

    resolved_core_zip = core_zip if core_zip is not None else (
        default_core_zip if default_core_zip.is_file() and not all((ROOT / rel).exists() for rel in INCLUDE_PATHS) else None
    )
    resolved_studio_zip = studio_zip if studio_zip is not None else (
        default_studio_zip if default_studio_zip.is_file() and not (s_dist / "OrionStudio.exe").is_file() else None
    )

    file_count = 0
    seen_arcnames: set[str] = set()

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as out_zf:
        if resolved_core_zip is not None:
            if not resolved_core_zip.is_file():
                raise FileNotFoundError(f"[package_release] Core zip not found: {resolved_core_zip}")
            with zipfile.ZipFile(resolved_core_zip, "r") as czf:
                for info in czf.infolist():
                    if info.is_dir() or info.filename in seen_arcnames:
                        continue
                    out_zf.writestr(info.filename, czf.read(info.filename))
                    seen_arcnames.add(info.filename)
                    file_count += 1
        else:
            for src, arcname in _iter_core_entries():
                if arcname in seen_arcnames:
                    continue
                out_zf.write(src, arcname=arcname)
                seen_arcnames.add(arcname)
                file_count += 1

        if resolved_studio_zip is not None:
            if not resolved_studio_zip.is_file():
                raise FileNotFoundError(f"[package_release] Studio zip not found: {resolved_studio_zip}")
            with zipfile.ZipFile(resolved_studio_zip, "r") as szf:
                for info in szf.infolist():
                    if info.is_dir():
                        continue
                    arcname = f"studio/dist/{info.filename.lstrip('/')}"
                    if arcname in seen_arcnames:
                        continue
                    out_zf.writestr(arcname, szf.read(info.filename))
                    seen_arcnames.add(arcname)
                    file_count += 1
        else:
            for src, rel_arcname in _iter_studio_entries(s_dist):
                arcname = f"studio/dist/{rel_arcname.lstrip('/')}"
                if arcname in seen_arcnames:
                    continue
                out_zf.write(src, arcname=arcname)
                seen_arcnames.add(arcname)
                file_count += 1

    sha, _ = _write_sha256(out_zip)
    print(f"[package_release] Created {out_zip} ({file_count} files, sha256={sha[:16]}...)")
    return out_zip


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="OrionCore & Orion Studio Release Packager")
    parser.add_argument(
        "--target",
        choices=("core", "studio", "complete", "all"),
        default="core",
        help="Archive target to package (default: core)",
    )
    parser.add_argument("--studio-dist", type=Path, default=None, help="Path to published Orion Studio directory")
    parser.add_argument("--core-zip", type=Path, default=None, help="Pre-built OrionCore zip for complete bundle")
    parser.add_argument("--studio-zip", type=Path, default=None, help="Pre-built Orion Studio zip for complete bundle")
    parser.add_argument("--dist-dir", type=Path, default=None, help="Output directory for archives and .sha256 files")
    args = parser.parse_args(argv)

    if args.target == "core":
        package_release(dist_dir=args.dist_dir)
    elif args.target == "studio":
        package_studio(studio_dist=args.studio_dist, dist_dir=args.dist_dir)
    elif args.target == "complete":
        package_complete(
            core_zip=args.core_zip,
            studio_zip=args.studio_zip,
            studio_dist=args.studio_dist,
            dist_dir=args.dist_dir,
        )
    elif args.target == "all":
        core_zip = package_release(dist_dir=args.dist_dir)
        studio_zip = package_studio(studio_dist=args.studio_dist, dist_dir=args.dist_dir)
        package_complete(
            core_zip=core_zip,
            studio_zip=studio_zip,
            studio_dist=args.studio_dist,
            dist_dir=args.dist_dir,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
