#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionScreenBuiltin.h"
#include "native/luau/OrionBuiltin.h"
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
using namespace internal;

int OrionLuauHost::RequireModule(LuauModInstance* mod, lua_State* L, const std::string& name) {
    if (name == "@orion/_native") {
        auto it = mod->require_cache.find("@orion/_native");
        if (it != mod->require_cache.end()) {
            lua_getref(L, it->second);
            return 1;
        }
        PushOrionV1Api(mod, L);
        lua_pushvalue(L, -1);
        mod->require_cache["@orion/_native"] = lua_ref(L, -1);
        lua_pop(L, 1);
        return 1;
    }

    if (name == "@orion/screen") {
        auto it = mod->require_cache.find("@orion/screen");
        if (it != mod->require_cache.end()) {
            lua_getref(L, it->second);
            return 1;
        }
        Luau::CompileOptions opts;
        opts.optimizationLevel = 2;
        opts.debugLevel = 1;
        std::string bc = Luau::compile(kOrionScreenBuiltinSource, opts);
        if (!bc.empty() && bc[0] == '\0') {
            luaL_error(L, "Compile error in @orion/screen: %s", bc.substr(1).c_str());
        }
        if (luau_load(L, "@orion/screen", bc.data(), bc.size(), 0) != 0) {
            lua_error(L);
        }
        if (lua_pcall(L, 0, 1, 0) != LUA_OK) {
            lua_error(L);
        }
        lua_pushvalue(L, -1);
        mod->require_cache["@orion/screen"] = lua_ref(L, -1);
        lua_pop(L, 1);
        return 1;
    }

    if (name == "@orion/v1" || name == "@orion") {
        auto it = mod->require_cache.find("@orion/v1");
        if (it != mod->require_cache.end()) {
            lua_getref(L, it->second);
            return 1;
        }
        Luau::CompileOptions opts;
        opts.optimizationLevel = 2;
        opts.debugLevel = 1;
        std::string bc = Luau::compile(kOrionBuiltinSource, opts);
        if (!bc.empty() && bc[0] == '\0') {
            luaL_error(L, "Compile error in @orion/v1: %s", bc.substr(1).c_str());
        }
        if (luau_load(L, "@orion/v1", bc.data(), bc.size(), 0) != 0) {
            lua_error(L);
        }
        if (lua_pcall(L, 0, 1, 0) != LUA_OK) {
            lua_error(L);
        }
        lua_pushvalue(L, -1);
        mod->require_cache["@orion/v1"] = lua_ref(L, -1);
        lua_pop(L, 1);
        return 1;
    }

    // Normalize relative path "./foo" -> "foo"
    std::string key = name;
    if (key.rfind("./", 0) == 0) key = key.substr(2);
    if (key.find("..") != std::string::npos) {
        luaL_error(L, "Sandbox violation: parent directory traversal not allowed in require('%s')", name.c_str());
    }

    auto cit = mod->require_cache.find(key);
    if (cit != mod->require_cache.end()) {
        lua_getref(L, cit->second);
        return 1;
    }

    std::string bytecode;
    bool use_codegen = mod->package.manifest.codegen_modules.count(key) > 0;

    if (mod->package.manifest.is_closed_package) {
        auto bit = mod->package.bytecode_modules.find(key);
        if (bit == mod->package.bytecode_modules.end()) {
            luaL_error(L, "Module '%s' not found in closed package '%s'", key.c_str(), mod->mod_id.c_str());
        }
        bytecode = bit->second;
    } else {
        auto sit = mod->package.source_modules.find(key);
        if (sit == mod->package.source_modules.end()) {
            luaL_error(L, "Module '%s' not found in dev mod '%s'", key.c_str(), mod->mod_id.c_str());
        }
        if (sit->second.find("--!native") != std::string::npos) {
            use_codegen = true;
        }
        Luau::CompileOptions opts;
        opts.optimizationLevel = 2;
        opts.debugLevel = 1;
        bytecode = Luau::compile(sit->second, opts);
        if (!bytecode.empty() && bytecode[0] == '\0') {
            luaL_error(L, "Compile error in '%s': %s", key.c_str(), bytecode.substr(1).c_str());
        }
    }

    std::string chunk_name = "@" + mod->mod_id + "/" + key;
    if (luau_load(L, chunk_name.c_str(), bytecode.data(), bytecode.size(), 0) != 0) {
        lua_error(L);
    }

    // Selective Luau CodeGen: only compile native x64 code when opted in
    if (use_codegen && luau_codegen_supported()) {
        if (!mod->codegen_initialized) {
            luau_codegen_create(L);
            mod->codegen_initialized = true;
        }
        luau_codegen_compile(L, -1);
    }

    if (lua_pcall(L, 0, 1, 0) != LUA_OK) {
        lua_error(L);
    }
    lua_pushvalue(L, -1);
    mod->require_cache[key] = lua_ref(L, -1);
    lua_pop(L, 1);
    return 1;
}

bool OrionLuauHost::LoadClosedMod(const std::filesystem::path& orionmod_path, std::string& out_error) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    LoadedPackage pkg;
    if (!LoadClosedOrionMod(orionmod_path, pkg, out_error)) return false;
    return BootPackage(std::move(pkg), out_error);
}

bool OrionLuauHost::LoadDevMod(const std::filesystem::path& mod_dir, std::string& out_error) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    LoadedPackage pkg;
    if (!LoadDevModFolder(mod_dir, pkg, out_error)) return false;
    return BootPackage(std::move(pkg), out_error);
}

int OrionLuauHost::DiscoverMods(const std::filesystem::path& mods_dir) {
    std::error_code ec;
    if (!std::filesystem::exists(mods_dir, ec)) return 0;
    int count = 0;
    auto try_load_closed = [&](const std::filesystem::path& p) {
        std::string err;
        if (LoadClosedMod(p, err)) ++count;
        else if (err.find("already loaded") == std::string::npos)
            api_->Log("ERROR", "OrionLuauHost", "Failed to load " + p.string() + ": " + err);
    };
    for (const auto& ent : std::filesystem::directory_iterator(mods_dir, ec)) {
        std::string err;
        if (ent.is_regular_file() && ent.path().extension() == ".orionmod") {
            try_load_closed(ent.path());
        } else if (ent.is_directory()) {
            auto dname = ent.path().filename().string();
            if (_stricmp(dname.c_str(), "disabled") == 0 || (!dname.empty() && dname[0] == '.')) continue;
            if (std::filesystem::exists(ent.path() / "orion_mod.json")) {
                if (LoadDevMod(ent.path(), err)) ++count;
                else api_->Log("ERROR", "OrionLuauHost", "Failed to load dev mod " + ent.path().string() + ": " + err);
            } else {
                // Also support .orionmod inside 1-level mod folders (e.g. GAMEDATA/MODS/MyMod/*.orionmod or legacy OrionMods/)
                for (const auto& sub : std::filesystem::directory_iterator(ent.path(), ec)) {
                    if (sub.is_regular_file() && sub.path().extension() == ".orionmod") {
                        try_load_closed(sub.path());
                    }
                }
            }
        }
    }
    return count;
}


} // namespace orion::luau
