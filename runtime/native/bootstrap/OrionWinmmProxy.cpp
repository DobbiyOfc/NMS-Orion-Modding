// OrionWinmmProxy (winmm.dll) — Portable Auto-Injector for OrionCore.
// Forwards all 180 System32\winmm.dll functions transparently via MASM64 jump stubs,
// and loads OrionCore.dll + Orion_BootStandaloneDefault when NMS.exe initializes.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdio>
#include <cwctype>
#include <fstream>
#include <string>
#include "WinmmExports.h"

extern "C" void* g_winmm_procs[ORION_WINMM_EXPORT_COUNT] = {};

static HMODULE g_orig_winmm = nullptr;
static HANDLE  g_loader_thread = nullptr;
static HANDLE  g_stop_event = nullptr;
static INIT_ONCE g_winmm_init_once = INIT_ONCE_STATIC_INIT;

static std::wstring Utf8ToWide(const std::string& s) {
    if (s.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), static_cast<int>(s.size()), nullptr, 0);
    if (n <= 0) return L"";
    std::wstring w(n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), static_cast<int>(s.size()), &w[0], n);
    return w;
}

static BOOL CALLBACK InitOriginalWinmmOnce(PINIT_ONCE, PVOID param, PVOID*) {
    if (g_orig_winmm) return TRUE;
    // Must use the full System32 path: a bare "winmm.dll" name resolves to this
    // already-loaded proxy module and causes every forwarded stub to jump to itself.
    wchar_t sys_dir[MAX_PATH]{};
    UINT len = GetSystemDirectoryW(sys_dir, MAX_PATH);
    if (len == 0 || len >= MAX_PATH) return FALSE;
    std::wstring path = std::wstring(sys_dir) + L"\\winmm.dll";
    g_orig_winmm = LoadLibraryW(path.c_str());
    if (!g_orig_winmm || g_orig_winmm == reinterpret_cast<HMODULE>(param)) {
        g_orig_winmm = nullptr;
        return FALSE;
    }
    for (size_t i = 0; i < ORION_WINMM_EXPORT_COUNT; ++i) {
        g_winmm_procs[i] = reinterpret_cast<void*>(GetProcAddress(g_orig_winmm, ORION_WINMM_EXPORT_NAMES[i]));
    }
    return TRUE;
}

static bool InitOriginalWinmm(HMODULE self_mod = nullptr) {
    return InitOnceExecuteOnce(&g_winmm_init_once, InitOriginalWinmmOnce, self_mod, nullptr) != FALSE;
}

extern "C" void* OrionWinmmLazyResolve(size_t index) {
    if (index >= ORION_WINMM_EXPORT_COUNT) return nullptr;
    InitOriginalWinmm(nullptr);
    return g_winmm_procs[index];
}

static bool IsTargetNmsProcess() {
    wchar_t exe_path[MAX_PATH]{};
    DWORD len = GetModuleFileNameW(nullptr, exe_path, MAX_PATH);
    if (len == 0 || len >= MAX_PATH) return false;
    std::wstring exe(exe_path, len);
    for (auto& ch : exe) ch = static_cast<wchar_t>(std::towlower(ch));
    auto slash = exe.find_last_of(L"\\/");
    std::wstring filename = (slash == std::wstring::npos) ? exe : exe.substr(slash + 1);
    return filename == L"nms.exe";
}

struct WindowSearchState {
    DWORD pid;
    bool found;
};

static BOOL CALLBACK CheckProcessWindowProc(HWND hwnd, LPARAM lparam) {
    auto* state = reinterpret_cast<WindowSearchState*>(lparam);
    DWORD win_pid = 0;
    GetWindowThreadProcessId(hwnd, &win_pid);
    if (win_pid == state->pid && IsWindowVisible(hwnd)) {
        state->found = true;
        return FALSE;
    }
    return TRUE;
}

static bool WaitForGameWindowReady(DWORD max_wait_ms) {
    const DWORD pid = GetCurrentProcessId();
    const DWORD step_ms = 100;
    DWORD elapsed = 0;
    while (elapsed < max_wait_ms) {
        if (g_stop_event && WaitForSingleObject(g_stop_event, 0) == WAIT_OBJECT_0) {
            return false;
        }
        WindowSearchState state{ pid, false };
        EnumWindows(CheckProcessWindowProc, reinterpret_cast<LPARAM>(&state));
        if (state.found) {
            return true;
        }
        if (g_stop_event) {
            if (WaitForSingleObject(g_stop_event, step_ms) == WAIT_OBJECT_0) {
                return false;
            }
        } else {
            Sleep(step_ms);
        }
        elapsed += step_ms;
    }
    return false;
}

