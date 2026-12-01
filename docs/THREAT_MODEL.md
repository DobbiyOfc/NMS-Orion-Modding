# NMS Orion Security & Threat Model

This document describes the **actual security boundaries, isolation mechanisms, and trust assumptions** implemented in `OrionCore` (`runtime/native/luau/host/LuauRuntimeHost.cpp`).

> [!IMPORTANT]
> **What "sandboxed Luau VM" means here:** Standard Luau mods run in isolated per-mod VMs with memory/CPU budgets and no direct OS/filesystem/process APIs. However, **user-approved `orion.unsafe` permissions or native C++ `native_extensions` run with full `NMS.exe` process privileges.**

---

## 1. Per-Mod VM Isolation (Default Sandbox)

Each loaded mod receives its own `LuauModInstance` and isolated `lua_State`:

1. **Frozen Globals (`luaL_sandbox`):**
   - Built-in tables and globals are marked read-only so one mod cannot monkey-patch shared Luau globals.
   - Standard `io`, `os.execute`, and arbitrary host filesystem APIs are **not** exposed to Luau mods.
2. **Per-Mod Memory Budget:**
   - Every `lua_State` uses a custom allocator (`ModAlloc`) tracking `allocated_bytes` against `manifest.max_memory_bytes`.
   - Exceeding the limit returns `nullptr` to Luau, raising an out-of-memory error inside that mod's VM without crashing `NMS.exe`.
3. **Per-Mod CPU Watchdog (`ModInterrupt`):**
   - Luau VM interrupt callbacks check `NowSeconds() > mod->deadline_sec` against `manifest.max_frame_budget_ms` (and a 50 ms boot budget on load).
   - Infinite loops or runaway callbacks raise `"OrionScheduler: CPU budget exceeded"` and increment `budget_overruns`.
4. **Path-Traversal Guards (`require` & `orion.assets`):**
   - `require(...)` and `orion.assets` reject `..` parent directory traversal and absolute/outside paths, restricting reads to the mod's own `.orionmod` archive or project directory.
5. **Scoped Persistence & Cross-Mod RPC:**
   - `orion.storage` restricts persistence to per-mod scoped JSON storage.
   - `orion.services` mediates cross-mod communication strictly via JSON-serialized RPC rather than shared Luau tables or pointers.

---

## 2. Opt-In Privileged Capabilities (`orion.unsafe` & `native_extensions`)

The following capabilities are **default-deny**:

- `unsafe.memory` (`orion.unsafe.getModuleBase`, `findAOB`, `resolvePointerChain`, `safeRead*`, `safeWriteBytes`, `invokeNative`, `orion.rtti.invokeVTable`, `orion.delta.*LiveArray*`)
- `unsafe.hooks` (`orion.unsafe.installDynamicHook`, `removeDynamicHook`, `setDynamicHookVTableGuard`, `orion.rtti.hookVTable`, `intercept`, `orion.prober.attach`)
- `native.extension` (loading mod-bundled native DLLs listed in `native_extensions`)

To activate each capability independently, **both** conditions must hold:
1. The mod manifest explicitly declares the permission (`unsafe.memory`, `unsafe.hooks`, or `native.extension`).
2. The user/host explicitly approves that specific capability (`OrionLuauHost::ApproveUnsafeMemoryForMod`, `ApproveUnsafeHooksForMod`, or `ApproveExtensionsForMod`).

### Known Limitations & Trust Boundaries
- **Three Trust Levels:**
  1. **Standard Luau (`@orion/v1`):** Isolated per-mod VM with `ModAlloc` and `ModInterrupt`.
  2. **Privileged Luau (`unsafe.memory` / `unsafe.hooks`):** SEH + `VirtualQuery` guarded reads/writes, but full `NMS.exe` process privileges once approved.
  3. **Native C/C++ Extensions (`native.extension`):** Full native `NMS.exe` process access with no VM isolation; extensions are responsible for their own thread safety, timeouts, and cleanup.
- **VM-Only Memory Budget:** `ModAlloc` tracks allocations made by the Luau VM only; C++ buffers, package loading structures, embedded assets, and native extensions are not billed to `ModAlloc`.
- **Watchdog Scope:** `ModInterrupt` bounds Luau bytecode execution, but cannot interrupt a blocking C++ native extension call or a blocking hook running on a game thread.
- **Pointer Validation Scope:** `orion::memory::IsReadableRegion` (`PointerValidator.h`) checks `MEM_COMMIT`, explicit readable page protections, region bounds, and SEH boundaries as a crash-mitigation layer—not an absolute safety guarantee.
- **Package Integrity vs. Authenticity:** `.orionmod` `sha256_tree` verifies file integrity against corruption, not cryptographic author identity (no digital signature).
