#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/host/OrionLuauInternal.h"
#include "native/diagnostics/ModHealthReport.h"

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

static bool IsSupportedApiVersion(const std::string& ver) {
    if (ver.empty()) return false;
    size_t dot1 = ver.find('.');
    if (dot1 == std::string::npos || dot1 == 0) return false;
    for (size_t i = 0; i < dot1; ++i) {
        if (!std::isdigit(static_cast<unsigned char>(ver[i]))) return false;
    }
    int major = std::atoi(ver.substr(0, dot1).c_str());
    return major == 1;
}

bool OrionLuauHost::BootPackage(LoadedPackage pkg, std::string& out_error) {
    if (!IsSupportedApiVersion(pkg.manifest.api_version)) {
        out_error = "Unsupported api_version '" + pkg.manifest.api_version + "' for mod '" + pkg.manifest.id + "' (expected 1.x)";
        return false;
    }
    const std::string mod_id = pkg.manifest.id;
    if (orion::diagnostics::ModHealthRegistry::Instance().IsQuarantined(mod_id)) {
        out_error = "Mod '" + mod_id + "' is quarantined due to previous failure (see mod_health_report.json)";
        api_->Log("WARN", mod_id, out_error);
        return false;
    }
    UnloadMod(mod_id);

    auto inst = std::make_unique<LuauModInstance>();
    inst->mod_id = mod_id;
    inst->max_memory_bytes = pkg.manifest.max_memory_bytes;
    inst->host = this;

    // Permission checks (deny by default, strictly isolated per {mod_id, package_sha256, api_version, capability})
    bool req_mem = pkg.manifest.permissions.count("unsafe.memory") > 0;
    bool req_hooks = pkg.manifest.permissions.count("unsafe.hooks") > 0;
    bool req_ext = pkg.manifest.permissions.count("native.extension") > 0;
    inst->allow_unsafe_memory = req_mem && IsCapabilityApproved(pkg.manifest, "unsafe.memory");
    inst->allow_unsafe_hooks = req_hooks && IsCapabilityApproved(pkg.manifest, "unsafe.hooks");
    inst->allow_extensions = req_ext && IsCapabilityApproved(pkg.manifest, "native.extension");

    inst->package = std::move(pkg);

    lua_State* L = lua_newstate(ModAlloc, inst.get());
    if (!L) {
        out_error = "Failed to allocate Luau VM for " + mod_id;
        return false;
    }
    inst->L = L;
    lua_setthreaddata(L, inst.get());
    lua_callbacks(L)->interrupt = ModInterrupt;

    luaL_openlibs(L);
    lua_pushcfunction(L, internal::l_print, "print");
    lua_setglobal(L, "print");
    lua_pushcfunction(L, l_require, "require");
    lua_setglobal(L, "require");
    luaL_sandbox(L); // Freeze built-ins & globals against tampering

    scheduler_.RegisterModBudget(mod_id, inst->package.manifest.max_frame_budget_ms);

    // Load entrypoint module under boot budget (50 ms, relaxed under AddressSanitizer)
#if defined(__SANITIZE_ADDRESS__)
    constexpr double kBootBudgetSec = 0.500;
#else
    constexpr double kBootBudgetSec = 0.250;
#endif
    inst->deadline_sec = NowSeconds() + kBootBudgetSec;
    lua_pushcfunction(L, l_require, "require");
    lua_pushstring(L, inst->package.manifest.entry.c_str());
    int status = lua_pcall(L, 1, 1, 0);
    inst->deadline_sec = 0.0;

    if (status != LUA_OK) {
        out_error = lua_tostring(L, -1) ? lua_tostring(L, -1) : "Unknown Luau boot error";
        orion::diagnostics::ModHealthRegistry::Instance().QuarantineMod(
            mod_id, "BOOT_ERROR", out_error, inst->package.manifest.entry);
        DestroyModInstance(inst);
        return false;
    }

    if (lua_istable(L, -1)) {
        inst->mod_table_ref = lua_ref(L, -1);
    }
    lua_pop(L, 1);

    // Optional native extensions (advanced opt-in)
    if (inst->allow_extensions && !inst->package.manifest.native_extensions.empty()) {
        std::error_code ec;
        const std::filesystem::path base_dir = inst->package.manifest.is_closed_package
            ? (storage_root_ / "_ext_cache" / inst->mod_id)
            : inst->package.source_path;
        const std::filesystem::path canon_base = std::filesystem::weakly_canonical(base_dir, ec);

        for (const auto& rel_dll : inst->package.manifest.native_extensions) {
            std::filesystem::path rel_p(rel_dll);
            if (rel_p.is_absolute() || rel_dll.find("..") != std::string::npos) {
                api_->Log("WARN", inst->mod_id, "Native extension rejected (unsafe path): " + rel_dll);
                continue;
            }

            std::filesystem::path full_dll;
            if (inst->package.manifest.is_closed_package) {
                auto bit = inst->package.native_extension_binaries.find(rel_dll);
                if (bit != inst->package.native_extension_binaries.end()) {
                    full_dll = base_dir / rel_p;
                    std::filesystem::path canon_target = std::filesystem::weakly_canonical(full_dll, ec);
                    auto [m1, m2] = std::mismatch(canon_base.begin(), canon_base.end(), canon_target.begin(), canon_target.end());
                    if (m1 != canon_base.end()) {
                        api_->Log("WARN", inst->mod_id, "Native extension rejected (escapes cache dir): " + rel_dll);
                        continue;
                    }
                    std::filesystem::create_directories(full_dll.parent_path(), ec);
                    std::ofstream df(full_dll, std::ios::binary | std::ios::trunc);
                    if (!df.write(reinterpret_cast<const char*>(bit->second.data()),
                                  static_cast<std::streamsize>(bit->second.size()))) {
                        api_->Log("WARN", inst->mod_id, "Native extension extraction failed: " + rel_dll);
                        continue;
                    }
                } else {
                    const std::filesystem::path pkg_dir = std::filesystem::weakly_canonical(inst->package.source_path.parent_path(), ec);
                    full_dll = inst->package.source_path.parent_path() / rel_p;
                    std::filesystem::path canon_target = std::filesystem::weakly_canonical(full_dll, ec);
                    auto [m1, m2] = std::mismatch(pkg_dir.begin(), pkg_dir.end(), canon_target.begin(), canon_target.end());
                    if (m1 != pkg_dir.end()) {
                        api_->Log("WARN", inst->mod_id, "Native extension rejected (escapes package dir): " + rel_dll);
                        continue;
                    }
                }
            } else {
                full_dll = base_dir / rel_p;
                std::filesystem::path canon_target = std::filesystem::weakly_canonical(full_dll, ec);
                auto [m1, m2] = std::mismatch(canon_base.begin(), canon_base.end(), canon_target.begin(), canon_target.end());
                if (m1 != canon_base.end()) {
                    api_->Log("WARN", inst->mod_id, "Native extension rejected (escapes mod dir): " + rel_dll);
                    continue;
                }
            }

            orion::extensions::OrionExtHostAPI_v1 ext_api{};
            ext_api.abi_version = orion::extensions::ORION_EXT_ABI_VERSION;
            ext_api.mod_id = inst->mod_id.c_str();
            ext_api.host_ctx = inst.get();
            ext_api.log_fn = [](const char* level, const char* mod_id_str, const char* msg) {
                if (!msg) return;
                // Safe stderr fallback if host is unavailable; avoids null-pointer crash in extensions.
                std::fprintf(stderr, "[OrionExt][%s][%s] %s\n",
                             level ? level : "INFO",
                             mod_id_str ? mod_id_str : "ext",
                             msg);
            };
            ext_api.register_luau_fn = [](void* ctx, const char* fn_name, int (*cfunc)(lua_State*)) -> bool {
                auto* m = static_cast<LuauModInstance*>(ctx);
                if (!m || !m->L || !m->host || !fn_name || !fn_name[0] || !cfunc) return false;
                lua_State* L = m->L;
                m->host->RequireModule(m, L, "@orion/_native");
                if (!lua_istable(L, -1)) {
                    lua_pop(L, 1);
                    return false;
                }
                const int was_ro = lua_getreadonly(L, -1);
                if (was_ro) lua_setreadonly(L, -1, 0);
                lua_getfield(L, -1, "ext");
                if (!lua_istable(L, -1)) {
                    lua_pop(L, 1);
                    lua_newtable(L);
                    lua_pushvalue(L, -1);
                    lua_setfield(L, -3, "ext");
                }
                lua_pushcfunction(L, cfunc, fn_name);
                lua_setfield(L, -2, fn_name);
                lua_pop(L, 1); // pop ext table
                if (was_ro) lua_setreadonly(L, -1, 1);
                lua_pop(L, 1); // pop @orion/_native table
                return true;
            };
            std::string ext_err;
            if (!ext_host_.LoadForMod(inst->mod_id, full_dll.string(), ext_api, ext_err)) {
                api_->Log("WARN", inst->mod_id, "Native extension skipped: " + ext_err);
            }
        }
    }

    if (!CallModLifecycle(inst.get(), "onBoot", 500.0)) {
        orion::diagnostics::ModHealthRegistry::Instance().RecordModDegraded(
            mod_id, "ON_BOOT_ERROR", "onBoot lifecycle callback failed", "onBoot");
    } else {
        orion::diagnostics::ModHealthRegistry::Instance().RecordModHealthy(mod_id);
    }
    orion::diagnostics::ModHealthRegistry::Instance().FlushReport();

    if (!inst->package.manifest.is_closed_package) {
        hot_reload_.WatchMod(mod_id, inst->package.source_path);
    }

    api_->Log("INFO", mod_id,
              "Loaded Luau mod (" + std::string(inst->package.manifest.is_closed_package ? "closed .orionmod" : "dev") +
              ", api v" + inst->package.manifest.api_version + ")");
    mods_[mod_id] = std::move(inst);
    return true;
}

