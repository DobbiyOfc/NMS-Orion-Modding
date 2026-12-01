#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <string>

namespace orion::diagnostics {

inline thread_local const char* g_orion_active_mod_id = nullptr;

struct ScopedActiveMod {
    const char* prev_;
    explicit ScopedActiveMod(const char* mod_id) : prev_(g_orion_active_mod_id) {
        g_orion_active_mod_id = mod_id;
    }
    ~ScopedActiveMod() { g_orion_active_mod_id = prev_; }
};

// Pure SEH trampoline (no C++ objects with destructors on stack -> safe under /EHsc)
inline bool SehRunGuarded(void (*fn)(void*), void* ctx, uint32_t* out_code = nullptr) {
    __try {
        fn(ctx);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (out_code) *out_code = GetExceptionCode();
        return false;
    }
}

class OrionCrashGuard {
public:
    static OrionCrashGuard& Instance() {
        static OrionCrashGuard inst;
        return inst;
    }

    void InstallVeh(HMODULE self_mod, const std::string& log_dir) {
        if (veh_handle_ != nullptr || !self_mod) return;
        mod_base_ = reinterpret_cast<uintptr_t>(self_mod);
        auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(mod_base_);
        if (dos->e_magic == IMAGE_DOS_SIGNATURE) {
            auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(mod_base_ + dos->e_lfanew);
            if (nt->Signature == IMAGE_NT_SIGNATURE) {
                mod_size_ = nt->OptionalHeader.SizeOfImage;
            }
        }
        std::error_code ec;
        std::filesystem::create_directories(log_dir, ec);
        log_path_ = (std::filesystem::path(log_dir) / "orion_crash_guard.log").string();
        sentinel_path_ = (std::filesystem::path(log_dir) / "boot_sentinel.txt").string();
        veh_handle_ = AddVectoredExceptionHandler(1, &VehCallback);
    }

    bool CheckAndEnterBoot() {
        if (sentinel_path_.empty()) return false;
        int prev_count = 0;
        if (FILE* f = std::fopen(sentinel_path_.c_str(), "r")) {
            std::fscanf(f, "%d", &prev_count);
            std::fclose(f);
        }
        if (prev_count >= 2) {
            safe_mode_.store(true, std::memory_order_relaxed);
            WriteSentinel(0);
            AppendLog("[BOOT_GUARD] 2 consecutive incomplete boots detected -> SAFE MODE ACTIVATED (skipping experimental hooks & mods).");
            return true;
        }
        WriteSentinel(prev_count + 1);
        boot_tick_ms_.store(GetTickCount64(), std::memory_order_relaxed);
        return false;
    }

    void PollBootHealthy() {
        if (boot_marked_healthy_.load(std::memory_order_relaxed)) return;
        uint64_t t0 = boot_tick_ms_.load(std::memory_order_relaxed);
        if (t0 > 0 && (GetTickCount64() - t0) >= 15000ULL) {
            boot_marked_healthy_.store(true, std::memory_order_relaxed);
            WriteSentinel(0);
        }
    }

    bool IsSafeMode() const { return safe_mode_.load(std::memory_order_relaxed); }

    void AppendLog(const char* msg) {
        if (log_path_.empty() || !msg) return;
        if (FILE* f = std::fopen(log_path_.c_str(), "a")) {
            SYSTEMTIME st{};
            GetLocalTime(&st);
            std::fprintf(f, "[%04d-%02d-%02d %02d:%02d:%02d] %s\n",
                         st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, msg);
            std::fclose(f);
        }
    }

private:
    void WriteSentinel(int val) {
        if (sentinel_path_.empty()) return;
        if (FILE* f = std::fopen(sentinel_path_.c_str(), "w")) {
            std::fprintf(f, "%d\n", val);
            std::fclose(f);
        }
    }

    static LONG CALLBACK VehCallback(EXCEPTION_POINTERS* ep) {
        if (!ep || !ep->ExceptionRecord || !ep->ContextRecord) return EXCEPTION_CONTINUE_SEARCH;
        DWORD code = ep->ExceptionRecord->ExceptionCode;
        if (code != EXCEPTION_ACCESS_VIOLATION &&
            code != EXCEPTION_ILLEGAL_INSTRUCTION &&
            code != EXCEPTION_INT_DIVIDE_BY_ZERO &&
            code != EXCEPTION_STACK_OVERFLOW) {
            return EXCEPTION_CONTINUE_SEARCH;
        }
        auto& self = Instance();
        uintptr_t rip = static_cast<uintptr_t>(ep->ContextRecord->Rip);
        if (self.mod_base_ && self.mod_size_ &&
            rip >= self.mod_base_ && rip < (self.mod_base_ + self.mod_size_)) {
            char buf[512];
            const char* mod_id = g_orion_active_mod_id ? g_orion_active_mod_id : "<runtime>";
            std::snprintf(buf, sizeof(buf),
                          "[VEH] Exception=0x%08lX Offset=0x%llX Mod=%s RCX=0x%llX RDX=0x%llX R8=0x%llX",
                          code,
                          static_cast<unsigned long long>(rip - self.mod_base_),
                          mod_id,
                          static_cast<unsigned long long>(ep->ContextRecord->Rcx),
                          static_cast<unsigned long long>(ep->ContextRecord->Rdx),
                          static_cast<unsigned long long>(ep->ContextRecord->R8));
            self.AppendLog(buf);
        }
        return EXCEPTION_CONTINUE_SEARCH;
    }

    PVOID veh_handle_ = nullptr;
    uintptr_t mod_base_ = 0;
    size_t mod_size_ = 0;
    std::string log_path_;
    std::string sentinel_path_;
    std::atomic<uint64_t> boot_tick_ms_{0};
    std::atomic<bool> boot_marked_healthy_{false};
    std::atomic<bool> safe_mode_{false};
};

} // namespace orion::diagnostics
