"""PAK packing, inspection, merging, and player-ready export commands."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from sdk.cli import common
from sdk.cli.validators.manifest import _load_mod_manifest


def cmd_pack(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import pack_directory

    info = pack_directory(args.mod_dir, args.out_pak, compress=not args.no_compress)
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def cmd_pak(args: argparse.Namespace) -> int:
    from toolchain.orion_pak import OrionPak, PakVFS
    from toolchain.ui_tokens.config import detect_nms_game_dir

    action = args.pak_action
    if action == "search":
        nms = detect_nms_game_dir()
        if not nms:
            print("[orion pak] Could not detect No Man's Sky directory.", file=sys.stderr)
            return 1
        cache = common.resolve_attr("ROOT") / "runtime" / "cache" / "pcbanks_index.json"
        with PakVFS(Path(nms) / "GAMEDATA" / "PCBANKS", cache_path=cache) as vfs:
            hits = vfs.glob(args.pattern or "*")
            for h in hits[: args.limit]:
                print(f"[{vfs.locate(h)}] {h}")
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total matches; pass --limit to show more)")
        return 0

    pak_path = Path(args.pak_file)
    with OrionPak(pak_path) as pak:
        if action == "info":
            print(json.dumps(pak.verify(check_chunks=False), indent=2, ensure_ascii=False))
        elif action == "verify":
            rep = pak.verify(check_chunks=True)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep["valid"] else 1
        elif action == "list":
            hits = pak.list_files(args.pattern)
            for h in hits[: args.limit]:
                print(h)
            if len(hits) > args.limit:
                print(f"... ({len(hits)} total files)")
        elif action == "extract":
            targets = pak.list_files(args.pattern) if args.pattern else pak.filenames
            written = pak.extract(targets, args.out)
            print(f"[orion pak] Extracted {len(written)} file(s) to {args.out}")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    from toolchain.platform.mod_merger import ModConflictMerger

    rep = ModConflictMerger().merge_mods(args.mod_dirs, args.out, out_pak=args.pak, compress_pak=not args.no_compress)
    print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Export player-ready packages for CurseForge/Vortex/Thunderstore OR 1-click Standalone bundles."""
    dist_dir = common.resolve_attr("DIST_DIR")
    root_dir = common.resolve_attr("ROOT")
    luauc_exe = common.resolve_attr("LUAUC_EXE")
    installer_exe = common.resolve_attr("INSTALLER_EXE")

    dist_dir.mkdir(parents=True, exist_ok=True)
    winmm_dll = root_dir / "runtime" / "winmm.dll"
    core_dll = root_dir / "runtime" / "OrionCore.dll"
    offsets_ini = root_dir / "mods" / "orion_offsets.ini"
    if not offsets_ini.exists():
        offsets_ini = root_dir / "runtime" / "orion_offsets.ini"

    if args.runtime:
        if not winmm_dll.exists() or not core_dll.exists():
            print("[orion export] Missing runtime DLLs. Run build.bat first.", file=sys.stderr)
            return 1
        out_zip = dist_dir / "OrionCore-Runtime-v5.0.0.zip"
        pkg_manifest = {
            "name": "OrionCore",
            "version_number": "5.0.0",
            "description": "Zero-Python Luau modding runtime for No Man's Sky (Portable Mode).",
            "dependencies": [],
        }
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(winmm_dll, "Binaries/winmm.dll")
            zf.write(core_dll, "Binaries/OrionCore.dll")
            if offsets_ini.exists():
                zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
            zf.writestr("manifest.json", json.dumps(pkg_manifest, indent=2))
        print(f"[orion export] Built shared dependency runtime: {out_zip}")
        return 0

    if not args.mod_dir:
        print("[orion export] Provide <mod_dir> or --runtime", file=sys.stderr)
        return 1

    mod_dir = Path(args.mod_dir).resolve()
    has_luau = any(mod_dir.rglob("*.luau"))
    meta_path = mod_dir / "mod_meta.json"
    manifest_path = mod_dir / "orion_mod.json"

    # Zero-Runtime export (patch / asset without Luau or DLLs)
    if not has_luau and (meta_path.exists() or manifest_path.exists()):
        meta = json.loads((meta_path if meta_path.exists() else manifest_path).read_text(encoding="utf-8"))
        mod_name = meta.get("name") or mod_dir.name
        mod_id = meta.get("id") or mod_name
        mod_ver = meta.get("version", "1.0.0")
        out_zip = dist_dir / f"{mod_id}-v{mod_ver}-ZeroRuntime.zip"
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(mod_dir.rglob("*")):
                if not f.is_file():
                    continue
                rel = f.relative_to(mod_dir)
                if any(part.startswith(".") for part in rel.parts) or f.name in (
                    "orion_mod.json",
                    "project.orionproj",
                    "mod_meta.json",
                    ".luaurc",
                ):
                    continue
                zf.write(f, f"{mod_name}/{rel.as_posix()}")
        print(f"[orion export] Built Zero-Runtime Nexus/Vortex package (no DLLs): {out_zip}")
        return 0

    if not luauc_exe.exists():
        print(f"[orion export] ERROR: {luauc_exe} not found. Run build.bat first.", file=sys.stderr)
        return 1
    manifest = _load_mod_manifest(mod_dir, "export")
    if manifest is None:
        return 1
    mod_id = manifest["id"]
    mod_ver = manifest.get("version", "1.0.0")
    tmp_pkg = dist_dir / f"{mod_id}.orionmod"
    try:
        rc = subprocess.run([str(luauc_exe), str(mod_dir), str(tmp_pkg)]).returncode
        if rc != 0:
            return rc

        if args.mode == "manager":
            out_zip = dist_dir / f"{mod_id}-v{mod_ver}-ModManager.zip"
            dep_manifest = {
                "name": manifest.get("name", mod_id),
                "version_number": mod_ver,
                "description": f"Orion NLM mod ({mod_id})",
                "dependencies": ["OrionCore-OrionCore-5.0.0"],
            }
            with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
                zf.writestr("manifest.json", json.dumps(dep_manifest, indent=2))
            print(f"[orion export] Built CurseForge/Vortex/Thunderstore package: {out_zip}")
        else:
            if not winmm_dll.exists() or not core_dll.exists() or not installer_exe.exists():
                print("[orion export] Missing runtime DLLs or OrionModInstaller.exe. Run build.bat first.", file=sys.stderr)
                return 1
            out_zip = dist_dir / f"{mod_id}-v{mod_ver}-Standalone.zip"
            with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(installer_exe, f"Install_{mod_id}.exe")
                zf.write(winmm_dll, "Binaries/winmm.dll")
                zf.write(core_dll, "Binaries/OrionCore.dll")
                if offsets_ini.exists():
                    zf.write(offsets_ini, "GAMEDATA/MODS/orion_offsets.ini")
                zf.write(tmp_pkg, f"GAMEDATA/MODS/{mod_id}.orionmod")
            print(f"[orion export] Built 1-click Standalone bundle (Mod + OrionCore): {out_zip}")
    finally:
        tmp_pkg.unlink(missing_ok=True)
    return 0


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            break
        shift += 7
    return result, pos


