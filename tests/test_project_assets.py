"""Tests for ProjectAssetManager (Mod Workspace add -> modify -> incremental build -> loose/pak)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.orion_pak import pack_directory
from toolchain.platform.project_assets import ProjectAssetManager


def _make_fake_game_dir(tmp_path: Path) -> Path:
    game_dir = tmp_path / "NMS"
    pcbanks = game_dir / "GAMEDATA" / "PCBANKS"
    pcbanks.mkdir(parents=True)

    staging = tmp_path / "pak_staging"
    (staging / "TEXTURES").mkdir(parents=True)
    (staging / "SHADERS").mkdir(parents=True)
    (staging / "TEXTURES" / "ICON.DDS").write_bytes(b"DDS_ORIGINAL_BYTES")
    (staging / "SHADERS" / "FLASH.GLSL").write_text("// original shader\n", encoding="utf-8")

    pack_directory(staging, pcbanks / "NMSARC.Test.pak", compress=True)
    return game_dir


def test_candidate_vpaths_expand_geometry_and_filter() -> None:
    from toolchain.platform.project_assets import _candidate_vpaths

    assert _candidate_vpaths("MODELS/X/SHIP.GEOMETRY.MBIN") == [
        "models/x/ship.geometry.mbin.pc",
        "models/x/ship.geometry.data.mbin.pc",
    ]
    assert _candidate_vpaths("TEXTURES/A/B.DDS") == ["textures/a/b.dds"]
    assert _candidate_vpaths("just a name") == []
    assert _candidate_vpaths("models/x/readme.txt") == []


def test_add_modify_and_incremental_build(tmp_path: Path) -> None:
    game_dir = _make_fake_game_dir(tmp_path)
    proj_dir = tmp_path / "BetterJetpack"
    proj_dir.mkdir()
    (proj_dir / "orion_mod.json").write_text(
        json.dumps({"id": "better_jetpack", "name": "BetterJetpack"}), encoding="utf-8"
    )

    mgr = ProjectAssetManager(proj_dir, game_dir=game_dir)
    add_res = mgr.add_assets(["TEXTURES/ICON.DDS", "SHADERS/FLASH.GLSL"])
    assert add_res["ok"] is True
    assert add_res["added_count"] == 2
    assert (proj_dir / "assets" / "source" / "textures" / "icon.dds").is_file()
    assert (proj_dir / "assets" / "workspace" / "shaders" / "flash.glsl").is_file()

    # Neither file modified yet -> incremental build skips both
    st0 = mgr.status()
    assert st0["counts"]["total"] == 2
    assert st0["counts"]["modified"] == 0

    b0 = mgr.build(package_mode="loose")
    assert b0["ok"] is True
    assert b0["compiled_count"] == 0
    assert b0["skipped_unmodified_count"] == 2

    # Modify only FLASH.GLSL in workspace
    ws_shader = proj_dir / "assets" / "workspace" / "shaders" / "flash.glsl"
    ws_shader.write_text("// modified flash shader\n", encoding="utf-8")

    st1 = mgr.status()
    assert st1["counts"]["modified"] == 1

    # Build Loose + PAK
    b1 = mgr.build(package_mode="both", install=True)
    assert b1["ok"] is True
    assert b1["compiled_count"] == 1
    assert b1["compiled"] == ["shaders/flash.glsl"]
    assert b1["skipped_unmodified_count"] == 1
    assert (proj_dir / "dist" / "Loose" / "BetterJetpack" / "shaders" / "flash.glsl").is_file()
    assert not (proj_dir / "dist" / "Loose" / "BetterJetpack" / "textures" / "icon.dds").exists()
    assert Path(b1["pak_path"]).is_file()
    assert (game_dir / "GAMEDATA" / "MODS" / "BetterJetpack" / "shaders" / "flash.glsl").is_file()
