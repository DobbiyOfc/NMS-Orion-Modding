#pragma once
// ============================================================================
// OrionOffsetsConfig.h — Single-File Hotfix & Auto-Sync System
// Reads and auto-syncs `orion_offsets.ini` in the MODS folder
// (<NMS>\GAMEDATA\MODS\orion_offsets.ini or <repo>\mods\orion_offsets.ini),
// falling back to adjacent to OrionCore.dll (zero C++ recompile needed).
//
// Supports:
//   [Meta]    enabled, safe_mode, nms_version, target_pe_timestamp,
//             match_mode (auto | exact), auto_sync (true | false)
//   [Hooks]   enable/disable individual hooks if an NMS update breaks one
//   [AOB]     override any byte-pattern (e.g. "48 8B C4 ?? 53")
//   [RVA]     override any function/global RVA directly in hex
//   [Offsets] override any struct field offset directly in hex
// ============================================================================

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace orion::reflection {

class OffsetsConfig {
public:
    static constexpr const char* kOrionDllVersion = "5.0.0";

    static OffsetsConfig& Instance() {
        static OffsetsConfig inst;
        return inst;
    }

    static int CompareSemver(const std::string& a, const std::string& b) {
        auto parse = [](const std::string& s) {
            std::vector<int> parts(3, 0);
            std::istringstream iss(s);
            std::string tok;
            for (int i = 0; i < 3 && std::getline(iss, tok, '.'); ++i) {
                parts[i] = std::atoi(tok.c_str());
            }
            return parts;
        };
        auto pa = parse(a);
        auto pb = parse(b);
        for (int i = 0; i < 3; ++i) {
            if (pa[i] != pb[i]) return (pa[i] < pb[i]) ? -1 : 1;
        }
        return 0;
    }

    static std::string Trim(const std::string& s) {
        size_t a = 0;
        while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
        size_t b = s.size();
        while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
        return s.substr(a, b - a);
    }

    static std::string ToLower(std::string s) {
        for (auto& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        return s;
    }

    static bool ParseBool(const std::string& v, bool fallback) {
        std::string lv = ToLower(Trim(v));
        if (lv == "1" || lv == "true" || lv == "yes" || lv == "on") return true;
        if (lv == "0" || lv == "false" || lv == "no" || lv == "off") return false;
        return fallback;
    }

    static uint64_t ParseHexOrDec(const std::string& v) {
        std::string t = Trim(v);
        if (t.empty()) return 0;
        return std::strtoull(t.c_str(), nullptr, 0);
    }

    static std::string FormatHex(uint64_t v) {
        std::ostringstream oss;
        oss << "0x" << std::uppercase << std::hex << v;
        return oss.str();
    }

    static std::vector<int16_t> ParseAOBString(const std::string& pat_str) {
        std::vector<int16_t> out;
        std::istringstream iss(pat_str);
        std::string tok;
        while (iss >> tok) {
            if (tok == "?" || tok == "??" || tok == "*") {
                out.push_back(-1);
            } else {
                char* endp = nullptr;
                unsigned long b = std::strtoul(tok.c_str(), &endp, 16);
                if (endp != tok.c_str() && b <= 0xFF) {
                    out.push_back(static_cast<int16_t>(b));
                }
            }
        }
        return out;
    }

    static std::string GetLiveExeVersion() {
        char exe_path[MAX_PATH]{};
        DWORD len = GetModuleFileNameA(nullptr, exe_path, MAX_PATH);
        if (len == 0 || len >= MAX_PATH) return "unknown";

        HMODULE ver_mod = LoadLibraryA("version.dll");
        if (!ver_mod) return "unknown";

        using FnGetFileVersionInfoSizeA = DWORD(WINAPI*)(LPCSTR, LPDWORD);
        using FnGetFileVersionInfoA = BOOL(WINAPI*)(LPCSTR, DWORD, DWORD, LPVOID);
        using FnVerQueryValueA = BOOL(WINAPI*)(LPCVOID, LPCSTR, LPVOID*, PUINT);

        auto pGetSize = reinterpret_cast<FnGetFileVersionInfoSizeA>(GetProcAddress(ver_mod, "GetFileVersionInfoSizeA"));
        auto pGetInfo = reinterpret_cast<FnGetFileVersionInfoA>(GetProcAddress(ver_mod, "GetFileVersionInfoA"));
        auto pQuery = reinterpret_cast<FnVerQueryValueA>(GetProcAddress(ver_mod, "VerQueryValueA"));
        if (!pGetSize || !pGetInfo || !pQuery) return "unknown";

        DWORD dummy = 0;
        DWORD info_sz = pGetSize(exe_path, &dummy);
        if (info_sz == 0) return "unknown";

        std::vector<uint8_t> buf(info_sz);
        if (!pGetInfo(exe_path, 0, info_sz, buf.data())) return "unknown";

        VS_FIXEDFILEINFO* ffi = nullptr;
        UINT ffi_len = 0;
        if (pQuery(buf.data(), "\\", reinterpret_cast<LPVOID*>(&ffi), &ffi_len) && ffi && ffi_len >= sizeof(VS_FIXEDFILEINFO)) {
            std::ostringstream oss;
            oss << HIWORD(ffi->dwFileVersionMS) << "."
                << LOWORD(ffi->dwFileVersionMS) << "."
                << HIWORD(ffi->dwFileVersionLS) << "."
                << LOWORD(ffi->dwFileVersionLS);
            return oss.str();
        }
        return "unknown";
    }

    static std::string GetDllDirectory() {
        HMODULE self_mod = nullptr;
        if (!GetModuleHandleExA(
                GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                reinterpret_cast<LPCSTR>(&OffsetsConfig::Instance), &self_mod)) {
            return {};
        }
        char dll_path[MAX_PATH]{};
        DWORD n = GetModuleFileNameA(self_mod, dll_path, MAX_PATH);
        if (n == 0 || n >= MAX_PATH) return {};
        std::filesystem::path p(dll_path);
        return p.parent_path().string();
    }

    static std::string ResolvePreferredModsDir() {
        // 1. Check host process (<NMS>\Binaries\NMS.exe -> <NMS>\GAMEDATA\MODS)
        char exe_path[MAX_PATH]{};
        if (GetModuleFileNameA(nullptr, exe_path, MAX_PATH) > 0) {
            std::filesystem::path ep(exe_path);
            auto bin_dir = ep.parent_path();
            if (_stricmp(bin_dir.filename().string().c_str(), "Binaries") == 0) {
                auto nms_mods = bin_dir.parent_path() / "GAMEDATA" / "MODS";
                std::error_code ec;
                std::filesystem::create_directories(nms_mods, ec);
                if (std::filesystem::exists(nms_mods, ec)) {
                    return nms_mods.string();
                }
            }
        }

        // 2. Check DLL location:
        //    - Portable (<NMS>\Binaries\OrionCore.dll -> <NMS>\GAMEDATA\MODS)
        //    - Dev Workspace (<repo>\runtime\OrionCore.dll -> <repo>\mods)
        std::string dll_dir_str = GetDllDirectory();
        if (!dll_dir_str.empty()) {
            std::filesystem::path dll_dir(dll_dir_str);
            std::string leaf = dll_dir.filename().string();
            auto root = dll_dir.parent_path();
            if (_stricmp(leaf.c_str(), "Binaries") == 0) {
                auto nms_mods = root / "GAMEDATA" / "MODS";
                std::error_code ec;
                std::filesystem::create_directories(nms_mods, ec);
                if (std::filesystem::exists(nms_mods, ec)) {
                    return nms_mods.string();
                }
            } else {
                auto dev_mods = root / "mods";
                std::error_code ec;
                if (std::filesystem::exists(dev_mods, ec)) {
                    return dev_mods.string();
                }
            }
            return dll_dir_str;
        }
        return ".";
    }

    void Reset() {
        loaded_ = false;
        exact_match_ = true;
        dll_is_newer_ = false;
        enabled_ = true;
        safe_mode_ = false;
        auto_sync_ = true;
        manual_override_ = false;
        orion_version_.clear();
        nms_version_ = "auto";
        match_mode_ = "auto";
        target_pe_timestamp_ = 0;
        loaded_path_.clear();
        hooks_.clear();
        aobs_.clear();
        raw_aobs_.clear();
        rvas_.clear();
        offsets_.clear();
        fallback_offsets_.clear();
    }

    bool LoadFromFile(const std::string& path, uint32_t live_pe_timestamp = 0) {
        Reset();
        std::ifstream in(path);
        if (!in.is_open()) return false;

        loaded_path_ = path;
        std::string section;
        std::string line;
        while (std::getline(in, line)) {
            auto c1 = line.find(';');
            auto c2 = line.find('#');
            size_t cut = std::string::npos;
            if (c1 != std::string::npos) cut = c1;
            if (c2 != std::string::npos && (cut == std::string::npos || c2 < cut)) cut = c2;
            if (cut != std::string::npos) line.resize(cut);

            line = Trim(line);
            if (line.empty()) continue;

            if (line.front() == '[' && line.back() == ']') {
                section = ToLower(Trim(line.substr(1, line.size() - 2)));
                continue;
            }

            auto eq = line.find('=');
            if (eq == std::string::npos) continue;
            std::string key = Trim(line.substr(0, eq));
            std::string val = Trim(line.substr(eq + 1));
            if (key.empty() || val.empty()) continue;

            std::string lkey = ToLower(key);
            if (section == "meta") {
                if (lkey == "enabled") enabled_ = ParseBool(val, true);
                else if (lkey == "safe_mode") safe_mode_ = ParseBool(val, false);
                else if (lkey == "auto_sync") auto_sync_ = ParseBool(val, true);
                else if (lkey == "manual_override") manual_override_ = ParseBool(val, false);
                else if (lkey == "orion_version") orion_version_ = val;
                else if (lkey == "nms_version") nms_version_ = val;
                else if (lkey == "match_mode") match_mode_ = ToLower(val);
                else if (lkey == "target_pe_timestamp") target_pe_timestamp_ = static_cast<uint32_t>(ParseHexOrDec(val));
            } else if (section == "hooks") {
                hooks_[lkey] = ParseBool(val, true);
            } else if (section == "aob") {
                auto pat = ParseAOBString(val);
                if (!pat.empty()) {
                    aobs_[lkey] = std::move(pat);
                    raw_aobs_[lkey] = val;
                }
            } else if (section == "rva") {
                uint64_t v = ParseHexOrDec(val);
                if (v != 0) rvas_[lkey] = v;
            } else if (section == "offsets") {
                uint64_t v = ParseHexOrDec(val);
                if (v != 0) offsets_[lkey] = v;
            }
        }

        if (!enabled_) {
            Reset();
            return false;
        }

        // Check if OrionCore.dll is newer than the config file's recorded orion_version
        if (!manual_override_ && (orion_version_.empty() || CompareSemver(kOrionDllVersion, orion_version_) > 0)) {
            dll_is_newer_ = true;
        }

        const bool timestamp_mismatch =
            (target_pe_timestamp_ != 0 && live_pe_timestamp != 0 && target_pe_timestamp_ != live_pe_timestamp);

        if (timestamp_mismatch || dll_is_newer_) {
            exact_match_ = !timestamp_mismatch;
            if (timestamp_mismatch && match_mode_ == "exact") {
                rvas_.clear();
                offsets_.clear();
                aobs_.clear();
            } else {
                // Smart compatibility mode ("auto") or newer DLL:
                // - Drop stale RVAs so dynamic AOB/RTTI resolves fresh addresses.
                // - Keep [AOB] byte patterns and [Hooks] toggles.
                // - Demote [Offsets] to low-priority fallback so dynamic AOB/RTTI runs first.
                rvas_.clear();
                fallback_offsets_ = std::move(offsets_);
                offsets_.clear();
            }
        } else {
            exact_match_ = true;
        }

        loaded_ = true;
        return true;
    }

    bool LoadFromModsOrAdjacent(uint32_t live_pe_timestamp) {
        std::vector<std::filesystem::path> candidates;
        std::string mods_dir = ResolvePreferredModsDir();
        if (!mods_dir.empty()) {
            std::filesystem::path md(mods_dir);
            if (live_pe_timestamp != 0) {
                std::ostringstream ts_name;
                ts_name << "orion_offsets_0x" << std::uppercase << std::hex << live_pe_timestamp << ".ini";
                candidates.push_back(md / ts_name.str());
            }
            candidates.push_back(md / "orion_offsets.ini");
        }

        std::string dll_dir = GetDllDirectory();
        if (!dll_dir.empty()) {
            std::filesystem::path dd(dll_dir);
            if (live_pe_timestamp != 0) {
                std::ostringstream ts_name;
                ts_name << "orion_offsets_0x" << std::uppercase << std::hex << live_pe_timestamp << ".ini";
                candidates.push_back(dd / ts_name.str());
            }
            candidates.push_back(dd / "orion_offsets.ini");
        }

        if (auto fb = GetLocalAppDataFallbackDir(); !fb.empty()) {
            if (live_pe_timestamp != 0) {
                std::ostringstream ts_name;
                ts_name << "orion_offsets_0x" << std::uppercase << std::hex << live_pe_timestamp << ".ini";
                candidates.push_back(fb / ts_name.str());
            }
            candidates.push_back(fb / "orion_offsets.ini");
        }

        std::error_code ec;
        for (const auto& cand : candidates) {
            if (std::filesystem::exists(cand, ec)) {
                if (LoadFromFile(cand.string(), live_pe_timestamp)) {
                    return true;
                }
            }
        }
        return false;
    }

    bool LoadAdjacentToModule(uint32_t live_pe_timestamp) {
        return LoadFromModsOrAdjacent(live_pe_timestamp);
    }

    bool SyncToModsFolder(
        uint32_t live_pe_timestamp,
        const std::vector<std::pair<std::string, uint64_t>>& resolved_rvas,
        const std::vector<std::pair<std::string, uint64_t>>& resolved_offsets) const {
        if (loaded_ && (!enabled_ || !auto_sync_)) return false;
        if (loaded_ && manual_override_ && exact_match_) return false;
        if (loaded_ && exact_match_ && !dll_is_newer_ && target_pe_timestamp_ == live_pe_timestamp && !loaded_path_.empty()) {
            return false; // Already synced to this exact NMS build & DLL version
        }

        std::string mods_dir = ResolvePreferredModsDir();
        std::filesystem::path out_path;
        std::ofstream out;
        if (!mods_dir.empty()) {
            out_path = std::filesystem::path(mods_dir) / "orion_offsets.ini";
            out.open(out_path, std::ios::trunc);
        }
        if (!out.is_open()) {
            auto fb = GetLocalAppDataFallbackDir();
            if (!fb.empty()) {
                std::error_code ec;
                std::filesystem::create_directories(fb, ec);
                out_path = fb / "orion_offsets.ini";
                out.open(out_path, std::ios::trunc);
            }
        }
        if (!out.is_open()) return false;

        std::string ver = GetLiveExeVersion();
        out << "; ============================================================================\n";
        out << "; Orion NLM — Single-File Hotfix & Version Compatibility Config (orion_offsets.ini)\n";
        out << "; ============================================================================\n";
        out << "; Located in the MODS folder so you never have to touch OrionCore.dll.\n";
        out << ";\n";
        out << "; How version matching works:\n";
        out << ";   - target_pe_timestamp: PE timestamp of the NMS.exe build these RVAs match.\n";
        out << ";   - match_mode = auto : If NMS updates, stale [RVA] entries are ignored,\n";
        out << ";       [AOB] + RTTI auto-detection resolves the new build, and this file\n";
        out << ";       is automatically re-synced if auto_sync = true.\n";
        out << ";   - match_mode = exact: Only applies [RVA]/[Offsets]/[AOB] on exact timestamp match.\n";
        out << ";   - safe_mode = true  : Disables all native hooks to prevent crashes.\n";
        out << "; ============================================================================\n\n";

        out << "[Meta]\n";
        out << "enabled = " << (enabled_ ? "true" : "false") << "\n";
        out << "safe_mode = " << (safe_mode_ ? "true" : "false") << "\n";
        out << "orion_version = " << kOrionDllVersion << "\n";
        out << "nms_version = " << ver << "\n";
        out << "target_pe_timestamp = " << FormatHex(live_pe_timestamp) << "\n";
        out << "match_mode = " << (match_mode_.empty() ? "auto" : match_mode_) << "\n";
        out << "auto_sync = " << (auto_sync_ ? "true" : "false") << "\n";
        out << "manual_override = " << (manual_override_ ? "true" : "false") << "\n\n";

        out << "[Hooks]\n";
        out << "; Toggle any subsystem individually if a major NMS update breaks that hook:\n";
        static const char* kDefaultHooks[] = {
            "ngui_ui", "input_cursor", "frontend_tracker",
            "world_interact", "ship_mesh_refresh", "vulkan_shaders"
        };
        for (const char* hk : kDefaultHooks) {
            bool val = IsHookEnabled(hk, true);
            out << hk << " = " << (val ? "true" : "false") << "\n";
        }
        for (const auto& kv : hooks_) {
            bool is_std = false;
            for (const char* hk : kDefaultHooks) {
                if (kv.first == hk) { is_std = true; break; }
            }
            if (!is_std) {
                out << kv.first << " = " << (kv.second ? "true" : "false") << "\n";
            }
        }
        out << "\n";

        out << "[AOB]\n";
        out << "; Optional custom byte-patterns (use ?? for wildcards) if NMS changes a prologue:\n";
        if (raw_aobs_.empty()) {
            out << "; ngui_layer_ctor = 48 89 5C 24 ?? 48 89 6C 24 ?? 48 89 74 24 ?? 57 48 83 EC ?? 48 8B F9 E8\n";
            out << "; ngui_load_from_metadata = 48 8B C4 53 48 81 EC ?? ?? ?? ?? 48 89 78 ?? 4C 8B D2\n";
            out << "; ngui_find_element_rec = 40 55 57 41 57 48 83 EC ?? 4C 8B 89\n";
            out << "; tk_hashed_ngui_element = 4C 8B D9 45 8B D0\n";
            out << "; frontend_update_render = 48 8B C4 48 89 58 ?? 55 56 57 41 54 41 55 41 56 41 57\n";
            out << "; simple_interact_do_action = 48 8B C4 48 89 48 ?? 55 41 56 48 8D A8\n";
            out << "; ship_mesh_refresh = 48 89 5C 24 ?? 48 89 74 24 ?? 55 57 41 54 41 56 41 57\n";
        } else {
            for (const auto& kv : raw_aobs_) {
                out << kv.first << " = " << kv.second << "\n";
            }
        }
        out << "\n";

        out << "[RVA]\n";
        out << "; Auto-synced RVAs for nms_version = " << ver << " (" << FormatHex(live_pe_timestamp) << "):\n";
        for (const auto& kv : resolved_rvas) {
            if (kv.second != 0) {
                out << kv.first << " = " << FormatHex(kv.second) << "\n";
            } else {
                out << "; " << kv.first << " = 0x0\n";
            }
        }
        out << "\n";

        out << "[Offsets]\n";
        out << "; Auto-synced struct field offsets:\n";
        for (const auto& kv : resolved_offsets) {
            if (kv.second != 0) {
                out << kv.first << " = " << FormatHex(kv.second) << "\n";
            } else {
                out << "; " << kv.first << " = 0x0\n";
            }
        }

        return true;
    }

    bool IsLoaded() const { return loaded_; }
    bool IsExactMatch() const { return exact_match_; }
    bool IsSafeMode() const { return loaded_ && safe_mode_; }
    const std::string& LoadedPath() const { return loaded_path_; }

    bool IsHookEnabled(const std::string& name, bool default_val = true) const {
        if (!loaded_) return default_val;
        if (safe_mode_) return false;
        auto it = hooks_.find(ToLower(name));
        return it != hooks_.end() ? it->second : default_val;
    }

    bool GetAOB(const std::string& name, std::vector<int16_t>& out) const {
        if (!loaded_) return false;
        auto it = aobs_.find(ToLower(name));
        if (it == aobs_.end() || it->second.empty()) return false;
        out = it->second;
        return true;
    }

    bool GetRVA(const std::string& name, uintptr_t& out) const {
        if (!loaded_) return false;
        auto it = rvas_.find(ToLower(name));
        if (it == rvas_.end() || it->second == 0) return false;
        out = static_cast<uintptr_t>(it->second);
        return true;
    }

    uint64_t GetRVAOr(const std::string& name, uint64_t fallback) const {
        if (!loaded_) return fallback;
        auto it = rvas_.find(ToLower(name));
        return (it != rvas_.end() && it->second != 0) ? it->second : fallback;
    }

    bool GetOffset(const std::string& name, size_t& out) const {
        if (!loaded_) return false;
        auto it = offsets_.find(ToLower(name));
        if (it != offsets_.end() && it->second != 0) {
            out = static_cast<size_t>(it->second);
            return true;
        }
        // In smart compatibility mode, only use fallback offsets if dynamic resolution left the field at 0
        if (!exact_match_ && out == 0) {
            auto fit = fallback_offsets_.find(ToLower(name));
            if (fit != fallback_offsets_.end() && fit->second != 0) {
                out = static_cast<size_t>(fit->second);
                return true;
            }
        }
        return false;
    }

    uint64_t GetOffsetOr(const std::string& name, uint64_t fallback) const {
        if (!loaded_) return fallback;
        auto it = offsets_.find(ToLower(name));
        if (it != offsets_.end() && it->second != 0) return it->second;
        if (!exact_match_ && fallback == 0) {
            auto fit = fallback_offsets_.find(ToLower(name));
            if (fit != fallback_offsets_.end() && fit->second != 0) return fit->second;
        }
        return fallback;
    }

private:
    OffsetsConfig() = default;

    static std::filesystem::path GetLocalAppDataFallbackDir() {
        char buf[MAX_PATH]{};
        DWORD len = GetEnvironmentVariableA("LOCALAPPDATA", buf, MAX_PATH);
        if (len == 0 || len >= MAX_PATH) return {};
        return std::filesystem::path(buf) / "OrionNLM";
    }

    bool loaded_ = false;
    bool exact_match_ = true;
    bool dll_is_newer_ = false;
    bool enabled_ = true;
    bool safe_mode_ = false;
    bool auto_sync_ = true;
    bool manual_override_ = false;
    std::string orion_version_;
    std::string nms_version_ = "auto";
    std::string match_mode_ = "auto";
    uint32_t target_pe_timestamp_ = 0;
    std::string loaded_path_;
    std::unordered_map<std::string, bool> hooks_;
    std::unordered_map<std::string, std::vector<int16_t>> aobs_;
    std::unordered_map<std::string, std::string> raw_aobs_;
    std::unordered_map<std::string, uint64_t> rvas_;
    std::unordered_map<std::string, uint64_t> offsets_;
    std::unordered_map<std::string, uint64_t> fallback_offsets_;
};

} // namespace orion::reflection
