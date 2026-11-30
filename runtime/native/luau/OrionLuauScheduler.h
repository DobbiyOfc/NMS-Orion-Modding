#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdint>
#include <functional>
#include <string>
#include <unordered_map>
#include <vector>

#include "lua.h"
#include "lualib.h"

namespace orion::luau {

inline double NowSeconds() {
    static double inv_freq = []() {
        LARGE_INTEGER f{};
        QueryPerformanceFrequency(&f);
        return f.QuadPart > 0 ? 1.0 / static_cast<double>(f.QuadPart) : 1e-6;
    }();
    LARGE_INTEGER c{};
    QueryPerformanceCounter(&c);
    return static_cast<double>(c.QuadPart) * inv_freq;
}

enum class TaskClass {
    UI,        // Event-driven (hotkeys, buttons, events)
    Gameplay,  // Per-frame (budgeted)
    Interval,  // Fixed interval (staggered)
    AsyncTask  // Coroutine time-sliced across frames using leftover global budget
};

struct ScheduledCallback {
    uint64_t id = 0;
    std::string mod_id;
    TaskClass klass = TaskClass::Interval;
    int lua_ref = LUA_NOREF;     // function or coroutine thread in registry
    lua_State* thread = nullptr; // non-null for AsyncTask coroutines
    double interval_sec = 0.0;
    double next_run_sec = 0.0;
    bool one_shot = false;
    bool active = true;
    std::string name;
};

struct ModBudgetStats {
    double max_frame_budget_ms = 0.5;
    double last_frame_ms = 0.0;
    double peak_frame_ms = 0.0;
    uint64_t budget_overruns = 0;
    uint64_t deferred_tasks = 0;
    bool suspended = false;
};

// Native CPU-budgeted scheduler preventing mods from tanking NMS frame rate.
class OrionLuauScheduler {
public:
    void SetGlobalFrameBudgetMs(double ms) { global_frame_budget_ms_ = ms; }
    double GetGlobalFrameBudgetMs() const { return global_frame_budget_ms_; }

    void RegisterModBudget(const std::string& mod_id, double max_frame_budget_ms) {
        auto& st = stats_[mod_id];
        st.max_frame_budget_ms = max_frame_budget_ms > 0.05 ? max_frame_budget_ms : 0.5;
        st.suspended = false;
    }

    uint64_t AddFrameCallback(const std::string& mod_id, int fn_ref) {
        uint64_t id = ++next_id_;
        tasks_.push_back(ScheduledCallback{id, mod_id, TaskClass::Gameplay, fn_ref, nullptr, 0.0, 0.0, false, true, "onFrame"});
        return id;
    }

    uint64_t AddIntervalCallback(const std::string& mod_id, double interval_sec, int fn_ref) {
        uint64_t id = ++next_id_;
        double now = NowSeconds();
        // Slight stagger based on id so intervals from multiple mods don't spike on the same frame
        double stagger = (id % 5) * 0.004;
        tasks_.push_back(ScheduledCallback{
            id, mod_id, TaskClass::Interval, fn_ref, nullptr,
            interval_sec > 0.01 ? interval_sec : 0.01,
            now + stagger,
            false, true, "interval"
        });
        return id;
    }

    uint64_t AddAfterCallback(const std::string& mod_id, double delay_sec, int fn_ref) {
        uint64_t id = ++next_id_;
        double now = NowSeconds();
        tasks_.push_back(ScheduledCallback{
            id, mod_id, TaskClass::Interval, fn_ref, nullptr,
            0.0,
            now + (delay_sec > 0.0 ? delay_sec : 0.0),
            true, true, "after"
        });
        return id;
    }

    uint64_t AddAsyncCoroutine(const std::string& mod_id, const std::string& name, int thread_ref, lua_State* co) {
        uint64_t id = ++next_id_;
        tasks_.push_back(ScheduledCallback{id, mod_id, TaskClass::AsyncTask, thread_ref, co, 0.0, 0.0, false, true, name});
        return id;
    }

    bool Cancel(uint64_t id, lua_State* L) {
        for (auto& t : tasks_) {
            if (t.id == id && t.active) {
                t.active = false;
                if (L && t.lua_ref != LUA_NOREF) {
                    lua_unref(L, t.lua_ref);
                    t.lua_ref = LUA_NOREF;
                }
                return true;
            }
        }
        return false;
    }

