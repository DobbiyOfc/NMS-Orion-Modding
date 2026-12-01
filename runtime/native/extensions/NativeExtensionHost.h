#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

struct lua_State;

namespace orion::extensions {

constexpr uint32_t ORION_EXT_ABI_VERSION = 1;

// Stable C ABI passed to opt-in native C/C++ extensions.
struct OrionExtHostAPI_v1 {
    uint32_t abi_version;
    const char* mod_id;
    void (*log_fn)(const char* level, const char* mod_id, const char* msg);
    // Allows an extension to register native C functions into the mod's Luau table.
    bool (*register_luau_fn)(void* host_ctx, const char* fn_name, int (*cfunc)(lua_State*));
    void* host_ctx;
};

using OrionExt_Init_t     = bool(*)(const OrionExtHostAPI_v1* host);
using OrionExt_Shutdown_t = void(*)();

struct LoadedExtension {
    std::string mod_id;
    std::string dll_path;
    HMODULE handle = nullptr;
    OrionExt_Shutdown_t shutdown_fn = nullptr;
};

class NativeExtensionHost {
public:
    ~NativeExtensionHost() {
        UnloadAll();
    }

    static bool CallInitGuarded(OrionExt_Init_t fn, const OrionExtHostAPI_v1* api, bool* out_ok) noexcept {
        __try {
            *out_ok = fn(api);
            return true;
        } __except (EXCEPTION_EXECUTE_HANDLER) {
            *out_ok = false;
            return false;
        }
    }

    static void CallShutdownGuarded(OrionExt_Shutdown_t fn) noexcept {
        __try {
            fn();
        } __except (EXCEPTION_EXECUTE_HANDLER) {}
    }

    static bool CallAbiVersionGuarded(uint32_t(*fn)(), uint32_t* out_ver) noexcept {
        __try {
            *out_ver = fn();
            return true;
        } __except (EXCEPTION_EXECUTE_HANDLER) {
            *out_ver = 0;
            return false;
        }
    }

    bool LoadForMod(
        const std::string& mod_id,
        const std::string& dll_path,
        const OrionExtHostAPI_v1& host_api,
        std::string& out_error)
    {
        if (host_api.abi_version != ORION_EXT_ABI_VERSION) {
            out_error = "Unsupported extension ABI version: " + std::to_string(host_api.abi_version);
            return false;
        }
        if (!host_api.log_fn || !host_api.register_luau_fn) {
            out_error = "Host API callbacks log_fn/register_luau_fn must be populated";
            return false;
        }
        int wlen = MultiByteToWideChar(CP_UTF8, 0, dll_path.c_str(), -1, nullptr, 0);
        if (wlen <= 0) {
            out_error = "Invalid UTF-8 path for extension: " + dll_path;
            return false;
        }
        std::wstring wpath(static_cast<size_t>(wlen), L'\0');
        MultiByteToWideChar(CP_UTF8, 0, dll_path.c_str(), -1, wpath.data(), wlen);

        HMODULE mod = LoadLibraryExW(
            wpath.c_str(),
            nullptr,
            LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
        if (!mod) {
            out_error = "LoadLibraryExW failed for extension: " + dll_path;
            return false;
        }
        using OrionExt_AbiVersion_t = uint32_t(*)();
        auto abi_fn = reinterpret_cast<OrionExt_AbiVersion_t>(GetProcAddress(mod, "OrionExt_AbiVersion"));
        if (!abi_fn) {
            FreeLibrary(mod);
            out_error = "Missing mandatory OrionExt_AbiVersion export in: " + dll_path;
            return false;
        }
        uint32_t ext_abi = 0;
        if (!CallAbiVersionGuarded(abi_fn, &ext_abi) || ext_abi != ORION_EXT_ABI_VERSION) {
            FreeLibrary(mod);
            out_error = "Extension reported incompatible or faulting ABI version in: " + dll_path;
            return false;
        }
        auto init_fn = reinterpret_cast<OrionExt_Init_t>(GetProcAddress(mod, "OrionExt_Init"));
        auto shut_fn = reinterpret_cast<OrionExt_Shutdown_t>(GetProcAddress(mod, "OrionExt_Shutdown"));
        if (!init_fn) {
            FreeLibrary(mod);
            out_error = "Missing OrionExt_Init export in: " + dll_path;
            return false;
        }
        bool init_ok = false;
        if (!CallInitGuarded(init_fn, &host_api, &init_ok) || !init_ok) {
            FreeLibrary(mod);
            out_error = "OrionExt_Init failed or faulted for: " + dll_path;
            return false;
        }
        loaded_.push_back(LoadedExtension{mod_id, dll_path, mod, shut_fn});
        return true;
    }

    void UnloadForMod(const std::string& mod_id) {
        auto it = loaded_.begin();
        while (it != loaded_.end()) {
            if (it->mod_id == mod_id) {
                if (it->shutdown_fn) CallShutdownGuarded(it->shutdown_fn);
                if (it->handle) FreeLibrary(it->handle);
                it = loaded_.erase(it);
            } else {
                ++it;
            }
        }
    }

    void UnloadAll() {
        for (auto it = loaded_.rbegin(); it != loaded_.rend(); ++it) {
            if (it->shutdown_fn) CallShutdownGuarded(it->shutdown_fn);
            if (it->handle) FreeLibrary(it->handle);
        }
        loaded_.clear();
    }

    size_t LoadedCount() const noexcept { return loaded_.size(); }

private:
    std::vector<LoadedExtension> loaded_;
};

} // namespace orion::extensions
