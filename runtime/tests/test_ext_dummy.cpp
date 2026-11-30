#include "native/extensions/NativeExtensionHost.h"

extern "C" __declspec(dllexport) bool OrionExt_Init(const orion::extensions::OrionExtHostAPI_v1* host) {
    if (!host || host->abi_version != orion::extensions::ORION_EXT_ABI_VERSION) {
        return false;
    }
    return true;
}

extern "C" __declspec(dllexport) void OrionExt_Shutdown() {
}