bool OrionLuauHost::CallModLifecycle(LuauModInstance* mod, const char* fn_name, double budget_ms) {
    if (!mod || !mod->L || mod->mod_table_ref == LUA_NOREF) return true;
    lua_State* L = mod->L;
    lua_getref(L, mod->mod_table_ref);
    lua_getfield(L, -1, fn_name);
    if (!lua_isfunction(L, -1)) {
        lua_pop(L, 2);
        return true;
    }
    mod->deadline_sec = NowSeconds() + (budget_ms / 1000.0);
    int rc = lua_pcall(L, 0, 0, 0);
    mod->deadline_sec = 0.0;
    if (rc != LUA_OK) {
        const char* err = lua_tostring(L, -1);
        api_->Log("ERROR", mod->mod_id, std::string(fn_name) + " failed: " + (err ? err : "unknown"));
        lua_pop(L, 2);
        return false;
    }
    lua_pop(L, 1);
    return true;
}

bool OrionLuauHost::ReloadMod(const std::string& mod_id, std::string& out_error) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    auto it = mods_.find(mod_id);
    if (it == mods_.end()) {
        out_error = "Mod not loaded: " + mod_id;
        return false;
    }
    auto path = it->second->package.source_path;
    bool closed = it->second->package.manifest.is_closed_package;
    LoadedPackage pkg;
    if (closed) {
        if (!LoadClosedOrionMod(path, pkg, out_error)) return false;
    } else {
        if (!LoadDevModFolder(path, pkg, out_error)) return false;
    }
    if (!BootPackage(std::move(pkg), out_error)) return false;
    CallModLifecycle(mods_[mod_id].get(), "onReload", 25.0);
    return true;
}

