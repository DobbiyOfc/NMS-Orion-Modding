#include "native/extensions/NativeExtensionHost.h"

extern "C" __declspec(dllexport) uint32_t OrionExt_AbiVersion() {
    return orion::extensions::ORION_EXT_ABI_VERSION;
}

static int dummy_ping(lua_State*) {
    return 0;
}

extern "C" __declspec(dllexport) bool OrionExt_Init(const orion::extensions::OrionExtHostAPI_v1* host) {
    if (!host || host->abi_version != orion::extensions::ORION_EXT_ABI_VERSION) {
        return false;
    }
    if (!host->log_fn || !host->register_luau_fn) {
        return false;
    }
    host->log_fn("INFO", host->mod_id, "test_ext_dummy initialized");
    return host->register_luau_fn(host->host_ctx, "dummyPing", &dummy_ping);
}

extern "C" __declspec(dllexport) void OrionExt_Shutdown() {
}
