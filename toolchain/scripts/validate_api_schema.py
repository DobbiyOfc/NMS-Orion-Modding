#!/usr/bin/env python3
"""
Orion API Schema Validator & Catalog Generator (A2 + API1).

Single source of truth validator ensuring consistency between:
  1. C++ runtime bindings (runtime/native/luau/host/LuauRuntimeHost.cpp)
  2. Luau type definitions (sdk/luau/types/orion.v1.d.luau)
  3. Public API documentation (docs/APIs/orion-v1.md)
  4. Central API catalog (api/api-schema.json)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "api" / "api-schema.json"
HOST_CPP = ROOT / "runtime" / "native" / "luau" / "host" / "LuauRuntimeHost.cpp"
TYPES_DLUAU = ROOT / "sdk" / "luau" / "types" / "orion.v1.d.luau"
DOCS_V1 = ROOT / "docs" / "APIs" / "orion-v1.md"

NAMESPACE_TIERS: dict[str, dict[str, Any]] = {
    "capabilities": {"tier": "stable", "permission": None},
    "ui": {"tier": "experimental", "permission": None},
    "overlay": {"tier": "experimental", "permission": None},
    "cursor": {"tier": "stable", "permission": None},
    "input": {"tier": "stable", "permission": None},
    "audio": {"tier": "stable", "permission": None},
    "game": {"tier": "stable", "permission": None},
    "shaders": {"tier": "experimental", "permission": None},
    "assets": {"tier": "stable", "permission": None},
    "world": {"tier": "experimental", "permission": None},
    "player": {"tier": "stable", "permission": None},
    "environment": {"tier": "experimental", "permission": None},
    "camera": {"tier": "experimental", "permission": None},
    "transform": {"tier": "experimental", "permission": None},
    "notifications": {"tier": "stable", "permission": None},
    "inventory": {"tier": "experimental", "permission": None},
    "ship": {"tier": "experimental", "permission": None},
    "multitool": {"tier": "experimental", "permission": None},
    "save": {"tier": "stable", "permission": None},
    "missions": {"tier": "experimental", "permission": None},
    "entities": {"tier": "experimental", "permission": None},
    "physics": {"tier": "experimental", "permission": None},
    "base": {"tier": "experimental", "permission": None},
    "render": {"tier": "experimental", "permission": None},
    "universe": {"tier": "experimental", "permission": None},
    "actors": {"tier": "experimental", "permission": None},
    "globals": {"tier": "experimental", "permission": None},
    "domains": {"tier": "stable", "permission": None},
    "rtti": {"tier": "experimental", "permission": "unsafe.memory / unsafe.hooks"},
    "prober": {"tier": "unsafe", "permission": "unsafe.hooks"},
    "delta": {"tier": "experimental", "permission": "unsafe.memory (for appendLiveArray/restoreLiveArrays)"},
    "math": {"tier": "stable", "permission": None},
    "inspect": {"tier": "stable", "permission": None},
    "events": {"tier": "stable", "permission": None},
    "services": {"tier": "stable", "permission": None},
    "scheduler": {"tier": "stable", "permission": None},
    "storage": {"tier": "stable", "permission": None},
    "runtime": {"tier": "stable", "permission": None},
    "unsafe": {"tier": "unsafe", "permission": "unsafe.memory / unsafe.hooks"},
}

V1_SERVICES_META: dict[str, dict[str, str]] = {
    "Player": {"tier": "stable", "permission": "none (writes in-memory)", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "Exosuit": {"tier": "stable", "permission": "none (live RAM global)", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "Starship": {"tier": "stable", "permission": "none (live RAM global)", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "Exocraft": {"tier": "stable", "permission": "none (live RAM global)", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "World": {"tier": "experimental", "permission": "none", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "Environment": {"tier": "experimental", "permission": "none", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "HudService": {"tier": "experimental", "permission": "none", "test_level": "Headless + Vulkan Smoke", "compat": "NMS 7.x (Vulkan)"},
    "SoundService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "NMS 7.x"},
    "InputService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "Windows x64"},
    "RunService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "All"},
    "TweenService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "All"},
    "SaveService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "All"},
    "ShaderService": {"tier": "experimental", "permission": "none", "test_level": "Headless", "compat": "NMS 7.x (Vulkan)"},
    "BuildingService": {"tier": "experimental", "permission": "none", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
    "UniverseService": {"tier": "experimental", "permission": "none", "test_level": "Headless", "compat": "NMS 7.x"},
    "InventoryService": {"tier": "experimental", "permission": "none", "test_level": "Headless", "compat": "NMS 7.x"},
    "CollectionService": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "All"},
    "Debris": {"tier": "stable", "permission": "none", "test_level": "Headless", "compat": "All"},
    "GameGlobals": {"tier": "experimental", "permission": "none (rollback on unload)", "test_level": "Headless + Reflect", "compat": "NMS 7.x"},
}

METHOD_PERMISSION_OVERRIDES: dict[str, dict[str, str]] = {
    "delta": {
        "appendLiveArray": "unsafe.memory",
        "restoreLiveArrays": "unsafe.memory",
    },
    "rtti": {
        "invokeVTable": "unsafe.memory",
        "hookVTable": "unsafe.hooks",
    },
}


def extract_cpp_namespaces(cpp_path: Path) -> dict[str, list[str]]:
    lines = cpp_path.read_text(encoding="utf-8").splitlines()
    namespaces: dict[str, list[str]] = {}
    current_methods: list[str] = []
    in_api = False

    for line in lines:
        if "PushOrionV1Api(" in line:
            in_api = True
            continue
        if not in_api:
            continue
        if line.strip().startswith("} // namespace") or line.strip().startswith("void "):
            break

        # Collect method registrations on the current table
        for m in re.finditer(r'lua_pushcfunction\(L,\s*\w+,\s*"([^"]+)"\)', line):
            current_methods.append(m.group(1))

        # Top-level namespace assignment: standalone lua_setfield(L, -2, "ns");
        if "lua_push" not in line:
            m_ns = re.match(r'^\s*lua_setfield\(L,\s*-2,\s*"([^"]+)"\);', line)
            if m_ns:
                ns = m_ns.group(1)
                if ns in ("Keys", "registerInteractToken"):
                    current_methods.clear()
                    continue
                namespaces[ns] = sorted(set(current_methods))
                current_methods.clear()

    return namespaces


def extract_dluau_types(dluau_path: Path) -> list[str]:
    text = dluau_path.read_text(encoding="utf-8")
    return re.findall(r'^export type (\w+)', text, flags=re.MULTILINE)


def extract_doc_services(doc_path: Path) -> list[str]:
    text = doc_path.read_text(encoding="utf-8")
    services: list[str] = []
    for line in text.splitlines():
        m = re.match(r'^\|\s*`(\w+)`\s*\|', line)
        if m:
            services.append(m.group(1))
    return services


def build_schema() -> dict[str, Any]:
    cpp_ns = extract_cpp_namespaces(HOST_CPP)
    dluau_types = extract_dluau_types(TYPES_DLUAU)
    doc_services = extract_doc_services(DOCS_V1)

    ns_entries = {}
    for ns, methods in sorted(cpp_ns.items()):
        meta = NAMESPACE_TIERS.get(ns, {"tier": "experimental", "permission": None})
        entry: dict[str, Any] = {
            "tier": meta["tier"],
            "permission": meta["permission"],
            "methods": methods,
        }
        overrides = {m: p for m, p in METHOD_PERMISSION_OVERRIDES.get(ns, {}).items() if m in methods}
        if overrides:
            entry["method_permissions"] = overrides
        ns_entries[ns] = entry

    svc_entries = {}
    for svc in doc_services:
        meta = V1_SERVICES_META.get(
            svc,
            {"tier": "experimental", "permission": "none", "test_level": "Headless", "compat": "NMS 7.x"},
        )
        svc_entries[svc] = meta

    return {
        "schema_version": "1.0.0",
        "api_version": "1.0.0",
        "runtime_api_id": "@orion/v1",
        "tiers": {
            "stable": "Default APIs: UI notifications, events, scheduler, storage, core math, safe queries.",
            "experimental": "Opt-in / subject to NMS update validation: Vulkan overlay, shaders, RTTI, live globals.",
            "unsafe": "Privileged capabilities requiring manifest approval: unsafe.memory, unsafe.hooks, native.extension.",
        },
        "dluau_exported_types": dluau_types,
        "namespaces": ns_entries,
        "services": svc_entries,
    }


def validate() -> list[str]:
    errors: list[str] = []
    if not SCHEMA_PATH.exists():
        return [f"Missing {SCHEMA_PATH}. Run with --generate first."]

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    cpp_ns = extract_cpp_namespaces(HOST_CPP)
    dluau_types = set(extract_dluau_types(TYPES_DLUAU))
    doc_services = set(extract_doc_services(DOCS_V1))

    schema_ns = schema.get("namespaces", {})
    for ns, methods in cpp_ns.items():
        if ns not in schema_ns:
            errors.append(f"C++ namespace '{ns}' missing from api/api-schema.json")
            continue
        tier = schema_ns[ns].get("tier")
        if tier not in ("stable", "experimental", "unsafe"):
            errors.append(f"Namespace '{ns}' has invalid tier: {tier!r}")
        expected_methods = set(schema_ns[ns].get("methods", []))
        missing_in_schema = set(methods) - expected_methods
        missing_in_cpp = expected_methods - set(methods)
        if missing_in_schema:
            errors.append(f"Namespace '{ns}' C++ methods missing in schema: {sorted(missing_in_schema)}")
        if missing_in_cpp:
            errors.append(f"Namespace '{ns}' schema methods missing in C++: {sorted(missing_in_cpp)}")

    for ns in schema_ns:
        if ns not in cpp_ns:
            errors.append(f"Schema namespace '{ns}' not registered in LuauRuntimeHost.cpp")

    schema_svcs = set(schema.get("services", {}).keys())
    if doc_services - schema_svcs:
        errors.append(f"Docs services missing in schema: {sorted(doc_services - schema_svcs)}")
    if schema_svcs - doc_services:
        errors.append(f"Schema services missing in docs/APIs/orion-v1.md: {sorted(schema_svcs - doc_services)}")

    for t in schema.get("dluau_exported_types", []):
        if t not in dluau_types:
            errors.append(f"Schema type '{t}' missing from orion.v1.d.luau")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate or generate api/api-schema.json")
    parser.add_argument("--generate", action="store_true", help="Regenerate api/api-schema.json from sources")
    args = parser.parse_args()

    if args.generate:
        SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
        schema = build_schema()
        SCHEMA_PATH.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
        print(f"[api-schema] Generated {SCHEMA_PATH} ({len(schema['namespaces'])} namespaces, {len(schema['services'])} services)")
        return 0

    errors = validate()
    if errors:
        for e in errors:
            print(f"[api-schema] ERROR: {e}", file=sys.stderr)
        return 1

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    print(
        f"[api-schema] OK: {len(schema['namespaces'])} C++ namespaces, "
        f"{len(schema['services'])} @orion/v1 services, "
        f"{len(schema['dluau_exported_types'])} Luau types synchronized."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