void OrionLuauHost::DestroyModInstance(std::unique_ptr<LuauModInstance>& inst) {
    if (!inst) return;
    for (auto it = services_.begin(); it != services_.end(); ) {
        if (it->second.owner_mod_id == inst->mod_id) {
            it = services_.erase(it);
        } else {
            ++it;
        }
    }
    if (inst->L) {
        CallModLifecycle(inst.get(), "onUnload", 25.0);
        scheduler_.RemoveAllForMod(inst->mod_id, inst->L);
        actors_.RemoveAllForMod(inst->mod_id);
        globals_.RestoreAllForMod(inst->mod_id, api_);
        ext_host_.UnloadForMod(inst->mod_id);
        rtti_.ProbeDetachOwn(api_, inst->mod_id);
        hook_chains_.RemoveForMod(inst->mod_id);
        for (const auto& ib : inst->intercept_bindings) {
            if (ib.before_ref != LUA_NOREF) lua_unref(inst->L, ib.before_ref);
            if (ib.after_ref != LUA_NOREF) lua_unref(inst->L, ib.after_ref);
        }
        inst->intercept_bindings.clear();
        lua_close(inst->L);
        inst->L = nullptr;
    }
    inst.reset();
}

void OrionLuauHost::UnloadMod(const std::string& mod_id) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    auto it = mods_.find(mod_id);
    if (it == mods_.end()) return;
    api_->SetCursorCapture(mod_id, false);
    hot_reload_.UnwatchMod(mod_id);
    DestroyModInstance(it->second);
    mods_.erase(it);
}