def _disassemble_luauc_stub(data: bytes, mod_name: str, entry_name: str) -> str:
    """Parse Luau bytecode header & string table to emit an editable Luau inspection stub."""
    lines = [
        f"--!nocheck",
        f"-- Unpacked from compiled Luau bytecode: bytecode/{mod_name}.luauc ({len(data)} bytes)",
        "-- NOTE: This .orionmod was built without --open, so original source comments/locals were stripped.",
    ]
    strings: list[str] = []
    if len(data) >= 3:
        ver = data[0]
        types_ver = data[1] if ver >= 4 else 0
        pos = 2 if ver >= 4 else 1
        lines.append(f"-- Luau bytecode version: {ver} (types_ver={types_ver})")
        try:
            str_count, pos = _read_varint(data, pos)
            for _ in range(min(str_count, 4096)):
                slen, pos = _read_varint(data, pos)
                raw = data[pos : pos + slen]
                pos += slen
                s = raw.decode("utf-8", errors="replace").replace("\n", "\\n").replace("\r", "")
                if s:
                    strings.append(s)
        except Exception:
            pass
    if strings:
        lines.append(f"-- Recovered string constants ({len(strings)}):")
        for s in strings[:120]:
            lines.append(f"--   {s!r}")
        if len(strings) > 120:
            lines.append(f"--   ... ({len(strings) - 120} more)")
    lines.append("")
    if mod_name == entry_name:
        lines.extend([
            "local nms = require(\"@orion/v1\")",
            "local Mod = {}",
            "",
            "function Mod.onBoot()",
            "end",
            "",
            "return Mod",
        ])
    else:
        lines.extend([
            "local Module = {}",
            "return Module",
        ])
    return "\n".join(lines) + "\n"


