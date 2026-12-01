# Advanced: `orion.unsafe`, RTTI/VTable & Native C++ Extensions

By default, every Orion Luau mod runs inside a strict sandbox (`@orion/v1`) with no arbitrary memory access and no direct native calls.

For **advanced developers** who need capabilities not yet exposed by the stable `@orion/v1` contract—such as reading/writing arbitrary `NMS.exe` memory, invoking unexposed internal C++ functions, installing dynamic hooks, or shipping custom C/C++ DLLs—Orion provides two **opt-in** escape hatches backed by `Microkernel.h` and `NativeExtensionHost.h`.

---

## 1. Security Model (Double Opt-In, Deny by Default)

Unsafe APIs and native extensions are **disabled by default**. Both conditions must be met before a mod can use them:

1. **Manifest declaration (`orion_mod.json`)**: The mod must explicitly request the permission(s):
   - `"unsafe.memory"` — enables `orion.unsafe` memory/AOB/invoker calls, `orion.rtti.invokeVTable`, and `orion.delta.*LiveArray*`.
   - `"unsafe.hooks"` — enables `orion.unsafe` dynamic hooks, `orion.rtti.hookVTable`, and `orion.prober.attach`.
   - `"native.extension"` — enables loading C/C++ DLLs listed in `native_extensions`.
2. **Host approval**: The runtime host must explicitly approve the `mod_id` via `OrionLuauHost::ApproveUnsafeMemoryForMod(mod_id, true)` / `ApproveUnsafeHooksForMod(mod_id, true)` (or `ApproveUnsafeForMod(mod_id, true)`) for `unsafe.*`, or `OrionLuauHost::ApproveExtensionsForMod(mod_id, true)` for `native.extension`.

If either check fails, `orion.unsafe` is `nil` and any gated call raises a Luau error.

```json
{
  "id": "my_advanced_mod",
  "version": "1.0.0",
  "api_version": "1.0",
  "entry": "main",
  "permissions": ["unsafe.memory", "unsafe.hooks", "native.extension"],
  "native_extensions": ["bin/my_ext.dll"]
}
```

### Stability & Update Trade-offs

| Layer | Sandbox | Crash Safety | Across NMS Updates |
|---|---|---|---|
| Standard `@orion/v1` | Full (CPU & RAM budgeted) | High | Cache-assisted (`OrionReflect` + `OrionMBIN`; verify in-game per update) |
| `orion.unsafe` / `orion.rtti` | Opt-in (`unsafe.*`) | SEH + `VirtualQuery` guarded | Depends on mod (use `findAOB` / `orion.rtti`, not hardcoded RVAs) |
| Native C/C++ Extension (`.dll`) | None (full native process access) | Developer responsibility | Developer responsibility |

---

## 2. `orion.unsafe` (Microkernel Memory, Native Invoker & Dynamic Hooks)

All memory reads/writes and native invocations in `orion.unsafe` run through `orion::microkernel` (`runtime/native/microkernel/Microkernel.h`), which validates page protections via `VirtualQuery` and wraps execution in Windows SEH (`__try` / `__except`) to prevent unhandled access violations.

### Memory & Pattern Scanning (`unsafe.memory`)
- `orion.unsafe.getModuleBase() -> number` — Returns the base address of `NMS.exe`.
- `orion.unsafe.findAOB(pattern: string) -> number` — Scans `NMS.exe` for an IDA-style byte pattern (e.g. `"48 8B 05 ? ? ? ? 48 85 C0"`). Returns the address or `0`.
- `orion.unsafe.resolvePointerChain(baseAddr: number, offsets: { number }) -> number?` — Safely dereferences a multi-level pointer chain (up to 32 levels).
- `orion.unsafe.safeReadU64(addr: number) -> number?`
- `orion.unsafe.safeReadInt32(addr: number) -> number?`
- `orion.unsafe.safeReadFloat(addr: number) -> number?`
- `orion.unsafe.safeReadBytes(addr: number, len: number) -> string?` (max 1 MiB per call)
- `orion.unsafe.safeWriteBytes(addr: number, bytes: string) -> boolean` (requires writable page; max 1 MiB)

### Calling Unexposed Internal C++ Functions (`unsafe.memory`)
- `orion.unsafe.invokeNative(funcAddr: number, intArgs?: { number }, floatArgs?: { number }, mainThread?: boolean) -> (status: number, retVal: number)`
  - Follows Windows x64 ABI (up to 6 integer/pointer args in `iargs`, up to 4 floating-point args in `fargs`).
  - `mainThread` defaults to `true`, dispatching the call onto the game's main thread via `MainThreadDispatcher` (2000 ms timeout).
  - Status codes: `0` = OK, `-2` = SEH fault, `-3` = invalid address, `-4` = main-thread timeout.

### Dynamic Native Hooks (`unsafe.hooks`)
Up to **16 simultaneous dynamic hook slots** (`MAX_DYNAMIC_HOOKS = 16`):
- `orion.unsafe.installDynamicHook(name: string, rva: number, patchLen: number, ruleMode?: number, ruleInt?: number, ruleFloat?: number) -> number` — Returns slot index (`>= 0`) or negative on error.
- `orion.unsafe.removeDynamicHook(slotIdx: number) -> boolean`
- `orion.unsafe.setDynamicHookVTableGuard(slotIdx: number, expectedVtableRva: number) -> boolean` — Auto-disables the hook if `this` does not match the expected VTable RVA.