void OrionLuauHost::UnloadAll() {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    for (auto& [id, inst] : mods_) {
        DestroyModInstance(inst);
    }
    mods_.clear();
}

void OrionLuauHost::PollDerivedLifecycleEvents() {
    // 1. UI_CLOSE lifecycle transition
    int32_t fstate = api_->GetFrontendState();
    bool menu_open = (fstate == 4);
    if (has_prev_menu_open_ && prev_menu_open_ && !menu_open) {
        EmitCustomEvent("UI_CLOSE",
            "{\"category\":\"" + EscapeJsonStr(last_ui_cat_) + "\",\"page\":\"" + EscapeJsonStr(last_ui_page_) + "\"}",
            "derived");
    }
    prev_menu_open_ = menu_open;
    has_prev_menu_open_ = true;

    // 2. Player currencies & location deltas
    auto p = api_->GetPlayerSnapshot();
    auto t = api_->GetTelemetry();
    if (p.valid) {
        if (has_prev_units_ && p.units != prev_units_) {
            EmitCustomEvent("UNITS_CHANGED",
                "{\"old\":" + std::to_string(prev_units_) + ",\"new\":" + std::to_string(p.units) +
                ",\"delta\":" + std::to_string(p.units - prev_units_) + "}", "derived");
        }
        prev_units_ = p.units;
        has_prev_units_ = true;

        if (has_prev_nanites_ && p.nanites != prev_nanites_) {
            EmitCustomEvent("NANITES_CHANGED",
                "{\"old\":" + std::to_string(prev_nanites_) + ",\"new\":" + std::to_string(p.nanites) +
                ",\"delta\":" + std::to_string(p.nanites - prev_nanites_) + "}", "derived");
        }
        prev_nanites_ = p.nanites;
        has_prev_nanites_ = true;
    }

    if (t.location_code >= 0) {
        if (has_prev_loc_ && t.location_code != prev_loc_) {
            EmitCustomEvent("LOCATION_CHANGED",
                "{\"old_code\":" + std::to_string(prev_loc_) + ",\"new_code\":" + std::to_string(t.location_code) +
                ",\"location\":\"" + EscapeJsonStr(t.location_name) + "\"}", "derived");
        }
        prev_loc_ = t.location_code;
        has_prev_loc_ = true;
    }

    // 3. Environment storm & planet transitions
    if (t.valid) {
        if (has_prev_storm_) {
            if (!prev_storm_ && t.is_storm) {
                EmitCustomEvent("STORM_STARTED", "{\"temp_c\":" + std::to_string(t.temperature) + "}", "derived");
            } else if (prev_storm_ && !t.is_storm) {
                EmitCustomEvent("STORM_ENDED", "{\"temp_c\":" + std::to_string(t.temperature) + "}", "derived");
            }
        }
        prev_storm_ = t.is_storm;
        has_prev_storm_ = true;

        if (t.planet_index >= 0) {
            if (has_prev_planet_ && t.planet_index != prev_planet_) {
                EmitCustomEvent("PLANET_CHANGED",
                    "{\"old_planet\":" + std::to_string(prev_planet_) + ",\"new_planet\":" + std::to_string(t.planet_index) + "}",
                    "derived");
            }
            prev_planet_ = t.planet_index;
            has_prev_planet_ = true;
        }
    }

    // 4. Universe / World lifecycle transitions
    auto u = api_->GetUniverseSnapshot();
    bool world_loaded = p.valid && u.valid;
    if (has_prev_world_loaded_) {
        if (!prev_world_loaded_ && world_loaded) {
            std::string wp = "{\"address\":\"" + EscapeJsonStr(u.portal_address) + "\",\"galaxy\":" + std::to_string(u.galaxy) +
                             ",\"planet_index\":" + std::to_string(u.planet_index) +
                             ",\"units\":" + std::to_string(p.units) + "}";
            EmitCustomEvent("WORLD_LOADED", wp, "derived");
            EmitCustomEvent("SAVE_LOADED", wp, "derived");
            if (!session_ready_emitted_) {
                session_ready_emitted_ = true;
                EmitCustomEvent("SESSION_READY", wp, "derived");
            }
        } else if (prev_world_loaded_ && !world_loaded) {
            EmitCustomEvent("WORLD_UNLOADED", "{}", "derived");
        }
    } else if (world_loaded) {
        std::string wp = "{\"address\":\"" + EscapeJsonStr(u.portal_address) + "\",\"galaxy\":" + std::to_string(u.galaxy) +
                         ",\"planet_index\":" + std::to_string(u.planet_index) +
                         ",\"units\":" + std::to_string(p.units) + "}";
        EmitCustomEvent("WORLD_LOADED", wp, "derived");
        EmitCustomEvent("SAVE_LOADED", wp, "derived");
        if (!session_ready_emitted_) {
            session_ready_emitted_ = true;
            EmitCustomEvent("SESSION_READY", wp, "derived");
        }
    }
    prev_world_loaded_ = world_loaded;
    has_prev_world_loaded_ = true;

    if (u.valid && !u.portal_address.empty()) {
        if (has_prev_portal_ && u.portal_address != prev_portal_addr_) {
            if (!in_warp_) {
                in_warp_ = true;
                EmitCustomEvent("WARP_BEGIN",
                    "{\"from_address\":\"" + EscapeJsonStr(prev_portal_addr_) + "\",\"galaxy\":" + std::to_string(u.galaxy) + "}",
                    "derived");
            }
            EmitCustomEvent("WARP_END",
                "{\"address\":\"" + EscapeJsonStr(u.portal_address) + "\",\"galaxy\":" + std::to_string(u.galaxy) +
                ",\"system_index\":" + std::to_string(u.system_index) + "}",
                "derived");
            in_warp_ = false;
        }
        prev_portal_addr_ = u.portal_address;
        has_prev_portal_ = true;
    }

    if (u.valid) {
        if (has_prev_galaxy_ && u.galaxy != prev_galaxy_) {
            EmitCustomEvent("GALAXY_CHANGED",
                "{\"old_galaxy\":" + std::to_string(prev_galaxy_) + ",\"new_galaxy\":" + std::to_string(u.galaxy) + "}",
                "derived");
        }
        prev_galaxy_ = u.galaxy;
        has_prev_galaxy_ = true;
    }
}

