#pragma once
#include <windows.h>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <string>
#include <unordered_map>

namespace orion::reflection {

struct CachedEntry {
    uintptr_t value = 0;
    int32_t   confidence = 0;
};

struct VerifiedCache {
    bool matched_executable = false;
    std::unordered_map<std::string, CachedEntry> rvas;
    std::unordered_map<std::string, CachedEntry> offsets;

    // Hard safety gates matching ConfidenceEngine v5.0:
    //   Hooks require confidence >= 95; read-only offsets/symbols require >= 80.
    bool GetHookRVA(const std::string& name, uintptr_t& out) const {
        auto it = rvas.find(name);
        if (it == rvas.end() || it->second.confidence < 95 || it->second.value == 0) return false;
        out = it->second.value;
        return true;
    }

    bool GetReadRVA(const std::string& name, uintptr_t& out) const {
        auto it = rvas.find(name);
        if (it == rvas.end() || it->second.confidence < 80 || it->second.value == 0) return false;
        out = it->second.value;
        return true;
    }

    bool GetOffset(const std::string& name, uintptr_t& out) const {
        auto it = offsets.find(name);
        if (it == offsets.end() || it->second.confidence < 80 || it->second.value == 0) return false;
        out = it->second.value;
        return true;
    }
};

inline VerifiedCache LoadVerifiedAdaptiveCache(uint32_t live_pe_ts, uint64_t live_text_hash) {
    VerifiedCache vc{};
    if (!live_pe_ts || !live_text_hash) return vc;

    // Resolve path relative to OrionCore.dll: ..\orion_reflect\cache\current\orion_reflect_cache.ini
    HMODULE self_mod = nullptr;
    if (!GetModuleHandleExA(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCSTR>(&LoadVerifiedAdaptiveCache), &self_mod)) {
        return vc;
    }
    char dll_path[MAX_PATH]{};
    DWORD n = GetModuleFileNameA(self_mod, dll_path, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return vc;

    std::string dir(dll_path);
    auto slash = dir.find_last_of("\\/");
    if (slash != std::string::npos) dir.resize(slash);
    auto parent = dir.find_last_of("\\/");
    if (parent == std::string::npos) return vc;
    std::string ini_path = dir.substr(0, parent) + "\\orion_reflect\\cache\\current\\orion_reflect_cache.ini";

    std::ifstream in(ini_path);
    if (!in.is_open()) return vc;

    uint32_t file_ts = 0;
    uint64_t file_hash = 0;
    std::string line;
    while (std::getline(in, line)) {
        auto eq = line.find('=');
        if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq);
        std::string v = line.substr(eq + 1);
        if (!v.empty() && v.back() == '\r') v.pop_back();

        if (k == "pe_timestamp") {
            file_ts = static_cast<uint32_t>(std::strtoul(v.c_str(), nullptr, 16));
        } else if (k == "text_hash") {
            file_hash = std::strtoull(v.c_str(), nullptr, 16);
        } else if (k.rfind("rva.", 0) == 0 || k.rfind("off.", 0) == 0) {
            auto colon = v.find(':');
            if (colon == std::string::npos) continue;
            uintptr_t val = static_cast<uintptr_t>(std::strtoull(v.substr(0, colon).c_str(), nullptr, 16));
            int32_t conf = std::atoi(v.substr(colon + 1).c_str());
            if (k.rfind("rva.", 0) == 0) {
                vc.rvas[k.substr(4)] = {val, conf};
            } else {
                vc.offsets[k.substr(4)] = {val, conf};
            }
        }
    }

    if (file_ts == live_pe_ts && file_hash == live_text_hash) {
        vc.matched_executable = true;
    } else {
        vc.rvas.clear();
        vc.offsets.clear();
    }
    return vc;
}

} // namespace orion::reflection