def cmd_unpack(args: argparse.Namespace) -> int:
    """Unpack an unencrypted .orionmod into an editable Orion Studio project folder."""
    pkg_path = Path(args.orionmod_file).resolve()
    if not pkg_path.exists():
        print(f"[orion unpack] File not found: {pkg_path}", file=sys.stderr)
        return 1

    with zipfile.ZipFile(pkg_path, "r") as zf:
        names = zf.namelist()
        if "manifest.json" not in names:
            print("[orion unpack] Invalid .orionmod: missing manifest.json", file=sys.stderr)
            return 1

        for n in names:
            if n.startswith("bytecode/") and n.endswith(".luauc"):
                if zf.read(n)[:4] == b"ORNC":
                    print(
                        "[orion unpack] ERROR: This .orionmod package is encrypted/protected (ORNC) and cannot be unpacked or decompiled.",
                        file=sys.stderr,
                    )
                    return 2

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        mod_id = manifest.get("id") or pkg_path.stem
        out_dir = Path(args.out).resolve() if args.out else (pkg_path.parent / f"{mod_id}_unpacked")
        out_dir.mkdir(parents=True, exist_ok=True)

        # Write orion_mod.json
        if "orion_mod.json" in names:
            (out_dir / "orion_mod.json").write_bytes(zf.read("orion_mod.json"))
        else:
            clean_manifest = {k: v for k, v in manifest.items() if k != "sha256_tree"}
            (out_dir / "orion_mod.json").write_text(json.dumps(clean_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        src_entries = [n for n in names if n.startswith("src/") and n.endswith(".luau")]
        extracted_assets = 0
        extracted_sources = 0

        for n in names:
            if n.endswith("/"):
                continue
            if n.startswith("assets/"):
                target = out_dir / n
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(n))
                extracted_assets += 1
            elif n.startswith("src/") and n.endswith(".luau"):
                target = out_dir / n
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(n))
                extracted_sources += 1

        if extracted_sources == 0:
            entry_name = manifest.get("entry", "main")
            bc_dir = out_dir / "bytecode_extracted"
            bc_dir.mkdir(parents=True, exist_ok=True)
            for n in names:
                if n.startswith("bytecode/") and n.endswith(".luauc"):
                    rel_mod = n[len("bytecode/") : -len(".luauc")]
                    raw_bc = zf.read(n)
                    bc_out = bc_dir / f"{rel_mod}.luauc"
                    bc_out.parent.mkdir(parents=True, exist_ok=True)
                    bc_out.write_bytes(raw_bc)

                    luau_out = out_dir / "src" / f"{rel_mod}.luau"
                    luau_out.parent.mkdir(parents=True, exist_ok=True)
                    luau_out.write_text(_disassemble_luauc_stub(raw_bc, rel_mod, entry_name), encoding="utf-8")
                    extracted_sources += 1

    mode = "original sources" if src_entries else "bytecode inspection stubs"
    print(f"[orion unpack] Unpacked '{mod_id}' to {out_dir} ({extracted_sources} Luau files [{mode}], {extracted_assets} assets)")
    return 0
