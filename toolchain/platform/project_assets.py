"""Project Asset Manager — Integrated Mod Workspace pipeline for Orion Studio & CLI.

Separates project assets into:
  - assets/source/     (read-only vanilla files extracted from PCBANKS)
  - assets/workspace/  (editable converted files, e.g. .MXML, .DDS, .GLSL)
  - build/compiled/    (recompiled files preserving original PCBANKS vpath)
  - dist/              (packaged Loose Files or .pak ready for distribution)

Tracks metadata, SHA-256 hashes, and asset states in `assets_manifest.json`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from toolchain.orion_pak import PakVFS, pack_directory
from toolchain.orion_pak.format import normalize_vpath
from toolchain.ui_tokens.config import detect_nms_game_dir


MANIFEST_FILENAME = "assets_manifest.json"
MANIFEST_SCHEMA_VERSION = 1

# MBIN extensions that are binary geometry/stream payloads rather than XML-editable tables
_NON_MXML_MBIN_SUFFIXES = (
    ".geometry.mbin.pc",
    ".geometry.data.mbin.pc",
    ".mbin.pc",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _classify_asset_type(vpath: str) -> str:
    low = vpath.lower()
    if low.endswith(".anim.mbin") or low.endswith(".anims.mbin"):
        return "animation"
    if low.endswith(".scene.mbin"):
        return "scene"
    if low.endswith(".material.mbin"):
        return "material"
    if low.endswith(".entity.mbin"):
        return "entity"
    if low.endswith(".geometry.mbin.pc") or low.endswith(".geometry.data.mbin.pc"):
        return "geometry"
    if low.endswith(".mbin") or low.endswith(".mbin.pc"):
        return "mbin"
    if low.endswith(".dds"):
        return "texture"
    if low.endswith(".glsl") or low.endswith(".spv") or low.endswith(".shader.bin"):
        return "shader"
    if low.endswith(".wem") or low.endswith(".bnk"):
        return "audio"
    return "asset"


def _is_decompilable_mbin(vpath: str) -> bool:
    low = vpath.lower()
    if not low.endswith(".mbin"):
        return False
    return not any(low.endswith(sfx) for sfx in _NON_MXML_MBIN_SUFFIXES)


def _workspace_rel_for_vpath(vpath: str, converted_mxml: bool) -> str:
    norm = normalize_vpath(vpath)
    if converted_mxml:
        stem = norm[:-5] if norm.lower().endswith(".mbin") else norm
        return f"assets/workspace/{stem}.MXML"
    return f"assets/workspace/{norm}"


_DEP_EXTENSIONS = (".mbin", ".dds", ".pc", ".glsl", ".spv")
_PARSEABLE_FOR_DEPS = (".scene.mbin", ".material.mbin", ".entity.mbin", ".descriptor.mbin")
_SCENE_SIBLINGS_FOR = (".geometry.mbin.pc", ".geometry.data.mbin.pc", ".anim.mbin", ".entity.mbin", ".descriptor.mbin")


def _candidate_vpaths(raw: str) -> list[str]:
    """Expand a referenced string into the concrete PCBANKS paths it can map to."""
    n = normalize_vpath(raw)
    if "/" not in n or not n.endswith(_DEP_EXTENSIONS):
        return []
    out = [n]
    if n.endswith(".geometry.mbin"):
        out = [n + ".pc", n.replace(".geometry.mbin", ".geometry.data.mbin.pc")]
    return out


def _walk_strings(node: Any):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _walk_strings(v)
    elif isinstance(node, (list, tuple)):
        for v in node:
            yield from _walk_strings(v)


def resolve_dependencies(
    vfs: PakVFS,
    reg: Any,
    seeds: list[str],
    *,
    max_files: int = 2000,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]], bool]:
    """Return the transitive closure of everything the selected files need to work in-game.

    Follows scene -> geometry/geometry-data/materials/entities/sub-scenes/animations, material -> textures,
    entity -> animations, and for geometry/anim/entity/descriptor also the owning scene.
    Returns (dependencies, missing references, truncated?). Dependencies exclude the seeds themselves.
    """
    from toolchain.mbin import read_mbin_bytes
    from toolchain.platform.pak_preview import _find_matching_scene_vpath

    deps: dict[str, dict[str, Any]] = {}
    missing: dict[str, str] = {}
    queue: list[tuple[str, str]] = [(s, s) for s in seeds]
    visited: set[str] = set(seeds)
    truncated = False

    def _enqueue(vp: str, owner: str) -> None:
        nonlocal truncated
        if not vfs.exists(vp):
            return
        if vp in visited:
            if vp in deps:
                deps[vp]["required_by"].add(owner)
            return
        if len(deps) >= max_files:
            truncated = True
            return
        visited.add(vp)
        deps[vp] = {"required_by": {owner}}
        queue.append((vp, owner))

    while queue:
        vp, root = queue.pop(0)
        if not vfs.exists(vp):
            continue

        # Selected files that only make sense with their owning scene (geometry, anim, entity, descriptor).
        # Dependencies were reached *from* a scene, so they never need this (expensive) lookup.
        if vp in seeds and vp.endswith(_SCENE_SIBLINGS_FOR) and not vp.endswith(".scene.mbin"):
            try:
                scene_vp = _find_matching_scene_vpath(vfs, vp, reg)
                if scene_vp:
                    _enqueue(normalize_vpath(scene_vp), vp)
            except Exception:
                pass

        if not vp.endswith(_PARSEABLE_FOR_DEPS):
            continue
        try:
            doc = read_mbin_bytes(vfs.read_bytes(vp), reg)
        except Exception:
            continue

        for s in _walk_strings(doc.data):
            for cand in _candidate_vpaths(s):
                if vfs.exists(cand):
                    _enqueue(cand, vp)
                elif cand.endswith(".mbin") or cand.endswith(".dds"):
                    missing.setdefault(cand, vp)

        # A scene always travels with its sibling animation clips (bounded)
        if vp.endswith(".scene.mbin") and vp in seeds:
            scene_dir = vp.rsplit("/", 1)[0]
            for anim_vp in sorted(vfs.glob(f"{scene_dir}/**/*.anim.mbin"))[:16]:
                _enqueue(normalize_vpath(anim_vp), vp)

    deps_out = {k: v for k, v in deps.items() if k not in seeds}
    missing_out = [{"vpath": k, "referenced_by": v} for k, v in sorted(missing.items())][:50]
    return deps_out, missing_out, truncated


class ProjectAssetManager:
    """Manages extracted, editable, compiled, and packaged assets for an Orion mod project."""

    def __init__(self, project_dir: str | Path, game_dir: Optional[str | Path] = None) -> None:
        self.project_dir = Path(project_dir).resolve()
        self.game_dir = Path(game_dir).resolve() if game_dir else self._detect_game_dir()
        self.manifest_path = self.project_dir / MANIFEST_FILENAME
        self.source_root = self.project_dir / "assets" / "source"
        self.workspace_root = self.project_dir / "assets" / "workspace"
        self.compiled_root = self.project_dir / "build" / "compiled"
        self.dist_root = self.project_dir / "dist"

    @staticmethod
    def _detect_game_dir() -> Optional[Path]:
        detected = detect_nms_game_dir()
        return Path(detected) if detected else None

    def _ensure_dirs(self) -> None:
        self.source_root.mkdir(parents=True, exist_ok=True)
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self.compiled_root.mkdir(parents=True, exist_ok=True)
        self.dist_root.mkdir(parents=True, exist_ok=True)

    def _load_mod_metadata(self) -> dict[str, Any]:
        mod_json = self.project_dir / "orion_mod.json"
        if mod_json.is_file():
            try:
                return json.loads(mod_json.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"id": self.project_dir.name.lower().replace(" ", "_"), "name": self.project_dir.name}

    def load_manifest(self) -> dict[str, Any]:
        if self.manifest_path.is_file():
            try:
                data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("assets"), list):
                    return data
            except Exception:
                pass
        mod_meta = self._load_mod_metadata()
        return {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "project_name": mod_meta.get("name", self.project_dir.name),
            "project_id": mod_meta.get("id", self.project_dir.name.lower()),
            "game_dir": str(self.game_dir) if self.game_dir else None,
            "assets": [],
        }

    def save_manifest(self, manifest: dict[str, Any]) -> None:
        self.project_dir.mkdir(parents=True, exist_ok=True)
        manifest["schema_version"] = MANIFEST_SCHEMA_VERSION
        if self.game_dir and not manifest.get("game_dir"):
            manifest["game_dir"] = str(self.game_dir)
        self.manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    def _open_vfs(self) -> PakVFS:
        if not self.game_dir:
            raise FileNotFoundError("No Man's Sky directory not found. Pass --game-dir or configure NMS path.")
        pcbanks = self.game_dir / "GAMEDATA" / "PCBANKS"
        if not pcbanks.is_dir():
            raise FileNotFoundError(f"PCBANKS directory not found: {pcbanks}")
        cache_path = self.project_dir / ".orion" / "pcbanks_index.json"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        return PakVFS(pcbanks, cache_path=cache_path)

    def _load_schema_registry(self):
        from toolchain.mbin.schema_extractor import DEFAULT_CACHE_PATH, SchemaRegistry

        exe = (self.game_dir / "Binaries" / "NMS.exe") if self.game_dir else None
        return SchemaRegistry.load_or_extract(
            exe_path=exe if (exe and exe.is_file()) else None,
            cache_path=DEFAULT_CACHE_PATH,
        )

    def add_assets(
        self,
        vpaths: list[str],
        *,
        with_deps: bool = True,
        convert_mbin: bool = True,
        max_files: int = 2000,
        folders: Optional[list[str]] = None,
        recursive: bool = True,
        progress: Optional[Any] = None,
    ) -> dict[str, Any]:
        """Extract selected vpaths (and/or whole PCBANKS folders) plus everything they depend on into
        assets/source, convert editable formats to assets/workspace, and register them."""
        self._ensure_dirs()
        manifest = self.load_manifest()
        existing_by_vpath: dict[str, dict[str, Any]] = {
            normalize_vpath(a["vpath"]): a for a in manifest["assets"] if isinstance(a, dict) and a.get("vpath")
        }

        added: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        reg = None

        selected = [normalize_vpath(v) for v in vpaths]
        dep_info: dict[str, dict[str, Any]] = {}
        missing_deps: list[dict[str, str]] = []
        truncated = False

        with self._open_vfs() as vfs:
            for folder in folders or []:
                prefix = normalize_vpath(folder).rstrip("/") + "/"
                for vp in vfs.glob("*"):
                    if vp.startswith(prefix) and (recursive or "/" not in vp[len(prefix):]):
                        selected.append(vp)
            selected = list(dict.fromkeys(selected))

            targets: list[str] = list(selected)
            if with_deps:
                reg = self._load_schema_registry()
                dep_info, missing_deps, truncated = resolve_dependencies(vfs, reg, selected, max_files=max_files)
                for dep_vp in dep_info:
                    if dep_vp not in targets:
                        targets.append(dep_vp)

            total_targets = len(targets)
            for idx, norm in enumerate(targets, 1):
                if progress is not None and (idx == 1 or idx % 20 == 0 or idx == total_targets):
                    progress(idx, total_targets, norm)
                if not vfs.exists(norm):
                    errors.append({"vpath": norm, "error": "Not found in PCBANKS"})
                    continue

                pak_name = vfs.locate(norm) or "PCBANKS"
                raw_bytes = vfs.read_bytes(norm)
                src_rel = f"assets/source/{norm}"
                src_abs = self.project_dir / src_rel
                src_abs.parent.mkdir(parents=True, exist_ok=True)
                src_abs.write_bytes(raw_bytes)
                src_sha = _sha256_file(src_abs)

                converted = False
                ws_rel = _workspace_rel_for_vpath(norm, converted_mxml=False)
                ws_abs = self.project_dir / ws_rel
                ws_abs.parent.mkdir(parents=True, exist_ok=True)
                last_err: Optional[str] = None

                if convert_mbin and _is_decompilable_mbin(norm):
                    try:
                        from toolchain.mbin.mxml import to_mxml_file
                        from toolchain.mbin.reader import read_mbin

                        if reg is None:
                            reg = self._load_schema_registry()
                        doc = read_mbin(src_abs, reg)
                        ws_rel = _workspace_rel_for_vpath(norm, converted_mxml=True)
                        ws_abs = self.project_dir / ws_rel
                        ws_abs.parent.mkdir(parents=True, exist_ok=True)
                        to_mxml_file(doc, ws_abs, reg)
                        converted = True
                    except Exception as exc:
                        # Fall back to raw copy in workspace if schema/MBIN decompile is unsupported
                        ws_rel = _workspace_rel_for_vpath(norm, converted_mxml=False)
                        ws_abs = self.project_dir / ws_rel
                        ws_abs.parent.mkdir(parents=True, exist_ok=True)
                        ws_abs.write_bytes(raw_bytes)
                        last_err = f"MXML conversion skipped: {exc}"
                else:
                    ws_abs.write_bytes(raw_bytes)

                ws_sha = _sha256_file(ws_abs)
                entry = {
                    "vpath": norm,
                    "pak_source": f"PCBANKS/{pak_name}",
                    "type": _classify_asset_type(norm),
                    "converted": converted,
                    "source_rel": src_rel,
                    "source_sha256": src_sha,
                    "workspace_rel": ws_rel,
                    "workspace_base_sha256": ws_sha,
                    "compiled_rel": existing_by_vpath.get(norm, {}).get("compiled_rel"),
                    "origin": "selected" if norm in selected else "dependency",
                    "required_by": sorted(dep_info.get(norm, {}).get("required_by", [])),
                    "status": "converted" if converted else "extracted",
                    "last_error": last_err,
                    "added_at": _utc_now_iso(),
                }
                existing_by_vpath[norm] = entry
                added.append(entry)

        manifest["assets"] = sorted(existing_by_vpath.values(), key=lambda a: a["vpath"])
        self.save_manifest(manifest)
        return {
            "ok": len(errors) == 0 or len(added) > 0,
            "project_dir": str(self.project_dir),
            "added_count": len(added),
            "selected_count": len([a for a in added if a["origin"] == "selected"]),
            "dependency_count": len([a for a in added if a["origin"] == "dependency"]),
            "dependencies_truncated": truncated,
            "missing_dependencies": missing_deps,
            "added": added,
            "errors": errors,
        }

    def status(self, *, check_game: bool = False) -> dict[str, Any]:
        """Recompute current state (unmodified, converted, extracted, modified, compiled, error, missing) for all registered assets."""
        manifest = self.load_manifest()
        vfs = None
        if check_game and self.game_dir:
            try:
                vfs = self._open_vfs()
            except Exception:
                vfs = None

        counts = {"total": 0, "modified": 0, "compiled": 0, "error": 0, "outdated": 0}
        try:
            for item in manifest["assets"]:
                counts["total"] += 1
                ws_rel = item.get("workspace_rel") or ""
                ws_abs = self.project_dir / ws_rel
                comp_rel = item.get("compiled_rel")
                comp_abs = (self.project_dir / comp_rel) if comp_rel else None

                if not ws_abs.is_file():
                    item["status"] = "missing"
                    item["modified"] = False
                else:
                    cur_sha = _sha256_file(ws_abs)
                    is_mod = cur_sha != item.get("workspace_base_sha256")
                    item["modified"] = is_mod
                    if item.get("last_error") and item.get("status") == "error":
                        counts["error"] += 1
                    elif is_mod:
                        if comp_abs and comp_abs.is_file() and comp_abs.stat().st_mtime >= ws_abs.stat().st_mtime:
                            item["status"] = "compiled"
                            counts["compiled"] += 1
                        else:
                            item["status"] = "modified"
                        counts["modified"] += 1
                    else:
                        item["status"] = "converted" if item.get("converted") else "unmodified"

                if vfs is not None:
                    vp = normalize_vpath(item.get("vpath", ""))
                    if vfs.exists(vp):
                        game_sha = hashlib.sha256(vfs.read_bytes(vp)).hexdigest()
                        outdated = game_sha != item.get("source_sha256")
                        item["game_updated"] = outdated
                        if outdated:
                            counts["outdated"] += 1
                    else:
                        item["game_updated"] = False
        finally:
            if vfs is not None:
                vfs.close()

        self.save_manifest(manifest)
        return {
            "ok": True,
            "project_dir": str(self.project_dir),
            "counts": counts,
            "assets": manifest["assets"],
        }

    def build(
        self,
        *,
        package_mode: str = "loose",
        install: bool = False,
        clean: bool = False,
        include_unmodified: bool = False,
    ) -> dict[str, Any]:
        """Incremental build: compile only modified assets, preserve original vpath structure, and package as Loose or PAK."""
        self._ensure_dirs()
        st = self.status(check_game=False)
        manifest = self.load_manifest()

        if clean and self.compiled_root.exists():
            shutil.rmtree(self.compiled_root)
            self.compiled_root.mkdir(parents=True, exist_ok=True)

        compiled_files: list[str] = []
        skipped_files: list[str] = []
        errors: list[dict[str, str]] = []
        reg = None

        for item in manifest["assets"]:
            vpath = normalize_vpath(item["vpath"])
            ws_abs = self.project_dir / item["workspace_rel"]
            is_mod = bool(item.get("modified"))

            if not is_mod and not include_unmodified:
                skipped_files.append(vpath)
                continue

            if not ws_abs.is_file():
                item["status"] = "error"
                item["last_error"] = f"Workspace file missing: {item['workspace_rel']}"
                errors.append({"vpath": vpath, "error": item["last_error"]})
                continue

            out_rel = f"build/compiled/{vpath}"
            out_abs = self.project_dir / out_rel
            out_abs.parent.mkdir(parents=True, exist_ok=True)

            # Incremental skip if compiled file is already up to date
            if not clean and out_abs.is_file() and out_abs.stat().st_mtime >= ws_abs.stat().st_mtime:
                item["compiled_rel"] = out_rel
                item["status"] = "compiled"
                item["last_error"] = None
                compiled_files.append(vpath)
                continue

            try:
                low_ws = ws_abs.name.lower()
                if low_ws.endswith(".mxml") or low_ws.endswith(".exml"):
                    from toolchain.mbin.mxml import from_mxml_file
                    from toolchain.mbin.writer import write_mbin

                    if reg is None:
                        reg = self._load_schema_registry()
                    doc = from_mxml_file(ws_abs, reg)
                    write_mbin(doc, out_abs, reg)
                else:
                    shutil.copy2(ws_abs, out_abs)

                item["compiled_rel"] = out_rel
                item["status"] = "compiled"
                item["last_error"] = None
                compiled_files.append(vpath)
            except Exception as exc:
                item["status"] = "error"
                item["last_error"] = str(exc)
                errors.append({"vpath": vpath, "error": str(exc)})

        self.save_manifest(manifest)

        # Package output (Loose Files and/or PAK Archive)
        mod_meta = self._load_mod_metadata()
        mod_name = mod_meta.get("name") or self.project_dir.name
        mod_id = mod_meta.get("id") or mod_name.lower().replace(" ", "_")

        loose_dir: Optional[Path] = None
        pak_path: Optional[Path] = None
        mode = package_mode.lower()

        if compiled_files:
            if mode in ("loose", "both"):
                loose_dir = self.dist_root / "Loose" / mod_name
                if loose_dir.exists():
                    shutil.rmtree(loose_dir)
                shutil.copytree(self.compiled_root, loose_dir)

            if mode in ("pak", "both"):
                pak_path = self.dist_root / f"{mod_id}.pak"
                pack_directory(self.compiled_root, pak_path, compress=True)

        installed_to: Optional[str] = None
        if install and compiled_files:
            if not self.game_dir:
                errors.append({"vpath": "*", "error": "Cannot install: NMS game directory not found"})
            else:
                mods_root = self.game_dir / "GAMEDATA" / "MODS" / mod_name
                if mods_root.exists():
                    shutil.rmtree(mods_root)
                mods_root.mkdir(parents=True, exist_ok=True)
                if mode == "pak" and pak_path and pak_path.is_file():
                    shutil.copy2(pak_path, mods_root / pak_path.name)
                else:
                    shutil.copytree(self.compiled_root, mods_root, dirs_exist_ok=True)
                installed_to = str(mods_root)

        return {
            "ok": len(errors) == 0,
            "package_mode": mode,
            "compiled_count": len(compiled_files),
            "compiled": compiled_files,
            "skipped_unmodified_count": len(skipped_files),
            "loose_dir": str(loose_dir) if loose_dir else None,
            "pak_path": str(pak_path) if pak_path else None,
            "installed_to": installed_to,
            "errors": errors,
        }

    def sync_update(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Check for NMS game updates on tracked assets and migrate MXML edits onto new vanilla MBINs."""
        st = self.status(check_game=True)
        manifest = self.load_manifest()
        updated: list[str] = []
        up_to_date: list[str] = []
        conflicts: list[dict[str, str]] = []

        outdated_items = [a for a in manifest["assets"] if a.get("game_updated")]
        if not outdated_items or dry_run:
            return {
                "ok": True,
                "dry_run": dry_run,
                "outdated_count": len(outdated_items),
                "outdated": [a["vpath"] for a in outdated_items],
                "updated": [],
                "conflicts": [],
            }

        from toolchain.mbin.mxml import from_mxml_file, to_mxml, to_mxml_file
        from toolchain.mbin.reader import read_mbin

        def _diff_dicts(old: Any, mod: Any) -> Any:
            if isinstance(old, dict) and isinstance(mod, dict):
                patch: dict[str, Any] = {}
                for k, mv in mod.items():
                    if k not in old:
                        patch[k] = mv
                    elif old[k] != mv:
                        sub = _diff_dicts(old[k], mv)
                        if sub is not None:
                            patch[k] = sub
                return patch if patch else None
            return mod if old != mod else None

        def _apply_patch(target: Any, patch: Any) -> Any:
            if isinstance(target, dict) and isinstance(patch, dict):
                for k, pv in patch.items():
                    if k in target and isinstance(target[k], dict) and isinstance(pv, dict):
                        _apply_patch(target[k], pv)
                    else:
                        target[k] = pv
                return target
            return patch

        reg = self._load_schema_registry()
        with self._open_vfs() as vfs:
            for item in manifest["assets"]:
                vp = normalize_vpath(item["vpath"])
                if not item.get("game_updated"):
                    up_to_date.append(vp)
                    continue
                if not vfs.exists(vp):
                    conflicts.append({"vpath": vp, "error": "Removed from NMS PCBANKS"})
                    continue

                old_src = self.project_dir / item["source_rel"]
                ws_abs = self.project_dir / item["workspace_rel"]
                new_bytes = vfs.read_bytes(vp)

                try:
                    if item.get("converted") and old_src.is_file() and ws_abs.is_file():
                        old_doc = read_mbin(old_src, reg)
                        mod_doc = from_mxml_file(ws_abs, reg)
                        patch = _diff_dicts(old_doc.data, mod_doc.data)

                        old_src.write_bytes(new_bytes)
                        new_doc = read_mbin(old_src, reg)
                        vanilla_mxml_text = to_mxml(new_doc, reg)
                        item["workspace_base_sha256"] = hashlib.sha256(vanilla_mxml_text.encode("utf-8")).hexdigest()

                        if patch:
                            _apply_patch(new_doc.data, patch)
                        to_mxml_file(new_doc, ws_abs, reg)

                        item["source_sha256"] = _sha256_file(old_src)
                        item["game_updated"] = False
                        item["status"] = "modified" if patch else "converted"
                        item["modified"] = bool(patch)
                        updated.append(vp)
                    else:
                        old_src.write_bytes(new_bytes)
                        item["source_sha256"] = _sha256_file(old_src)
                        if not item.get("modified"):
                            ws_abs.write_bytes(new_bytes)
                            item["workspace_base_sha256"] = _sha256_file(ws_abs)
                        item["game_updated"] = False
                        updated.append(vp)
                except Exception as exc:
                    conflicts.append({"vpath": vp, "error": str(exc)})

        self.save_manifest(manifest)
        return {
            "ok": len(conflicts) == 0,
            "dry_run": False,
            "updated": updated,
            "up_to_date": up_to_date,
            "conflicts": conflicts,
        }
