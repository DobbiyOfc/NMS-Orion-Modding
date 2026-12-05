"""Argument parser and entrypoint for the Orion NLM Unified Offline CLI."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Sequence

from sdk.cli import common  # noqa: F401 - ensures repo root on sys.path
from sdk.cli.commands.assets import (
    cmd_add_item,
    cmd_asset,
    cmd_audio_to_wem,
    cmd_convert,
    cmd_exml_patch,
    cmd_export_asset,
    cmd_export_exml,
    cmd_extract_pak,
    cmd_hot_reload,
    cmd_inspect_model,
    cmd_loctable,
    cmd_mbin,
    cmd_patch_gen,
    cmd_preview_model,
    cmd_preview_nms_local,
    cmd_preview_pak,
    cmd_batch_preview_pak,
    cmd_replace,
    cmd_replace_list,
    cmd_replace_revert,
    cmd_scene_edit,
    cmd_scene_inspect,
    cmd_validate_assets,
)
from sdk.cli.commands.build import (
    cmd_build,
    cmd_build_data,
    cmd_build_dryrun,
    cmd_compile_shader,
    cmd_offsets,
    cmd_sync,
)
from sdk.cli.commands.diagnostics import (
    cmd_conflicts,
    cmd_diff,
    cmd_doctor,
    cmd_docs,
    cmd_find_refs,
    cmd_health,
    cmd_inspect,
    cmd_mcp,
    cmd_ood,
    cmd_query,
    cmd_research,
    cmd_rtti,
    cmd_search_dds,
    cmd_search_text,
)
from sdk.cli.commands.install import (
    cmd_install,
    cmd_install_mod,
    cmd_install_runtime,
    cmd_uninstall,
)
from sdk.cli.commands.package import (
    cmd_export,
    cmd_merge,
    cmd_pack,
    cmd_pak,
    cmd_unpack,
)
from sdk.cli.commands.project import (
    cmd_check,
    cmd_new,
    cmd_test,
    cmd_validate,
)
from sdk.cli.commands.saves import (
    cmd_backup_saves,
    cmd_list_saves,
    cmd_restore_saves,
    cmd_save,
)
from sdk.cli.commands.signing import (
    cmd_keygen,
    cmd_sign,
    cmd_verify,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orion", description="Orion NLM Unified Modding CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new")
    p_new.add_argument("name")
    p_new.add_argument("--type", choices=("patch", "asset", "luau", "hybrid"), default="luau")
    p_new.add_argument("--template", choices=("hud", "gameplay"), default="hud")
    p_new.add_argument("--author", default="Developer")
    p_new.add_argument("--dir", default=None)
    p_new.add_argument(
        "--force",
        action="store_true",
        help="Allow writing into a non-empty target directory (overwriting generated files)",
    )
    p_new.add_argument(
        "--dry-run",
        action="store_true",
        help="List files that would be created/overwritten without modifying disk",
    )
    p_new.set_defaults(fn=cmd_new)

    p_build = sub.add_parser("build")
    p_build.add_argument("mod_dir")
    p_build.add_argument("--out", "-o", default=None)
    p_build.add_argument("--debug", action="store_true")
    mode_grp = p_build.add_mutually_exclusive_group()
    mode_grp.add_argument("--open", action="store_true", help="Include original src/*.luau and orion_mod.json so users can open & edit")
    mode_grp.add_argument("--encrypt", action="store_true", help="Encrypt bytecode/*.luauc (ORNC) to protect from decompilation")
    p_build.set_defaults(fn=cmd_build)

    p_bdata = sub.add_parser("build-data")
    p_bdata.add_argument("manifest")
    p_bdata.add_argument("--out", "-o", default=None)
    p_bdata.add_argument("--install", action="store_true")
    p_bdata.add_argument("--pak", nargs="?", const=True, default=None)
    p_bdata.set_defaults(fn=cmd_build_data)

    p_check = sub.add_parser("check")
    p_check.add_argument("mod_dir")
    p_check.set_defaults(fn=cmd_check)

    p_pack = sub.add_parser("pack", help="Pack loose NMS gamedata into HGPAK v2 .pak via native orion_pak")
    p_pack.add_argument("mod_dir")
    p_pack.add_argument("out_pak")
    p_pack.add_argument("--no-compress", action="store_true")
    p_pack.add_argument("--platform", default="windows")
    p_pack.set_defaults(fn=cmd_pack)

    p_pak = sub.add_parser("pak", help="Inspect, search, extract, or verify NMS HGPAK v2 .pak archives")
    p_pak.add_argument("pak_action", choices=("info", "list", "search", "extract", "verify"))
    p_pak.add_argument("pak_file", nargs="?", default="")
    p_pak.add_argument("--pattern", default=None)
    p_pak.add_argument("--out", default="extracted_pak")
    p_pak.add_argument("--limit", type=int, default=80)
    p_pak.set_defaults(fn=cmd_pak)

    p_unpack = sub.add_parser("unpack", help="Unpack/decompile an unencrypted .orionmod into an editable Orion project")
    p_unpack.add_argument("orionmod_file", help="Path to .orionmod package")
    p_unpack.add_argument("--out", "-o", default=None, help="Output project directory")
    p_unpack.set_defaults(fn=cmd_unpack)

    p_prev = sub.add_parser("preview-pak", help="Extract & decode a PCBANKS asset for Orion Studio preview")
    p_prev.add_argument("vpath")
    p_prev.add_argument("--out-dir", required=True)
    p_prev.add_argument("--game-dir", default=None)
    p_prev.add_argument("--anim", default=None)
    p_prev.add_argument("--hidden-ui", default=None)
    p_prev.add_argument("--seed", type=int, default=0)
    p_prev.set_defaults(fn=cmd_preview_pak)

    p_bprev = sub.add_parser("batch-preview-pak", help="Stream batch PCBANKS previews in a single process")
    p_bprev.add_argument("--list-file", required=True)
    p_bprev.add_argument("--out-dir", required=True)
    p_bprev.add_argument("--game-dir", default=None)
    p_bprev.set_defaults(fn=cmd_batch_preview_pak)

    p_pmodel = sub.add_parser("preview-model", help="Decode a local 3D model (.FBX/.GLB/.OBJ/.STL) + embedded textures for preview")
    p_pmodel.add_argument("model")
    p_pmodel.add_argument("--out-dir", required=True)
    p_pmodel.add_argument("--height", type=float, default=2.0)
    p_pmodel.add_argument("--rotate-x", type=float, default=0.0)
    p_pmodel.add_argument("--rotate-y", type=float, default=0.0)
    p_pmodel.add_argument("--anim", default=None)
    p_pmodel.add_argument("--max-frames", type=int, default=120)
    p_pmodel.set_defaults(fn=cmd_preview_model)

    p_pnms = sub.add_parser("preview-nms-local", help="Decode a compiled local NMS .SCENE.MBIN/.GEOMETRY.MBIN.PC into mesh.json")
    p_pnms.add_argument("file")
    p_pnms.add_argument("--out-dir", required=True)
    p_pnms.add_argument("--anim", default=None)
    p_pnms.add_argument("--anim-file", default=None)
    p_pnms.add_argument("--draft-specs", default=None)
    p_pnms.add_argument("--max-frames", type=int, default=120)
    p_pnms.set_defaults(fn=cmd_preview_nms_local)

    p_imodel = sub.add_parser("inspect-model", help="Inspect submeshes, bones, and animations of a local 3D model")
    p_imodel.add_argument("model")
    p_imodel.add_argument("--height", type=float, default=1.6)
    p_imodel.add_argument("--rotate-x", type=float, default=0.0)
    p_imodel.add_argument("--rotate-y", type=float, default=0.0)
    p_imodel.set_defaults(fn=cmd_inspect_model)

    p_si = sub.add_parser("scene-inspect", help="Inspect a compiled NMS .SCENE.MBIN (nodes, joints, locators, animations, Luau snippet)")
    p_si.add_argument("scene")
    p_si.add_argument("--mod-root", default=None)
    p_si.add_argument("--extract-anim", default=None)
    p_si.set_defaults(fn=cmd_scene_inspect)

    p_se = sub.add_parser("scene-edit", help="Edit a compiled NMS .SCENE.MBIN in-place (add locators/lights, transforms, attach animations)")
    p_se.add_argument("scene")
    p_se.add_argument("--mod-root", default=None)
    p_se.add_argument("--add-locator", default=None)
    p_se.add_argument("--add-light", default=None)
    p_se.add_argument("--set-transform", default=None)
    p_se.add_argument("--parent", default=None)
    p_se.add_argument("--pos", default=None)
    p_se.add_argument("--rot", default=None)
    p_se.add_argument("--scale", default=None)
    p_se.add_argument("--attach-anim", action="append", default=None)
    p_se.add_argument("--link-anim", default=None)
    p_se.add_argument("--delete-anim", default=None)
    p_se.add_argument("--auto-rig", action="store_true")
    p_se.add_argument("--anim-name", default=None)
    p_se.add_argument("--anim-type", default="Loop")
    p_se.add_argument("--speed", type=float, default=1.0)
    p_se.add_argument("--anim-specs", default=None)
    p_se.add_argument("--preview", default=None)
    p_se.set_defaults(fn=cmd_scene_edit)

    p_ext = sub.add_parser("extract-pak", help="Extract PCBANKS assets into a mod project folder")
    p_ext.add_argument("vpaths", nargs="+")
    p_ext.add_argument("--out-dir", required=True)
    p_ext.add_argument("--game-dir", default=None)
    p_ext.add_argument("--with-deps", action="store_true")
    p_ext.set_defaults(fn=cmd_extract_pak)

    p_exp = sub.add_parser("export-asset", help="Export a PCBANKS asset and selected dependencies into an organized folder")
    p_exp.add_argument("vpath")
    p_exp.add_argument("--out-dir", required=True)
    p_exp.add_argument("--game-dir", default=None)
    p_exp.add_argument("--flat-pcbanks", action="store_true")
    p_exp.add_argument("--no-subfolder", action="store_true")
    p_exp.add_argument("--no-geometry", action="store_true")
    p_exp.add_argument("--no-materials", action="store_true")
    p_exp.add_argument("--no-animations", action="store_true")
    p_exp.add_argument("--dds-to-png", action="store_true")
    p_exp.add_argument("--to-mxml", action="store_true")
    p_exp.set_defaults(fn=cmd_export_asset)

    p_merge = sub.add_parser("merge")
    p_merge.add_argument("mod_dirs", nargs="+")
    p_merge.add_argument("--out", required=True)
    p_merge.add_argument("--pak", default=None)
    p_merge.add_argument("--no-compress", action="store_true")
    p_merge.set_defaults(fn=cmd_merge)

    p_off = sub.add_parser("offsets", help="Manage orion_offsets.ini & rebuild OrionCore.dll for new mods")
    p_off.add_argument("--game-dir", default=None)
    p_off.add_argument("--sync-to-sdk", action="store_true")
    p_off.add_argument("--rebuild-dll", action="store_true")
    p_off.add_argument("--edit", action="store_true")
    p_off.set_defaults(fn=cmd_offsets)

    p_conv = sub.add_parser("convert", help="Convert 3D model + PBR textures + animations to 1:1 NMS bundle")
    p_conv.add_argument("model")
    p_conv.add_argument("--id", required=True)
    p_conv.add_argument("--out", required=True)
    p_conv.add_argument("--display-name", default=None)
    p_conv.add_argument("--height", type=float, default=2.0)
    p_conv.add_argument("--rotate-x", type=float, default=0.0)
    p_conv.add_argument("--rotate-y", type=float, default=0.0)
    p_conv.add_argument("--textures-dir", default=None)
    p_conv.add_argument("--diffuse", default=None)
    p_conv.add_argument("--normal", default=None)
    p_conv.add_argument("--masks", default=None)
    p_conv.add_argument("--texture-size", type=int, default=1024)
    p_conv.add_argument("--animate", default="auto")
    p_conv.add_argument("--collision", default="box")
    p_conv.add_argument("--role", default="prop", choices=("prop", "turret", "droid", "static"))
    p_conv.add_argument("--bone-map", default=None)
    p_conv.add_argument("--anim-specs", default=None)
    p_conv.add_argument("--attach-anim", action="append", default=None, help="Attach external .fbx/.glb/.gltf animation clip(s)")
    p_conv.add_argument("--preview", default=None)
    p_conv.add_argument("--no-buildable", action="store_true")
    p_conv.add_argument("--build-group", default="PLANET_TECH")
    p_conv.add_argument("--build-subgroup", default="")
    p_conv.add_argument("--build-subtitle", default="")
    p_conv.add_argument("--build-cost-id", default="FUEL1")
    p_conv.add_argument("--build-cost-amount", type=int, default=1)
    p_conv.add_argument("--build-recipe-json", default="", help="JSON array of {id, amount, type} build ingredients")
    p_conv.add_argument("--no-build-planet", action="store_true")
    p_conv.add_argument("--no-build-base", action="store_true")
    p_conv.add_argument("--no-build-freighter", action="store_true")
    p_conv.add_argument("--no-pickup", action="store_true")
    p_conv.set_defaults(fn=cmd_convert)

    p_mbin = sub.add_parser("mbin", help="Decompile, compile, regenerate, create MBINs or convert PNG/JPG to NMS .DDS")
    p_mbin.add_argument("mbin_action", choices=("decompile", "compile", "regenerate", "create", "convert-tex"))
    p_mbin.add_argument("target", nargs="?", default="")
    p_mbin.add_argument("--out", default=None)
    p_mbin.add_argument("--template", default="cGcProductTable")
    p_mbin.add_argument("--kind", default="diffuse", choices=("diffuse", "normal", "masks", "icon"))
    p_mbin.add_argument("--size", type=int, default=1024)
    p_mbin.set_defaults(fn=cmd_mbin)

    p_a2w = sub.add_parser("audio-to-wem", help="Convert WAV/MP3/OGG/FLAC audio into NMS Wwise .WEM")
    p_a2w.add_argument("input")
    p_a2w.add_argument("-o", "--out", default=None)
    p_a2w.add_argument("--codec", default="pcm", choices=("pcm", "adpcm"))
    p_a2w.set_defaults(fn=cmd_audio_to_wem)

    p_rep = sub.add_parser("replace", help="Replace any NMS asset (audio, DDS texture/decal, 3D model, MBIN) in a project")
    p_rep.add_argument("project")
    p_rep.add_argument("target_vpath")
    p_rep.add_argument("source")
    p_rep.add_argument("--tex-size", type=int, default=1024)
    p_rep.add_argument("--codec", default="pcm", choices=("pcm", "adpcm"))
    p_rep.set_defaults(fn=cmd_replace)

    p_repl = sub.add_parser("replace-list", help="List active NMS asset replacements in a project")
    p_repl.add_argument("project")
    p_repl.set_defaults(fn=cmd_replace_list)

    p_repr = sub.add_parser("replace-revert", help="Revert an NMS asset replacement in a project")
    p_repr.add_argument("project")
    p_repr.add_argument("target_vpath")
    p_repr.set_defaults(fn=cmd_replace_revert)

    p_sh = sub.add_parser("compile-shader")
    p_sh.add_argument("input")
    p_sh.add_argument("output")
    p_sh.set_defaults(fn=cmd_compile_shader)

    p_inst = sub.add_parser("install", help="Install a .orionmod package (if target given) or OrionCore runtime")
    p_inst.add_argument("target", nargs="?", default=None)
    p_inst.add_argument("--game-dir", default=None)
    p_inst.add_argument("--platform", choices=("auto", "steam", "gamepass", "proton", "custom"), default="auto")
    p_inst.add_argument("--dry-run", action="store_true")
    p_inst.set_defaults(fn=cmd_install)

    p_inst_rt = sub.add_parser("install-runtime", help="Install or update OrionCore winmm.dll & OrionCore.dll into NMS")
    p_inst_rt.add_argument("--game-dir", default=None)
    p_inst_rt.add_argument("--platform", choices=("auto", "steam", "gamepass", "proton", "custom"), default="auto")
    p_inst_rt.add_argument("--dry-run", action="store_true")
    p_inst_rt.set_defaults(fn=cmd_install_runtime)

    p_inst_mod = sub.add_parser("install-mod", help="Install a compiled .orionmod package into GAMEDATA/MODS")
    p_inst_mod.add_argument("mod_package")
    p_inst_mod.add_argument("--game-dir", default=None)
    p_inst_mod.add_argument("--dry-run", action="store_true")
    p_inst_mod.set_defaults(fn=cmd_install_mod)

    p_uninst = sub.add_parser("uninstall")
    p_uninst.add_argument("--game-dir", default=None)
    p_uninst.add_argument("--platform", choices=("auto", "steam", "gamepass", "proton", "custom"), default="auto")
    p_uninst.add_argument("--dry-run", action="store_true")
    p_uninst.set_defaults(fn=cmd_uninstall)

    p_bk = sub.add_parser("backup-saves")
    p_bk.add_argument("--tag", default="manual")
    p_bk.add_argument("--profile", default="default")
    p_bk.add_argument("--save-dir", type=Path, default=None)
    p_bk.add_argument("--backup-root", type=Path, default=None)
    p_bk.set_defaults(fn=cmd_backup_saves)

    p_ls = sub.add_parser("list-saves")
    p_ls.add_argument("--backup-root", type=Path, default=None)
    p_ls.set_defaults(fn=cmd_list_saves)

    p_rs = sub.add_parser("restore-saves")
    p_rs.add_argument("backup_id")
    p_rs.add_argument("--save-dir", type=Path, default=None)
    p_rs.add_argument("--backup-root", type=Path, default=None)
    p_rs.add_argument("--no-safety", action="store_true")
    p_rs.set_defaults(fn=cmd_restore_saves)

    p_insp = sub.add_parser("inspect", help="Read live inspector snapshot or send console command")
    p_insp.add_argument("--cmd", default=None)
    p_insp.add_argument("--timeout", type=float, default=3.0)
    p_insp.set_defaults(fn=cmd_inspect)

    p_val = sub.add_parser("validate", help="Run full Orion NLM + Toolchain validation suite")
    p_val.set_defaults(fn=cmd_validate)

    p_docs = sub.add_parser("docs", help="Build or serve the Engine API Reference site with 1-click updater")
    p_docs.add_argument("--serve", action="store_true", help="Start local server with 1-click Engine API Updater")
    p_docs.add_argument("--port", type=int, default=8765)
    p_docs.add_argument("--no-open", action="store_true")
    p_docs.set_defaults(fn=cmd_docs)

    p_exp = sub.add_parser("export", help="Export player-ready ModManager or 1-click Standalone bundle")
    p_exp.add_argument("mod_dir", nargs="?", default=None)
    p_exp.add_argument("--runtime", action="store_true", help="Export shared OrionCore Runtime dependency zip")
    p_exp.add_argument("--mode", choices=("standalone", "manager"), default="standalone")
    p_exp.set_defaults(fn=cmd_export)

    p_sync = sub.add_parser("sync", help="Auto-detect NMS updates and self-heal Reflect cache, VFS, schemas & active mods")
    p_sync.add_argument("--force", action="store_true", help="Force full resync even if NMS fingerprint did not change")
    p_sync.add_argument("--skip-reflect", action="store_true", help="Skip OrionReflect binary analysis")
    p_sync.add_argument("--skip-mods", action="store_true", help="Skip rebuilding active mods")
    p_sync.add_argument("--game-dir", default=None)
    p_sync.set_defaults(fn=cmd_sync)

    p_test = sub.add_parser("test")
    p_test.add_argument("orionmod", nargs="?", default=None)
    p_test.set_defaults(fn=cmd_test)

    p_mcp = sub.add_parser("mcp", help="Run or configure the Orion Studio MCP (Model Context Protocol) server")
    p_mcp.add_argument("mcp_action", choices=("serve", "status", "config"), default="status", nargs="?")
    p_mcp.add_argument("--project", type=Path, default=None)
    p_mcp.add_argument("--game-dir", type=Path, default=None)
    p_mcp.add_argument("--read-only", action="store_true")
    p_mcp.add_argument("--allow-live-ipc", action="store_true")
    p_mcp.add_argument("--client", choices=("antigravity", "claude", "cursor", "vscode", "generic"), default="generic")
    p_mcp.add_argument("--out", type=Path, default=None)
    p_mcp.set_defaults(fn=cmd_mcp)

    p_diff = sub.add_parser("diff", help="Compute side-by-side DiffCheck (Vanilla or Backup) for MBIN/MXML/Luau/DDS")
    p_diff.add_argument("mod_file")
    p_diff.add_argument("--mode", choices=("vanilla", "backup"), default="vanilla")
    p_diff.add_argument("--compare", default=None)
    p_diff.add_argument("--vpath", default=None)
    p_diff.add_argument("--game-dir", default=None)
    p_diff.add_argument("--out-dir", default=None)
    p_diff.add_argument("--only-changes", action="store_true")
    p_diff.set_defaults(fn=cmd_diff)

    p_conf = sub.add_parser("conflicts", help="Scan GAMEDATA/MODS for load-order conflicts or run 1-click Orion Merge")
    p_conf.add_argument("--game-dir", default=None)
    p_conf.add_argument("--merge", action="store_true")
    p_conf.set_defaults(fn=cmd_conflicts)

    p_ood = sub.add_parser("ood", help="Out-of-Date (OOD) MBIN Checker via live NMS.exe RTTI + 1-click Migrate")
    p_ood.add_argument("--target-dir", default=None)
    p_ood.add_argument("--game-dir", default=None)
    p_ood.add_argument("--migrate", default=None)
    p_ood.set_defaults(fn=cmd_ood)

    p_rtti = sub.add_parser("rtti", help="Query 3-column RTTI / Schema Explorer (Enums, Classes, Inverse Refs, MBINs)")
    p_rtti.add_argument("--query", default="")
    p_rtti.add_argument("--class", dest="cls", default=None)
    p_rtti.add_argument("--game-dir", default=None)
    p_rtti.set_defaults(fn=cmd_rtti)

    p_res = sub.add_parser("research", help="Query NMS Language, Items (Substances/Products/Tech), and Recipes tables")
    p_res.add_argument("tab", choices=("language", "items", "recipes"))
    p_res.add_argument("--query", default="")
    p_res.add_argument("--category", default="ALL")
    p_res.add_argument("--lang", default="ENGLISH")
    p_res.add_argument("--limit", type=int, default=250)
    p_res.add_argument("--csv-out", default=None)
    p_res.add_argument("--game-dir", default=None)
    p_res.set_defaults(fn=cmd_research)

    p_st = sub.add_parser("search-text", help="Global full-text search across decompiled MBINs (SQLite FTS5 or live Regex)")
    p_st.add_argument("pattern", nargs="?", default="")
    p_st.add_argument("--regex", action="store_true")
    p_st.add_argument("--case", action="store_true")
    p_st.add_argument("--whole-word", action="store_true")
    p_st.add_argument("--glob", default="*.mbin")
    p_st.add_argument("--limit", type=int, default=200)
    p_st.add_argument("--no-fts", action="store_true")
    p_st.add_argument("--build-index", action="store_true")
    p_st.add_argument("--max-files", type=int, default=1500)
    p_st.add_argument("--game-dir", default=None)
    p_st.set_defaults(fn=cmd_search_text)

    p_sd = sub.add_parser("search-dds", help="Global wildcard/regex search for .DDS textures in PCBANKS")
    p_sd.add_argument("pattern", nargs="?", default="*")
    p_sd.add_argument("--regex", action="store_true")
    p_sd.add_argument("--limit", type=int, default=80)
    p_sd.add_argument("--thumbs", action="store_true")
    p_sd.add_argument("--thumb-dir", default=None)
    p_sd.add_argument("--game-dir", default=None)
    p_sd.set_defaults(fn=cmd_search_dds)

    p_qry = sub.add_parser("query", help="Run an ad-hoc read-only data mining query script over PCBANKS/MBIN/Language")
    p_qry.add_argument("--script", default=None)
    p_qry.add_argument("--code", default=None)
    p_qry.add_argument("--csv-out", default=None)
    p_qry.add_argument("--game-dir", default=None)
    p_qry.set_defaults(fn=cmd_query)

    p_dry = sub.add_parser("build-dryrun", help="Simulate project build with shared DataCache and semantic log")
    p_dry.add_argument("project_dir")
    p_dry.add_argument("--game-dir", default=None)
    p_dry.set_defaults(fn=cmd_build_dryrun)

    p_asset = sub.add_parser("asset", help="Manage Mod Workspace assets (add, status, build, sync)")
    asset_sub = p_asset.add_subparsers(dest="asset_action", required=True)

    p_aa = asset_sub.add_parser("add", help="Extract PCBANKS assets into project source & workspace")
    p_aa.add_argument("project_dir")
    p_aa.add_argument("vpaths", nargs="*")
    p_aa.add_argument("--folder", action="append", default=None, help="Add a whole PCBANKS folder (repeatable)")
    p_aa.add_argument("--no-recursive", action="store_true", help="With --folder: only files directly inside it")
    p_aa.add_argument("--no-deps", action="store_true")
    p_aa.add_argument("--no-convert", action="store_true")
    p_aa.add_argument("--max-files", type=int, default=2000)
    p_aa.add_argument("--game-dir", default=None)
    p_aa.set_defaults(fn=cmd_asset)

    p_as = asset_sub.add_parser("status", help="Inspect modified/compiled/outdated status of project assets")
    p_as.add_argument("project_dir")
    p_as.add_argument("--check-game", action="store_true")
    p_as.add_argument("--game-dir", default=None)
    p_as.set_defaults(fn=cmd_asset)

    p_ab = asset_sub.add_parser("build", help="Incremental build of modified workspace assets into Loose or PAK")
    p_ab.add_argument("project_dir")
    p_ab.add_argument("--mode", choices=("loose", "pak", "both"), default="loose")
    p_ab.add_argument("--install", action="store_true")
    p_ab.add_argument("--clean", action="store_true")
    p_ab.add_argument("--include-unmodified", action="store_true")
    p_ab.add_argument("--game-dir", default=None)
    p_ab.set_defaults(fn=cmd_asset)

    p_ay = asset_sub.add_parser("sync", help="Check & migrate workspace edits after an NMS game update")
    p_ay.add_argument("project_dir")
    p_ay.add_argument("--dry-run", action="store_true")
    p_ay.add_argument("--game-dir", default=None)
    p_ay.set_defaults(fn=cmd_asset)

    p_exml = sub.add_parser("exml-patch", help="Generate minimal NMS 5.58+ .EXML patch from original & modified MXML")
    p_exml.add_argument("original")
    p_exml.add_argument("modified")
    p_exml.add_argument("--out", "-o", required=True)
    p_exml.add_argument("--project-dir", default=None, help="Auto-route *.GLOBAL.EXML into GLOBALS/ inside project")
    p_exml.set_defaults(fn=cmd_exml_patch)

    p_loc = sub.add_parser("loctable", help="Generate LocTable.MXML at project root from JSON entries")
    p_loc.add_argument("project_dir")
    p_loc.add_argument("entries_json")
    p_loc.set_defaults(fn=cmd_loctable)

    p_hr = sub.add_parser("hot-reload", help="Enable/disable HotReloadModGlobals EXML patch in GAMEDATA/MODS")
    p_hr.add_argument("--game-dir", default=None)
    p_hr.add_argument("--disable", action="store_true")
    p_hr.set_defaults(fn=cmd_hot_reload)

    p_ee = sub.add_parser("export-exml", help="Runtime-to-Static: convert live globals diffs JSON into Zero-Runtime .EXML mod")
    p_ee.add_argument("diffs_json")
    p_ee.add_argument("out_mod_dir")
    p_ee.set_defaults(fn=cmd_export_exml)

    p_va = sub.add_parser("validate-assets", help="WolvenKit Depot-style validator for MODELS/TEXTURES/AUDIO references")
    p_va.add_argument("project_dir")
    p_va.add_argument("--game-dir", default=None)
    p_va.set_defaults(fn=cmd_validate_assets)

    p_ai = sub.add_parser("add-item", help="Create additive item .EXML + LocTable.MXML entry")
    p_ai.add_argument("project_dir")
    p_ai.add_argument("item_id")
    p_ai.add_argument("--name", required=True)
    p_ai.add_argument("--desc", default="Custom item added via Orion")
    p_ai.set_defaults(fn=cmd_add_item)

    p_fr = sub.add_parser("find-refs", help="Find inverse references to an asset path or ID across PCBANKS")
    p_fr.add_argument("query")
    p_fr.add_argument("--limit", type=int, default=40)
    p_fr.add_argument("--game-dir", default=None)
    p_fr.set_defaults(fn=cmd_find_refs)

    p_kg = sub.add_parser("keygen", help="Generate Ed25519 publisher keypair (.key / .pub)")
    p_kg.add_argument("--out", "-o", required=True, help="Output path prefix (creates <prefix>.key and <prefix>.pub)")
    p_kg.set_defaults(fn=cmd_keygen)

    p_sg = sub.add_parser("sign", help="Sign a .orionmod package with an Ed25519 private key")
    p_sg.add_argument("package")
    p_sg.add_argument("--key", "-k", required=True, help="Path to Ed25519 private key (.key)")
    p_sg.set_defaults(fn=cmd_sign)

    p_vf = sub.add_parser("verify", help="Verify Ed25519 signature and SHA-256 tree of a .orionmod package")
    p_vf.add_argument("package")
    p_vf.add_argument("--pubkey", "-p", default=None, help="Expected publisher .pub file or hex key")
    p_vf.set_defaults(fn=cmd_verify)

    p_hl = sub.add_parser("health", help="Detect NMS installs (Steam/GOG/Game Pass) & check runtime/offsets health")
    p_hl.add_argument("--game-dir", type=Path, default=None)
    p_hl.set_defaults(fn=cmd_health)

    p_dr = sub.add_parser("doctor", help="Run Mod Guard diagnostics (winmm/OrionCore, conflicts, and crash logs)")
    p_dr.add_argument("--game-dir", type=Path, default=None)
    p_dr.set_defaults(fn=cmd_doctor)

    p_sv = sub.add_parser("save", help="Inspect, export, or import NMS .hg (LZ4) and orion.storage mod saves")
    p_sv.add_argument("save_action", choices=("list", "inspect", "export-json", "import-json"))
    p_sv.add_argument("target", nargs="?", default="")
    p_sv.add_argument("--source", default="")
    p_sv.add_argument("--out", default=None)
    p_sv.set_defaults(fn=cmd_save)

    p_pg = sub.add_parser("patch-gen", help="Generate structured .EXML/.MXML patch from JSON field overrides")
    p_pg.add_argument("source", help="Source .MBIN or .MXML file")
    p_pg.add_argument("ops", help="JSON file or inline JSON ({field: value} or [{name, value}])")
    p_pg.add_argument("--out", "-o", required=True, help="Output .EXML/.MXML path")
    p_pg.set_defaults(fn=cmd_patch_gen)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.fn(args)
