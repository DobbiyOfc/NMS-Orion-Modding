#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/host/OrionLuauInternal.h"
#include "native/diagnostics/CrashGuard.h"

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

// ============================================================================
// OrionLuauHost Implementation
// ============================================================================

OrionLuauHost::OrionLuauHost(orion::contract::IOrionApiV1* api, std::filesystem::path storage_root)
    : api_(api), storage_root_(std::move(storage_root))
{
    if (storage_root_.empty()) {
        storage_root_ = std::filesystem::current_path() / "mods_data";
    }
    telemetry_dir_ = storage_root_.parent_path() / "telemetry";
    globals_.AutoLoadCache(storage_root_);
    rtti_.AutoLoad(storage_root_);
    ReloadApprovals();
}

std::vector<std::string> OrionLuauHost::LoadedModIds() const {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    std::vector<std::string> out;
    out.reserve(mods_.size());
    for (const auto& [id, _] : mods_) out.push_back(id);
    std::sort(out.begin(), out.end());
    return out;
}

OrionLuauHost::~OrionLuauHost() {
    StopBackgroundLoop();
    UnloadAll();
}

void OrionLuauHost::PushOrionV1Api(LuauModInstance* mod, lua_State* L) {
    lua_newtable(L);

    // capabilities
    lua_newtable(L);
    lua_pushcfunction(L, l_cap_has, "has"); lua_setfield(L, -2, "has");
    lua_pushcfunction(L, l_cap_get, "get"); lua_setfield(L, -2, "get");
    lua_setfield(L, -2, "capabilities");

    // ui
    lua_newtable(L);
    lua_pushcfunction(L, l_ui_registerLayer, "registerLayer"); lua_setfield(L, -2, "registerLayer");
    lua_pushcfunction(L, l_ui_setVisible, "setVisible");       lua_setfield(L, -2, "setVisible");
    lua_pushcfunction(L, l_ui_setText, "setText");             lua_setfield(L, -2, "setText");
    lua_pushcfunction(L, l_ui_setElementVisible, "setElementVisible"); lua_setfield(L, -2, "setElementVisible");
    lua_pushcfunction(L, l_ui_setElementPos, "setElementPos"); lua_setfield(L, -2, "setElementPos");
    lua_pushcfunction(L, l_ui_setElementWidth, "setElementWidth"); lua_setfield(L, -2, "setElementWidth");
    lua_pushcfunction(L, l_ui_animateElementPos, "animateElementPos"); lua_setfield(L, -2, "animateElementPos");
    lua_pushcfunction(L, l_ui_bindButton, "bindButton");       lua_setfield(L, -2, "bindButton");
    lua_pushcfunction(L, l_ui_attachToPage, "attachToPage");   lua_setfield(L, -2, "attachToPage");
    lua_pushcfunction(L, l_ui_setActiveButtonPrefix, "setActiveButtonPrefix"); lua_setfield(L, -2, "setActiveButtonPrefix");
    lua_setfield(L, -2, "ui");

    // overlay
    lua_newtable(L);
    lua_pushcfunction(L, l_ov_setVisible, "setVisible"); lua_setfield(L, -2, "setVisible");
    lua_pushcfunction(L, l_ov_beginFrame, "beginFrame"); lua_setfield(L, -2, "beginFrame");
    lua_pushcfunction(L, l_ov_drawRect, "drawRect");     lua_setfield(L, -2, "drawRect");
    lua_pushcfunction(L, l_ov_drawText, "drawText");     lua_setfield(L, -2, "drawText");
    lua_pushcfunction(L, l_ov_endFrame, "endFrame");     lua_setfield(L, -2, "endFrame");
    lua_setfield(L, -2, "overlay");

    // cursor (modular mouse cursor unlock + state polling)
    lua_newtable(L);
    lua_pushcfunction(L, l_cursor_setCaptured, "setCaptured");       lua_setfield(L, -2, "setCaptured");
    lua_pushcfunction(L, l_cursor_isCaptured, "isCaptured");         lua_setfield(L, -2, "isCaptured");
    lua_pushcfunction(L, l_cursor_getState, "getState");             lua_setfield(L, -2, "getState");
    lua_pushcfunction(L, l_cursor_setPosition, "setPosition");       lua_setfield(L, -2, "setPosition");
    lua_pushcfunction(L, l_cursor_setUseOS, "setUseOSCursor");       lua_setfield(L, -2, "setUseOSCursor");
    lua_setfield(L, -2, "cursor");

    // input + full VK constants + extended input & gamepad
    lua_newtable(L);
    lua_pushcfunction(L, l_input_bindHotkey, "bindHotkey"); lua_setfield(L, -2, "bindHotkey");
    lua_pushcfunction(L, l_input_isKeyDown, "isKeyDown"); lua_setfield(L, -2, "isKeyDown");
    lua_pushcfunction(L, l_input_isComboDown, "isComboDown"); lua_setfield(L, -2, "isComboDown");
    lua_pushcfunction(L, l_input_getMouseDelta, "getMouseDelta"); lua_setfield(L, -2, "getMouseDelta");
    lua_pushcfunction(L, l_input_getScrollDelta, "getScrollDelta"); lua_setfield(L, -2, "getScrollDelta");
    lua_pushcfunction(L, l_input_getGamepad, "getGamepad"); lua_setfield(L, -2, "getGamepad");
    lua_pushcfunction(L, l_input_setActionBlocked, "setActionBlocked"); lua_setfield(L, -2, "setActionBlocked");
    lua_newtable(L);
    lua_pushinteger(L, 0x01); lua_setfield(L, -2, "LBUTTON");
    lua_pushinteger(L, 0x02); lua_setfield(L, -2, "RBUTTON");
    lua_pushinteger(L, 0x09); lua_setfield(L, -2, "TAB");
    lua_pushinteger(L, 0x0D); lua_setfield(L, -2, "RETURN");
    lua_pushinteger(L, 0x10); lua_setfield(L, -2, "SHIFT");
    lua_pushinteger(L, 0x11); lua_setfield(L, -2, "CONTROL");
    lua_pushinteger(L, 0x12); lua_setfield(L, -2, "ALT");
    lua_pushinteger(L, 0x1B); lua_setfield(L, -2, "ESCAPE");
    lua_pushinteger(L, 0x20); lua_setfield(L, -2, "SPACE");
    lua_pushinteger(L, 0x25); lua_setfield(L, -2, "LEFT");
    lua_pushinteger(L, 0x26); lua_setfield(L, -2, "UP");
    lua_pushinteger(L, 0x27); lua_setfield(L, -2, "RIGHT");
    lua_pushinteger(L, 0x28); lua_setfield(L, -2, "DOWN");
    for (char c = 'A'; c <= 'Z'; ++c) {
        char k[2] = {c, '\0'};
        lua_pushinteger(L, static_cast<int>(c));
        lua_setfield(L, -2, k);
    }
    for (int f = 1; f <= 12; ++f) {
        std::string fk = "F" + std::to_string(f);
        lua_pushinteger(L, 0x6F + f);
        lua_setfield(L, -2, fk.c_str());
    }
    lua_setfield(L, -2, "Keys");
    lua_setfield(L, -2, "input");

    // audio (2D + in-memory asset + 3D spatial + native Wwise SFX)
    lua_newtable(L);
    lua_pushcfunction(L, l_audio_play, "play");                   lua_setfield(L, -2, "play");
    lua_pushcfunction(L, l_audio_playAsset, "playAsset");         lua_setfield(L, -2, "playAsset");
    lua_pushcfunction(L, l_audio_play3D, "play3D");               lua_setfield(L, -2, "play3D");
    lua_pushcfunction(L, l_audio_stop, "stop");                   lua_setfield(L, -2, "stop");
    lua_pushcfunction(L, l_audio_setVolume, "setVolume");         lua_setfield(L, -2, "setVolume");
    lua_pushcfunction(L, l_audio_setPaused, "setPaused");         lua_setfield(L, -2, "setPaused");
    lua_pushcfunction(L, l_audio_isPlaying, "isPlaying");         lua_setfield(L, -2, "isPlaying");
    lua_pushcfunction(L, l_audio_getPositionMs, "getPositionMs"); lua_setfield(L, -2, "getPositionMs");
    lua_pushcfunction(L, l_audio_getDurationMs, "getDurationMs"); lua_setfield(L, -2, "getDurationMs");
    lua_pushcfunction(L, l_audio_fade, "fade");                   lua_setfield(L, -2, "fade");
    lua_pushcfunction(L, l_audio_analyzeAsset, "analyzeAsset");   lua_setfield(L, -2, "analyzeAsset");
    lua_pushcfunction(L, l_audio_getWwiseRTPC, "getWwiseRTPC");   lua_setfield(L, -2, "getWwiseRTPC");
    lua_pushcfunction(L, l_audio_getWwiseState, "getWwiseState"); lua_setfield(L, -2, "getWwiseState");
    lua_pushcfunction(L, l_audio_seekMs, "seekMs");               lua_setfield(L, -2, "seekMs");
    lua_pushcfunction(L, l_audio_setPosition3D, "setPosition3D"); lua_setfield(L, -2, "setPosition3D");
    lua_pushcfunction(L, l_audio_setListener3D, "setListener3D");       lua_setfield(L, -2, "setListener3D");
    lua_pushcfunction(L, l_audio_playNativeSFX, "playNativeSFX");       lua_setfield(L, -2, "playNativeSFX");
    lua_pushcfunction(L, l_audio_muteVanillaMusic, "muteVanillaMusic"); lua_setfield(L, -2, "muteVanillaMusic");
    lua_pushcfunction(L, l_audio_setMuffle, "setMuffle");             lua_setfield(L, -2, "setMuffle");
    lua_pushcfunction(L, l_audio_getMusicVolume, "getMusicVolume");   lua_setfield(L, -2, "getMusicVolume");
    lua_pushcfunction(L, l_audio_getAudioSettings, "getAudioSettings"); lua_setfield(L, -2, "getAudioSettings");
    lua_setfield(L, -2, "audio");

    // game
    lua_newtable(L);
    lua_pushcfunction(L, l_game_getPlayer, "getPlayer");             lua_setfield(L, -2, "getPlayer");
    lua_pushcfunction(L, l_game_getTelemetry, "getTelemetry");       lua_setfield(L, -2, "getTelemetry");
    lua_pushcfunction(L, l_game_getDiagnostics, "getDiagnostics");   lua_setfield(L, -2, "getDiagnostics");
    lua_pushcfunction(L, l_game_getFrontendState, "getFrontendState"); lua_setfield(L, -2, "getFrontendState");
    lua_pushcfunction(L, l_game_getActivePage, "getActivePage");     lua_setfield(L, -2, "getActivePage");
    lua_pushcfunction(L, l_game_isNearSettlement, "isNearSettlement"); lua_setfield(L, -2, "isNearSettlement");
    lua_pushcfunction(L, l_game_awardUnits, "awardUnits");           lua_setfield(L, -2, "awardUnits");
    lua_pushcfunction(L, l_game_awardNanites, "awardNanites");       lua_setfield(L, -2, "awardNanites");
    lua_setfield(L, -2, "game");

    // shaders (Vulkan SPIR-V overrides + live uniform bank)
    lua_newtable(L);
    lua_pushcfunction(L, l_shaders_installHook, "installHook");           lua_setfield(L, -2, "installHook");
    lua_pushcfunction(L, l_shaders_uninstallHook, "uninstallHook");       lua_setfield(L, -2, "uninstallHook");
    lua_pushcfunction(L, l_shaders_registerOverride, "registerOverride"); lua_setfield(L, -2, "registerOverride");
    lua_pushcfunction(L, l_shaders_removeOverride, "removeOverride");     lua_setfield(L, -2, "removeOverride");
    lua_pushcfunction(L, l_shaders_clearOverrides, "clearOverrides");     lua_setfield(L, -2, "clearOverrides");
    lua_pushcfunction(L, l_shaders_setUniform, "setUniform");             lua_setfield(L, -2, "setUniform");
    lua_pushcfunction(L, l_shaders_getUniform, "getUniform");             lua_setfield(L, -2, "getUniform");
    lua_pushcfunction(L, l_shaders_clearUniforms, "clearUniforms");       lua_setfield(L, -2, "clearUniforms");
    lua_setfield(L, -2, "shaders");

    // assets (sandboxed in-memory reader for closed .orionmod)
    lua_newtable(L);
    lua_pushcfunction(L, l_assets_exists, "exists");       lua_setfield(L, -2, "exists");
    lua_pushcfunction(L, l_assets_readBytes, "readBytes"); lua_setfield(L, -2, "readBytes");
    lua_pushcfunction(L, l_assets_list, "list");           lua_setfield(L, -2, "list");
    lua_setfield(L, -2, "assets");

    // world
    lua_newtable(L);
    lua_pushcfunction(L, l_world_get, "get"); lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_world_registerInteractToken, "registerInteractToken");
    lua_setfield(L, -2, "registerInteractToken");
    lua_setfield(L, -2, "world");

    // player
    lua_newtable(L);
    lua_pushcfunction(L, l_player_get, "get");                         lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_player_get, "getSnapshot");                 lua_setfield(L, -2, "getSnapshot");
    lua_pushcfunction(L, l_player_getCombat, "getCombat");             lua_setfield(L, -2, "getCombat");
    lua_pushcfunction(L, l_game_awardUnits, "awardUnits");             lua_setfield(L, -2, "awardUnits");
    lua_pushcfunction(L, l_game_awardNanites, "awardNanites");         lua_setfield(L, -2, "awardNanites");
    lua_pushcfunction(L, l_player_setHealth, "setHealth");             lua_setfield(L, -2, "setHealth");
    lua_pushcfunction(L, l_player_setShield, "setShield");             lua_setfield(L, -2, "setShield");
    lua_pushcfunction(L, l_player_setQuicksilver, "setQuicksilver");   lua_setfield(L, -2, "setQuicksilver");
    lua_pushcfunction(L, l_player_getSpeed, "getSpeed");               lua_setfield(L, -2, "getSpeed");
    lua_pushcfunction(L, l_player_setSpeed, "setSpeed");               lua_setfield(L, -2, "setSpeed");
    lua_pushcfunction(L, l_player_resetSpeed, "resetSpeed");           lua_setfield(L, -2, "resetSpeed");
    lua_setfield(L, -2, "player");

    // environment (read + Phase 3 live weather & time control)
    lua_newtable(L);
    lua_pushcfunction(L, l_game_getTelemetry, "get");        lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_env_getBiome, "getBiome");        lua_setfield(L, -2, "getBiome");
    lua_pushcfunction(L, l_env_setTimeOfDay, "setTimeOfDay"); lua_setfield(L, -2, "setTimeOfDay");
    lua_pushcfunction(L, l_env_getTimeOfDay, "getTimeOfDay"); lua_setfield(L, -2, "getTimeOfDay");
    lua_pushcfunction(L, l_env_freezeTime, "freezeTime");    lua_setfield(L, -2, "freezeTime");
    lua_pushcfunction(L, l_env_setStorm, "setStorm");        lua_setfield(L, -2, "setStorm");
    lua_pushcfunction(L, l_env_setGravity, "setGravity");    lua_setfield(L, -2, "setGravity");
    lua_pushcfunction(L, l_env_setFog, "setFog");            lua_setfield(L, -2, "setFog");
    lua_setfield(L, -2, "environment");

    // camera (Phase 1)
    lua_newtable(L);
    lua_pushcfunction(L, l_camera_get, "get");                     lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_camera_worldToScreen, "worldToScreen"); lua_setfield(L, -2, "worldToScreen");
    lua_setfield(L, -2, "camera");

    // transform (Phase 1)
    lua_newtable(L);
    lua_pushcfunction(L, l_transform_getPlayer, "getPlayer");       lua_setfield(L, -2, "getPlayer");
    lua_pushcfunction(L, l_transform_teleport, "teleport");         lua_setfield(L, -2, "teleport");
    lua_pushcfunction(L, l_transform_applyImpulse, "applyImpulse"); lua_setfield(L, -2, "applyImpulse");
    lua_setfield(L, -2, "transform");

    // notifications & 3D waypoints (Phase 1)
    lua_newtable(L);
    lua_pushcfunction(L, l_notif_show, "show");                     lua_setfield(L, -2, "show");
    lua_pushcfunction(L, l_notif_addWaypoint, "addWaypoint");       lua_setfield(L, -2, "addWaypoint");
    lua_pushcfunction(L, l_notif_removeWaypoint, "removeWaypoint"); lua_setfield(L, -2, "removeWaypoint");
    lua_pushcfunction(L, l_notif_clearWaypoints, "clearWaypoints"); lua_setfield(L, -2, "clearWaypoints");
    lua_setfield(L, -2, "notifications");

    // inventory (Phase 2)
    lua_newtable(L);
    lua_pushcfunction(L, l_inv_getSlots, "getSlots");         lua_setfield(L, -2, "getSlots");
    lua_pushcfunction(L, l_inv_addItem, "addItem");           lua_setfield(L, -2, "addItem");
    lua_pushcfunction(L, l_inv_removeItem, "removeItem");     lua_setfield(L, -2, "removeItem");
    lua_pushcfunction(L, l_inv_hasItem, "hasItem");           lua_setfield(L, -2, "hasItem");
    lua_pushcfunction(L, l_inv_unlockRecipe, "unlockRecipe"); lua_setfield(L, -2, "unlockRecipe");
    lua_pushcfunction(L, l_inv_hasRecipe, "hasRecipe");       lua_setfield(L, -2, "hasRecipe");
    lua_pushcfunction(L, l_inv_repairTech, "repairTech");     lua_setfield(L, -2, "repairTech");
    lua_setfield(L, -2, "inventory");

    // ship (Phase 2)
    lua_newtable(L);
    lua_pushcfunction(L, l_ship_get, "get");         lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_ship_setFuel, "setFuel"); lua_setfield(L, -2, "setFuel");
    lua_pushcfunction(L, l_ship_summon, "summon");   lua_setfield(L, -2, "summon");
    lua_setfield(L, -2, "ship");

    // multitool (Phase 2)
    lua_newtable(L);
    lua_pushcfunction(L, l_mt_get, "get");         lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_mt_setAmmo, "setAmmo"); lua_setfield(L, -2, "setAmmo");
    lua_setfield(L, -2, "multitool");

    // save (Phase 2)
    lua_newtable(L);
    lua_pushcfunction(L, l_save_getMetadata, "getMetadata"); lua_setfield(L, -2, "getMetadata");
    lua_setfield(L, -2, "save");

    // missions (Phase 2)
    lua_newtable(L);
    lua_pushcfunction(L, l_missions_getActive, "getActive"); lua_setfield(L, -2, "getActive");
    lua_setfield(L, -2, "missions");

    // entities (Phase 3)
    lua_newtable(L);
    lua_pushcfunction(L, l_entities_list, "list");                 lua_setfield(L, -2, "list");
    lua_pushcfunction(L, l_entities_damage, "damage");             lua_setfield(L, -2, "damage");
    lua_pushcfunction(L, l_entities_spawnScene, "spawnScene");     lua_setfield(L, -2, "spawnScene");
    lua_pushcfunction(L, l_entities_despawnScene, "despawnScene"); lua_setfield(L, -2, "despawnScene");
    lua_setfield(L, -2, "entities");

    // physics (Phase 3)
    lua_newtable(L);
    lua_pushcfunction(L, l_physics_raycast, "raycast"); lua_setfield(L, -2, "raycast");
    lua_setfield(L, -2, "physics");

    // base (Phase 4)
    lua_newtable(L);
    lua_pushcfunction(L, l_base_list, "list");                   lua_setfield(L, -2, "list");
    lua_pushcfunction(L, l_base_getPowerStats, "getPowerStats"); lua_setfield(L, -2, "getPowerStats");
    lua_pushcfunction(L, l_base_placePart, "placePart");         lua_setfield(L, -2, "placePart");
    lua_pushcfunction(L, l_base_removePart, "removePart");       lua_setfield(L, -2, "removePart");
    lua_setfield(L, -2, "base");

    // render (Phase 4)
    lua_newtable(L);
    lua_pushcfunction(L, l_render_getTargetInfo, "getTargetInfo"); lua_setfield(L, -2, "getTargetInfo");
    lua_setfield(L, -2, "render");

    // universe
    lua_newtable(L);
    lua_pushcfunction(L, l_universe_get, "get");         lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_universe_get, "getSnapshot"); lua_setfield(L, -2, "getSnapshot");
    lua_setfield(L, -2, "universe");

    // actors (3D FSM engine)
    lua_newtable(L);
    lua_pushcfunction(L, l_actors_spawn, "spawn");             lua_setfield(L, -2, "spawn");
    lua_pushcfunction(L, l_actors_get, "get");                 lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_actors_list, "list");               lua_setfield(L, -2, "list");
    lua_pushcfunction(L, l_actors_despawn, "despawn");         lua_setfield(L, -2, "despawn");
    lua_pushcfunction(L, l_actors_setPosition, "setPosition"); lua_setfield(L, -2, "setPosition");
    lua_pushcfunction(L, l_actors_setMode, "setMode");         lua_setfield(L, -2, "setMode");
    lua_pushcfunction(L, l_actors_damage, "damage");           lua_setfield(L, -2, "damage");
    lua_pushcfunction(L, l_actors_heal, "heal");               lua_setfield(L, -2, "heal");
    lua_pushcfunction(L, l_actors_feed, "feed");               lua_setfield(L, -2, "feed");
    lua_pushcfunction(L, l_actors_findNearest, "findNearest"); lua_setfield(L, -2, "findNearest");
    lua_setfield(L, -2, "actors");

    // globals (real NMS RAM sync + transactional batch + auto-rollback)
    lua_newtable(L);
    lua_pushcfunction(L, l_globals_get, "get");                     lua_setfield(L, -2, "get");
    lua_pushcfunction(L, l_globals_set, "set");                     lua_setfield(L, -2, "set");
    lua_pushcfunction(L, l_globals_restore, "restore");             lua_setfield(L, -2, "restore");
    lua_pushcfunction(L, l_globals_restoreAll, "restoreAll");       lua_setfield(L, -2, "restoreAll");
    lua_pushcfunction(L, l_globals_applyPreset, "applyPreset");     lua_setfield(L, -2, "applyPreset");
    lua_pushcfunction(L, l_globals_listPresets, "listPresets");     lua_setfield(L, -2, "listPresets");
    lua_pushcfunction(L, l_globals_search, "search");               lua_setfield(L, -2, "search");
    lua_pushcfunction(L, l_globals_diff, "diff");                   lua_setfield(L, -2, "diff");
    lua_pushcfunction(L, l_globals_available, "available");         lua_setfield(L, -2, "available");
    lua_pushcfunction(L, l_globals_fields, "fields");               lua_setfield(L, -2, "fields");
    lua_pushcfunction(L, l_globals_beginBatch, "beginBatch");       lua_setfield(L, -2, "beginBatch");
    lua_pushcfunction(L, l_globals_commitBatch, "commitBatch");     lua_setfield(L, -2, "commitBatch");
    lua_pushcfunction(L, l_globals_rollbackBatch, "rollbackBatch"); lua_setfield(L, -2, "rollbackBatch");
    lua_setfield(L, -2, "globals");

    // domains (curated recipes across all 30+ NMS domains)
    lua_newtable(L);
    lua_pushcfunction(L, l_domains_list, "list");       lua_setfield(L, -2, "list");
    lua_pushcfunction(L, l_domains_recipe, "recipe");   lua_setfield(L, -2, "recipe");
    lua_setfield(L, -2, "domains");

    // rtti (Layer 4 RTTI & VTable Explorer)
    lua_newtable(L);
    lua_pushcfunction(L, l_rtti_summary, "summary");           lua_setfield(L, -2, "summary");
    lua_pushcfunction(L, l_rtti_classes, "classes");           lua_setfield(L, -2, "classes");
    lua_pushcfunction(L, l_rtti_methods, "methods");           lua_setfield(L, -2, "methods");
    lua_pushcfunction(L, l_rtti_search, "search");             lua_setfield(L, -2, "search");
    lua_pushcfunction(L, l_rtti_getVTableRva, "getVTableRva"); lua_setfield(L, -2, "getVTableRva");
    lua_pushcfunction(L, l_rtti_getMethodRva, "getMethodRva"); lua_setfield(L, -2, "getMethodRva");
    lua_pushcfunction(L, l_rtti_invokeVTable, "invokeVTable"); lua_setfield(L, -2, "invokeVTable");
    lua_pushcfunction(L, l_rtti_hookVTable, "hookVTable");     lua_setfield(L, -2, "hookVTable");
    lua_pushcfunction(L, l_rtti_intercept, "intercept");       lua_setfield(L, -2, "intercept");
    lua_pushcfunction(L, l_rtti_unintercept, "unintercept");   lua_setfield(L, -2, "unintercept");
    lua_setfield(L, -2, "rtti");

    // prober (Stage 4 Active Gameplay Slot Prober)
    lua_newtable(L);
    lua_pushcfunction(L, l_prober_attach, "attach");       lua_setfield(L, -2, "attach");
    lua_pushcfunction(L, l_prober_setTag, "setTag");       lua_setfield(L, -2, "setTag");
    lua_pushcfunction(L, l_prober_ingest, "ingest");       lua_setfield(L, -2, "ingest");
    lua_pushcfunction(L, l_prober_confirmed, "confirmed"); lua_setfield(L, -2, "confirmed");
    lua_pushcfunction(L, l_prober_detachOwn, "detachOwn"); lua_setfield(L, -2, "detachOwn");
    lua_pushcfunction(L, l_prober_detachAll, "detachAll"); lua_setfield(L, -2, "detachAll");
    lua_setfield(L, -2, "prober");

    // delta (Runtime cTkDynamicArray Patching)
    lua_newtable(L);
    lua_pushcfunction(L, l_delta_appendLiveArray, "appendLiveArray");     lua_setfield(L, -2, "appendLiveArray");
    lua_pushcfunction(L, l_delta_restoreLiveArrays, "restoreLiveArrays"); lua_setfield(L, -2, "restoreLiveArrays");
    lua_setfield(L, -2, "delta");

    // math (fast native 3D math, aiming & easing)
    lua_newtable(L);
    lua_pushcfunction(L, l_math_distance, "distance");     lua_setfield(L, -2, "distance");
    lua_pushcfunction(L, l_math_lerp, "lerp");             lua_setfield(L, -2, "lerp");
    lua_pushcfunction(L, l_math_clamp, "clamp");           lua_setfield(L, -2, "clamp");
    lua_pushcfunction(L, l_math_smoothstep, "smoothstep"); lua_setfield(L, -2, "smoothstep");
    lua_pushcfunction(L, l_math_computeAim, "computeAim"); lua_setfield(L, -2, "computeAim");
    lua_setfield(L, -2, "math");

    // inspect (runtime API discovery, selftest, compatibility & live console)
    lua_newtable(L);
    lua_pushcfunction(L, l_inspect_namespaces, "namespaces");           lua_setfield(L, -2, "namespaces");
    lua_pushcfunction(L, l_inspect_capabilities, "capabilities");       lua_setfield(L, -2, "capabilities");
    lua_pushcfunction(L, l_inspect_search, "search");                   lua_setfield(L, -2, "search");
    lua_pushcfunction(L, l_inspect_eventQueueStats, "eventQueueStats"); lua_setfield(L, -2, "eventQueueStats");
    lua_pushcfunction(L, l_inspect_overlayStats, "overlayStats");       lua_setfield(L, -2, "overlayStats");
    lua_pushcfunction(L, l_inspect_compatibility, "compatibility");     lua_setfield(L, -2, "compatibility");
    lua_pushcfunction(L, l_inspect_selftest, "selftest");               lua_setfield(L, -2, "selftest");
    lua_pushcfunction(L, l_inspect_execCommand, "execCommand");         lua_setfield(L, -2, "execCommand");
    lua_setfield(L, -2, "inspect");

    // events
    lua_newtable(L);
    lua_pushcfunction(L, l_events_on, "on");           lua_setfield(L, -2, "on");
    lua_pushcfunction(L, l_events_once, "once");       lua_setfield(L, -2, "once");
    lua_pushcfunction(L, l_events_off, "off");         lua_setfield(L, -2, "off");
    lua_pushcfunction(L, l_events_emit, "emit");       lua_setfield(L, -2, "emit");
    lua_pushcfunction(L, l_events_history, "history"); lua_setfield(L, -2, "history");
    lua_setfield(L, -2, "events");

    // services (cross-mod sandboxed RPC)
    lua_newtable(L);
    lua_pushcfunction(L, l_services_register, "register"); lua_setfield(L, -2, "register");
    lua_pushcfunction(L, l_services_has, "has");           lua_setfield(L, -2, "has");
    lua_pushcfunction(L, l_services_call, "call");         lua_setfield(L, -2, "call");
    lua_setfield(L, -2, "services");

    // scheduler
    lua_newtable(L);
    lua_pushcfunction(L, l_sched_onFrame, "onFrame"); lua_setfield(L, -2, "onFrame");
    lua_pushcfunction(L, l_sched_every, "every");     lua_setfield(L, -2, "every");
    lua_pushcfunction(L, l_sched_after, "after");     lua_setfield(L, -2, "after");
    lua_pushcfunction(L, l_sched_spawn, "spawn");     lua_setfield(L, -2, "spawn");
    lua_pushcfunction(L, l_sched_yield, "yield");     lua_setfield(L, -2, "yield");
    lua_pushcfunction(L, l_sched_cancel, "cancel");   lua_setfield(L, -2, "cancel");
    lua_setfield(L, -2, "scheduler");

    // storage
    lua_newtable(L);
    lua_pushcfunction(L, l_storage_load, "load"); lua_setfield(L, -2, "load");
    lua_pushcfunction(L, l_storage_save, "save"); lua_setfield(L, -2, "save");
    lua_setfield(L, -2, "storage");

    // runtime
    lua_newtable(L);
    lua_pushcfunction(L, l_runtime_log, "log");                             lua_setfield(L, -2, "log");
    lua_pushcfunction(L, l_runtime_info, "info");                           lua_setfield(L, -2, "info");
    lua_pushcfunction(L, l_runtime_getDomainHealth, "getDomainHealth");     lua_setfield(L, -2, "getDomainHealth");
    lua_pushcfunction(L, l_runtime_getNativeTickCount, "getNativeTickCount"); lua_setfield(L, -2, "getNativeTickCount");
    lua_pushcfunction(L, l_runtime_getModStats, "getModStats");             lua_setfield(L, -2, "getModStats");
    lua_setfield(L, -2, "runtime");

    // unsafe (exposed only if explicitly requested & approved per capability)
    if (mod->allow_unsafe_memory || mod->allow_unsafe_hooks) {
        lua_newtable(L);
        if (mod->allow_unsafe_memory) {
            lua_pushcfunction(L, l_unsafe_getModuleBase, "getModuleBase");             lua_setfield(L, -2, "getModuleBase");
            lua_pushcfunction(L, l_unsafe_findAOB, "findAOB");                         lua_setfield(L, -2, "findAOB");
            lua_pushcfunction(L, l_unsafe_resolvePointerChain, "resolvePointerChain"); lua_setfield(L, -2, "resolvePointerChain");
            lua_pushcfunction(L, l_unsafe_safeReadU64, "safeReadU64");                 lua_setfield(L, -2, "safeReadU64");
            lua_pushcfunction(L, l_unsafe_safeReadInt32, "safeReadInt32");             lua_setfield(L, -2, "safeReadInt32");
            lua_pushcfunction(L, l_unsafe_safeReadFloat, "safeReadFloat");             lua_setfield(L, -2, "safeReadFloat");
            lua_pushcfunction(L, l_unsafe_safeReadBytes, "safeReadBytes");             lua_setfield(L, -2, "safeReadBytes");
            lua_pushcfunction(L, l_unsafe_safeWriteBytes, "safeWriteBytes");           lua_setfield(L, -2, "safeWriteBytes");
            lua_pushcfunction(L, l_unsafe_invokeNative, "invokeNative");               lua_setfield(L, -2, "invokeNative");
        }
        if (mod->allow_unsafe_hooks) {
            lua_pushcfunction(L, l_unsafe_installDynamicHook, "installDynamicHook");           lua_setfield(L, -2, "installDynamicHook");
            lua_pushcfunction(L, l_unsafe_removeDynamicHook, "removeDynamicHook");             lua_setfield(L, -2, "removeDynamicHook");
            lua_pushcfunction(L, l_unsafe_setDynamicHookVTableGuard, "setDynamicHookVTableGuard"); lua_setfield(L, -2, "setDynamicHookVTableGuard");
            lua_pushinteger(L, 0); lua_setfield(L, -2, "HOOK_OBSERVER");
            lua_pushinteger(L, 1); lua_setfield(L, -2, "HOOK_CANCEL_RETURN_CONST");
            lua_pushinteger(L, 2); lua_setfield(L, -2, "HOOK_MULTIPLY_ARG1_I32");
        }
        lua_setfield(L, -2, "unsafe");
    }

    lua_setreadonly(L, -1, 1);
}