Hook rule modes (also exposed as constants on `orion.unsafe`):
- `orion.unsafe.HOOK_OBSERVER` (`0`) — Pushes an event to Event Queue 2.0 and calls the original function.
- `orion.unsafe.HOOK_CANCEL_RETURN_CONST` (`1`) — Pushes an event, skips the original function, and returns `ruleInt`.
- `orion.unsafe.HOOK_MULTIPLY_ARG1_I32` (`2`) — Pushes an event, multiplies integer arg1 (`edx`) by `ruleFloat`, and calls the original function.

### Example (`orion.unsafe`)
```luau
--!strict
local orion = require("@orion/v1")

if not orion.unsafe then
    orion.runtime.log("WARN", "unsafe permission not approved; running in safe mode.")
    return
end

local base = orion.unsafe.getModuleBase()
local hit = orion.unsafe.findAOB("48 8B 05 ? ? ? ? 48 85 C0 74")
if hit ~= 0 then
    local val = orion.unsafe.safeReadFloat(hit)
    orion.runtime.log("INFO", string.format("NMS base=0x%X hit=0x%X val=%s", base, hit, tostring(val)))
end

-- Observer hook on a known RVA (emits into orion.events)
local slot = orion.unsafe.installDynamicHook("my_probe", 0x123456, 14, orion.unsafe.HOOK_OBSERVER)
if slot >= 0 then
    orion.runtime.log("INFO", "Installed dynamic hook in slot " .. tostring(slot))
end
```

---

## 3. `orion.rtti`, `orion.prober` & `orion.delta` (Live RTTI/VTable & Array Patching)

### Read-Only RTTI Inspection (Always Available)
- `orion.rtti.summary() -> { domains: number, classes: number, methods: number }`
- `orion.rtti.classes(domainFilter?: string) -> { string }`
- `orion.rtti.methods(className: string) -> { { vtableSlot: number, rva: number } }`
- `orion.rtti.search(query?: string, limit?: number) -> { { className: string, domain: string, vtableRva: number, slotCount: number } }`
- `orion.rtti.getVTableRva(className: string) -> number`
- `orion.rtti.getMethodRva(className: string, slotIdx: number) -> number`

### Permission-Gated VTable Calls, Slot Probing & Live Array Patching
- `orion.rtti.invokeVTable(className: string, slotIdx: number, instancePtr: number, extraIntArgs?: { number }, mainThread?: boolean) -> (status: number, retVal: number)` *(requires `unsafe.memory`)*
- `orion.rtti.hookVTable(hookName: string, className: string, slotIdx: number, ruleMode?: number, ruleInt?: number, ruleFloat?: number) -> number` *(requires `unsafe.hooks`)*
- `orion.prober.attach(className: string, maxHooks?: number) -> number` *(requires `unsafe.hooks`)* — Attaches observer hooks across VTable slots to discover live method behavior (`setTag`, `ingest`, `confirmed`, `detachAll`).
- `orion.delta.appendLiveArray(arrayHeaderAddr: number, entryBytes: string) -> number` *(requires `unsafe.memory`)* — Appends an entry to a live `cTkDynamicArray` in memory.
- `orion.delta.restoreLiveArrays() -> number` *(requires `unsafe.memory`)* — Restores all live-patched arrays.

---

## 4. Native C/C++ Extensions (`NativeExtensionHost` ABI v1)

When Luau + `orion.unsafe` is not enough (for example, heavy per-frame C++ logic, custom MinHook detours, or direct OS/library integration), a mod can bundle a Windows x64 DLL declared in `orion_mod.json` under `"native_extensions"` with `"native.extension"` permission.

### ABI Contract (`runtime/native/extensions/NativeExtensionHost.h`)
Your DLL must export `OrionExt_Init` (and optionally `OrionExt_Shutdown`):

```cpp
#include <cstdint>

struct lua_State;

struct OrionExtHostAPI_v1 {
    uint32_t abi_version; // == 1
    const char* mod_id;
    void (*log_fn)(const char* level, const char* mod_id, const char* msg);
    bool (*register_luau_fn)(void* host_ctx, const char* fn_name, int (*cfunc)(lua_State*));
    void* host_ctx;
};

extern "C" __declspec(dllexport) bool OrionExt_Init(const OrionExtHostAPI_v1* host) {
    if (!host || host->abi_version != 1) return false;
    if (host->log_fn) {
        host->log_fn("INFO", host->mod_id, "Custom native extension initialized!");
    }
    return true;
}

extern "C" __declspec(dllexport) void OrionExt_Shutdown() {
    // Clean up hooks, threads, and allocations before FreeLibrary.
}
```

Native extensions are loaded after the mod's Luau entrypoint boots and are automatically unloaded via `OrionExt_Shutdown()` + `FreeLibrary()` when the mod unloads or the runtime shuts down.

### Loading Contract, Path Validation & Trust Boundary
- **Dev Mode (`LoadDevMod`):** `native_extensions` entries are resolved relative to the mod's root directory (`source_path`).
- **Closed `.orionmod` Packages (`LoadClosedMod`):** Declared `native_extensions` DLLs are SHA-256 verified and extracted into `_ext_cache/<mod_id>/` before loading.
- **Path & Search Policy:** Absolute paths, `..` traversal, and paths escaping the authorized directory are rejected (`std::filesystem::weakly_canonical`). DLLs are loaded via `LoadLibraryExW` with `LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS`.
- **Full-Trust Warning:** Approving `native.extension` grants the DLL full native execution privileges inside `NMS.exe`; `ModAlloc` and `ModInterrupt` do not constrain native C++ threads, memory, or cleanup.
