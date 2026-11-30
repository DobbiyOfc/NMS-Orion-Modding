"""Pillar 2 — Pluggable Symbol Packs Loader & Confidence-Gated Registry.

Loads declarative `*.symbols.json` packs (starting with `official_pack.json` and
any third-party mod packs), merges resolved RVAs/offsets from the verified
`orion_reflect_cache.json` + optional `GlobalsScanner`, and gates every symbol
through ConfidenceEngine thresholds (`>= 95` for write/hook, `>= 80` for read).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from toolchain.ui_tokens.config import ORION_ROOT

OFFICIAL_PACK_PATH = ORION_ROOT / "toolchain" / "reflect" / "symbols" / "official_pack.json"
DEFAULT_CACHE_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json"
GLOBALS_CACHE_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json"


def _parse_int(val: Any) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        return int(val, 16) if val.lower().startswith("0x") else int(val)
    return 0


@dataclass(frozen=True)
class ResolvedFunctionSymbol:
    name: str
    rva: int
    confidence: int
    args: tuple[str, ...]
    return_type: str
    main_thread: bool
    aob: str = ""
    pack_id: str = ""

    @property
    def safe_to_invoke(self) -> bool:
        return self.rva > 0 and self.confidence >= 95

    @property
    def safe_to_hook(self) -> bool:
        return self.rva > 0 and self.confidence >= 95


@dataclass(frozen=True)
class ResolvedStructField:
    struct_name: str
    field_name: str
    root_pointer_rva: int
    base_offset: int
    field_offset: int
    field_type: str
    confidence: int

    @property
    def total_offset(self) -> int:
        return self.base_offset + self.field_offset

    @property
    def safe_to_read(self) -> bool:
        return self.root_pointer_rva > 0 and self.base_offset > 0 and self.confidence >= 80

    @property
    def safe_to_write(self) -> bool:
        return self.root_pointer_rva > 0 and self.base_offset > 0 and self.confidence >= 95


@dataclass(frozen=True)
class ResolvedGlobalField:
    alias: str
    class_name: str
    singleton_rva: int
    field_name: str
    offset: int
    size: int
    field_type: str
    confidence: int


@dataclass(frozen=True)
class DomainActionSpec:
    domain: str
    name: str
    function_name: str
    fallback_struct: str = ""
    fallback_field: str = ""
    fallback_mode: str = ""  # "", "add", "set"
    default_args: tuple[Any, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class DomainFieldSpec:
    domain: str
    name: str
    struct_name: str
    field_name: str
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    readonly: bool = False
    description: str = ""


@dataclass
class DomainSpec:
    name: str
    actions: dict[str, DomainActionSpec] = field(default_factory=dict)
    fields: dict[str, DomainFieldSpec] = field(default_factory=dict)


@dataclass
class SymbolRegistry:
    """In-memory resolved catalog of all loaded Symbol Packs."""

    packs_loaded: list[str] = field(default_factory=list)
    functions: dict[str, ResolvedFunctionSymbol] = field(default_factory=dict)
    structs: dict[str, dict[str, ResolvedStructField]] = field(default_factory=dict)
    globals_rvas: dict[str, int] = field(default_factory=dict)
    globals_fields: dict[str, dict[str, ResolvedGlobalField]] = field(default_factory=dict)
    globals_classes: dict[str, str] = field(default_factory=dict)
    domains: dict[str, DomainSpec] = field(default_factory=dict)

    def get_function(self, name: str) -> Optional[ResolvedFunctionSymbol]:
        return self.functions.get(name)

    def get_struct_field(self, struct_name: str, field_name: str) -> Optional[ResolvedStructField]:
        return self.structs.get(struct_name, {}).get(field_name)

    def get_global_rva(self, alias: str) -> int:
        return self.globals_rvas.get(alias.lower(), 0)

    def get_global_field(self, alias: str, field_name: str) -> Optional[ResolvedGlobalField]:
        return self.globals_fields.get(alias.lower(), {}).get(field_name)

    def summary(self) -> dict[str, Any]:
        return {
            "packs_loaded": list(self.packs_loaded),
            "functions": len(self.functions),
            "invocable_functions": sum(1 for f in self.functions.values() if f.safe_to_invoke),
            "structs": len(self.structs),
            "globals_singletons": len(self.globals_rvas),
            "globals_fields": sum(len(v) for v in self.globals_fields.values()),
        }


class SymbolPackLoader:
    """Loads official + third-party declarative Symbol Packs and binds them to verified cache."""

    def __init__(
        self,
        cache_path: Path = DEFAULT_CACHE_PATH,
        globals_cache_path: Path = GLOBALS_CACHE_PATH,
    ) -> None:
        self.cache_path = Path(cache_path)
        self.globals_cache_path = Path(globals_cache_path)

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def discover_pack_files(self, extra_dirs: Optional[list[Path]] = None) -> list[Path]:
        files: list[Path] = []
        if OFFICIAL_PACK_PATH.exists():
            files.append(OFFICIAL_PACK_PATH)
        sym_dir = OFFICIAL_PACK_PATH.parent
        if sym_dir.exists():
            for p in sorted(sym_dir.glob("*.symbols.json")):
                if p not in files:
                    files.append(p)
        search_dirs = list(extra_dirs or [])
        mods_dir = ORION_ROOT / "mods_projects"
        if mods_dir.exists():
            search_dirs.append(mods_dir)
        for root in search_dirs:
            if root.exists():
                for p in sorted(root.rglob("*.symbols.json")):
                    if p not in files:
                        files.append(p)
        return files

    def refresh_globals_cache(self, exe_path: str | Path, pack_paths: Optional[list[Path]] = None) -> dict[str, Any]:
        """Run GlobalsScanner on NMS.exe for all globals declared in packs and persist cache."""
        from toolchain.reflect.scanners.globals_scanner import GlobalsScanner

        files = pack_paths if pack_paths is not None else self.discover_pack_files()
        classes: dict[str, str] = {}
        fields: dict[str, list[str]] = {}
        for fp in files:
            data = self._load_json(fp)
            for alias, cfg in data.get("globals", {}).items():
                key = alias.lower()
                if "class_name" in cfg:
                    classes[key] = cfg["class_name"]
                flist = fields.setdefault(key, [])
                for fn in cfg.get("fields", []):
                    if fn not in flist:
                        flist.append(fn)

        scanner = GlobalsScanner(exe_path)
        scanned = scanner.scan_bulk(fields)
        payload = {
            "exe_path": str(exe_path),
            "globals": {k: v.to_dict() for k, v in scanned.items()},
        }
        self.globals_cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.globals_cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    def load_registry(
        self,
        pack_paths: Optional[list[Path]] = None,
        extra_dirs: Optional[list[Path]] = None,
    ) -> SymbolRegistry:
        """Load all Symbol Packs and resolve them against verified reflection + globals caches."""
        reg = SymbolRegistry()
        cache = self._load_json(self.cache_path)
        gcache = self._load_json(self.globals_cache_path).get("globals", {})

        cache_funcs = cache.get("rvas") or cache.get("functions", {})
        cache_rva_conf = cache.get("rva_confidence", {})
        cache_ptrs = cache.get("rvas") or cache.get("pointers", {})
        cache_offs = cache.get("offsets", {})
        cache_off_conf = cache.get("offset_confidence", {})

        def _extract(
            mapping: dict[str, Any],
            conf_map: dict[str, Any],
            key: str,
            val_key: str,
            default_conf: int = 98,
        ) -> tuple[int, int]:
            entry = mapping.get(key)
            if entry is None:
                return 0, 0
            c_entry = conf_map.get(key)
            conf_val = int(round(float(c_entry.get("score", default_conf)))) if isinstance(c_entry, dict) else default_conf
            if isinstance(entry, dict):
                return _parse_int(entry.get(val_key, entry.get("rva", entry.get("value", 0)))), int(
                    entry.get("confidence", conf_val)
                )
            return _parse_int(entry), conf_val

        files = pack_paths if pack_paths is not None else self.discover_pack_files(extra_dirs=extra_dirs)
        for fp in files:
            pack = self._load_json(fp)
            if not pack:
                continue
            pack_id = str(pack.get("pack_id", fp.stem))
            reg.packs_loaded.append(pack_id)

            # 1. Functions
            for fname, fcfg in pack.get("functions", {}).items():
                ckey = fcfg.get("cache_key", fname)
                rva, conf = _extract(cache_funcs, cache_rva_conf, ckey, "rva")
                if not rva and "rva" in fcfg:
                    rva = _parse_int(fcfg["rva"])
                    conf = int(fcfg.get("confidence", 0))
                reg.functions[fname] = ResolvedFunctionSymbol(
                    name=fname,
                    rva=rva,
                    confidence=conf,
                    args=tuple(fcfg.get("args", ())),
                    return_type=str(fcfg.get("return_type", "void")),
                    main_thread=bool(fcfg.get("main_thread", True)),
                    aob=str(fcfg.get("aob", "")),
                    pack_id=pack_id,
                )

            # 2. Structs
            for sname, scfg in pack.get("structs", {}).items():
                root_key = scfg.get("root_pointer", "")
                root_rva, root_conf = _extract(cache_ptrs, cache_rva_conf, root_key, "rva")

                base_key = scfg.get("base_offset_key", "")
                base_off, base_conf = _extract(cache_offs, cache_off_conf, base_key, "value")

                sfields = reg.structs.setdefault(sname, {})
                for fld_name, fld_cfg in scfg.get("fields", {}).items():
                    okey = fld_cfg.get("offset_key", "")
                    raw_off, oconf = _extract(cache_offs, cache_off_conf, okey, "value")
                    if not raw_off and "offset" in fld_cfg:
                        raw_off = _parse_int(fld_cfg["offset"])
                        oconf = int(fld_cfg.get("confidence", 95))
                    oval = raw_off + int(fld_cfg.get("delta", 0))
                    eff_conf = min(root_conf, base_conf, oconf) if (root_conf and base_conf) else oconf
                    sfields[fld_name] = ResolvedStructField(
                        struct_name=sname,
                        field_name=fld_name,
                        root_pointer_rva=root_rva,
                        base_offset=base_off,
                        field_offset=oval,
                        field_type=str(fld_cfg.get("type", "i32")),
                        confidence=eff_conf,
                    )

            # 3. Live Globals
            for alias, gcfg in pack.get("globals", {}).items():
                key = alias.lower()
                gentry = gcache.get(key, {})
                grva = _parse_int(gentry.get("rva", 0))
                cls_name = str(gentry.get("class_name", gcfg.get("class_name", "")))
                if grva > 0:
                    reg.globals_rvas[key] = grva
                if cls_name:
                    reg.globals_classes[key] = cls_name
                gfields = reg.globals_fields.setdefault(key, {})
                for fld_name, fmeta in gentry.get("fields", {}).items():
                    gfields[fld_name] = ResolvedGlobalField(
                        alias=key,
                        class_name=cls_name,
                        singleton_rva=grva,
                        field_name=fld_name,
                        offset=_parse_int(fmeta.get("offset", 0)),
                        size=int(fmeta.get("size", 4)),
                        field_type=str(fmeta.get("type", "f32")),
                        confidence=int(fmeta.get("confidence", 98)),
                    )

            # 4. Categorized Domains (actions, fields, shims, fallback chains, canary bounds)
            for dname, dcfg in pack.get("domains", {}).items():
                dkey = dname.lower()
                dspec = reg.domains.setdefault(dkey, DomainSpec(name=dkey))
                for aname, acfg in dcfg.get("actions", {}).items():
                    dspec.actions[aname] = DomainActionSpec(
                        domain=dkey,
                        name=aname,
                        function_name=str(acfg.get("function", aname)),
                        fallback_struct=str(acfg.get("fallback_struct", "")),
                        fallback_field=str(acfg.get("fallback_field", "")),
                        fallback_mode=str(acfg.get("fallback_mode", "")),
                        default_args=tuple(acfg.get("default_args", ())),
                        description=str(acfg.get("description", "")),
                    )
                for fname_d, fcfg_d in dcfg.get("fields", {}).items():
                    dspec.fields[fname_d] = DomainFieldSpec(
                        domain=dkey,
                        name=fname_d,
                        struct_name=str(fcfg_d.get("struct", "")),
                        field_name=str(fcfg_d.get("field", fname_d)),
                        min_value=fcfg_d.get("min"),
                        max_value=fcfg_d.get("max"),
                        readonly=bool(fcfg_d.get("readonly", False)),
                        description=str(fcfg_d.get("description", "")),
                    )

        return reg


