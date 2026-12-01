#include "native/extensions/NativeExtensionHost.h"

// Deliberately omits OrionExt_AbiVersion() to test mandatory ABI rejection.

extern "C" __declspec(dllexport) bool OrionExt_Init(const orion::extensions::OrionExtHostAPI_v1* host) {
    return host != nullptr;
}

extern "C" __declspec(dllexport) void OrionExt_Shutdown() {
}