void OrionLuauHost::DispatchUIAndEvents() {
    // 1. Drain native Event Queue 2.0 + enrich UI_OPEN / SHIP_MESH_REFRESH / DYN_HOOK
    orion::contract::EngineEventV1 ev;
    int drained = 0;
    while (drained < 32 && api_->PopEngineEvent(ev)) {
        if (ev.type == "UI_OPEN") {
            std::string page = ev.payload_json;
            std::string cat = ClassifyUiPage(page);
            std::string prev_cat = last_ui_cat_;
            last_ui_cat_ = cat;
            last_ui_page_ = page;
            std::string payload = "{\"page\":\"" + EscapeJsonStr(page) + "\",\"category\":\"" + cat + "\"}";
            EmitCustomEvent("UI_OPEN", payload, "native");
            if (cat != "NONE") EmitCustomEvent(cat + "_OPEN", payload, "native");
            if (prev_cat != "NONE" && prev_cat != cat) {
                EmitCustomEvent("UI_CHANGED",
                    "{\"old_category\":\"" + prev_cat + "\",\"new_category\":\"" + cat +
                    "\",\"page\":\"" + EscapeJsonStr(page) + "\"}", "native");
            }
        } else if (ev.type == "SHIP_MESH_REFRESH") {
            auto p = api_->GetPlayerSnapshot();
            int32_t spent = (has_prev_units_ && p.valid) ? (prev_units_ - p.units) : 0;
            if (spent < 0) spent = 0;
            bool purchased = (last_ui_cat_ == "SHIP_BUY" || last_ui_cat_ == "SHIP_SWAP" ||
                              last_ui_cat_ == "SHIP_BUILDER" || spent > 50000);
            std::string payload = "{\"units_spent\":" + std::to_string(spent) +
                                  ",\"ui_category\":\"" + EscapeJsonStr(last_ui_cat_) + "\"}";
            EmitCustomEvent("SHIP_CHANGED", payload, "native");
            if (purchased) EmitCustomEvent("SHIP_PURCHASED", payload, "native");
        } else if (ev.type == "DYN_HOOK") {
            rtti_.ProbeIngestPayload(ev.payload_json);
            auto sep = ev.payload_json.find('|');
            std::string hname = (sep == std::string::npos) ? ev.payload_json : ev.payload_json.substr(0, sep);
            std::string payload = "{\"hook\":\"" + EscapeJsonStr(hname) + "\",\"raw\":\"" + EscapeJsonStr(ev.payload_json) + "\"}";
            EmitCustomEvent("DYN_HOOK", payload, "native");
            DispatchInterceptChain(hname, payload);
            if (!hname.empty() && hname != "DYN_HOOK") {
                std::string upper = hname;
                std::transform(upper.begin(), upper.end(), upper.begin(), [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
                EmitCustomEvent(upper, payload, "native");
            }
        } else {
            EmitCustomEvent(ev.type, ev.payload_json, "native");
        }
        ++drained;
    }

    // 2. World interact
    std::string interact_tag = api_->ConsumeWorldInteract();
    if (!interact_tag.empty()) {
        EmitCustomEvent("WORLD_INTERACT", "{\"tag\":\"" + EscapeJsonStr(interact_tag) + "\"}", "native");
    }

    // 3. Derived Event System 2.0 lifecycle transitions
    PollDerivedLifecycleEvents();

    // 4. Hotkeys & UI buttons (event-driven UI priority)
    // Consume each bound virtual-key once per frame so multiple mods binding the same key all receive it.
    std::unordered_map<int32_t, int32_t> frame_hotkeys;
    for (auto& [mid, mod] : mods_) {
        for (const auto& hk : mod->hotkey_bindings) {
            if (frame_hotkeys.find(hk.vk) == frame_hotkeys.end()) {
                frame_hotkeys[hk.vk] = api_->ConsumeHotkey(hk.vk);
            }
        }
    }
    for (auto& [mid, mod] : mods_) {
        if (!mod || !mod->L) continue;
        lua_State* L = mod->L;
        for (const auto& hk : mod->hotkey_bindings) {
            auto hk_it = frame_hotkeys.find(hk.vk);
            if (hk_it != frame_hotkeys.end() && hk_it->second > 0) {
                lua_getref(L, hk.fn_ref);
                mod->deadline_sec = NowSeconds() + 0.060;
                if (lua_pcall(L, 0, 0, 0) != LUA_OK) {
                    const char* err = lua_tostring(L, -1);
                    api_->Log("ERROR", mod->mod_id, std::string("Hotkey error: ") + (err ? err : ""));
                    lua_pop(L, 1);
                }
                mod->deadline_sec = 0.0;
            }
        }
        for (const auto& btn : mod->button_bindings) {
            int32_t clicks = api_->ConsumeButtonClicks(btn.layer, btn.btn_id);
            if (clicks > 0) {
                lua_getref(L, btn.fn_ref);
                lua_pushinteger(L, clicks);
                mod->deadline_sec = NowSeconds() + 0.025;
                if (lua_pcall(L, 1, 0, 0) != LUA_OK) {
                    const char* err = lua_tostring(L, -1);
                    api_->Log("ERROR", mod->mod_id, std::string("Button error: ") + (err ? err : ""));
                    lua_pop(L, 1);
                }
                mod->deadline_sec = 0.0;
            }
        }
    }
}


} // namespace orion::luau
