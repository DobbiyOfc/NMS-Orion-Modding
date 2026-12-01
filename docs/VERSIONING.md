# Orion Versioning & Compatibility Policy (SemVer)

Orion maintains **four independent version numbers** so that internal runtime updates, Luau API additions, package format changes, and C/C++ native extension ABIs can evolve without unnecessary breakage:

| Layer | Current Version | Compatibility Rule | Where Enforced |
|---|---|---|---|
| **OrionCore Runtime** | `VERSION` (e.g. `5.5.0`) | Semantic Versioning (`MAJOR.MINOR.PATCH`). Patch/Minor updates preserve backward compatibility for mods targeting the same API Major. | `VERSION`, `CMakeLists.txt`, `OrionCore.dll` |
| **Luau API (`@orion/v1`)** | `1.0.0` (accepts `1.x`, e.g. `1.0`, `1.0.0`–`1.x.y`) | Major `1` is backward-compatible across `1.x`. Major `>= 2` is rejected by v1 hosts. | `sdk/cli/validators/manifest.py`, `ModLifecycle.cpp`, `api/api-schema.json` |
| **`.orionmod` Package Format** | `1` (ORIONMOD magic + JSON manifest) | Additive manifest fields (such as `signature`, `publisher_pubkey`) are backward-compatible within format v1. | `OrionLuauPackage.h`, `orion_luauc` |
| **Native Extension C ABI** | `1` (`ORION_EXT_ABI_VERSION`) | Exact major match required; extensions must export `OrionExt_AbiVersion()` returning `1`. | `NativeExtensionHost.h` |

## Upgrade & Rejection Behavior

- **Compatible (`1.0`, `1.0.0`, `1.2.0`):** Accepted by CLI `orion check`, `orion_luauc`, and `OrionLuauHost`.
- **Incompatible (`2.0.0`, `0.9`, malformed):** Rejected cleanly at validation and load time with an explicit version mismatch diagnostic rather than silent undefined behavior.
