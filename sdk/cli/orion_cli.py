"""Orion NLM Unified Offline CLI (``sdk/cli/orion_cli.py``).

Backward-compatible entrypoint and symbol facade delegating to ``sdk.cli.main``,
``sdk.cli.commands``, and ``sdk.cli.validators``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from sdk.cli.commands import (  # noqa: E402,F401
    _install_mod_package,
    _load_json_arg,
    _parse_vec3_csv,
    cmd_add_item,
    cmd_asset,
    cmd_backup_saves,
    cmd_build,
    cmd_build_data,
    cmd_build_dryrun,
    cmd_check,
    cmd_compile_shader,
    cmd_conflicts,
    cmd_convert,
    cmd_diff,
    cmd_docs,
    cmd_exml_patch,
    cmd_export,
    cmd_export_asset,
    cmd_export_exml,
    cmd_extract_pak,
    cmd_find_refs,
    cmd_hot_reload,
    cmd_inspect,
    cmd_inspect_model,
    cmd_install,
    cmd_install_mod,
    cmd_install_runtime,
    cmd_list_saves,
    cmd_loctable,
    cmd_mbin,
    cmd_mcp,
    cmd_merge,
    cmd_new,
    cmd_offsets,
    cmd_ood,
    cmd_pack,
    cmd_pak,
    cmd_preview_model,
    cmd_preview_nms_local,
    cmd_preview_pak,
    cmd_query,
    cmd_research,
    cmd_restore_saves,
    cmd_rtti,
    cmd_scene_edit,
    cmd_scene_inspect,
    cmd_search_dds,
    cmd_search_text,
    cmd_sync,
    cmd_test,
    cmd_uninstall,
    cmd_validate,
    cmd_validate_assets,
)
from sdk.cli.common import (  # noqa: E402,F401
    DIST_DIR,
    GLSLANG_EXE,
    INSTALLER_EXE,
    LUAUC_EXE,
    ROOT,
    TESTS_EXE,
    TYPES_FILE,
    ensure_repo_on_path,
)
from sdk.cli.main import build_parser, main  # noqa: E402,F401
from sdk.cli.validators import (  # noqa: E402,F401
    _ALLOWED_PERMISSIONS,
    _load_mod_manifest,
    _validate_manifest_schema,
    find_non_empty_entries,
    validate_new_target,
)

if __name__ == "__main__":
    raise SystemExit(main())
