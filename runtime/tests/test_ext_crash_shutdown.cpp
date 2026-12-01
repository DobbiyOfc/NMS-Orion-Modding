#include "native/extensions/NativeExtensionHost.h"
#include <cstdint>

extern "C" __declspec(dllexport) uint32_t OrionExt_AbiVersion() {
    return orion::extensions::ORION_EXT_ABI_VERSION;
}

extern "C" __declspec(dllexport) bool OrionExt_Init(const orion::extensions::OrionExtHostAPI_v1* host) {
    if (!host || host->abi_version != orion::extensions::ORION_EXT_ABI_VERSION) {
        return false;
    }
    return host->log_fn != nullptr && host->register_luau_fn != nullptr;
}

extern "C" __declspec(dllexport) void OrionExt_Shutdown() {
    // Deterministic Access Violation to test SEH protection in UnloadAll()
    volatile uintptr_t bad_addr = 0x10;
    *reinterpret_cast<volatile int*>(bad_addr) = 0xDEAD;
}
