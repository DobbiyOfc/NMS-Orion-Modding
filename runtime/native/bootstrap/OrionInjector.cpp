// OrionInjector.exe — Standalone Native Injector + Auto-Boot Host
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <tlhelp32.h>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <string>

#include "native/bootstrap/InjectorValidation.h"

static DWORD FindProcessByName(const wchar_t* proc_name) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) return 0;
    PROCESSENTRY32W pe{};
    pe.dwSize = sizeof(pe);
    DWORD found = 0;
    if (Process32FirstW(snap, &pe)) {
        do {
            if (_wcsicmp(pe.szExeFile, proc_name) == 0) {
                found = pe.th32ProcessID;
                break;
            }
        } while (Process32NextW(snap, &pe));
    }
    CloseHandle(snap);
    return found;
}

static bool InjectAndBoot(DWORD pid, const std::wstring& dll_path, bool boot_host) {
    orion::bootstrap::PeIdentity local_pe{};
    if (!orion::bootstrap::ReadLocalPeIdentity(dll_path, "Orion_BootStandaloneDefault", local_pe) ||
        !local_pe.valid || local_pe.export_rva == 0) {
        std::printf("[OrionInjector] Local DLL failed PE64/export preflight.\n");
        return false;
    }

    HANDLE hProc = OpenProcess(
        PROCESS_CREATE_THREAD | PROCESS_QUERY_INFORMATION | PROCESS_VM_OPERATION | PROCESS_VM_WRITE | PROCESS_VM_READ,
        FALSE, pid);
    if (!hProc) {
        std::printf("[OrionInjector] OpenProcess failed (err=%lu).\n", GetLastError());
        return false;
    }

    const std::wstring mod_filename = std::filesystem::path(dll_path).filename().wstring();
    auto remote_mod = orion::bootstrap::FindRemoteModuleInfo(pid, mod_filename.c_str());
    if (!remote_mod.found) {
        size_t bytes = (dll_path.size() + 1) * sizeof(wchar_t);
        void* remote_mem = VirtualAllocEx(hProc, nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (!remote_mem) {
            CloseHandle(hProc);
            return false;
        }
        bool ok = WriteProcessMemory(hProc, remote_mem, dll_path.c_str(), bytes, nullptr) != 0;
        bool thread_finished = false;
        if (ok) {
            HMODULE hK32 = GetModuleHandleW(L"kernel32.dll");
            auto pLoadLibW = reinterpret_cast<LPTHREAD_START_ROUTINE>(GetProcAddress(hK32, "LoadLibraryW"));
            HANDLE hThread = CreateRemoteThread(hProc, nullptr, 0, pLoadLibW, remote_mem, 0, nullptr);
            if (hThread) {
                DWORD wait_res = WaitForSingleObject(hThread, 10000);
                thread_finished = (wait_res == WAIT_OBJECT_0);
                if (!thread_finished) {
                    ok = false;
                }
                CloseHandle(hThread);
            } else {
                ok = false;
                thread_finished = true;
            }
        } else {
            thread_finished = true;
        }
        if (thread_finished) {
            VirtualFreeEx(hProc, remote_mem, 0, MEM_RELEASE);
        }
        if (!ok) {
            CloseHandle(hProc);
            return false;
        }
        remote_mod = orion::bootstrap::FindRemoteModuleInfo(pid, mod_filename.c_str());
    } else {
        std::printf("[OrionInjector] %ls already loaded at 0x%llX.\n",
                    mod_filename.c_str(),
                    static_cast<unsigned long long>(remote_mod.base));
    }

    orion::bootstrap::PeIdentity remote_pe{};
    std::string val_err;
    if (!orion::bootstrap::ValidateRemoteDllIdentity(
            hProc, remote_mod, dll_path, "Orion_BootStandaloneDefault", remote_pe, val_err)) {
        std::printf("[OrionInjector] Security validation rejected remote DLL: %s\n", val_err.c_str());
        CloseHandle(hProc);
        return false;
    }

    if (boot_host && remote_mod.base && remote_pe.export_rva) {
        auto pBoot = reinterpret_cast<LPTHREAD_START_ROUTINE>(remote_mod.base + remote_pe.export_rva);
        HANDLE hBoot = CreateRemoteThread(hProc, nullptr, 0, pBoot, nullptr, 0, nullptr);
        if (hBoot) {
            WaitForSingleObject(hBoot, 5000);
            CloseHandle(hBoot);
            std::printf("[OrionInjector] OrionCore Luau Host booted inside NMS.exe!\n");
        }
    }

    CloseHandle(hProc);
    return remote_mod.base != 0;
}

int wmain(int argc, wchar_t** argv) {
    DWORD pid = 0;
    std::wstring dll_path;
    bool boot_host = true;

    for (int i = 1; i < argc; ++i) {
        if (wcscmp(argv[i], L"--pid") == 0 && i + 1 < argc) {
            pid = static_cast<DWORD>(_wtoi(argv[++i]));
        } else if (wcscmp(argv[i], L"--dll") == 0 && i + 1 < argc) {
            dll_path = argv[++i];
        } else if (wcscmp(argv[i], L"--no-boot") == 0 || wcscmp(argv[i], L"--no-python") == 0) {
            boot_host = false;
        } else if (wcscmp(argv[i], L"--help") == 0 || wcscmp(argv[i], L"-h") == 0) {
            std::wprintf(L"OrionInjector v5.5 — Standalone Injector + OrionCore Host Launcher\n");
            std::wprintf(L"Usage: OrionInjector.exe [--dll <path>] [--pid <pid>] [--no-boot]\n");
            return 0;
        }
    }

    if (dll_path.empty()) {
        wchar_t exe_dir[MAX_PATH]{};
        GetModuleFileNameW(nullptr, exe_dir, MAX_PATH);
        std::wstring s(exe_dir);
        auto p1 = s.find_last_of(L"\\/");
        if (p1 != std::wstring::npos) s.resize(p1);
        std::wstring sibling = s + L"\\OrionCore.dll";
        if (GetFileAttributesW(sibling.c_str()) != INVALID_FILE_ATTRIBUTES) {
            dll_path = sibling;
        } else {
            auto p2 = s.find_last_of(L"\\/");
            if (p2 != std::wstring::npos) s.resize(p2);
            dll_path = s + L"\\runtime\\OrionCore.dll";
        }
    }

    if (GetFileAttributesW(dll_path.c_str()) == INVALID_FILE_ATTRIBUTES) {
        std::wprintf(L"[OrionInjector] DLL not found: %ls\n", dll_path.c_str());
        return 1;
    }

    if (!pid) {
        std::wprintf(L"[OrionInjector] Waiting for NMS.exe...\n");
        pid = FindProcessByName(L"NMS.exe");
    }
    if (!pid) {
        std::wprintf(L"[OrionInjector] NMS.exe is not running. Launch No Man's Sky first.\n");
        return 2;
    }

    std::wprintf(L"[OrionInjector] Injecting %ls into PID %lu...\n", dll_path.c_str(), pid);
    if (!InjectAndBoot(pid, dll_path, boot_host)) {
        std::wprintf(L"[OrionInjector] Injection failed.\n");
        return 3;
    }
    return 0;
}