uint64_t OrionLuauHost::RegisterIntercept(
    LuauModInstance* mod,
    const std::string& target_key,
    const std::string& class_name,
    int slot,
    int32_t priority,
    int before_ref,
    int after_ref) {
    uint64_t id = hook_chains_.Add(target_key, mod->mod_id, priority);
    mod->intercept_bindings.push_back(ModInterceptBinding{id, target_key, class_name, slot, priority, before_ref, after_ref});
    return id;
}

void OrionLuauHost::StepOnce(double dt, uint64_t frame_tick) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);

    // 1. Event-driven UI & Engine events + Derived Event System 2.0 (SEH-guarded)
    {
        struct DispatchCtx { OrionLuauHost* host; } dctx{this};
        uint32_t seh_code = 0;
        if (!orion::diagnostics::SehRunGuarded([](void* p) {
                static_cast<DispatchCtx*>(p)->host->DispatchUIAndEvents();
            }, &dctx, &seh_code)) {
            char ebuf[128];
            std::snprintf(ebuf, sizeof(ebuf), "DispatchUIAndEvents caught native SEH 0x%08X (isolated)", seh_code);
            api_->Log("ERROR", "OrionLuauHost", ebuf);
        }
    }

    // 1.5 Live Mod Inspector (JSONL console + overlay HUD + live_inspector.json)
    PollLiveInspector(frame_tick);

    // 2. Budgeted Scheduler (Gameplay -> Interval -> AsyncTask coroutines)
    scheduler_.StepFrame(dt, frame_tick, [this](ScheduledCallback& task, double deadline_sec, double fdt, uint64_t ftick) -> bool {
        auto it = mods_.find(task.mod_id);
        if (it == mods_.end()) { task.active = false; return true; }
        auto* mod = it->second.get();
        if (!mod || !mod->L) { task.active = false; return true; }
        orion::diagnostics::ScopedActiveMod active_scope(mod->mod_id.c_str());
        lua_State* L = mod->L;
        mod->deadline_sec = deadline_sec;

        struct TaskExecCtx {
            OrionLuauHost* host;
            ScheduledCallback* task;
            LuauModInstance* mod;
            lua_State* L;
            double fdt;
            uint64_t ftick;
            bool ok;
        } exec_ctx{this, &task, mod, L, fdt, ftick, true};

        uint32_t seh_code = 0;
        bool seh_ok = orion::diagnostics::SehRunGuarded([](void* raw) {
            auto* c = static_cast<TaskExecCtx*>(raw);
            if (c->task->klass == TaskClass::AsyncTask && c->task->thread) {
                int status = lua_resume(c->task->thread, c->L, 0);
                if (status == LUA_YIELD) {
                    c->ok = true;
                } else if (status == LUA_OK) {
                    c->task->active = false;
                    lua_unref(c->L, c->task->lua_ref);
                    c->task->lua_ref = LUA_NOREF;
                } else {
                    const char* err = lua_tostring(c->task->thread, -1);
                    c->host->api_->Log("ERROR", c->mod->mod_id, "Task '" + c->task->name + "' error: " + (err ? err : ""));
                    c->task->active = false;
                    lua_unref(c->L, c->task->lua_ref);
                    c->task->lua_ref = LUA_NOREF;
                    c->ok = false;
                }
            } else {
                lua_getref(c->L, c->task->lua_ref);
                int nargs = 0;
                if (c->task->klass == TaskClass::Gameplay) {
                    lua_pushnumber(c->L, c->fdt);
                    lua_pushnumber(c->L, static_cast<double>(c->ftick));
                    nargs = 2;
                }
                if (lua_pcall(c->L, nargs, 0, 0) != LUA_OK) {
                    const char* err = lua_tostring(c->L, -1);
                    c->host->api_->Log("ERROR", c->mod->mod_id, "Scheduled callback error: " + std::string(err ? err : ""));
                    lua_pop(c->L, 1);
                    c->ok = false;
                }
            }
        }, &exec_ctx, &seh_code);

        if (!seh_ok) {
            char ebuf[160];
            std::snprintf(ebuf, sizeof(ebuf), "Mod '%s' caught native SEH 0x%08X -> task suspended (game protected)", mod->mod_id.c_str(), seh_code);
            api_->Log("ERROR", mod->mod_id, ebuf);
            task.active = false;
            exec_ctx.ok = false;
        }
        mod->deadline_sec = 0.0;
        return exec_ctx.ok;
    });

    // 3. Dev-mode hot-reload polling + Live Vulkan Shader manifest polling (every 0.5s)
    double now = NowSeconds();
    if (now - last_hot_reload_poll_ >= 0.5) {
        last_hot_reload_poll_ = now;
        // Poll runtime/telemetry/live_shaders/manifest.txt for live GPU shader hot-swap
        auto smanifest = storage_root_.parent_path() / "telemetry" / "live_shaders" / "manifest.txt";
        std::error_code sec;
        if (std::filesystem::exists(smanifest, sec)) {
            auto mt = std::filesystem::last_write_time(smanifest, sec);
            if (!has_shader_manifest_time_ || mt != last_shader_manifest_time_) {
                last_shader_manifest_time_ = mt;
                has_shader_manifest_time_ = true;
                std::ifstream mf(smanifest);
                std::string line;
                int files_loaded = 0;
                int pipelines_swapped = 0;
                while (std::getline(mf, line)) {
                    auto sp = line.find(' ');
                    if (sp == std::string::npos) continue;
                    try {
                        uint64_t orig_hash = std::stoull(line.substr(0, sp), nullptr, 0);
                        std::string spv_path = line.substr(sp + 1);
                        if (!spv_path.empty() && spv_path.back() == '\r') spv_path.pop_back();
                        std::ifstream sf(spv_path, std::ios::binary | std::ios::ate);
                        if (!sf.is_open()) continue;
                        auto raw_sz = sf.tellg();
                        if (raw_sz < 0) continue;
                        size_t sz = static_cast<size_t>(raw_sz);
                        sf.seekg(0, std::ios::beg);
                        std::vector<uint8_t> bytes(sz);
                        if (sz > 0 && sf.read(reinterpret_cast<char*>(bytes.data()), sz)) {
                            int32_t swapped = api_->HotSwapShader(orig_hash, bytes.data(), static_cast<uint32_t>(sz));
                            if (swapped >= 0) {
                                ++files_loaded;
                                pipelines_swapped += swapped;
                            }
                        }
                    } catch (...) {}
                }
                if (pipelines_swapped > 0) {
                    api_->Log("INFO", "VulkanHotSwap",
                        "LIVE GPU SWAP: " + std::to_string(pipelines_swapped) + " pipeline(s) replaced from " +
                        std::to_string(files_loaded) + " shader(s)!");
                } else if (files_loaded > 0) {
                    api_->Log("WARN", "VulkanHotSwap",
                        "Loaded " + std::to_string(files_loaded) +
                        " shader(s) but 0 live GPU pipelines matched (check startup hashes or Vulkan hook).");
                }
            }
        }
        std::vector<std::string> to_reload;
        hot_reload_.Poll([&](const std::string& mid, const std::filesystem::path&) {
            to_reload.push_back(mid);
        });
        for (const auto& mid : to_reload) {
            std::string err;
            auto it = mods_.find(mid);
            if (it != mods_.end() && it->second) {
                auto src_path = it->second->package.source_path;
                LoadedPackage pkg;
                if (LoadDevModFolder(src_path, pkg, err)) {
                    const std::string new_id = pkg.manifest.id;
                    if (BootPackage(std::move(pkg), err)) {
                        auto reloaded = mods_.find(new_id);
                        if (reloaded != mods_.end() && reloaded->second) {
                            CallModLifecycle(reloaded->second.get(), "onReload", 25.0);
                        }
                    } else {
                        // Keep watching the folder so fixing the syntax error triggers another reload.
                        hot_reload_.WatchMod(mid, src_path);
                    }
                }
            }
        }
    }
}

bool OrionLuauHost::StartBackgroundLoop(const std::filesystem::path& mods_dir) {
    bool expected = false;
    if (!running_.compare_exchange_strong(expected, true)) return true;

    CheckAndAdapt(true);
    DiscoverMods(mods_dir);

    bg_thread_ = std::thread([this]() {
        double last = NowSeconds();
        uint64_t tick = 0;
        while (running_.load(std::memory_order_relaxed)) {
            double now = NowSeconds();
            double dt = now - last;
            last = now;
            StepOnce(dt, ++tick);
            std::this_thread::sleep_for(std::chrono::milliseconds(16));
        }
    });
    return true;
}

void OrionLuauHost::StopBackgroundLoop() {
    running_.store(false);
    if (bg_thread_.joinable()) {
        bg_thread_.join();
    }
}


} // namespace orion::luau