static std::wstring ResolveOrionCoreDllPath(HMODULE self_mod) {
    wchar_t mod_path[MAX_PATH]{};
    GetModuleFileNameW(self_mod, mod_path, MAX_PATH);
    std::wstring dir(mod_path);
    auto slash = dir.find_last_of(L"\\/");
    if (slash != std::wstring::npos) dir.resize(slash);

    // 1. Read orion_install.cfg in the same folder as winmm.dll (written by Orion Installer)
    std::wstring cfg_path = dir + L"\\orion_install.cfg";
    std::ifstream cfg(cfg_path);
    if (cfg.is_open()) {
        std::string line;
        while (std::getline(cfg, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line.rfind("orion_root=", 0) == 0) {
                std::wstring root = Utf8ToWide(line.substr(11));
                if (!root.empty()) {
                    return root + L"\\runtime\\OrionCore.dll";
                }
            }
        }
    }

    // 2. Fallback: ORION_ROOT environment variable
    wchar_t env_buf[MAX_PATH]{};
    DWORD n = GetEnvironmentVariableW(L"ORION_ROOT", env_buf, MAX_PATH);
    if (n > 0 && n < MAX_PATH) {
        return std::wstring(env_buf) + L"\\runtime\\OrionCore.dll";
    }

    // 3. Portable Player Mode: OrionCore.dll placed right next to winmm.dll in <NMS>/Binaries
    std::wstring adjacent = dir + L"\\OrionCore.dll";
    if (GetFileAttributesW(adjacent.c_str()) != INVALID_FILE_ATTRIBUTES) {
        return adjacent;
    }

    // 4. Fallback: adjacent runtime\OrionCore.dll
    return dir + L"\\runtime\\OrionCore.dll";
}

static DWORD OrionAutoLoaderBody(HMODULE self_mod) {
    if (g_stop_event && WaitForSingleObject(g_stop_event, 0) == WAIT_OBJECT_0) {
        return 0;
    }

    if (!InitOriginalWinmm(self_mod)) {
        return 1;
    }

    std::wstring dll_path = ResolveOrionCoreDllPath(self_mod);
    if (GetFileAttributesW(dll_path.c_str()) == INVALID_FILE_ATTRIBUTES) {
        return 1;
    }

    HMODULE hOrion = LoadLibraryW(dll_path.c_str());
    if (!hOrion) return 1;

    // Wait explicitly for NMS.exe to create a visible top-level window (bounded at 15s)
    // before installing any graphics/shader hooks or booting mods.
    if (!WaitForGameWindowReady(15000)) {
        if (g_stop_event && WaitForSingleObject(g_stop_event, 0) == WAIT_OBJECT_0) {
            return 0;
        }
    }

    using InstallVkFn_t = int(__cdecl*)();
    auto fn_vk = reinterpret_cast<InstallVkFn_t>(GetProcAddress(hOrion, "Orion_InstallVulkanShaderHook"));
    if (fn_vk) {
        fn_vk();
    }

    using BootFn_t = DWORD(WINAPI*)(LPVOID);
    auto fn_boot = reinterpret_cast<BootFn_t>(GetProcAddress(hOrion, "Orion_BootStandaloneDefault"));
    if (fn_boot) {
        fn_boot(nullptr);
    }
    return 0;
}

static DWORD WINAPI OrionAutoLoaderThread(LPVOID param) {
    HMODULE self_mod = reinterpret_cast<HMODULE>(param);
    __try {
        return OrionAutoLoaderBody(self_mod);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return 1;
    }
}

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID lpReserved) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        // Never call LoadLibraryW under the Windows Loader Lock inside DllMain.
        // g_winmm_procs is lazily resolved on first stub call or by OrionAutoLoaderThread.
        if (IsTargetNmsProcess()) {
            g_stop_event = CreateEventW(nullptr, TRUE, FALSE, nullptr);
            g_loader_thread = CreateThread(nullptr, 0, OrionAutoLoaderThread, hModule, 0, nullptr);
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        // Signal the loader thread to stop, but never WaitForSingleObject or FreeLibrary
        // inside DllMain (both risk Loader Lock deadlocks or handle races).
        if (g_stop_event) {
            SetEvent(g_stop_event);
        }
        if (lpReserved != nullptr) {
            if (g_loader_thread) {
                CloseHandle(g_loader_thread);
                g_loader_thread = nullptr;
            }
            if (g_stop_event) {
                CloseHandle(g_stop_event);
                g_stop_event = nullptr;
            }
        }
    }
    return TRUE;
}
