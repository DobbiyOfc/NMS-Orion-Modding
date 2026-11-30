#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionScreenBuiltin.h"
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

// --- orion.rtti & orion.prober (Layer 4 RTTI/VTable Explorer + Stage 4 Active Slot Prober) ---
int l_rtti_summary(lua_State* L) {
    auto& r = GetMod(L)->host->Rtti();
    lua_newtable(L);
    lua_pushinteger(L, static_cast<int>(r.DomainCount())); lua_setfield(L, -2, "domains");
    lua_pushinteger(L, static_cast<int>(r.ClassCount()));  lua_setfield(L, -2, "classes");
    lua_pushinteger(L, static_cast<int>(r.MethodCount())); lua_setfield(L, -2, "methods");
    return 1;
}

int l_rtti_classes(lua_State* L) {
    const char* dom = luaL_optstring(L, 1, "");
    auto list = GetMod(L)->host->Rtti().Classes(dom);
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_pushstring(L, list[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_rtti_methods(lua_State* L) {
    auto list = GetMod(L)->host->Rtti().Methods(luaL_checkstring(L, 1));
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_newtable(L);
        lua_pushinteger(L, list[i].vtable_slot);               lua_setfield(L, -2, "vtableSlot");
        lua_pushnumber(L, static_cast<double>(list[i].rva));   lua_setfield(L, -2, "rva");
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_rtti_search(lua_State* L) {
    const char* q = luaL_optstring(L, 1, "");
    int lim = static_cast<int>(luaL_optinteger(L, 2, 40));
    auto list = GetMod(L)->host->Rtti().Search(q, lim > 0 ? static_cast<size_t>(lim) : 40);
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_newtable(L);
        lua_pushstring(L, list[i].class_name.c_str());              lua_setfield(L, -2, "className");
        lua_pushstring(L, list[i].domain.c_str());                  lua_setfield(L, -2, "domain");
        lua_pushnumber(L, static_cast<double>(list[i].vtable_rva)); lua_setfield(L, -2, "vtableRva");
        lua_pushinteger(L, list[i].slot_count);                     lua_setfield(L, -2, "slotCount");
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_rtti_getVTableRva(lua_State* L) {
    lua_pushnumber(L, static_cast<double>(GetMod(L)->host->Rtti().GetVTableRva(luaL_checkstring(L, 1))));
    return 1;
}

int l_rtti_getMethodRva(lua_State* L) {
    lua_pushnumber(L, static_cast<double>(GetMod(L)->host->Rtti().GetMethodRva(
        luaL_checkstring(L, 1), static_cast<int>(luaL_checkinteger(L, 2)))));
    return 1;
}

int l_rtti_invokeVTable(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.rtti.invokeVTable denied: requires 'unsafe.memory'");
    const char* cls = luaL_checkstring(L, 1);
    int slot = static_cast<int>(luaL_checkinteger(L, 2));
    uint64_t inst = static_cast<uint64_t>(luaL_checknumber(L, 3));
    std::vector<uint64_t> iargs;
    std::vector<double> fargs;
    if (lua_istable(L, 4)) {
        int n = lua_objlen(L, 4);
        for (int i = 1; i <= n; ++i) {
            lua_rawgeti(L, 4, i);
            iargs.push_back(static_cast<uint64_t>(lua_tonumber(L, -1)));
            lua_pop(L, 1);
        }
    }
    bool mt = (lua_gettop(L) < 5) ? true : (lua_toboolean(L, 5) != 0);
    uint64_t ret = 0;
    int32_t st = mod->host->Rtti().InvokeVTable(mod->host->Api(), cls, slot, inst, iargs, fargs, mt, ret);
    lua_pushinteger(L, st);
    lua_pushnumber(L, static_cast<double>(ret));
    return 2;
}

// --- orion.delta (Live Runtime cTkDynamicArray Patching) ---
int l_delta_appendLiveArray(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.delta.appendLiveArray denied: requires 'unsafe.memory'");
    uint64_t addr = static_cast<uint64_t>(luaL_checknumber(L, 1));
    size_t len = 0;
    const char* bytes = luaL_checklstring(L, 2, &len);
    lua_pushinteger(L, mod->host->Api()->AppendDynamicArray(addr, reinterpret_cast<const uint8_t*>(bytes), static_cast<int32_t>(len)));
    return 1;
}

int l_delta_restoreLiveArrays(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.delta.restoreLiveArrays denied: requires 'unsafe.memory'");
    lua_pushinteger(L, mod->host->Api()->RestoreDynamicArrays());
    return 1;
}

// --- orion.unsafe (opt-in only, guarded by sandbox) ---
int l_unsafe_getModuleBase(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    lua_pushnumber(L, static_cast<double>(mod->host->Api()->GetModuleBase()));
    return 1;
}

int l_unsafe_findAOB(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    lua_pushnumber(L, static_cast<double>(mod->host->Api()->FindAOB(luaL_checkstring(L, 1))));
    return 1;
}

int l_unsafe_resolvePointerChain(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    uint64_t base = static_cast<uint64_t>(luaL_checknumber(L, 1));
    luaL_checktype(L, 2, LUA_TTABLE);
    std::vector<int64_t> offs;
    int n = lua_objlen(L, 2);
    for (int i = 1; i <= n; ++i) {
        lua_rawgeti(L, 2, i);
        offs.push_back(static_cast<int64_t>(lua_tonumber(L, -1)));
        lua_pop(L, 1);
    }
    uint64_t out_addr = 0;
    if (!mod->host->Api()->ResolvePointerChain(base, offs, out_addr)) { lua_pushnil(L); return 1; }
    lua_pushnumber(L, static_cast<double>(out_addr));
    return 1;
}

int l_unsafe_safeReadU64(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    uint64_t val = 0;
    if (!mod->host->Api()->SafeReadU64(static_cast<uint64_t>(luaL_checknumber(L, 1)), val)) { lua_pushnil(L); return 1; }
    lua_pushnumber(L, static_cast<double>(val));
    return 1;
}

int l_unsafe_safeReadInt32(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    int32_t val = 0;
    bool ok = mod->host->Api()->SafeReadInt32(static_cast<uint64_t>(luaL_checknumber(L, 1)), val);
    if (!ok) { lua_pushnil(L); return 1; }
    lua_pushinteger(L, val);
    return 1;
}

int l_unsafe_safeReadFloat(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    float val = 0.0f;
    if (!mod->host->Api()->SafeReadFloat(static_cast<uint64_t>(luaL_checknumber(L, 1)), val)) { lua_pushnil(L); return 1; }
    lua_pushnumber(L, val);
    return 1;
}

int l_unsafe_safeReadBytes(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    std::vector<uint8_t> buf;
    if (!mod->host->Api()->SafeReadBytes(static_cast<uint64_t>(luaL_checknumber(L, 1)), buf, static_cast<int32_t>(luaL_checkinteger(L, 2)))) {
        lua_pushnil(L);
        return 1;
    }
    lua_pushlstring(L, reinterpret_cast<const char*>(buf.data()), buf.size());
    return 1;
}

int l_unsafe_safeWriteBytes(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    size_t len = 0;
    const char* bytes = luaL_checklstring(L, 2, &len);
    bool ok = mod->host->Api()->SafeWriteBytes(static_cast<uint64_t>(luaL_checknumber(L, 1)), reinterpret_cast<const uint8_t*>(bytes), static_cast<int32_t>(len));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_unsafe_invokeNative(lua_State* L) {
    auto* mod = GetMod(L);
    if (!mod->allow_unsafe_memory) luaL_error(L, "orion.unsafe denied: permission 'unsafe.memory' not approved");
    uint64_t fn_addr = static_cast<uint64_t>(luaL_checknumber(L, 1));
    std::vector<uint64_t> iargs;
    std::vector<double> fargs;
    if (lua_istable(L, 2)) {
        int n = lua_objlen(L, 2);
        for (int i = 1; i <= n; ++i) {
            lua_rawgeti(L, 2, i);
            iargs.push_back(static_cast<uint64_t>(lua_tonumber(L, -1)));
            lua_pop(L, 1);
        }
    }
    if (lua_istable(L, 3)) {
        int n = lua_objlen(L, 3);
        for (int i = 1; i <= n; ++i) {
            lua_rawgeti(L, 3, i);
            fargs.push_back(lua_tonumber(L, -1));
            lua_pop(L, 1);
        }
    }
    bool mt = (lua_gettop(L) < 4) ? true : (lua_toboolean(L, 4) != 0);
    uint64_t ret = 0;
    int32_t st = mod->host->Api()->InvokeNative(fn_addr, iargs, fargs, mt, ret);
    lua_pushinteger(L, st);
    lua_pushnumber(L, static_cast<double>(ret));
    return 2;
}

} // namespace internal


} // namespace orion::luau
