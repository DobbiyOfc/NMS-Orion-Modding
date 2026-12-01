#pragma once
#include <windows.h>
#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>
#include "../memory/PointerValidator.h"
#include "../memory/MemoryReader.h"
#include "../events/EventQueue.h"

namespace orion::microkernel {

// ============================================================================
// 1. Safe Generic Read / Write (PointerValidator + SEH)
// ============================================================================
inline bool SafeReadBytes(uintptr_t addr, uint8_t* out_buf, int32_t len) noexcept {
    if (!out_buf || len <= 0 || len > (1 << 20)) return false;
    if (!orion::memory::IsReadableRegion(addr, static_cast<size_t>(len))) return false;
    __try {
        std::memcpy(out_buf, reinterpret_cast<const void*>(addr), static_cast<size_t>(len));
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

inline bool IsWritableRegion(uintptr_t addr, size_t len) noexcept {
    if (!orion::memory::IsValidUserPtr(addr) || len == 0 || (addr + len < addr)) return false;
    MEMORY_BASIC_INFORMATION mbi{};
    if (!VirtualQuery(reinterpret_cast<const void*>(addr), &mbi, sizeof(mbi))) return false;
    if (mbi.State != MEM_COMMIT) return false;
    DWORD p = mbi.Protect & 0xFF;
    bool writable = (p == PAGE_READWRITE || p == PAGE_WRITECOPY ||
                     p == PAGE_EXECUTE_READWRITE || p == PAGE_EXECUTE_WRITECOPY);
    if (!writable || (mbi.Protect & PAGE_GUARD)) return false;
    uintptr_t region_end = reinterpret_cast<uintptr_t>(mbi.BaseAddress) + mbi.RegionSize;
    return (addr + len) <= region_end;
}

inline bool SafeWriteBytes(uintptr_t addr, const uint8_t* data, int32_t len) noexcept {
    if (!data || len <= 0 || len > (1 << 20)) return false;
    if (!IsWritableRegion(addr, static_cast<size_t>(len))) return false;
    __try {
        std::memcpy(reinterpret_cast<void*>(addr), data, static_cast<size_t>(len));
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

inline bool ResolvePointerChain(uintptr_t base_addr, const int64_t* offsets, int32_t count, uint64_t* out_addr) noexcept {
    if (!out_addr || !orion::memory::IsValidUserPtr(base_addr)) return false;
    if (count < 0 || count > 32) return false;
    uintptr_t cur = base_addr;
    for (int32_t i = 0; i < count; ++i) {
        if (i > 0) {
            uint64_t deref = 0;
            if (!orion::memory::ReadU64(cur, &deref) || !orion::memory::IsValidUserPtr(static_cast<uintptr_t>(deref))) {
                return false;
            }
            cur = static_cast<uintptr_t>(deref);
        }
        cur = static_cast<uintptr_t>(static_cast<int64_t>(cur) + offsets[i]);
        if (!orion::memory::IsValidUserPtr(cur)) return false;
    }
    *out_addr = static_cast<uint64_t>(cur);
    return true;
}

// ============================================================================
// 2. Generic x64 ABI Native Invoker + Main-Thread Dispatcher
// ============================================================================
struct NativeInvokeRequest {
    uintptr_t fn_addr = 0;
    uint64_t  iargs[6]{};
    int32_t   icount = 0;
    double    fargs[4]{};
    int32_t   fcount = 0;
    uint64_t  ret_val = 0;
    int32_t   status = -1; // 0 = OK, -2 = SEH fault, -3 = invalid addr
    bool      done = false;
    bool      cancelled = false;
    std::mutex mtx;
    std::condition_variable cv;
};

inline int32_t ExecuteInvokeSEH(NativeInvokeRequest& req) noexcept {
    if (!orion::memory::IsReadableRegion(req.fn_addr, 4)) {
        req.status = -3;
        return -3;
    }
    __try {
        if (req.fcount == 0) {
            using Fn6 = uint64_t(*)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
            auto fn = reinterpret_cast<Fn6>(req.fn_addr);
            req.ret_val = fn(req.iargs[0], req.iargs[1], req.iargs[2], req.iargs[3], req.iargs[4], req.iargs[5]);
        } else if (req.icount <= 1 && req.fcount == 1) {
            using Fn1F = uint64_t(*)(uint64_t, float);
            auto fn = reinterpret_cast<Fn1F>(req.fn_addr);
            req.ret_val = fn(req.iargs[0], static_cast<float>(req.fargs[0]));
        } else if (req.icount <= 1 && req.fcount == 2) {
            using Fn2F = uint64_t(*)(uint64_t, float, float);
            auto fn = reinterpret_cast<Fn2F>(req.fn_addr);
            req.ret_val = fn(req.iargs[0], static_cast<float>(req.fargs[0]), static_cast<float>(req.fargs[1]));
        } else {
            using FnMix = uint64_t(*)(uint64_t, double, double, double);
            auto fn = reinterpret_cast<FnMix>(req.fn_addr);
            req.ret_val = fn(req.iargs[0], req.fargs[0], req.fargs[1], req.fargs[2]);
        }
        req.status = 0;
        return 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        req.status = -2;
        return -2;
    }
}

class MainThreadDispatcher {
public:
    void SetMainThreadId(DWORD tid) noexcept { main_tid_.store(tid, std::memory_order_relaxed); }

    int32_t Invoke(NativeInvokeRequest& req, bool require_main_thread, uint32_t timeout_ms = 2000) {
        DWORD mtid = main_tid_.load(std::memory_order_relaxed);
        if (!require_main_thread || mtid == 0 || GetCurrentThreadId() == mtid) {
            return ExecuteInvokeSEH(req);
        }
        auto shared_req = std::make_shared<NativeInvokeRequest>();
        shared_req->fn_addr = req.fn_addr;
        std::memcpy(shared_req->iargs, req.iargs, sizeof(req.iargs));
        std::memcpy(shared_req->fargs, req.fargs, sizeof(req.fargs));
        shared_req->icount = req.icount;
        shared_req->fcount = req.fcount;
        {
            std::lock_guard<std::mutex> lk(q_mtx_);
            queue_.push_back(shared_req);
        }
        std::unique_lock<std::mutex> rlk(shared_req->mtx);
        if (!shared_req->cv.wait_for(rlk, std::chrono::milliseconds(timeout_ms), [&]() { return shared_req->done; })) {
            shared_req->cancelled = true;
            return -4; // timeout waiting for main thread (shared_ptr keeps request alive safely)
        }
        req.ret_val = shared_req->ret_val;
        req.status = shared_req->status;
        return shared_req->status;
    }

    void DrainOnMainThread() {
        main_tid_.store(GetCurrentThreadId(), std::memory_order_relaxed);
        std::deque<std::shared_ptr<NativeInvokeRequest>> batch;
        {
            std::lock_guard<std::mutex> lk(q_mtx_);
            if (queue_.empty()) return;
            batch.swap(queue_);
        }
        for (auto& req : batch) {
            {
                std::lock_guard<std::mutex> rlk(req->mtx);
                if (req->cancelled) continue;
            }
            ExecuteInvokeSEH(*req);
            {
                std::lock_guard<std::mutex> rlk(req->mtx);
                req->done = true;
            }
            req->cv.notify_one();
        }
    }

private:
    std::atomic<DWORD> main_tid_{0};
    std::mutex q_mtx_;
    std::deque<std::shared_ptr<NativeInvokeRequest>> queue_;
};

// ============================================================================
// 3. Data-Driven Dynamic Hooks (Observer + Declarative Native Rules)
// ============================================================================
// rule_mode:
//   0 = OBSERVER (push event to EventQueue 2.0, call original)
//   1 = CANCEL_RETURN_CONST (push event, skip original, return rule_int_val)
//   2 = MULTIPLY_ARG1_I32 (push event, multiply edx by rule_float_val, call original)
struct DynamicHookSlot {
    bool        active = false;
    std::string name;
    uint8_t*    target = nullptr;
    uint8_t*    trampoline = nullptr;
    uint8_t     orig_bytes[32]{};
    size_t      patch_len = 0;
    int32_t     rule_mode = 0;
    int64_t     rule_int_val = 0;
    double      rule_float_val = 1.0;
    uint64_t    expected_vtable_rva = 0;
    bool        vtable_verified = false;
    bool        auto_disabled = false;
};

constexpr size_t MAX_DYNAMIC_HOOKS = 16;

// ============================================================================
// 4. Multi-Mod Hook Chain Pipeline (Ordered Before / After Listeners)
// ============================================================================
struct HookStageListener {
    uint64_t    listener_id = 0;
    std::string mod_id;
    std::string target_key;
    int32_t     priority = 0; // Higher runs first for 'before', reverse/lower for 'after'
    bool        enabled = true;
};

class HookChainRegistry {
public:
    uint64_t Add(const std::string& target_key, const std::string& mod_id, int32_t priority) {
        std::lock_guard<std::mutex> lk(mtx_);
        uint64_t id = ++next_id_;
        auto& vec = chains_[target_key];
        vec.push_back(HookStageListener{id, mod_id, target_key, priority, true});
        std::stable_sort(vec.begin(), vec.end(), [](const HookStageListener& a, const HookStageListener& b) {
            return a.priority > b.priority;
        });
        return id;
    }

    bool Remove(uint64_t listener_id) {
        std::lock_guard<std::mutex> lk(mtx_);
        for (auto& [k, vec] : chains_) {
            for (auto it = vec.begin(); it != vec.end(); ++it) {
                if (it->listener_id == listener_id) {
                    vec.erase(it);
                    return true;
                }
            }
        }
        return false;
    }

    void RemoveForMod(const std::string& mod_id) {
        std::lock_guard<std::mutex> lk(mtx_);
        for (auto& [k, vec] : chains_) {
            vec.erase(
                std::remove_if(vec.begin(), vec.end(), [&](const HookStageListener& l) { return l.mod_id == mod_id; }),
                vec.end());
        }
    }

    std::vector<HookStageListener> Snapshot(const std::string& target_key) const {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = chains_.find(target_key);
        return (it != chains_.end()) ? it->second : std::vector<HookStageListener>{};
    }

    size_t ListenerCount(const std::string& target_key) const {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = chains_.find(target_key);
        return (it != chains_.end()) ? it->second.size() : 0;
    }

private:
    mutable std::mutex mtx_;
    uint64_t next_id_ = 0;
    std::unordered_map<std::string, std::vector<HookStageListener>> chains_;
};

} // namespace orion::microkernel
