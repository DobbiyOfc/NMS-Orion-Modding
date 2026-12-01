#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/host/OrionLuauInternal.h"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <sstream>

#include "Luau/Compiler.h"
#include "luacodegen.h"

namespace orion::luau {
namespace internal {

// --- orion.scheduler ---
int l_sched_onFrame(lua_State* L) {
    auto* mod = GetMod(L);
    luaL_checktype(L, 1, LUA_TFUNCTION);
    int ref = lua_ref(L, 1);
    uint64_t id = mod->host->Scheduler().AddFrameCallback(mod->mod_id, ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_sched_every(lua_State* L) {
    auto* mod = GetMod(L);
    double sec = luaL_checknumber(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    int ref = lua_ref(L, 2);
    uint64_t id = mod->host->Scheduler().AddIntervalCallback(mod->mod_id, sec, ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_sched_after(lua_State* L) {
    auto* mod = GetMod(L);
    double sec = luaL_checknumber(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    int ref = lua_ref(L, 2);
    uint64_t id = mod->host->Scheduler().AddAfterCallback(mod->mod_id, sec, ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_sched_spawn(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    lua_State* co = lua_newthread(L);
    int thread_ref = lua_ref(L, -1);
    lua_pop(L, 1); // pop thread from caller stack
    lua_pushvalue(L, 2);
    lua_xmove(L, co, 1);
    uint64_t id = mod->host->Scheduler().AddAsyncCoroutine(mod->mod_id, name, thread_ref, co);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_sched_yield(lua_State* L) {
    return lua_yield(L, 0);
}

int l_sched_cancel(lua_State* L) {
    auto* mod = GetMod(L);
    uint64_t id = static_cast<uint64_t>(luaL_checknumber(L, 1));
    lua_pushboolean(L, mod->host->Scheduler().Cancel(id, mod->L) ? 1 : 0);
    return 1;
}

} // namespace internal

using namespace internal;

void OrionLuauHost::RegisterEventBinding(LuauModInstance* mod, const std::string& ev, int fn_ref, bool once, uint64_t& out_id, int predicate_ref) {
    out_id = ++next_event_id_;
    mod->event_bindings.push_back(ModEventBinding{out_id, ev, fn_ref, predicate_ref, once});
}

bool OrionLuauHost::UnregisterEventBinding(LuauModInstance* mod, uint64_t id) {
    if (!mod) return false;
    for (auto it = mod->event_bindings.begin(); it != mod->event_bindings.end(); ++it) {
        if (it->id == id) {
            if (mod->L) {
                lua_unref(mod->L, it->fn_ref);
                if (it->predicate_ref != LUA_NOREF) lua_unref(mod->L, it->predicate_ref);
            }
            mod->event_bindings.erase(it);
            return true;
        }
    }
    return false;
}

bool OrionLuauHost::UnregisterIntercept(LuauModInstance* mod, uint64_t id) {
    if (!mod) return false;
    for (auto it = mod->intercept_bindings.begin(); it != mod->intercept_bindings.end(); ++it) {
        if (it->id == id) {
            if (mod->L) {
                if (it->before_ref != LUA_NOREF) lua_unref(mod->L, it->before_ref);
                if (it->after_ref != LUA_NOREF) lua_unref(mod->L, it->after_ref);
            }
            mod->intercept_bindings.erase(it);
            hook_chains_.Remove(id);
            return true;
        }
    }
    return false;
}

void OrionLuauHost::DispatchInterceptChain(const std::string& target_key, const std::string& payload_json) {
    auto ordered = hook_chains_.Snapshot(target_key);
    if (ordered.empty()) return;

    auto find_binding = [&](const std::string& mid, uint64_t lid) -> std::pair<LuauModInstance*, ModInterceptBinding*> {
        auto mit = mods_.find(mid);
        if (mit == mods_.end() || !mit->second || !mit->second->L) return {nullptr, nullptr};
        for (auto& b : mit->second->intercept_bindings) {
            if (b.id == lid) return {mit->second.get(), &b};
        }
        return {nullptr, nullptr};
    };

    auto invoke_stage = [&](LuauModInstance* mod, int fn_ref, const char* stage) {
        if (fn_ref == LUA_NOREF || !mod || !mod->L) return;
        lua_State* L = mod->L;
        mod->deadline_sec = NowSeconds() + (mod->package.manifest.max_frame_budget_ms / 1000.0);
        lua_getref(L, fn_ref);
        lua_newtable(L);
        lua_pushstring(L, target_key.c_str()); lua_setfield(L, -2, "target");
        lua_pushstring(L, stage);              lua_setfield(L, -2, "stage");
        lua_pushstring(L, payload_json.c_str()); lua_setfield(L, -2, "payload");
        if (lua_pcall(L, 1, 0, 0) != LUA_OK) {
            const char* err = lua_tostring(L, -1);
            api_->Log("ERROR", mod->mod_id, std::string("intercept ") + stage + " error: " + (err ? err : "unknown"));
            lua_pop(L, 1);
        }
        mod->deadline_sec = 0.0;
    };

    for (const auto& listener : ordered) {
        if (!listener.enabled) continue;
        auto [mod, b] = find_binding(listener.mod_id, listener.listener_id);
        if (b && b->before_ref != LUA_NOREF) invoke_stage(mod, b->before_ref, "before");
    }
    for (auto it = ordered.rbegin(); it != ordered.rend(); ++it) {
        if (!it->enabled) continue;
        auto [mod, b] = find_binding(it->mod_id, it->listener_id);
        if (b && b->after_ref != LUA_NOREF) invoke_stage(mod, b->after_ref, "after");
    }
}

void OrionLuauHost::EmitCustomEvent(const std::string& ev, const std::string& payload_json, const std::string& source) {
    uint64_t seq = ++event_seq_;
    uint64_t ts_ms = static_cast<uint64_t>(NowSeconds() * 1000.0);
    event_history_.push_back(EventHistoryRecord{seq, ts_ms, ev, source, payload_json});
    while (event_history_.size() > 256) event_history_.pop_front();

    for (auto& [mid, mod] : mods_) {
        if (!mod || !mod->L) continue;
        // Snapshot matching binding IDs so callbacks calling orion.events.on/off cannot invalidate iterators.
        std::vector<uint64_t> matching_ids;
        matching_ids.reserve(mod->event_bindings.size());
        for (const auto& b : mod->event_bindings) {
            if (b.event_name == ev || b.event_name == "*") {
                matching_ids.push_back(b.id);
            }
        }
        for (uint64_t bid : matching_ids) {
            auto bit = std::find_if(mod->event_bindings.begin(), mod->event_bindings.end(),
                                    [bid](const ModEventBinding& item) { return item.id == bid; });
            if (bit == mod->event_bindings.end()) continue;
            int fn_ref = bit->fn_ref;
            int pred_ref = bit->predicate_ref;
            bool is_once = bit->once;
            lua_State* L = mod->L;
            bool pass = true;
            if (pred_ref != LUA_NOREF) {
                lua_getref(L, pred_ref);
                PushSimpleJsonObject(L, payload_json);
                if (lua_istable(L, -1)) {
                    lua_pushstring(L, ev.c_str()); lua_setfield(L, -2, "_event");
                }
                mod->deadline_sec = NowSeconds() + 0.010;
                if (lua_pcall(L, 1, 1, 0) == LUA_OK) {
                    pass = lua_toboolean(L, -1) != 0;
                } else {
                    pass = false;
                }
                lua_pop(L, 1);
                mod->deadline_sec = 0.0;
            }
            if (pass) {
                lua_getref(L, fn_ref);
                PushSimpleJsonObject(L, payload_json);
                if (lua_istable(L, -1)) {
                    lua_pushstring(L, ev.c_str()); lua_setfield(L, -2, "_event");
                }
                mod->deadline_sec = NowSeconds() + 0.025;
                if (lua_pcall(L, 1, 0, 0) != LUA_OK) {
                    const char* err = lua_tostring(L, -1);
                    api_->Log("ERROR", mod->mod_id, "Event '" + ev + "' error: " + (err ? err : ""));
                    lua_pop(L, 1);
                }
                mod->deadline_sec = 0.0;
                if (is_once) {
                    UnregisterEventBinding(mod.get(), bid);
                }
            }
        }
    }
}

void OrionLuauHost::RegisterHotkeyBinding(LuauModInstance* mod, int32_t vk, int fn_ref) {
    mod->hotkey_bindings.push_back(ModHotkeyBinding{vk, fn_ref});
}

void OrionLuauHost::RegisterButtonBinding(LuauModInstance* mod, const std::string& layer, const std::string& btn_id, int fn_ref) {
    mod->button_bindings.push_back(ModButtonBinding{layer, btn_id, fn_ref});
}

void OrionLuauHost::RegisterService(const std::string& name, LuauModInstance* owner, int fn_ref) {
    services_[name] = ServiceEntry{owner->mod_id, fn_ref};
}

bool OrionLuauHost::HasService(const std::string& name) const {
    return services_.count(name) > 0;
}

bool OrionLuauHost::CallService(const std::string& name, const std::string& req_json, std::string& out_resp_json, std::string& out_err) {
    auto sit = services_.find(name);
    if (sit == services_.end()) {
        out_err = "Service not found: " + name;
        return false;
    }
    auto mit = mods_.find(sit->second.owner_mod_id);
    if (mit == mods_.end() || !mit->second || !mit->second->L) {
        out_err = "Service provider unloaded: " + sit->second.owner_mod_id;
        return false;
    }
    auto* provider = mit->second.get();
    lua_State* PL = provider->L;
    lua_getref(PL, sit->second.fn_ref);
    PushSimpleJsonObject(PL, req_json);
    double prev_deadline = provider->deadline_sec;
    provider->deadline_sec = NowSeconds() + 0.015;
    int rc = lua_pcall(PL, 1, 1, 0);
    provider->deadline_sec = prev_deadline;
    if (rc != LUA_OK) {
        out_err = lua_tostring(PL, -1) ? lua_tostring(PL, -1) : "Service call error";
        lua_pop(PL, 1);
        return false;
    }
    std::ostringstream oss;
    SerializeLuaValueToJson(PL, -1, oss);
    lua_pop(PL, 1);
    out_resp_json = oss.str();
    return true;
}


} // namespace orion::luau
