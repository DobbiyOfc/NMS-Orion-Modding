#pragma once
// ============================================================================
// OrionCore Native Diagnostics: Live Resource File-Access Tracer
// Hooks kernelbase.dll!CreateFileW to log every file open/miss matching
// custom mod paths into live_telemetry/orion_resource_trace.log.
// Zero performance impact on unrelated paths (fast substring filter).
// ============================================================================

#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cwctype>
#include <mutex>

namespace orion::diagnostics {

using PFN_CreateFileW = HANDLE(WINAPI*)(
    LPCWSTR lpFileName,
    DWORD dwDesiredAccess,
    DWORD dwShareMode,
    LPSECURITY_ATTRIBUTES lpSecurityAttributes,
    DWORD dwCreationDisposition,
    DWORD dwFlagsAndAttributes,
    HANDLE hTemplateFile
);

class ResourceTraceHook {
public:
    static ResourceTraceHook& Instance() noexcept {
        static ResourceTraceHook inst;
        return inst;
    }

    int32_t Install() noexcept {
        if (installed_.load()) return 1;
        HMODULE hKb = GetModuleHandleW(L"kernelbase.dll");
        if (!hKb) hKb = GetModuleHandleW(L"kernel32.dll");
        if (!hKb) return -1;
        void* target = reinterpret_cast<void*>(GetProcAddress(hKb, "CreateFileW"));
        if (!target) return -2;

        // Allocate executable trampoline (16 bytes copied? Wait: inspect prologue safely:
        // on Win10/11 x64 kernelbase!CreateFileW starts with `4C 8B DC` (3) `48 83 EC 58` (4) ...
        // Use IAT hook on NMS.exe instead of inline detour so we NEVER break RIP-relative prologues!)
        HMODULE hExe = GetModuleHandleW(nullptr);
        if (!hExe) return -3;

        if (!PatchIAT(hExe, "CreateFileW", reinterpret_cast<void*>(&HookedCreateFileW), reinterpret_cast<void**>(&orig_fn_))) {
            return -4;
        }
        installed_.store(true);
        LogLine("[ResourceTrace] IAT hook on NMS.exe!CreateFileW installed successfully.\n");
        return 0;
    }

private:
    static bool PatchIAT(HMODULE mod, const char* func_name, void* new_fn, void** out_orig) noexcept {
        auto* base = reinterpret_cast<uint8_t*>(mod);
        auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
        auto* nt = reinterpret_cast<IMAGE_NT_HEADERS64*>(base + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE) return false;

        auto& dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
        if (!dir.VirtualAddress) return false;

        auto* imp = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base + dir.VirtualAddress);
        for (; imp->Name; ++imp) {
            auto* orig_thunk = reinterpret_cast<IMAGE_THUNK_DATA64*>(base + (imp->OriginalFirstThunk ? imp->OriginalFirstThunk : imp->FirstThunk));
            auto* first_thunk = reinterpret_cast<IMAGE_THUNK_DATA64*>(base + imp->FirstThunk);
            for (; orig_thunk->u1.AddressOfData; ++orig_thunk, ++first_thunk) {
                if (IMAGE_SNAP_BY_ORDINAL64(orig_thunk->u1.Ordinal)) continue;
                auto* ibn = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base + orig_thunk->u1.AddressOfData);
                if (std::strcmp(reinterpret_cast<const char*>(ibn->Name), func_name) == 0) {
                    DWORD old_prot = 0;
                    if (!VirtualProtect(&first_thunk->u1.Function, sizeof(void*), PAGE_READWRITE, &old_prot)) {
                        return false;
                    }
                    if (out_orig) *out_orig = reinterpret_cast<void*>(first_thunk->u1.Function);
                    first_thunk->u1.Function = reinterpret_cast<ULONGLONG>(new_fn);
                    VirtualProtect(&first_thunk->u1.Function, sizeof(void*), old_prot, &old_prot);
                    return true;
                }
            }
        }
        return false;
    }

    static bool MatchesFilter(LPCWSTR path) noexcept {
        if (!path || !path[0]) return false;
        // Fast ASCII-ish case-insensitive scan for our mod keywords
        wchar_t buf[512];
        size_t n = 0;
        for (; path[n] && n < 511; ++n) {
            buf[n] = static_cast<wchar_t>(towupper(path[n]));
        }
        buf[n] = L'\0';
        return (wcsstr(buf, L"ORION") != nullptr) ||
               (wcsstr(buf, L"BASEBUILDING") != nullptr) ||
               (wcsstr(buf, L"NMS_BASEPART") != nullptr) ||
               (wcsstr(buf, L"ORIONCELSHADING") != nullptr);
    }

    static std::string ResolveTraceLogPath() noexcept {
        char env_buf[MAX_PATH]{};
        DWORD n = GetEnvironmentVariableA("ORION_ROOT", env_buf, MAX_PATH);
        std::string base;
        if (n > 0 && n < MAX_PATH) {
            base = std::string(env_buf) + "\\live_telemetry";
        } else {
            char exe_buf[MAX_PATH]{};
            DWORD m = GetModuleFileNameA(nullptr, exe_buf, MAX_PATH);
            std::string exe_dir = (m > 0 && m < MAX_PATH) ? std::string(exe_buf) : ".";
            auto sep = exe_dir.find_last_of("\\/");
            base = (sep != std::string::npos ? exe_dir.substr(0, sep) : ".") + "\\live_telemetry";
        }
        CreateDirectoryA(base.c_str(), nullptr);
        return base + "\\orion_resource_trace.log";
    }

    static void LogLine(const char* line) noexcept {
        auto& self = Instance();
        std::lock_guard<std::mutex> lk(self.mtx_);
        static const std::string log_path = ResolveTraceLogPath();
        FILE* f = std::fopen(log_path.c_str(), "a");
        if (f) {
            std::fputs(line, f);
            std::fclose(f);
        }
    }

    static HANDLE WINAPI HookedCreateFileW(
        LPCWSTR lpFileName,
        DWORD dwDesiredAccess,
        DWORD dwShareMode,
        LPSECURITY_ATTRIBUTES lpSecurityAttributes,
        DWORD dwCreationDisposition,
        DWORD dwFlagsAndAttributes,
        HANDLE hTemplateFile)
    {
        auto& self = Instance();
        HANDLE h = self.orig_fn_(
            lpFileName, dwDesiredAccess, dwShareMode,
            lpSecurityAttributes, dwCreationDisposition,
            dwFlagsAndAttributes, hTemplateFile
        );
        DWORD err = (h == INVALID_HANDLE_VALUE) ? GetLastError() : 0;

        if (MatchesFilter(lpFileName)) {
            char utf8[600]{};
            WideCharToMultiByte(CP_UTF8, 0, lpFileName, -1, utf8, sizeof(utf8) - 1, nullptr, nullptr);
            char line[700]{};
            if (h != INVALID_HANDLE_VALUE) {
                std::snprintf(line, sizeof(line), "[OK]   %s\n", utf8);
            } else {
                std::snprintf(line, sizeof(line), "[MISS err=%lu] %s\n", static_cast<unsigned long>(err), utf8);
            }
            LogLine(line);
            SetLastError(err);
        }
        return h;
    }

    std::atomic<bool> installed_{false};
    std::mutex mtx_;
    PFN_CreateFileW orig_fn_ = nullptr;
};

} // namespace orion::diagnostics
