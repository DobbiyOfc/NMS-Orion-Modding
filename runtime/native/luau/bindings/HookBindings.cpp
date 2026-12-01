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

int l_rtti_hookVTable(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.rtti.hookVTable denied: requires 'unsafe.hooks'");
    const char* hname = luaL_checkstring(L, 1);
    const char* cls = luaL_checkstring(L, 2);
    int slot = static_cast<int>(luaL_checkinteger(L, 3));
    int32_t mode = static_cast<int32_t>(luaL_optinteger(L, 4, 0));
    int64_t rint = static_cast<int64_t>(luaL_optnumber(L, 5, 0.0));
    double rflt = luaL_optnumber(L, 6, 1.0);
    lua_pushinteger(L, mod->host->Rtti().HookVTable(mod->host->Api(), hname, cls, slot, mode, rint, rflt));
    return 1;
}

int l_rtti_intercept(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.rtti.intercept denied: requires 'unsafe.hooks'");
    const char* cls = luaL_checkstring(L, 1);
    int slot = static_cast<int>(luaL_checkinteger(L, 2));
    luaL_checktype(L, 3, LUA_TTABLE);

    int before_ref = LUA_NOREF;
    int after_ref = LUA_NOREF;
    int32_t priority = 0;
    int32_t mode = 0;

    lua_getfield(L, 3, "before");
    if (lua_isfunction(L, -1)) before_ref = lua_ref(L, -1);
    lua_pop(L, 1);

    lua_getfield(L, 3, "after");
    if (lua_isfunction(L, -1)) after_ref = lua_ref(L, -1);
    lua_pop(L, 1);

    lua_getfield(L, 3, "priority");
    if (lua_isnumber(L, -1)) priority = static_cast<int32_t>(lua_tointeger(L, -1));
    lua_pop(L, 1);

    lua_getfield(L, 3, "mode");
    if (lua_isnumber(L, -1)) mode = static_cast<int32_t>(lua_tointeger(L, -1));
    lua_pop(L, 1);

    if (before_ref == LUA_NOREF && after_ref == LUA_NOREF) {
        luaL_error(L, "orion.rtti.intercept requires 'before' and/or 'after' callback");
    }

    std::string target_key = std::string("RTTI_") + cls + "_" + std::to_string(slot);
    // Ensure underlying native VTable hook is attached once; multiple mods share this target_key via HookChainRegistry
    mod->host->Rtti().HookVTable(mod->host->Api(), target_key, cls, slot, mode, 0, 1.0);
    uint64_t id = mod->host->RegisterIntercept(mod, target_key, cls, slot, priority, before_ref, after_ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_rtti_unintercept(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.rtti.unintercept denied: requires 'unsafe.hooks'");
    uint64_t id = static_cast<uint64_t>(luaL_checknumber(L, 1));
    lua_pushboolean(L, mod->host->UnregisterIntercept(mod, id) ? 1 : 0);
    return 1;
}

int l_prober_attach(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.attach denied: requires 'unsafe.hooks'");
    const char* cls = luaL_checkstring(L, 1);
    int max_h = static_cast<int>(luaL_optinteger(L, 2, 12));
    lua_pushinteger(L, mod->host->Rtti().ProbeAttach(mod->host->Api(), cls, max_h, mod->mod_id));
    return 1;
}

int l_prober_setTag(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.setTag denied: requires 'unsafe.hooks'");
    mod->host->Rtti().ProbeSetTag(luaL_checkstring(L, 1));
    return 0;
}

int l_prober_ingest(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.ingest denied: requires 'unsafe.hooks'");
    lua_pushboolean(L, mod->host->Rtti().ProbeIngestPayload(luaL_checkstring(L, 1)) ? 1 : 0);
    return 1;
}

int l_prober_confirmed(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.confirmed denied: requires 'unsafe.hooks'");
    auto res = mod->host->Rtti().ProbeConfirmed();
    lua_newtable(L);
    for (size_t i = 0; i < res.size(); ++i) {
        lua_newtable(L);
        lua_pushstring(L, res[i].class_name.c_str()); lua_setfield(L, -2, "className");
        lua_pushinteger(L, res[i].slot_idx);          lua_setfield(L, -2, "vtableSlot");
        lua_pushnumber(L, static_cast<double>(res[i].rva)); lua_setfield(L, -2, "rva");
        lua_pushinteger(L, res[i].hits);              lua_setfield(L, -2, "hits");
        lua_newtable(L);
        for (size_t j = 0; j < res[i].tags.size(); ++j) {
            lua_pushstring(L, res[i].tags[j].c_str());
            lua_rawseti(L, -2, static_cast<int>(j + 1));
        }
        lua_setfield(L, -2, "tags");
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_prober_detachOwn(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.detachOwn denied: requires 'unsafe.hooks'");
    lua_pushinteger(L, mod->host->Rtti().ProbeDetachOwn(mod->host->Api(), mod->mod_id));
    return 1;
}

int l_prober_detachAll(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.prober.detachAll denied: requires 'unsafe.hooks'");
    lua_pushinteger(L, mod->host->Rtti().ProbeDetachAll(mod->host->Api()));
    return 1;
}

int l_unsafe_installDynamicHook(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.unsafe denied: permission 'unsafe.hooks' not approved");
    int32_t rule_mode = static_cast<int32_t>(luaL_optinteger(L, 4, 0));
    int64_t rule_int = static_cast<int64_t>(luaL_optnumber(L, 5, 0.0));
    double rule_flt = luaL_optnumber(L, 6, 0.0);
    int32_t slot = mod->host->Api()->InstallDynamicHook(
        luaL_checkstring(L, 1), static_cast<uint64_t>(luaL_checknumber(L, 2)),
        static_cast<int32_t>(luaL_checkinteger(L, 3)), rule_mode, rule_int, rule_flt);
    lua_pushinteger(L, slot);
    return 1;
}

int l_unsafe_removeDynamicHook(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.unsafe denied: permission 'unsafe.hooks' not approved");
    lua_pushboolean(L, mod->host->Api()->RemoveDynamicHook(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}

int l_unsafe_setDynamicHookVTableGuard(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_hooks) luaL_error(L, "orion.unsafe denied: permission 'unsafe.hooks' not approved");
    bool ok = mod->host->Api()->SetDynamicHookVTableGuard(
        static_cast<int32_t>(luaL_checkinteger(L, 1)),
        static_cast<uint64_t>(luaL_checknumber(L, 2)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

} // namespace internal


} // namespace orion::luau
