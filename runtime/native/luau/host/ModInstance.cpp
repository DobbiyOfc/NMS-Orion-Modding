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

// Per-mod memory-bounded allocator for Luau VM
void* ModAlloc(void* ud, void* ptr, size_t osize, size_t nsize) {
    auto* mod = static_cast<LuauModInstance*>(ud);
    if (nsize == 0) {
        if (ptr && mod->allocated_bytes >= osize) {
            mod->allocated_bytes -= osize;
        }
        std::free(ptr);
        return nullptr;
    }
    size_t delta = (nsize > osize) ? (nsize - osize) : 0;
    if (mod->allocated_bytes + delta > mod->max_memory_bytes) {
        return nullptr; // Triggers Luau OOM inside this mod's sandbox without crashing NMS
    }
    void* nptr = std::realloc(ptr, nsize);
    if (nptr) {
        if (nsize >= osize) mod->allocated_bytes += (nsize - osize);
        else if (mod->allocated_bytes >= (osize - nsize)) mod->allocated_bytes -= (osize - nsize);
    }
    return nptr;
}

// Watchdog interrupt callback triggered by Luau VM on loops/calls
void ModInterrupt(lua_State* L, int gc) {
    if (gc >= 0) return;
    auto* mod = static_cast<LuauModInstance*>(lua_getthreaddata(lua_mainthread(L)));
    if (!mod || mod->deadline_sec <= 0.0) return;
    if (NowSeconds() > mod->deadline_sec) {
        luaL_error(L, "OrionScheduler: CPU budget exceeded for mod '%s'", mod->mod_id.c_str());
    }
}

LuauModInstance* GetMod(lua_State* L) {
    return static_cast<LuauModInstance*>(lua_getthreaddata(lua_mainthread(L)));
}

std::string ClassifyUiPage(const std::string& raw) {
    std::string u = raw;
    std::transform(u.begin(), u.end(), u.begin(), [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    if (u.empty() || u == "HUD") return "NONE";
    if (u.find("SHIPBUY") != std::string::npos || u.find("BUYSHIP") != std::string::npos) return "SHIP_BUY";
    if (u.find("SHIPSWAP") != std::string::npos) return "SHIP_SWAP";
    if (u.find("SHIPBUILDER") != std::string::npos || u.find("CUSTOMISESHIP") != std::string::npos) return "SHIP_BUILDER";
    if (u.find("INVENTORY") != std::string::npos) return "INVENTORY";
    if (u.find("SHOP") != std::string::npos || u.find("TRADE") != std::string::npos) return "SHOP";
    if (u.find("DISCOVERY") != std::string::npos) return "DISCOVERY";
    if (u.find("MISSION") != std::string::npos || u.find("LOG") != std::string::npos) return "MISSION_LOG";
    if (u.find("OPTIONS") != std::string::npos || u.find("PAUSE") != std::string::npos) return "OPTIONS";
    if (u.find("TELEPORT") != std::string::npos) return "TELEPORT";
    if (u.find("FREIGHTER") != std::string::npos) return "FREIGHTER";
    if (u.find("DIALOG") != std::string::npos || u.find("INTERACT") != std::string::npos) return "DIALOG";
    return "UI_OTHER";
}

// ============================================================================
// Luau C Bindings — @orion/v1
// ============================================================================

int l_require(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    return mod->host->RequireModule(mod, L, name);
}

} // namespace internal


} // namespace orion::luau