    void RemoveAllForMod(const std::string& mod_id, lua_State* L) {
        for (auto& t : tasks_) {
            if (t.mod_id == mod_id && t.active) {
                t.active = false;
                if (L && t.lua_ref != LUA_NOREF) {
                    lua_unref(L, t.lua_ref);
                    t.lua_ref = LUA_NOREF;
                }
            }
        }
        stats_.erase(mod_id);
    }

    const ModBudgetStats* GetStats(const std::string& mod_id) const {
        auto it = stats_.find(mod_id);
        return it != stats_.end() ? &it->second : nullptr;
    }

    // Executes one frame slice respecting both global and per-mod CPU budgets.
    // `run_fn` is called to execute a task under the mod's watchdog deadline.
    using RunCallback_t = std::function<bool(ScheduledCallback& task, double deadline_sec, double dt, uint64_t frame_tick)>;

    void StepFrame(double dt, uint64_t frame_tick, const RunCallback_t& run_fn) {
        const double frame_start = NowSeconds();
        const double global_deadline = frame_start + (global_frame_budget_ms_ / 1000.0);

        for (auto& [mid, st] : stats_) {
            st.last_frame_ms = 0.0;
        }

        // Priority pass 1: Gameplay (per-frame)
        RunPass(TaskClass::Gameplay, frame_start, global_deadline, dt, frame_tick, run_fn);
        // Priority pass 2: Interval (secondary systems)
        RunPass(TaskClass::Interval, frame_start, global_deadline, dt, frame_tick, run_fn);
        // Priority pass 3: AsyncTask (distributed coroutines using remaining frame budget)
        RunPass(TaskClass::AsyncTask, frame_start, global_deadline, dt, frame_tick, run_fn);

        // Compact inactive tasks
        tasks_.erase(
            std::remove_if(tasks_.begin(), tasks_.end(), [](const ScheduledCallback& t) { return !t.active; }),
            tasks_.end());
    }

private:
    void RunPass(TaskClass target_class, double now, double global_deadline,
                 double dt, uint64_t frame_tick, const RunCallback_t& run_fn)
    {
        for (size_t i = 0; i < tasks_.size(); ++i) {
            auto& t = tasks_[i];
            if (!t.active || t.klass != target_class) continue;

            auto& st = stats_[t.mod_id];
            if (st.suspended) continue;

            if (target_class == TaskClass::Interval && now < t.next_run_sec) {
                continue;
            }

            double cur = NowSeconds();
            if (cur >= global_deadline && target_class != TaskClass::Gameplay) {
                st.deferred_tasks++;
                continue;
            }

            // Soft budget controls task deferral across frames; hard watchdog deadline
            // only kills genuine infinite loops without false-positives from OS preemption or audio disk I/O.
            double soft_budget_ms = (target_class == TaskClass::Interval) ? 20.0 : st.max_frame_budget_ms;
            double mod_remaining_ms = soft_budget_ms - st.last_frame_ms;
            if (mod_remaining_ms <= 0.01) {
                st.deferred_tasks++;
                continue;
            }

            double watchdog_ms = (target_class == TaskClass::Interval) ? 3000.0 : 1500.0;
            double task_deadline = cur + (watchdog_ms / 1000.0);

            double t0 = NowSeconds();
            bool ok = run_fn(t, task_deadline, dt, frame_tick);
            double elapsed_ms = (NowSeconds() - t0) * 1000.0;

            st.last_frame_ms += elapsed_ms;
            if (ok && st.budget_overruns > 0) st.budget_overruns--;
            if (st.last_frame_ms > st.peak_frame_ms) st.peak_frame_ms = st.last_frame_ms;

            if (!ok) {
                st.budget_overruns++;
                if (st.budget_overruns >= 50) {
                    st.suspended = true;
                }
            }
            if (target_class == TaskClass::Interval && t.active) {
                if (t.one_shot) {
                    t.active = false;
                } else {
                    t.next_run_sec = NowSeconds() + t.interval_sec;
                }
            }
        }
    }

    double global_frame_budget_ms_ = 2.0; // Total mod CPU budget per frame
    uint64_t next_id_ = 0;
    std::vector<ScheduledCallback> tasks_;
    std::unordered_map<std::string, ModBudgetStats> stats_;
};

} // namespace orion::luau
