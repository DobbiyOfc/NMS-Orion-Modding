#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/host/OrionLuauInternal.h"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <unordered_set>

#include "Luau/Compiler.h"
#include "luacodegen.h"

namespace orion::luau {
namespace internal {

// --- orion.capabilities ---
int l_cap_has(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    lua_pushboolean(L, mod->host->Api()->Capabilities().Has(name) ? 1 : 0);
    return 1;
}

int l_cap_get(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    auto st = mod->host->Api()->Capabilities().Get(name);
    lua_newtable(L);
    lua_pushboolean(L, st.available ? 1 : 0);
    lua_setfield(L, -2, "available");
    lua_pushstring(L, st.reason.c_str());
    lua_setfield(L, -2, "reason");
    return 1;
}

// --- orion.ui ---
static std::unordered_map<std::string, std::string> g_ui_layer_owners;
int l_ui_registerLayer(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    const char* mbin = luaL_checkstring(L, 2);
    bool capture = false;
    if (lua_istable(L, 3)) {
        lua_getfield(L, 3, "captureMouse");
        capture = lua_toboolean(L, -1) != 0;
        lua_pop(L, 1);
    } else if (lua_isboolean(L, 3)) {
        capture = lua_toboolean(L, 3) != 0;
    }
    auto it = g_ui_layer_owners.find(name);
    if (it != g_ui_layer_owners.end() && it->second != mod->mod_id) {
        mod->host->Api()->Log("WARN", mod->mod_id, "[COEXIST] UI layer '" + std::string(name) + "' already owned by '" + it->second + "' (also registered by '" + mod->mod_id + "').");
    }
    g_ui_layer_owners[name] = mod->mod_id;
    lua_pushboolean(L, mod->host->Api()->RegisterLayer(name, mbin, capture) ? 1 : 0);
    return 1;
}

int l_ui_setVisible(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Api()->SetLayerVisible(luaL_checkstring(L, 1), lua_toboolean(L, 2) != 0);
    return 0;
}

int l_ui_setText(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Api()->SetLayerText(luaL_checkstring(L, 1), luaL_checkstring(L, 2), luaL_checkstring(L, 3));
    return 0;
}

int l_ui_setElementVisible(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Api()->SetElementVisible(luaL_checkstring(L, 1), luaL_checkstring(L, 2), lua_toboolean(L, 3) != 0);
    return 0;
}

int l_ui_setElementPos(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Api()->SetElementPosPct(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2),
        static_cast<float>(luaL_checknumber(L, 3)), static_cast<float>(luaL_checknumber(L, 4)));
    return 0;
}

int l_ui_bindButton(lua_State* L) {
    auto* mod = GetMod(L);
    const char* layer = luaL_checkstring(L, 1);
    const char* btn_id = luaL_checkstring(L, 2);
    luaL_checktype(L, 3, LUA_TTABLE);
    luaL_checktype(L, 4, LUA_TFUNCTION);

    auto getf = [&](const char* k) -> float {
        lua_getfield(L, 3, k);
        float v = static_cast<float>(lua_tonumber(L, -1));
        lua_pop(L, 1);
        return v;
    };
    mod->host->Api()->RegisterButton(layer, btn_id, getf("x"), getf("y"), getf("w"), getf("h"));
    int ref = lua_ref(L, 4);
    mod->host->RegisterButtonBinding(mod, layer, btn_id, ref);
    return 0;
}

int l_ui_attachToPage(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Api()->AttachLayerToFrontendPage(luaL_checkstring(L, 1), luaL_checkstring(L, 2));
    return 0;
}

int l_ui_setElementWidth(lua_State* L) {
    GetMod(L)->host->Api()->SetElementWidthPct(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2), static_cast<float>(luaL_checknumber(L, 3)));
    return 0;
}

int l_ui_animateElementPos(lua_State* L) {
    GetMod(L)->host->Api()->AnimateElementPos(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2),
        static_cast<float>(luaL_checknumber(L, 3)), static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<float>(luaL_checknumber(L, 5)), static_cast<float>(luaL_checknumber(L, 6)),
        static_cast<float>(luaL_checknumber(L, 7)));
    return 0;
}

int l_ui_setActiveButtonPrefix(lua_State* L) {
    GetMod(L)->host->Api()->SetActiveButtonPrefix(luaL_checkstring(L, 1), luaL_checkstring(L, 2));
    return 0;
}

// --- orion.overlay ---
int l_ov_setVisible(lua_State* L) { GetMod(L)->host->Api()->OverlaySetVisible(lua_toboolean(L, 1) != 0); return 0; }
int l_ov_beginFrame(lua_State* L) { GetMod(L)->host->Api()->OverlayBeginFrame(); return 0; }
int l_ov_drawRect(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->OverlayDrawRect(
        static_cast<float>(luaL_checknumber(L, 1)), static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)), static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<uint32_t>(luaL_checkunsigned(L, 5)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}
int l_ov_drawText(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->OverlayDrawText(
        static_cast<float>(luaL_checknumber(L, 1)), static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<uint32_t>(luaL_checkunsigned(L, 3)), luaL_checkstring(L, 4));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}
int l_ov_endFrame(lua_State* L) {
    lua_pushunsigned(L, GetMod(L)->host->Api()->OverlayEndFrame());
    return 1;
}

// --- orion.cursor (Modular Mouse Unlock & Modal Input Capture) ---
int l_cursor_setCaptured(lua_State* L) {
    auto* mod = GetMod(L);
    bool cap = lua_toboolean(L, 1) != 0;
    mod->host->Api()->SetCursorCapture(mod->mod_id, cap);
    return 0;
}
int l_cursor_isCaptured(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->IsCursorCaptured() ? 1 : 0);
    return 1;
}
int l_cursor_getState(lua_State* L) {
    auto s = GetMod(L)->host->Api()->GetCursorState();
    lua_newtable(L);
    lua_pushboolean(L, s.valid ? 1 : 0);       lua_setfield(L, -2, "valid");
    lua_pushboolean(L, s.captured ? 1 : 0);    lua_setfield(L, -2, "captured");
    lua_pushnumber(L, s.x);                    lua_setfield(L, -2, "x");
    lua_pushnumber(L, s.y);                    lua_setfield(L, -2, "y");
    lua_pushnumber(L, s.px);                   lua_setfield(L, -2, "px");
    lua_pushnumber(L, s.py);                   lua_setfield(L, -2, "py");
    lua_pushboolean(L, s.left_down ? 1 : 0);   lua_setfield(L, -2, "leftDown");
    lua_pushboolean(L, s.right_down ? 1 : 0);  lua_setfield(L, -2, "rightDown");
    lua_pushinteger(L, s.left_clicks);         lua_setfield(L, -2, "leftClicks");
    lua_pushinteger(L, s.right_clicks);        lua_setfield(L, -2, "rightClicks");
    return 1;
}
int l_cursor_setPosition(lua_State* L) {
    float x = static_cast<float>(luaL_checknumber(L, 1));
    float y = static_cast<float>(luaL_checknumber(L, 2));
    GetMod(L)->host->Api()->SetCursorPosition(x, y);
    return 0;
}
int l_cursor_setUseOS(lua_State* L) {
    bool use_os = lua_toboolean(L, 1) != 0;
    GetMod(L)->host->Api()->SetCursorUseOS(use_os);
    return 0;
}

// --- orion.input ---
int l_input_bindHotkey(lua_State* L) {
    auto* mod = GetMod(L);
    int32_t vk = static_cast<int32_t>(luaL_checkinteger(L, 1));
    luaL_checktype(L, 2, LUA_TFUNCTION);
    mod->host->Api()->RegisterHotkey(vk);
    int ref = lua_ref(L, 2);
    mod->host->RegisterHotkeyBinding(mod, vk, ref);
    return 0;
}

// Safe relative path resolution preventing absolute path replacement and '..' traversal
inline bool ResolveSafeRelativeAssetPath(
    const std::filesystem::path& base_dir,
    const std::string& rel,
    std::filesystem::path& out_path) {
    if (rel.empty() || rel.find('\0') != std::string::npos) return false;
    if (rel.find(':') != std::string::npos) return false;
    std::filesystem::path p_rel = std::filesystem::u8path(rel);
    if (p_rel.is_absolute() || p_rel.has_root_name() || p_rel.has_root_directory()) return false;
    for (const auto& part : p_rel) {
        if (part == "..") return false;
    }
    std::error_code ec;
    auto base_canon = std::filesystem::weakly_canonical(base_dir, ec);
    if (ec) return false;
    auto target_canon = std::filesystem::weakly_canonical(base_canon / p_rel, ec);
    if (ec) return false;
    auto base_str = base_canon.lexically_normal().native();
    auto target_str = target_canon.lexically_normal().native();
    if (target_str.size() < base_str.size()) return false;
    if (target_str.compare(0, base_str.size(), base_str) != 0) return false;
    if (target_str.size() > base_str.size() &&
        target_str[base_str.size()] != L'\\' && target_str[base_str.size()] != L'/') {
        return false;
    }
    out_path = target_canon;
    return true;
}

// --- orion.audio ---
int l_audio_play(lua_State* L) {
    auto* mod = GetMod(L);
    std::string rel = luaL_checkstring(L, 1);
    std::filesystem::path safe_path;
    if (!ResolveSafeRelativeAssetPath(mod->package.source_path, rel, safe_path)) {
        luaL_error(L, "Sandbox violation: invalid audio path '%s'", rel.c_str());
    }
    float vol = static_cast<float>(luaL_optnumber(L, 2, 1.0));
    bool loop = lua_toboolean(L, 3) != 0;
    lua_pushinteger(L, mod->host->Api()->PlaySound2D(safe_path.string().c_str(), vol, loop));
    return 1;
}
template <typename TMod>
inline std::filesystem::path ResolveExternalPackageAssetsDir(const TMod* mod) {
    if (!mod) return {};
    auto parent = mod->package.source_path.parent_path();
    if (parent.empty()) return {};
    auto by_id = parent / (mod->package.manifest.id + "_assets");
    std::error_code ec;
    if (std::filesystem::exists(by_id, ec) && std::filesystem::is_directory(by_id, ec)) {
        return by_id;
    }
    return {};
}

static bool ResolveModAssetLocation(
    LuauModInstance* mod,
    const std::string& rel,
    std::filesystem::path& out_disk_path,
    const std::vector<uint8_t>*& out_mem_bytes) {
    out_disk_path.clear();
    out_mem_bytes = nullptr;
    if (mod->package.manifest.is_closed_package) {
        if (rel.find("..") != std::string::npos || rel.find(':') != std::string::npos ||
            (!rel.empty() && (rel[0] == '/' || rel[0] == '\\'))) {
            return false;
        }
        auto ext_dir = ResolveExternalPackageAssetsDir(mod);
        std::filesystem::path ext_p;
        std::error_code ec;
        if (!ext_dir.empty() && ResolveSafeRelativeAssetPath(ext_dir, rel, ext_p) &&
            std::filesystem::exists(ext_p, ec) && std::filesystem::is_regular_file(ext_p, ec)) {
            out_disk_path = std::move(ext_p);
            return true;
        }
        auto it = mod->package.assets.find(rel);
        if (it != mod->package.assets.end() && !it->second.empty()) {
            out_mem_bytes = &it->second;
            return true;
        }
        return false;
    }
    std::filesystem::path dev_p;
    if (!ResolveSafeRelativeAssetPath(mod->package.source_path / "assets", rel, dev_p)) {
        return false;
    }
    std::error_code ec;
    if (std::filesystem::exists(dev_p, ec) && std::filesystem::is_regular_file(dev_p, ec)) {
        out_disk_path = std::move(dev_p);
        return true;
    }
    return false;
}

int l_audio_playAsset(lua_State* L) {
    auto* mod = GetMod(L);
    std::string rel = luaL_checkstring(L, 1);
    float vol = static_cast<float>(luaL_optnumber(L, 2, 1.0));
    bool loop = lua_toboolean(L, 3) != 0;
    bool stream = true;
    bool bypass_muffle = false;
    if (lua_istable(L, 4)) {
        lua_getfield(L, 4, "stream");
        if (!lua_isnil(L, -1)) stream = lua_toboolean(L, -1) != 0;
        lua_pop(L, 1);
        lua_getfield(L, 4, "bypassMuffle");
        if (!lua_isnil(L, -1)) bypass_muffle = lua_toboolean(L, -1) != 0;
        lua_pop(L, 1);
    }

    if (rel.find("..") != std::string::npos || rel.find(':') != std::string::npos ||
        (!rel.empty() && (rel[0] == '/' || rel[0] == '\\'))) {
        luaL_error(L, "Sandbox violation: invalid audio asset path '%s'", rel.c_str());
    }

    std::filesystem::path p;
    const std::vector<uint8_t>* mem_bytes = nullptr;
    if (!ResolveModAssetLocation(mod, rel, p, mem_bytes)) {
        lua_pushinteger(L, 0);
        return 1;
    }
    if (mem_bytes != nullptr) {
        lua_pushinteger(L, mod->host->Api()->PlaySoundFromMemoryEx(
            mem_bytes->data(), static_cast<uint32_t>(mem_bytes->size()), vol, loop, bypass_muffle));
        return 1;
    }
    if (stream) {
        lua_pushinteger(L, mod->host->Api()->PlaySoundEx(p.u8string(), vol, loop, true, bypass_muffle));
        return 1;
    }
    std::ifstream f(p, std::ios::binary | std::ios::ate);
    if (!f.is_open()) { lua_pushinteger(L, 0); return 1; }
    const auto raw_sz = f.tellg();
    if (raw_sz < 0 || static_cast<uint64_t>(raw_sz) > 256ULL * 1024ULL * 1024ULL) {
        lua_pushinteger(L, 0);
        return 1;
    }
    size_t sz = static_cast<size_t>(raw_sz);
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> buf(sz);
    if (sz > 0) f.read(reinterpret_cast<char*>(buf.data()), sz);
    lua_pushinteger(L, mod->host->Api()->PlaySoundFromMemoryEx(
        buf.data(), static_cast<uint32_t>(buf.size()), vol, loop, bypass_muffle));
    return 1;
}
int l_audio_stop(lua_State* L) {
    GetMod(L)->host->Api()->StopSound(static_cast<int32_t>(luaL_checkinteger(L, 1)));
    return 0;
}
int l_audio_playNativeSFX(lua_State* L) {
    const char* ev = luaL_checkstring(L, 1);
    uint64_t obj = static_cast<uint64_t>(luaL_optnumber(L, 2, 0.0));
    lua_pushunsigned(L, GetMod(L)->host->Api()->PlayNativeSFX(ev, obj));
    return 1;
}
int l_audio_muteVanillaMusic(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->MuteVanillaMusic(lua_toboolean(L, 1) != 0) ? 1 : 0);
    return 1;
}
int l_audio_setMuffle(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetAudioMuffle(static_cast<float>(luaL_checknumber(L, 1))) ? 1 : 0);
    return 1;
}
int l_audio_getMusicVolume(lua_State* L) {
    lua_pushnumber(L, GetMod(L)->host->Api()->GetMusicVolume());
    return 1;
}
int l_audio_getAudioSettings(lua_State* L) {
    auto s = GetMod(L)->host->Api()->GetAudioSettings();
    lua_newtable(L);
    lua_pushboolean(L, s.valid ? 1 : 0);     lua_setfield(L, -2, "valid");
    lua_pushnumber(L, s.music_volume);       lua_setfield(L, -2, "musicVolume");
    lua_pushnumber(L, s.sfx_volume);         lua_setfield(L, -2, "sfxVolume");
    lua_pushnumber(L, s.voice_volume);       lua_setfield(L, -2, "voiceVolume");
    return 1;
}
int l_audio_getDurationMs(lua_State* L) {
    lua_pushinteger(L, GetMod(L)->host->Api()->GetSoundDurationMs(static_cast<int32_t>(luaL_checkinteger(L, 1))));
    return 1;
}
int l_audio_fade(lua_State* L) {
    int32_t id = static_cast<int32_t>(luaL_checkinteger(L, 1));
    float target = static_cast<float>(luaL_checknumber(L, 2));
    int32_t ms = static_cast<int32_t>(luaL_optinteger(L, 3, 1000));
    lua_pushboolean(L, GetMod(L)->host->Api()->FadeSound(id, target, ms) ? 1 : 0);
    return 1;
}
int l_audio_analyzeAsset(lua_State* L) {
    auto* mod = GetMod(L);
    std::string rel = luaL_checkstring(L, 1);
    if (rel.find("..") != std::string::npos || rel.find(':') != std::string::npos ||
        (!rel.empty() && (rel[0] == '/' || rel[0] == '\\'))) {
        luaL_error(L, "Sandbox violation: invalid audio asset path '%s'", rel.c_str());
    }
    std::filesystem::path p;
    const std::vector<uint8_t>* mem_bytes = nullptr;
    orion::contract::AudioAnalysisV1 a;
    if (ResolveModAssetLocation(mod, rel, p, mem_bytes)) {
        if (mem_bytes != nullptr) {
            a = mod->host->Api()->AnalyzeAudioMemory(mem_bytes->data(), static_cast<uint32_t>(mem_bytes->size()));
        } else {
            a = mod->host->Api()->AnalyzeAudioFile(p.u8string());
        }
    }
    lua_newtable(L);
    lua_pushboolean(L, a.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushinteger(L, a.duration_ms);   lua_setfield(L, -2, "durationMs");
    lua_pushnumber(L, a.rms);            lua_setfield(L, -2, "rms");
    lua_pushnumber(L, a.peak);           lua_setfield(L, -2, "peak");
    lua_pushnumber(L, a.energy);         lua_setfield(L, -2, "energy");
    return 1;
}
int l_audio_getWwiseRTPC(lua_State* L) {
    const char* name = luaL_checkstring(L, 1);
    float val = 0.0f;
    if (GetMod(L)->host->Api()->WwiseGetRTPC(name, val)) {
        lua_pushnumber(L, val);
    } else {
        lua_pushnil(L);
    }
    return 1;
}
int l_audio_getWwiseState(lua_State* L) {
    const char* group = luaL_checkstring(L, 1);
    uint32_t state_id = 0;
    if (GetMod(L)->host->Api()->WwiseGetState(group, state_id)) {
        lua_pushunsigned(L, state_id);
    } else {
        lua_pushnil(L);
    }
    return 1;
}
int l_audio_play3D(lua_State* L) {
    const char* path = luaL_checkstring(L, 1);
    float x = static_cast<float>(luaL_checknumber(L, 2));
    float y = static_cast<float>(luaL_checknumber(L, 3));
    float z = static_cast<float>(luaL_checknumber(L, 4));
    float vol = static_cast<float>(luaL_optnumber(L, 5, 1.0));
    bool loop = lua_toboolean(L, 6) != 0;
    lua_pushinteger(L, GetMod(L)->host->Api()->PlaySound3D(path, x, y, z, vol, loop));
    return 1;
}
int l_audio_setVolume(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetSoundVolume(static_cast<int32_t>(luaL_checkinteger(L, 1)), static_cast<float>(luaL_checknumber(L, 2))) ? 1 : 0);
    return 1;
}
int l_audio_setPaused(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetSoundPaused(static_cast<int32_t>(luaL_checkinteger(L, 1)), lua_toboolean(L, 2) != 0) ? 1 : 0);
    return 1;
}
int l_audio_isPlaying(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->IsSoundPlaying(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}
int l_audio_getPositionMs(lua_State* L) {
    lua_pushinteger(L, GetMod(L)->host->Api()->GetSoundPositionMs(static_cast<int32_t>(luaL_checkinteger(L, 1))));
    return 1;
}
int l_audio_seekMs(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SeekSoundMs(static_cast<int32_t>(luaL_checkinteger(L, 1)), static_cast<int32_t>(luaL_checkinteger(L, 2))) ? 1 : 0);
    return 1;
}
int l_audio_setPosition3D(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetSoundPosition3D(
        static_cast<int32_t>(luaL_checkinteger(L, 1)),
        static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4))) ? 1 : 0);
    return 1;
}
int l_audio_setListener3D(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetAudioListener3D(
        static_cast<float>(luaL_checknumber(L, 1)), static_cast<float>(luaL_checknumber(L, 2)), static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4)), static_cast<float>(luaL_checknumber(L, 5)), static_cast<float>(luaL_checknumber(L, 6))) ? 1 : 0);
    return 1;
}

// --- orion.game ---
int l_game_getPlayer(lua_State* L) {
    auto p = GetMod(L)->host->Api()->GetPlayerSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, p.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushinteger(L, p.health);        lua_setfield(L, -2, "health");
    lua_pushinteger(L, p.shield);        lua_setfield(L, -2, "shield");
    lua_pushinteger(L, p.ship_health);   lua_setfield(L, -2, "shipHealth");
    lua_pushinteger(L, p.ship_shield);   lua_setfield(L, -2, "shipShield");
    lua_pushinteger(L, p.units);         lua_setfield(L, -2, "units");
    lua_pushinteger(L, p.nanites);       lua_setfield(L, -2, "nanites");
    lua_pushinteger(L, p.quicksilver);   lua_setfield(L, -2, "quicksilver");
    return 1;
}

int l_game_getTelemetry(lua_State* L) {
    auto t = GetMod(L)->host->Api()->GetTelemetry();
    lua_newtable(L);
    lua_pushboolean(L, t.valid ? 1 : 0);        lua_setfield(L, -2, "valid");
    lua_pushinteger(L, t.location_code);        lua_setfield(L, -2, "locationCode");
    lua_pushinteger(L, t.planet_index);         lua_setfield(L, -2, "planetIndex");
    lua_pushnumber(L, t.temperature);           lua_setfield(L, -2, "temperature");
    lua_pushnumber(L, t.base_temperature);      lua_setfield(L, -2, "baseTemperature");
    lua_pushnumber(L, t.toxicity);              lua_setfield(L, -2, "toxicity");
    lua_pushnumber(L, t.radiation);             lua_setfield(L, -2, "radiation");
    lua_pushboolean(L, t.is_storm ? 1 : 0);     lua_setfield(L, -2, "isStorm");
    lua_pushstring(L, t.location_name.c_str()); lua_setfield(L, -2, "locationName");
    return 1;
}

int l_game_awardUnits(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->AwardUnits(static_cast<int32_t>(luaL_checkinteger(L, 1)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_game_awardNanites(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->AwardNanites(static_cast<int32_t>(luaL_checkinteger(L, 1)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_player_setHealth(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetPlayerHealth(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}
int l_player_setShield(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetPlayerShield(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}
int l_player_setQuicksilver(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetPlayerQuicksilver(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}

int l_player_getSpeed(lua_State* L) {
    auto* mod = GetMod(L);
    auto* api = mod->host->Api();
    auto& g = mod->host->Globals();
    double runSpd = 0.0, walkSpd = 0.0, jetMax = 0.0, jetFill = 0.0;
    bool ok = g.Get("player", "GroundRunSpeed", runSpd, api);
    ok = g.Get("player", "GroundWalkSpeed", walkSpd, api) && ok;
    g.Get("player", "JetpackMaxSpeed", jetMax, api);
    g.Get("player", "JetpackFillRate", jetFill, api);
    lua_newtable(L);
    lua_pushboolean(L, ok ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushnumber(L, runSpd);        lua_setfield(L, -2, "runSpeed");
    lua_pushnumber(L, walkSpd);       lua_setfield(L, -2, "walkSpeed");
    lua_pushnumber(L, jetMax);        lua_setfield(L, -2, "jetpackMaxSpeed");
    lua_pushnumber(L, jetFill);       lua_setfield(L, -2, "jetpackFillRate");
    return 1;
}

int l_player_setSpeed(lua_State* L) {
    auto* mod = GetMod(L);
    auto* api = mod->host->Api();
    auto& g = mod->host->Globals();
    double runSpd = luaL_checknumber(L, 1);
    if (!(runSpd > 0.0 && runSpd <= 5000.0)) {
        lua_pushboolean(L, 0);
        return 1;
    }
    double walkSpd = lua_isnumber(L, 2) ? lua_tonumber(L, 2) : (runSpd * 0.5);
    bool ok = g.Set(mod->mod_id, "player", "GroundRunSpeed", runSpd, api);
    ok = g.Set(mod->mod_id, "player", "GroundWalkSpeed", walkSpd, api) && ok;
    if (lua_isnumber(L, 3)) {
        double jetMax = lua_tonumber(L, 3);
        if (jetMax > 0.0 && jetMax <= 5000.0) {
            ok = g.Set(mod->mod_id, "player", "JetpackMaxSpeed", jetMax, api) && ok;
        }
    }
    if (lua_isnumber(L, 4)) {
        double jetFill = lua_tonumber(L, 4);
        if (jetFill > 0.0 && jetFill <= 5000.0) {
            ok = g.Set(mod->mod_id, "player", "JetpackFillRate", jetFill, api) && ok;
        }
    }
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_player_resetSpeed(lua_State* L) {
    auto* mod = GetMod(L);
    auto* api = mod->host->Api();
    auto& g = mod->host->Globals();
    bool ok = false;
    ok = g.Restore(mod->mod_id, "player", "GroundRunSpeed", api) || ok;
    ok = g.Restore(mod->mod_id, "player", "GroundWalkSpeed", api) || ok;
    ok = g.Restore(mod->mod_id, "player", "JetpackMaxSpeed", api) || ok;
    ok = g.Restore(mod->mod_id, "player", "JetpackFillRate", api) || ok;
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_game_getFrontendState(lua_State* L) {
    lua_pushinteger(L, GetMod(L)->host->Api()->GetFrontendState());
    return 1;
}

int l_game_getActivePage(lua_State* L) {
    auto page = GetMod(L)->host->Api()->GetActiveFrontendPage();
    lua_pushlstring(L, page.data(), page.size());
    return 1;
}

int l_game_getDiagnostics(lua_State* L) {
    auto d = GetMod(L)->host->Api()->GetDiagnostics();
    lua_newtable(L);
    lua_pushboolean(L, d.in_world ? 1 : 0);    lua_setfield(L, -2, "inWorld");
    lua_pushinteger(L, d.native_renders);      lua_setfield(L, -2, "nativeRenders");
    lua_pushboolean(L, d.audio_ready ? 1 : 0); lua_setfield(L, -2, "audioReady");
    lua_pushinteger(L, d.width);               lua_setfield(L, -2, "width");
    lua_pushinteger(L, d.height);              lua_setfield(L, -2, "height");
    return 1;
}

int l_game_isNearSettlement(lua_State* L) {
    float radius = static_cast<float>(luaL_optnumber(L, 1, 260.0));
    if (radius <= 1.0f) radius = 260.0f;
    lua_pushboolean(L, GetMod(L)->host->Api()->IsNearSettlement(radius) ? 1 : 0);
    return 1;
}

// --- orion.shaders ---
int l_shaders_installHook(lua_State* L) {
    lua_pushinteger(L, GetMod(L)->host->Api()->InstallVulkanShaderHook());
    return 1;
}
int l_shaders_uninstallHook(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->UninstallVulkanShaderHook() ? 1 : 0);
    return 1;
}
static uint64_t parseShaderHashArg(lua_State* L, int idx) {
    if (lua_type(L, idx) == LUA_TSTRING) {
        const char* s = lua_tostring(L, idx);
        if (s && *s) {
            try { return std::stoull(s, nullptr, 0); } catch (...) { return 0; }
        }
        return 0;
    }
    return static_cast<uint64_t>(luaL_checknumber(L, idx));
}
int l_shaders_registerOverride(lua_State* L) {
    uint64_t hash = parseShaderHashArg(L, 1);
    size_t len = 0;
    const char* bytes = luaL_checklstring(L, 2, &len);
    bool ok = GetMod(L)->host->Api()->RegisterShaderOverride(hash, reinterpret_cast<const uint8_t*>(bytes), static_cast<uint32_t>(len));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}
int l_shaders_removeOverride(lua_State* L) {
    uint64_t hash = parseShaderHashArg(L, 1);
    lua_pushboolean(L, GetMod(L)->host->Api()->RemoveShaderOverride(hash) ? 1 : 0);
    return 1;
}
int l_shaders_clearOverrides(lua_State* L) {
    GetMod(L)->host->Api()->ClearShaderOverrides();
    return 0;
}

int l_shaders_setUniform(lua_State* L) {
    const char* name = luaL_checkstring(L, 1);
    float x = static_cast<float>(luaL_checknumber(L, 2));
    float y = static_cast<float>(luaL_optnumber(L, 3, 0.0));
    float z = static_cast<float>(luaL_optnumber(L, 4, 0.0));
    float w = static_cast<float>(luaL_optnumber(L, 5, 0.0));
    lua_pushboolean(L, GetMod(L)->host->Api()->SetShaderUniform(name, x, y, z, w) ? 1 : 0);
    return 1;
}

int l_shaders_getUniform(lua_State* L) {
    const char* name = luaL_checkstring(L, 1);
    float x = 0, y = 0, z = 0, w = 0;
    if (!GetMod(L)->host->Api()->GetShaderUniform(name, x, y, z, w)) {
        lua_pushnil(L);
        return 1;
    }
    lua_newtable(L);
    lua_pushnumber(L, x); lua_setfield(L, -2, "x");
    lua_pushnumber(L, y); lua_setfield(L, -2, "y");
    lua_pushnumber(L, z); lua_setfield(L, -2, "z");
    lua_pushnumber(L, w); lua_setfield(L, -2, "w");
    return 1;
}

int l_shaders_clearUniforms(lua_State* L) {
    GetMod(L)->host->Api()->ClearShaderUniforms();
    return 0;
}

// --- Phase 1: Extended Input + Gamepad ---
int l_input_isKeyDown(lua_State* L) {
    int32_t vk = static_cast<int32_t>(luaL_checkinteger(L, 1));
    lua_pushboolean(L, GetMod(L)->host->Api()->IsKeyDown(vk) ? 1 : 0);
    return 1;
}

int l_input_isComboDown(lua_State* L) {
    luaL_checktype(L, 1, LUA_TTABLE);
    auto* api = GetMod(L)->host->Api();
    int n = lua_objlen(L, 1);
    if (n <= 0) { lua_pushboolean(L, 0); return 1; }
    for (int i = 1; i <= n; ++i) {
        lua_rawgeti(L, 1, i);
        int32_t vk = static_cast<int32_t>(lua_tointeger(L, -1));
        lua_pop(L, 1);
        if (!api->IsKeyDown(vk)) { lua_pushboolean(L, 0); return 1; }
    }
    lua_pushboolean(L, 1);
    return 1;
}

int l_input_getMouseDelta(lua_State* L) {
    float dx = 0.0f, dy = 0.0f;
    GetMod(L)->host->Api()->ConsumeMouseDelta(dx, dy);
    lua_pushnumber(L, dx);
    lua_pushnumber(L, dy);
    return 2;
}

int l_input_getScrollDelta(lua_State* L) {
    lua_pushnumber(L, GetMod(L)->host->Api()->ConsumeScrollDelta());
    return 1;
}

int l_input_getGamepad(lua_State* L) {
    int32_t idx = static_cast<int32_t>(luaL_optinteger(L, 1, 0));
    auto g = GetMod(L)->host->Api()->GetGamepadState(idx);
    lua_newtable(L);
    lua_pushboolean(L, g.connected ? 1 : 0); lua_setfield(L, -2, "connected");
    lua_pushinteger(L, static_cast<int>(g.buttons)); lua_setfield(L, -2, "buttons");
    lua_pushnumber(L, g.left_stick_x);  lua_setfield(L, -2, "leftStickX");
    lua_pushnumber(L, g.left_stick_y);  lua_setfield(L, -2, "leftStickY");
    lua_pushnumber(L, g.right_stick_x); lua_setfield(L, -2, "rightStickX");
    lua_pushnumber(L, g.right_stick_y); lua_setfield(L, -2, "rightStickY");
    lua_pushnumber(L, g.left_trigger);  lua_setfield(L, -2, "leftTrigger");
    lua_pushnumber(L, g.right_trigger); lua_setfield(L, -2, "rightTrigger");
    return 1;
}

int l_input_setActionBlocked(lua_State* L) {
    GetMod(L)->host->Api()->SetInputActionBlocked(luaL_checkstring(L, 1), lua_toboolean(L, 2) != 0);
    return 0;
}

// --- Phase 1: Camera & Transform ---
int l_camera_get(lua_State* L) {
    auto c = GetMod(L)->host->Api()->GetCameraSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, c.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushnumber(L, c.pos_x); lua_setfield(L, -2, "x");
    lua_pushnumber(L, c.pos_y); lua_setfield(L, -2, "y");
    lua_pushnumber(L, c.pos_z); lua_setfield(L, -2, "z");
    lua_pushnumber(L, c.fwd_x); lua_setfield(L, -2, "fwdX");
    lua_pushnumber(L, c.fwd_y); lua_setfield(L, -2, "fwdY");
    lua_pushnumber(L, c.fwd_z); lua_setfield(L, -2, "fwdZ");
    lua_pushnumber(L, c.fov_deg); lua_setfield(L, -2, "fov");
    lua_pushnumber(L, c.near_z);  lua_setfield(L, -2, "nearZ");
    lua_pushnumber(L, c.far_z);   lua_setfield(L, -2, "farZ");
    return 1;
}

int l_camera_worldToScreen(lua_State* L) {
    float wx = static_cast<float>(luaL_checknumber(L, 1));
    float wy = static_cast<float>(luaL_checknumber(L, 2));
    float wz = static_cast<float>(luaL_checknumber(L, 3));
    auto p = GetMod(L)->host->Api()->WorldToScreen(wx, wy, wz);
    lua_newtable(L);
    lua_pushboolean(L, p.visible ? 1 : 0); lua_setfield(L, -2, "visible");
    lua_pushnumber(L, p.x_pct); lua_setfield(L, -2, "x");
    lua_pushnumber(L, p.y_pct); lua_setfield(L, -2, "y");
    lua_pushnumber(L, p.depth); lua_setfield(L, -2, "depth");
    return 1;
}

int l_transform_getPlayer(lua_State* L) {
    auto t = GetMod(L)->host->Api()->GetPlayerTransform();
    lua_newtable(L);
    lua_pushboolean(L, t.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushnumber(L, t.x); lua_setfield(L, -2, "x");
    lua_pushnumber(L, t.y); lua_setfield(L, -2, "y");
    lua_pushnumber(L, t.z); lua_setfield(L, -2, "z");
    lua_pushnumber(L, t.fwd_x); lua_setfield(L, -2, "fwdX");
    lua_pushnumber(L, t.fwd_y); lua_setfield(L, -2, "fwdY");
    lua_pushnumber(L, t.fwd_z); lua_setfield(L, -2, "fwdZ");
    lua_pushnumber(L, t.vx); lua_setfield(L, -2, "vx");
    lua_pushnumber(L, t.vy); lua_setfield(L, -2, "vy");
    lua_pushnumber(L, t.vz); lua_setfield(L, -2, "vz");
    lua_pushnumber(L, t.speed); lua_setfield(L, -2, "speed");
    return 1;
}

int l_transform_teleport(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->TeleportPlayer(
        static_cast<float>(luaL_checknumber(L, 1)),
        static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_transform_applyImpulse(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->ApplyPlayerImpulse(
        static_cast<float>(luaL_checknumber(L, 1)),
        static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

// --- Phase 1: Notifications & Waypoints ---
int l_notif_show(lua_State* L) {
    const char* title = luaL_checkstring(L, 1);
    const char* body = luaL_optstring(L, 2, "");
    float dur = static_cast<float>(luaL_optnumber(L, 3, 4.0));
    const char* style = luaL_optstring(L, 4, "info");
    GetMod(L)->host->Api()->ShowNotification(title, body, dur, style);
    return 0;
}

int l_notif_addWaypoint(lua_State* L) {
    bool ok = GetMod(L)->host->Api()->AddWaypoint(
        luaL_checkstring(L, 1),
        luaL_checkstring(L, 2),
        static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<float>(luaL_checknumber(L, 5)),
        static_cast<uint32_t>(luaL_optnumber(L, 6, 0x00E5FFFFu)));
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_notif_removeWaypoint(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->RemoveWaypoint(luaL_checkstring(L, 1)) ? 1 : 0);
    return 1;
}

int l_notif_clearWaypoints(lua_State* L) {
    GetMod(L)->host->Api()->ClearWaypoints();
    return 0;
}

// --- Phase 2: Inventory, Ship, MultiTool, Save, Missions ---
int l_inv_getSlots(lua_State* L) {
    auto slots = GetMod(L)->host->Api()->GetInventorySlots(luaL_optstring(L, 1, "exosuit"));
    lua_newtable(L);
    int idx = 1;
    for (const auto& s : slots) {
        lua_newtable(L);
        lua_pushinteger(L, s.index); lua_setfield(L, -2, "index");
        lua_pushstring(L, s.id.c_str()); lua_setfield(L, -2, "id");
        lua_pushstring(L, s.kind.c_str()); lua_setfield(L, -2, "kind");
        lua_pushinteger(L, s.amount); lua_setfield(L, -2, "amount");
        lua_pushinteger(L, s.max_amount); lua_setfield(L, -2, "maxAmount");
        lua_pushboolean(L, s.damaged ? 1 : 0); lua_setfield(L, -2, "damaged");
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_inv_addItem(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->AddInventoryItem(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2), static_cast<int32_t>(luaL_checkinteger(L, 3))) ? 1 : 0);
    return 1;
}

int l_inv_removeItem(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->RemoveInventoryItem(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2), static_cast<int32_t>(luaL_checkinteger(L, 3))) ? 1 : 0);
    return 1;
}

int l_inv_hasItem(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->HasInventoryItem(
        luaL_checkstring(L, 1), luaL_checkstring(L, 2), static_cast<int32_t>(luaL_optinteger(L, 3, 1))) ? 1 : 0);
    return 1;
}

int l_inv_unlockRecipe(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->UnlockRecipe(luaL_checkstring(L, 1)) ? 1 : 0);
    return 1;
}

int l_inv_hasRecipe(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->HasRecipe(luaL_checkstring(L, 1)) ? 1 : 0);
    return 1;
}

int l_inv_repairTech(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->RepairTechnology(
        luaL_checkstring(L, 1), static_cast<int32_t>(luaL_checkinteger(L, 2))) ? 1 : 0);
    return 1;
}

int l_ship_get(lua_State* L) {
    auto s = GetMod(L)->host->Api()->GetShipSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, s.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushstring(L, s.name.c_str()); lua_setfield(L, -2, "name");
    lua_pushinteger(L, s.health); lua_setfield(L, -2, "health");
    lua_pushinteger(L, s.shield); lua_setfield(L, -2, "shield");
    lua_pushnumber(L, s.launch_fuel_pct); lua_setfield(L, -2, "launchFuel");
    lua_pushnumber(L, s.pulse_fuel_pct); lua_setfield(L, -2, "pulseFuel");
    lua_pushnumber(L, s.hyperdrive_fuel_pct); lua_setfield(L, -2, "hyperdriveFuel");
    lua_pushnumber(L, s.speed); lua_setfield(L, -2, "speed");
    lua_pushboolean(L, s.is_landed ? 1 : 0); lua_setfield(L, -2, "isLanded");
    lua_pushboolean(L, s.is_warping ? 1 : 0); lua_setfield(L, -2, "isWarping");
    lua_pushinteger(L, s.active_ship_index); lua_setfield(L, -2, "activeShipIndex");
    return 1;
}

int l_ship_setFuel(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetShipFuel(
        luaL_checkstring(L, 1), static_cast<float>(luaL_checknumber(L, 2))) ? 1 : 0);
    return 1;
}

int l_ship_summon(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SummonShip() ? 1 : 0);
    return 1;
}

int l_mt_get(lua_State* L) {
    auto m = GetMod(L)->host->Api()->GetMultiToolSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, m.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushstring(L, m.name.c_str()); lua_setfield(L, -2, "name");
    lua_pushstring(L, m.mode.c_str()); lua_setfield(L, -2, "mode");
    lua_pushinteger(L, m.ammo); lua_setfield(L, -2, "ammo");
    lua_pushinteger(L, m.max_ammo); lua_setfield(L, -2, "maxAmmo");
    lua_pushnumber(L, m.heat); lua_setfield(L, -2, "heat");
    lua_pushboolean(L, m.overheated ? 1 : 0); lua_setfield(L, -2, "overheated");
    lua_pushnumber(L, m.damage_potential); lua_setfield(L, -2, "damagePotential");
    lua_pushnumber(L, m.scanner_range); lua_setfield(L, -2, "scannerRange");
    return 1;
}

int l_mt_setAmmo(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetMultiToolAmmo(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}

int l_save_getMetadata(lua_State* L) {
    auto s = GetMod(L)->host->Api()->GetSaveMetadata();
    lua_newtable(L);
    lua_pushboolean(L, s.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushinteger(L, s.slot_index); lua_setfield(L, -2, "slotIndex");
    lua_pushstring(L, s.game_mode.c_str()); lua_setfield(L, -2, "gameMode");
    lua_pushnumber(L, static_cast<double>(s.play_time_sec)); lua_setfield(L, -2, "playTimeSec");
    lua_pushboolean(L, s.is_multiplayer ? 1 : 0); lua_setfield(L, -2, "isMultiplayer");
    lua_pushinteger(L, s.peer_count); lua_setfield(L, -2, "peerCount");
    return 1;
}

int l_missions_getActive(lua_State* L) {
    auto m = GetMod(L)->host->Api()->GetActiveMission();
    lua_newtable(L);
    lua_pushboolean(L, m.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushstring(L, m.mission_id.c_str()); lua_setfield(L, -2, "missionId");
    lua_pushstring(L, m.title.c_str()); lua_setfield(L, -2, "title");
    lua_pushstring(L, m.objective.c_str()); lua_setfield(L, -2, "objective");
    lua_pushinteger(L, m.progress); lua_setfield(L, -2, "progress");
    lua_pushinteger(L, m.target); lua_setfield(L, -2, "target");
    return 1;
}

// --- Phase 3: Entities, Physics Raycast, Scene Spawn, Weather R/W ---
int l_entities_list(lua_State* L) {
    const char* kind = luaL_optstring(L, 1, "");
    float max_range = static_cast<float>(luaL_optnumber(L, 2, 0.0));
    auto list = GetMod(L)->host->Api()->ListWorldEntities(kind, max_range);
    lua_newtable(L);
    int idx = 1;
    for (const auto& e : list) {
        lua_newtable(L);
        lua_pushinteger(L, e.id); lua_setfield(L, -2, "id");
        lua_pushstring(L, e.kind.c_str()); lua_setfield(L, -2, "kind");
        lua_pushstring(L, e.archetype.c_str()); lua_setfield(L, -2, "archetype");
        lua_pushstring(L, e.name.c_str()); lua_setfield(L, -2, "name");
        lua_pushnumber(L, e.x); lua_setfield(L, -2, "x");
        lua_pushnumber(L, e.y); lua_setfield(L, -2, "y");
        lua_pushnumber(L, e.z); lua_setfield(L, -2, "z");
        lua_pushnumber(L, e.hp); lua_setfield(L, -2, "hp");
        lua_pushnumber(L, e.max_hp); lua_setfield(L, -2, "maxHp");
        lua_pushnumber(L, e.distance); lua_setfield(L, -2, "distance");
        lua_pushboolean(L, e.hostile ? 1 : 0); lua_setfield(L, -2, "hostile");
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_entities_damage(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->DamageWorldEntity(
        static_cast<int32_t>(luaL_checkinteger(L, 1)),
        static_cast<float>(luaL_checknumber(L, 2))) ? 1 : 0);
    return 1;
}

int l_entities_spawnScene(lua_State* L) {
    int32_t id = GetMod(L)->host->Api()->SpawnWorldScene(
        luaL_checkstring(L, 1),
        static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<float>(luaL_optnumber(L, 5, 0.0)),
        static_cast<float>(luaL_optnumber(L, 6, 0.0)),
        static_cast<float>(luaL_optnumber(L, 7, 0.0)));
    lua_pushinteger(L, id);
    return 1;
}

int l_entities_despawnScene(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->DespawnWorldScene(static_cast<int32_t>(luaL_checkinteger(L, 1))) ? 1 : 0);
    return 1;
}

int l_physics_raycast(lua_State* L) {
    auto h = GetMod(L)->host->Api()->Raycast(
        static_cast<float>(luaL_checknumber(L, 1)),
        static_cast<float>(luaL_checknumber(L, 2)),
        static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<float>(luaL_checknumber(L, 5)),
        static_cast<float>(luaL_checknumber(L, 6)),
        static_cast<float>(luaL_optnumber(L, 7, 100.0)));
    lua_newtable(L);
    lua_pushboolean(L, h.hit ? 1 : 0); lua_setfield(L, -2, "hit");
    lua_pushnumber(L, h.x); lua_setfield(L, -2, "x");
    lua_pushnumber(L, h.y); lua_setfield(L, -2, "y");
    lua_pushnumber(L, h.z); lua_setfield(L, -2, "z");
    lua_pushnumber(L, h.nx); lua_setfield(L, -2, "nx");
    lua_pushnumber(L, h.ny); lua_setfield(L, -2, "ny");
    lua_pushnumber(L, h.nz); lua_setfield(L, -2, "nz");
    lua_pushnumber(L, h.distance); lua_setfield(L, -2, "distance");
    lua_pushinteger(L, h.entity_id); lua_setfield(L, -2, "entityId");
    lua_pushstring(L, h.surface.c_str()); lua_setfield(L, -2, "surface");
    return 1;
}

int l_env_setTimeOfDay(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetTimeOfDay(static_cast<float>(luaL_checknumber(L, 1))) ? 1 : 0);
    return 1;
}
int l_env_getTimeOfDay(lua_State* L) {
    lua_pushnumber(L, GetMod(L)->host->Api()->GetTimeOfDay());
    return 1;
}
int l_env_freezeTime(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->FreezeTimeOfDay(lua_toboolean(L, 1) != 0) ? 1 : 0);
    return 1;
}
int l_env_setStorm(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetStormState(
        lua_toboolean(L, 1) != 0, static_cast<float>(luaL_optnumber(L, 2, 1.0))) ? 1 : 0);
    return 1;
}
int l_env_setGravity(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetLocalGravity(static_cast<float>(luaL_checknumber(L, 1))) ? 1 : 0);
    return 1;
}
int l_env_setFog(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->SetFogDensity(static_cast<float>(luaL_checknumber(L, 1))) ? 1 : 0);
    return 1;
}

// --- Phase 4: Base Building & Render Targets ---
int l_base_list(lua_State* L) {
    auto list = GetMod(L)->host->Api()->ListBases();
    lua_newtable(L);
    int idx = 1;
    for (const auto& b : list) {
        lua_newtable(L);
        lua_pushstring(L, b.id.c_str()); lua_setfield(L, -2, "id");
        lua_pushstring(L, b.name.c_str()); lua_setfield(L, -2, "name");
        lua_pushnumber(L, b.x); lua_setfield(L, -2, "x");
        lua_pushnumber(L, b.y); lua_setfield(L, -2, "y");
        lua_pushnumber(L, b.z); lua_setfield(L, -2, "z");
        lua_pushinteger(L, b.part_count); lua_setfield(L, -2, "partCount");
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_base_getPowerStats(lua_State* L) {
    auto p = GetMod(L)->host->Api()->GetBasePowerStats(luaL_checkstring(L, 1));
    lua_newtable(L);
    lua_pushboolean(L, p.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushnumber(L, p.generated_kp); lua_setfield(L, -2, "generatedKp");
    lua_pushnumber(L, p.consumed_kp); lua_setfield(L, -2, "consumedKp");
    lua_pushnumber(L, p.stored_kp); lua_setfield(L, -2, "storedKp");
    lua_pushnumber(L, p.battery_capacity_kp); lua_setfield(L, -2, "batteryCapacityKp");
    lua_pushinteger(L, p.part_count); lua_setfield(L, -2, "partCount");
    return 1;
}

int l_base_placePart(lua_State* L) {
    int32_t uid = GetMod(L)->host->Api()->PlaceBasePart(
        luaL_checkstring(L, 1),
        luaL_checkstring(L, 2),
        static_cast<float>(luaL_checknumber(L, 3)),
        static_cast<float>(luaL_checknumber(L, 4)),
        static_cast<float>(luaL_checknumber(L, 5)),
        static_cast<float>(luaL_optnumber(L, 6, 0.0)));
    lua_pushinteger(L, uid);
    return 1;
}

int l_base_removePart(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Api()->RemoveBasePart(
        luaL_checkstring(L, 1), static_cast<int32_t>(luaL_checkinteger(L, 2))) ? 1 : 0);
    return 1;
}

int l_render_getTargetInfo(lua_State* L) {
    auto r = GetMod(L)->host->Api()->GetRenderTargetInfo();
    lua_newtable(L);
    lua_pushinteger(L, r.width); lua_setfield(L, -2, "width");
    lua_pushinteger(L, r.height); lua_setfield(L, -2, "height");
    lua_pushboolean(L, r.hdr_enabled ? 1 : 0); lua_setfield(L, -2, "hdrEnabled");
    lua_pushboolean(L, r.depth_available ? 1 : 0); lua_setfield(L, -2, "depthAvailable");
    lua_pushboolean(L, r.color_available ? 1 : 0); lua_setfield(L, -2, "colorAvailable");
    lua_pushinteger(L, r.active_pipelines); lua_setfield(L, -2, "activePipelines");
    lua_pushinteger(L, r.intercepted_modules); lua_setfield(L, -2, "interceptedModules");
    lua_pushinteger(L, r.uniform_count); lua_setfield(L, -2, "uniformCount");
    return 1;
}

// --- orion.assets (reads embedded .orionmod assets from memory or dev assets/ dir) ---
static std::filesystem::path ResolveDevAssetsDir(const std::filesystem::path& source_path) {
    auto a = source_path / "assets";
    std::error_code ec;
    if (std::filesystem::exists(a, ec)) return a;
    auto r = source_path / "raw";
    if (std::filesystem::exists(r, ec)) return r;
    return a;
}

int l_assets_exists(lua_State* L) {
    auto* mod = GetMod(L);
    std::string rel = luaL_checkstring(L, 1);
    if (mod->package.manifest.is_closed_package) {
        if (rel.find("..") != std::string::npos || rel.find(':') != std::string::npos ||
            (!rel.empty() && (rel[0] == '/' || rel[0] == '\\'))) {
            lua_pushboolean(L, 0);
            return 1;
        }
        bool found = mod->package.assets.count(rel) > 0;
        if (!found) {
            auto ext_dir = ResolveExternalPackageAssetsDir(mod);
            std::filesystem::path ext_p;
            std::error_code ec;
            if (!ext_dir.empty() && ResolveSafeRelativeAssetPath(ext_dir, rel, ext_p) &&
                std::filesystem::exists(ext_p, ec)) {
                found = true;
            }
        }
        lua_pushboolean(L, found ? 1 : 0);
    } else {
        std::filesystem::path p;
        if (!ResolveSafeRelativeAssetPath(ResolveDevAssetsDir(mod->package.source_path), rel, p)) {
            lua_pushboolean(L, 0);
            return 1;
        }
        lua_pushboolean(L, std::filesystem::exists(p) ? 1 : 0);
    }
    return 1;
}

int l_assets_readBytes(lua_State* L) {
    auto* mod = GetMod(L);
    std::string rel = luaL_checkstring(L, 1);
    std::filesystem::path p;
    if (mod->package.manifest.is_closed_package) {
        if (rel.find("..") != std::string::npos || rel.find(':') != std::string::npos ||
            (!rel.empty() && (rel[0] == '/' || rel[0] == '\\'))) {
            luaL_error(L, "Sandbox violation: invalid asset path '%s'", rel.c_str());
        }
        auto ext_dir = ResolveExternalPackageAssetsDir(mod);
        std::filesystem::path ext_p;
        std::error_code ec;
        if (!ext_dir.empty() && ResolveSafeRelativeAssetPath(ext_dir, rel, ext_p) &&
            std::filesystem::exists(ext_p, ec) && std::filesystem::is_regular_file(ext_p, ec)) {
            p = std::move(ext_p);
        } else {
            auto it = mod->package.assets.find(rel);
            if (it == mod->package.assets.end()) { lua_pushnil(L); return 1; }
            lua_pushlstring(L, reinterpret_cast<const char*>(it->second.data()), it->second.size());
            return 1;
        }
    } else {
        if (!ResolveSafeRelativeAssetPath(ResolveDevAssetsDir(mod->package.source_path), rel, p)) {
            luaL_error(L, "Sandbox violation: invalid asset path '%s'", rel.c_str());
        }
    }
    if (!std::filesystem::exists(p)) { lua_pushnil(L); return 1; }
    std::ifstream f(p, std::ios::binary | std::ios::ate);
    if (!f.is_open()) { lua_pushnil(L); return 1; }
    const auto raw_sz = f.tellg();
    if (raw_sz < 0 || static_cast<uint64_t>(raw_sz) > 256ULL * 1024ULL * 1024ULL) {
        lua_pushnil(L);
        return 1;
    }
    size_t sz = static_cast<size_t>(raw_sz);
    f.seekg(0, std::ios::beg);
    std::string buf(sz, '\0');
    if (sz > 0) f.read(&buf[0], sz);
    lua_pushlstring(L, buf.data(), buf.size());
    return 1;
}

int l_assets_list(lua_State* L) {
    auto* mod = GetMod(L);
    lua_newtable(L);
    int idx = 1;
    if (mod->package.manifest.is_closed_package) {
        std::unordered_set<std::string> seen;
        auto ext_dir = ResolveExternalPackageAssetsDir(mod);
        std::error_code ec;
        if (!ext_dir.empty() && std::filesystem::exists(ext_dir, ec)) {
            for (const auto& ent : std::filesystem::recursive_directory_iterator(
                     ext_dir, std::filesystem::directory_options::skip_permission_denied, ec)) {
                if (!ent.is_regular_file(ec)) continue;
                auto rel = std::filesystem::relative(ent.path(), ext_dir, ec).generic_u8string();
                if (ec || rel.empty() || !seen.insert(rel).second) continue;
                lua_pushlstring(L, rel.data(), rel.size());
                lua_rawseti(L, -2, idx++);
            }
        }
        for (const auto& [k, _] : mod->package.assets) {
            if (!seen.insert(k).second) continue;
            lua_pushlstring(L, k.data(), k.size());
            lua_rawseti(L, -2, idx++);
        }
    } else {
        auto dir = ResolveDevAssetsDir(mod->package.source_path);
        std::error_code ec;
        if (std::filesystem::exists(dir, ec)) {
            for (const auto& ent : std::filesystem::recursive_directory_iterator(
                     dir, std::filesystem::directory_options::skip_permission_denied, ec)) {
                if (!ent.is_regular_file(ec)) continue;
                auto rel = std::filesystem::relative(ent.path(), dir, ec).generic_u8string();
                if (ec || rel.empty()) continue;
                lua_pushlstring(L, rel.data(), rel.size());
                lua_rawseti(L, -2, idx++);
            }
        }
    }
    return 1;
}

// --- orion.world ---
int l_world_registerInteractToken(lua_State* L) {
    GetMod(L)->host->Api()->RegisterWorldInteractToken(luaL_checkstring(L, 1), luaL_checkstring(L, 2));
    return 0;
}

int l_world_get(lua_State* L) {
    auto* api = GetMod(L)->host->Api();
    auto p = api->GetPlayerSnapshot();
    auto u = api->GetUniverseSnapshot();
    auto t = api->GetTelemetry();
    auto b = api->GetBiomeSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, (p.valid && u.valid) ? 1 : 0); lua_setfield(L, -2, "isLoaded");
    lua_pushinteger(L, t.planet_index >= 0 ? t.planet_index : u.planet_index); lua_setfield(L, -2, "currentPlanet");
    lua_pushstring(L, u.system_id.c_str());      lua_setfield(L, -2, "currentSystem");
    lua_pushinteger(L, u.galaxy);                lua_setfield(L, -2, "currentGalaxy");
    lua_pushstring(L, u.galaxy_name.c_str());    lua_setfield(L, -2, "currentGalaxyName");
    lua_pushstring(L, u.portal_address.c_str()); lua_setfield(L, -2, "portalAddress");
    lua_pushstring(L, b.biome_name.c_str());     lua_setfield(L, -2, "biomeName");
    return 1;
}

// --- orion.player (enriched typed snapshot) ---
int l_player_get(lua_State* L) {
    auto* api = GetMod(L)->host->Api();
    auto p = api->GetPlayerSnapshot();
    auto t = api->GetTelemetry();
    int loc = t.location_code;
    lua_newtable(L);
    lua_pushboolean(L, p.valid ? 1 : 0); lua_setfield(L, -2, "valid");
    lua_pushinteger(L, p.health);        lua_setfield(L, -2, "health");
    lua_pushinteger(L, p.shield);        lua_setfield(L, -2, "shield");
    lua_pushinteger(L, p.ship_health);   lua_setfield(L, -2, "shipHealth");
    lua_pushinteger(L, p.ship_shield);   lua_setfield(L, -2, "shipShield");
    lua_pushinteger(L, p.units);         lua_setfield(L, -2, "units");
    lua_pushinteger(L, p.nanites);       lua_setfield(L, -2, "nanites");
    lua_pushinteger(L, p.quicksilver);   lua_setfield(L, -2, "quicksilver");
    lua_pushinteger(L, loc);             lua_setfield(L, -2, "locationCode");
    lua_pushstring(L, t.location_name.c_str()); lua_setfield(L, -2, "location");
    lua_pushboolean(L, (loc >= 3 && loc <= 8) ? 1 : 0);   lua_setfield(L, -2, "isOnPlanet");
    lua_pushboolean(L, (loc == 0 || loc == 1) ? 1 : 0);   lua_setfield(L, -2, "isInSpace");
    lua_pushboolean(L, (loc == 2) ? 1 : 0);               lua_setfield(L, -2, "isInSpaceStation");
    lua_pushboolean(L, (loc == 14 || loc == 15) ? 1 : 0); lua_setfield(L, -2, "isInAnomaly");
    lua_pushboolean(L, (loc >= 9 && loc <= 11) ? 1 : 0);  lua_setfield(L, -2, "isOnFreighter");
    lua_pushboolean(L, (loc == 5) ? 1 : 0);               lua_setfield(L, -2, "inExocraft");
    lua_pushboolean(L, (loc == 4) ? 1 : 0);               lua_setfield(L, -2, "inShipAtmosphere");
    const char* mv = (loc == 5) ? "EXOCRAFT" : ((loc == 0 || loc == 1 || loc == 4) ? "SHIP" : (loc == 6 ? "SWIMMING" : (loc >= 0 ? "ON_FOOT" : "UNKNOWN")));
    lua_pushstring(L, mv); lua_setfield(L, -2, "movementState");
    return 1;
}

int l_player_getCombat(lua_State* L) {
    auto c = GetMod(L)->host->Api()->GetCombatSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, c.ground_combat ? 1 : 0); lua_setfield(L, -2, "groundCombat");
    lua_pushboolean(L, c.space_combat ? 1 : 0);  lua_setfield(L, -2, "spaceCombat");
    lua_pushinteger(L, c.wanted_level);          lua_setfield(L, -2, "wantedLevel");
    lua_pushinteger(L, c.space_battle_state);    lua_setfield(L, -2, "spaceBattleState");
    lua_pushboolean(L, (c.ground_combat || c.space_combat) ? 1 : 0); lua_setfield(L, -2, "inCombat");
    return 1;
}

// --- orion.universe ---
int l_universe_get(lua_State* L) {
    auto u = GetMod(L)->host->Api()->GetUniverseSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, u.valid ? 1 : 0);         lua_setfield(L, -2, "valid");
    lua_pushinteger(L, u.galaxy);                lua_setfield(L, -2, "galaxy");
    lua_pushstring(L, u.galaxy_name.c_str());    lua_setfield(L, -2, "galaxyName");
    lua_pushinteger(L, u.voxel_x);               lua_setfield(L, -2, "voxelX");
    lua_pushinteger(L, u.voxel_y);               lua_setfield(L, -2, "voxelY");
    lua_pushinteger(L, u.voxel_z);               lua_setfield(L, -2, "voxelZ");
    lua_pushinteger(L, u.system_index);          lua_setfield(L, -2, "systemIndex");
    lua_pushinteger(L, u.planet_index);          lua_setfield(L, -2, "planetIndex");
    lua_pushstring(L, u.system_id.c_str());      lua_setfield(L, -2, "systemId");
    lua_pushstring(L, u.portal_address.c_str()); lua_setfield(L, -2, "portalAddress");
    return 1;
}

// --- orion.environment ---
int l_env_getBiome(lua_State* L) {
    auto b = GetMod(L)->host->Api()->GetBiomeSnapshot();
    lua_newtable(L);
    lua_pushboolean(L, b.valid ? 1 : 0);       lua_setfield(L, -2, "valid");
    lua_pushinteger(L, b.biome_id);            lua_setfield(L, -2, "biomeId");
    lua_pushstring(L, b.biome_name.c_str());   lua_setfield(L, -2, "biomeName");
    lua_pushinteger(L, b.sub_biome_id);        lua_setfield(L, -2, "subBiomeId");
    lua_pushboolean(L, b.is_infested ? 1 : 0); lua_setfield(L, -2, "isInfested");
    return 1;
}

// --- orion.actors (native C++ 3D Actor & FSM engine) ---
static void PushActorTable(lua_State* L, const ActorRecord& a) {
    lua_newtable(L);
    lua_pushnumber(L, static_cast<double>(a.id)); lua_setfield(L, -2, "id");
    lua_pushstring(L, a.role.c_str());            lua_setfield(L, -2, "role");
    lua_pushstring(L, a.archetype_id.c_str());    lua_setfield(L, -2, "archetype");
    lua_pushstring(L, a.name.c_str());            lua_setfield(L, -2, "name");
    lua_pushstring(L, a.mode.c_str());            lua_setfield(L, -2, "mode");
    lua_pushnumber(L, a.x);                       lua_setfield(L, -2, "x");
    lua_pushnumber(L, a.y);                       lua_setfield(L, -2, "y");
    lua_pushnumber(L, a.z);                       lua_setfield(L, -2, "z");
    lua_pushnumber(L, a.hp);                      lua_setfield(L, -2, "hp");
    lua_pushnumber(L, a.max_hp);                  lua_setfield(L, -2, "maxHp");
    lua_pushnumber(L, a.shield);                  lua_setfield(L, -2, "shield");
    lua_pushnumber(L, a.trust);                   lua_setfield(L, -2, "trust");
    lua_pushstring(L, a.mood.c_str());            lua_setfield(L, -2, "mood");
    lua_pushboolean(L, a.alive ? 1 : 0);          lua_setfield(L, -2, "alive");
}

int l_actors_spawn(lua_State* L) {
    auto* mod = GetMod(L);
    luaL_checktype(L, 1, LUA_TTABLE);
    ActorRecord rec;
    rec.owner_mod = mod->mod_id;
    auto getStr = [&](const char* k, const char* def) -> std::string {
        lua_getfield(L, 1, k);
        std::string s = lua_isstring(L, -1) ? lua_tostring(L, -1) : def;
        lua_pop(L, 1);
        return s;
    };
    auto getNum = [&](const char* k, double def) -> double {
        lua_getfield(L, 1, k);
        double v = lua_isnumber(L, -1) ? lua_tonumber(L, -1) : def;
        lua_pop(L, 1);
        return v;
    };
    rec.role = getStr("role", "droid");
    rec.archetype_id = getStr("archetype", "ORION_ACTOR");
    rec.name = getStr("name", rec.archetype_id.c_str());
    rec.mode = getStr("mode", "Follow");
    rec.x = getNum("x", 0.0); rec.y = getNum("y", 0.0); rec.z = getNum("z", 0.0);
    rec.hp = getNum("hp", 100.0); rec.max_hp = rec.hp;
    rec.shield = getNum("shield", 0.0); rec.max_shield = rec.shield;
    uint64_t id = mod->host->Actors().Spawn(rec);
    mod->host->EmitCustomEvent("ACTOR_SPAWNED", "{\"id\":" + std::to_string(id) + ",\"role\":\"" + rec.role + "\"}");
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_actors_get(lua_State* L) {
    auto* a = GetMod(L)->host->Actors().Get(static_cast<uint64_t>(luaL_checknumber(L, 1)));
    if (!a) { lua_pushnil(L); return 1; }
    PushActorTable(L, *a);
    return 1;
}

int l_actors_list(lua_State* L) {
    const char* role = luaL_optstring(L, 1, "");
    auto vec = GetMod(L)->host->Actors().List(role);
    lua_newtable(L);
    for (size_t i = 0; i < vec.size(); ++i) {
        PushActorTable(L, vec[i]);
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_actors_despawn(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Actors().Despawn(static_cast<uint64_t>(luaL_checknumber(L, 1))) ? 1 : 0);
    return 1;
}

int l_actors_setPosition(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Actors().SetPosition(
        static_cast<uint64_t>(luaL_checknumber(L, 1)),
        luaL_checknumber(L, 2), luaL_checknumber(L, 3), luaL_checknumber(L, 4)) ? 1 : 0);
    return 1;
}

int l_actors_setMode(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->Actors().SetMode(
        static_cast<uint64_t>(luaL_checknumber(L, 1)), luaL_checkstring(L, 2)) ? 1 : 0);
    return 1;
}

int l_actors_damage(lua_State* L) {
    auto* mod = GetMod(L);
    uint64_t id = static_cast<uint64_t>(luaL_checknumber(L, 1));
    bool died = false;
    double rem = mod->host->Actors().Damage(id, luaL_checknumber(L, 2), died);
    if (died) mod->host->EmitCustomEvent("ACTOR_DIED", "{\"id\":" + std::to_string(id) + "}");
    lua_pushnumber(L, rem);
    lua_pushboolean(L, died ? 1 : 0);
    return 2;
}

int l_actors_heal(lua_State* L) {
    lua_pushnumber(L, GetMod(L)->host->Actors().Heal(static_cast<uint64_t>(luaL_checknumber(L, 1)), luaL_checknumber(L, 2)));
    return 1;
}

int l_actors_feed(lua_State* L) {
    lua_pushnumber(L, GetMod(L)->host->Actors().Feed(static_cast<uint64_t>(luaL_checknumber(L, 1)), luaL_checknumber(L, 2)));
    return 1;
}

int l_actors_findNearest(lua_State* L) {
    auto res = GetMod(L)->host->Actors().FindNearest(
        luaL_checknumber(L, 1), luaL_checknumber(L, 2), luaL_checknumber(L, 3),
        luaL_checknumber(L, 4), luaL_optstring(L, 5, ""));
    if (!res.found) { lua_pushnil(L); return 1; }
    PushActorTable(L, res.actor);
    lua_pushnumber(L, res.distance);
    lua_setfield(L, -2, "distance");
    return 1;
}

// --- orion.globals (transactional live globals with auto-rollback) ---
static void SyncLiveSkyGlobal(orion::contract::IOrionApiV1* api, const std::string& domain, const std::string& field, double value) {
    if (!api) return;
    const uint64_t base = api->GetModuleBase();
    if (base == 0) return;

    if (domain == "env") {
        // cGcEnvironmentGlobals (RVA 0x53434B0): CloudProperties.AbsorptionFactor @ +96
        // Used as the live 0.0..1.0 hurricane vortex strength channel into NMS's cloud shaders!
        constexpr uint64_t kEnvGlobalsRva = 0x53434B0ULL;
        constexpr uint64_t kOffVolCloudFadeIn = 1816ULL;
        constexpr uint64_t kOffAbsorptionFactor = 96ULL;

        uint64_t envBase = base + kEnvGlobalsRva;
        float fadeIn = 0.0f;
        bool valid = api->SafeReadFloat(envBase + kOffVolCloudFadeIn, fadeIn) && (fadeIn >= 500.0f && fadeIn <= 25000.0f);
        if (!valid) {
            uint64_t ptr = 0;
            if (api->SafeReadU64(envBase, ptr) && ptr > 0x10000ULL) {
                if (api->SafeReadFloat(ptr + kOffVolCloudFadeIn, fadeIn) && (fadeIn >= 500.0f && fadeIn <= 25000.0f)) {
                    envBase = ptr;
                    valid = true;
                }
            }
        }
        if (!valid) return;
        if (field == "HurricaneStrength" || field == "AbsorptionFactor") {
            float f = static_cast<float>(value);
            api->SafeWriteBytes(envBase + kOffAbsorptionFactor, reinterpret_cast<const uint8_t*>(&f), sizeof(f));
        }
        return;
    }

    if (domain != "sky") return;
    constexpr uint64_t kSkyGlobalsRva = 0x5313E20ULL;
    constexpr uint64_t kOffRainbowDistance = 7516ULL;
    constexpr uint64_t kOffForceStormSetting = 7639ULL;
    constexpr uint64_t kOffForceStormStrength = 7244ULL;
    constexpr uint64_t kOffInFlightStormStrength = 7256ULL;
    constexpr uint64_t kOffMaxStormCloudCover = 7296ULL;

    // Support both inline global struct and pointer-to-struct layouts
    uint64_t skyBase = base + kSkyGlobalsRva;
    float rainbow = 0.0f;
    bool valid = api->SafeReadFloat(skyBase + kOffRainbowDistance, rainbow) && (rainbow >= 100.0f && rainbow <= 5000.0f);
    if (!valid) {
        uint64_t ptr = 0;
        if (api->SafeReadU64(skyBase, ptr) && ptr > 0x10000ULL) {
            if (api->SafeReadFloat(ptr + kOffRainbowDistance, rainbow) && (rainbow >= 100.0f && rainbow <= 5000.0f)) {
                skyBase = ptr;
                valid = true;
            }
        }
    }
    if (!valid) {
        api->Log("WARN", "OrionGlobals", "GcSkyGlobals signature check failed for sky." + field);
        return;
    }

    if (field == "ForceStormSetting") {
        uint8_t b = (value >= 0.5) ? 1 : 0;
        api->SafeWriteBytes(skyBase + kOffForceStormSetting, &b, 1);
    } else if (field == "ForceStormStrength") {
        float f = static_cast<float>(value);
        api->SafeWriteBytes(skyBase + kOffForceStormStrength, reinterpret_cast<const uint8_t*>(&f), sizeof(f));
    } else if (field == "InFlightStormStrength") {
        float f = static_cast<float>(value);
        api->SafeWriteBytes(skyBase + kOffInFlightStormStrength, reinterpret_cast<const uint8_t*>(&f), sizeof(f));
    } else if (field == "MaxStormCloudCover") {
        float f = static_cast<float>(value);
        api->SafeWriteBytes(skyBase + kOffMaxStormCloudCover, reinterpret_cast<const uint8_t*>(&f), sizeof(f));
    }
}

int l_globals_get(lua_State* L) {
    auto* mod = GetMod(L);
    double v = 0.0;
    if (!mod->host->Globals().Get(luaL_checkstring(L, 1), luaL_checkstring(L, 2), v, mod->host->Api())) {
        lua_pushnil(L);
        return 1;
    }
    lua_pushnumber(L, v);
    return 1;
}

int l_globals_set(lua_State* L) {
    auto* mod = GetMod(L);
    const char* domain = luaL_checkstring(L, 1);
    const char* field = luaL_checkstring(L, 2);
    double val = luaL_checknumber(L, 3);
    bool ok = mod->host->Globals().Set(mod->mod_id, domain, field, val, mod->host->Api());
    if (ok) SyncLiveSkyGlobal(mod->host->Api(), domain, field, val);
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_globals_restore(lua_State* L) {
    auto* mod = GetMod(L);
    const char* domain = luaL_checkstring(L, 1);
    const char* field = luaL_checkstring(L, 2);
    bool ok = mod->host->Globals().Restore(mod->mod_id, domain, field, mod->host->Api());
    if (ok) {
        double restored = 0.0;
        if (mod->host->Globals().Get(domain, field, restored, mod->host->Api())) {
            SyncLiveSkyGlobal(mod->host->Api(), domain, field, restored);
        }
    }
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

int l_globals_restoreAll(lua_State* L) {
    auto* mod = GetMod(L);
    lua_pushinteger(L, mod->host->Globals().RestoreAllForMod(mod->mod_id, mod->host->Api()));
    return 1;
}

int l_globals_applyPreset(lua_State* L) {
    auto* mod = GetMod(L);
    lua_pushboolean(L, mod->host->Globals().ApplyPreset(mod->mod_id, luaL_checkstring(L, 1), mod->host->Api()) ? 1 : 0);
    return 1;
}

int l_globals_listPresets(lua_State* L) {
    auto list = GetMod(L)->host->Globals().ListPresets();
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_pushstring(L, list[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_globals_search(lua_State* L) {
    const char* q = luaL_optstring(L, 1, "");
    int limit = static_cast<int>(luaL_optinteger(L, 2, 50));
    auto hits = GetMod(L)->host->Globals().Search(q, limit > 0 ? static_cast<size_t>(limit) : 50);
    lua_newtable(L);
    for (size_t i = 0; i < hits.size(); ++i) {
        lua_pushstring(L, hits[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_globals_diff(lua_State* L) {
    auto diffs = GetMod(L)->host->Globals().Diff();
    lua_newtable(L);
    for (const auto& d : diffs) {
        lua_newtable(L);
        lua_pushnumber(L, d.original_val); lua_setfield(L, -2, "original");
        lua_pushnumber(L, d.current_val);  lua_setfield(L, -2, "current");
        lua_setfield(L, -2, d.full_key.c_str());
    }
    return 1;
}

int l_globals_available(lua_State* L) {
    auto list = GetMod(L)->host->Globals().AvailableGlobals();
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_pushstring(L, list[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_globals_fields(lua_State* L) {
    auto list = GetMod(L)->host->Globals().ListFields(luaL_checkstring(L, 1));
    lua_newtable(L);
    for (size_t i = 0; i < list.size(); ++i) {
        lua_pushstring(L, list[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    return 1;
}

int l_globals_beginBatch(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Globals().BeginBatch(mod->mod_id);
    return 0;
}

int l_globals_commitBatch(lua_State* L) {
    auto* mod = GetMod(L);
    mod->host->Globals().CommitBatch(mod->mod_id);
    return 0;
}

int l_globals_rollbackBatch(lua_State* L) {
    auto* mod = GetMod(L);
    lua_pushinteger(L, mod->host->Globals().RollbackBatch(mod->mod_id, mod->host->Api()));
    return 1;
}

// --- orion.domains (Curated High-Level Domain Recipes across all NMS domains) ---
int l_domains_list(lua_State* L) {
    static const char* kDomains[] = {
        "player", "ship", "inventory", "storage", "multitool", "tech", "upgrades",
        "combat", "sentinels", "hazards", "building", "base", "wire", "power",
        "freighter", "fleet", "frigates", "squadron", "settlement", "economy",
        "trade", "blackmarket", "vehicle", "fauna", "flora", "fishing",
        "camera", "photo_mode", "hud", "audio", "multiplayer", "missions"
    };
    lua_newtable(L);
    int idx = 1;
    for (const char* d : kDomains) {
        lua_pushstring(L, d);
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_domains_recipe(lua_State* L) {
    auto* mod = GetMod(L);
    auto* api = mod->host->Api();
    auto& g = mod->host->Globals();
    std::string name = luaL_checkstring(L, 1);
    bool enabled = (lua_gettop(L) < 2) ? true : (lua_toboolean(L, 2) != 0);
    double arg = (lua_gettop(L) >= 3 && lua_isnumber(L, 3)) ? lua_tonumber(L, 3) : 0.0;
    auto setOrRestore = [&](const char* dom, const char* fld, double val) -> bool {
        return enabled ? g.Set(mod->mod_id, dom, fld, val, api)
                       : g.Restore(mod->mod_id, dom, fld, api);
    };

    bool ok = false;
    if (name == "player.heal") ok = api->SetPlayerHealth(arg > 0 ? static_cast<int32_t>(arg) : 100);
    else if (name == "player.recharge_shield") ok = api->SetPlayerShield(arg > 0 ? static_cast<int32_t>(arg) : 100);
    else if (name == "player.super_jetpack") ok = enabled ? g.ApplyPreset(mod->mod_id, "super_jetpack", api) : (g.Restore(mod->mod_id, "player", "JetpackMaxSpeed", api) || g.Restore(mod->mod_id, "player", "JetpackForce", api));
    else if (name == "player.run_speed") ok = setOrRestore("player", "GroundRunSpeed", arg > 0 ? arg : 16.0);
    else if (name == "ship.boost_mode") ok = setOrRestore("spaceship", "LandingMaxSpeed", 150.0) && setOrRestore("spaceship", "ShieldRechargeRate", 20.0);
    else if (name == "ship.hover_takeoff") ok = setOrRestore("spaceship", "HoverTakeoffHeight", arg > 0 ? arg : 60.0);
    else if (name == "multitool.instant_scan") ok = setOrRestore("gameplay", "BinocTimeBeforeScan", 0.05) && setOrRestore("gameplay", "BinocScanTime", 0.1) && setOrRestore("gameplay", "BinocCreatureScanTime", 0.1);
    else if (name == "multitool.no_tech_damage") ok = setOrRestore("gameplay", "HardModeTechDamageHighPercent", 0.0) && setOrRestore("gameplay", "HardModeTechDamageMidPercent", 0.0);
    else if (name == "combat.peaceful_sentinels") ok = setOrRestore("gameplay", "AggressiveSentinelProbability", 0.0) && setOrRestore("gameplay", "AggressiveSentinelProbabilitySurvival", 0.0);
    else if (name == "building.free_build") ok = enabled ? g.ApplyPreset(mod->mod_id, "free_build", api) : g.Restore(mod->mod_id, "building", "MinRadiusForBases", api);
    else if (name == "inventory.allow_sorting") ok = setOrRestore("ui", "AllowInventorySorting", 1.0);
    else if (name == "camera.fov") ok = setOrRestore("camera", "FirstPersonFoV", arg > 0 ? arg : 95.0);
    lua_pushboolean(L, ok ? 1 : 0);
    return 1;
}

// --- orion.math (fast native 3D math, aiming & easing) ---
int l_math_distance(lua_State* L) {
    double dx = luaL_checknumber(L, 4) - luaL_checknumber(L, 1);
    double dy = luaL_checknumber(L, 5) - luaL_checknumber(L, 2);
    double dz = luaL_checknumber(L, 6) - luaL_checknumber(L, 3);
    lua_pushnumber(L, std::sqrt(dx * dx + dy * dy + dz * dz));
    return 1;
}
int l_math_lerp(lua_State* L) {
    double a = luaL_checknumber(L, 1), b = luaL_checknumber(L, 2), t = luaL_checknumber(L, 3);
    lua_pushnumber(L, a + (b - a) * t);
    return 1;
}
int l_math_clamp(lua_State* L) {
    double v = luaL_checknumber(L, 1), lo = luaL_checknumber(L, 2), hi = luaL_checknumber(L, 3);
    lua_pushnumber(L, v < lo ? lo : (v > hi ? hi : v));
    return 1;
}
int l_math_smoothstep(lua_State* L) {
    double e0 = luaL_checknumber(L, 1), e1 = luaL_checknumber(L, 2), x = luaL_checknumber(L, 3);
    double t = (e1 != e0) ? ((x - e0) / (e1 - e0)) : 0.0;
    if (t < 0.0) t = 0.0; else if (t > 1.0) t = 1.0;
    lua_pushnumber(L, t * t * (3.0 - 2.0 * t));
    return 1;
}
int l_math_computeAim(lua_State* L) {
    double dx = luaL_checknumber(L, 4) - luaL_checknumber(L, 1);
    double dy = luaL_checknumber(L, 5) - luaL_checknumber(L, 2);
    double dz = luaL_checknumber(L, 6) - luaL_checknumber(L, 3);
    double dist = std::sqrt(dx * dx + dy * dy + dz * dz);
    double horiz = (std::max)(std::sqrt(dx * dx + dz * dz), 1e-4);
    constexpr double kRadToDeg = 57.29577951308232;
    lua_newtable(L);
    lua_pushnumber(L, std::atan2(dx, dz) * kRadToDeg);    lua_setfield(L, -2, "yaw");
    lua_pushnumber(L, std::atan2(dy, horiz) * kRadToDeg); lua_setfield(L, -2, "pitch");
    lua_pushnumber(L, dist);                              lua_setfield(L, -2, "distance");
    return 1;
}

// --- orion.inspect (live API discovery, diagnostics & console) ---
int l_inspect_namespaces(lua_State* L) {
    static const char* kNS[] = {
        "capabilities", "ui", "overlay", "cursor", "input", "audio", "game", "player",
        "environment", "universe", "world", "actors", "globals", "domains",
        "rtti", "prober", "delta", "math", "shaders", "assets", "events",
        "services", "scheduler", "storage", "runtime", "inspect",
        "camera", "transform", "notifications", "inventory", "ship", "multitool",
        "save", "missions", "entities", "physics", "base", "render"
    };
    lua_newtable(L);
    int idx = 1;
    for (const char* n : kNS) {
        lua_pushstring(L, n);
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_inspect_capabilities(lua_State* L) {
    auto snap = GetMod(L)->host->Api()->Capabilities().Snapshot();
    lua_newtable(L);
    for (const auto& [k, st] : snap) {
        lua_newtable(L);
        lua_pushboolean(L, st.available ? 1 : 0); lua_setfield(L, -2, "available");
        lua_pushstring(L, st.reason.c_str());     lua_setfield(L, -2, "reason");
        lua_setfield(L, -2, k.c_str());
    }
    return 1;
}

int l_inspect_search(lua_State* L) {
    auto* host = GetMod(L)->host;
    const char* q = luaL_optstring(L, 1, "");
    int lim = static_cast<int>(luaL_optinteger(L, 2, 25));
    size_t ulim = lim > 0 ? static_cast<size_t>(lim) : 25;
    lua_newtable(L);

    auto ghits = host->Globals().Search(q, ulim);
    lua_newtable(L);
    for (size_t i = 0; i < ghits.size(); ++i) {
        lua_pushstring(L, ghits[i].c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    lua_setfield(L, -2, "globals");

    auto rhits = host->Rtti().Search(q, ulim);
    lua_newtable(L);
    for (size_t i = 0; i < rhits.size(); ++i) {
        lua_pushstring(L, rhits[i].class_name.c_str());
        lua_rawseti(L, -2, static_cast<int>(i + 1));
    }
    lua_setfield(L, -2, "rttiClasses");
    return 1;
}

int l_inspect_eventQueueStats(lua_State* L) {
    auto st = GetMod(L)->host->Api()->GetEventQueueStats();
    lua_newtable(L);
    lua_pushunsigned(L, st.queued);                            lua_setfield(L, -2, "queued");
    lua_pushnumber(L, static_cast<double>(st.total_pushed));   lua_setfield(L, -2, "totalPushed");
    lua_pushnumber(L, static_cast<double>(st.dropped));        lua_setfield(L, -2, "dropped");
    return 1;
}

int l_inspect_overlayStats(lua_State* L) {
    auto st = GetMod(L)->host->Api()->GetVulkanOverlayStats();
    lua_newtable(L);
    lua_pushboolean(L, st.hook_installed != 0 ? 1 : 0);        lua_setfield(L, -2, "hookInstalled");
    lua_pushboolean(L, st.visible != 0 ? 1 : 0);               lua_setfield(L, -2, "visible");
    lua_pushnumber(L, static_cast<double>(st.present_count));  lua_setfield(L, -2, "presentCount");
    lua_pushunsigned(L, st.active_commands);                   lua_setfield(L, -2, "activeCommands");
    lua_pushnumber(L, st.fps);                                 lua_setfield(L, -2, "fps");
    return 1;
}

int l_inspect_compatibility(lua_State* L) {
    auto rep = GetMod(L)->host->CheckCompatibility();
    lua_newtable(L);
    lua_pushboolean(L, rep.compatible ? 1 : 0);       lua_setfield(L, -2, "compatible");
    lua_pushstring(L, rep.status.c_str());            lua_setfield(L, -2, "status");
    lua_pushstring(L, rep.live_timestamp.c_str());    lua_setfield(L, -2, "liveTimestamp");
    lua_pushstring(L, rep.cache_timestamp.c_str());   lua_setfield(L, -2, "cacheTimestamp");
    return 1;
}

int l_inspect_selftest(lua_State* L) {
    auto json = GetMod(L)->host->DumpSelftestSnapshot();
    PushSimpleJsonObject(L, json);
    return 1;
}

int l_inspect_execCommand(lua_State* L) {
    auto* mod = GetMod(L);
    if (mod->package.manifest.permissions.count("debug.inspector") == 0) {
        luaL_error(L, "Sandbox violation: 'orion.inspect.execCommand' requires 'debug.inspector' permission");
    }
    std::string cmd = luaL_checkstring(L, 1);
    // Never allow cross-mod eval or destructive reload from inside Luau scripts
    std::string trimmed = cmd;
    while (!trimmed.empty() && trimmed.front() == ' ') trimmed.erase(0, 1);
    if (trimmed.rfind("eval", 0) == 0 || trimmed.rfind("reload", 0) == 0) {
        luaL_error(L, "Sandbox violation: 'eval' and 'reload' inspector commands cannot be invoked from Luau");
    }
    auto json = mod->host->ExecuteInspectorCommand(cmd);
    PushSimpleJsonObject(L, json);
    return 1;
}

// --- orion.events ---
int l_events_on(lua_State* L) {
    auto* mod = GetMod(L);
    const char* ev = luaL_checkstring(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    int ref = lua_ref(L, 2);
    int pred_ref = LUA_NOREF;
    if (lua_gettop(L) >= 3 && lua_isfunction(L, 3)) {
        pred_ref = lua_ref(L, 3);
    }
    uint64_t id = 0;
    mod->host->RegisterEventBinding(mod, ev, ref, false, id, pred_ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_events_once(lua_State* L) {
    auto* mod = GetMod(L);
    const char* ev = luaL_checkstring(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    int ref = lua_ref(L, 2);
    int pred_ref = LUA_NOREF;
    if (lua_gettop(L) >= 3 && lua_isfunction(L, 3)) {
        pred_ref = lua_ref(L, 3);
    }
    uint64_t id = 0;
    mod->host->RegisterEventBinding(mod, ev, ref, true, id, pred_ref);
    lua_pushnumber(L, static_cast<double>(id));
    return 1;
}

int l_events_history(lua_State* L) {
    int lim = static_cast<int>(luaL_optinteger(L, 1, 32));
    const auto& hist = GetMod(L)->host->EventHistory();
    size_t count = hist.size();
    size_t start = (lim > 0 && static_cast<size_t>(lim) < count) ? (count - static_cast<size_t>(lim)) : 0;
    lua_newtable(L);
    int idx = 1;
    for (size_t i = start; i < count; ++i) {
        lua_newtable(L);
        lua_pushnumber(L, static_cast<double>(hist[i].sequence));     lua_setfield(L, -2, "sequence");
        lua_pushnumber(L, static_cast<double>(hist[i].timestamp_ms)); lua_setfield(L, -2, "timestamp");
        lua_pushstring(L, hist[i].name.c_str());                      lua_setfield(L, -2, "name");
        lua_pushstring(L, hist[i].source.c_str());                    lua_setfield(L, -2, "source");
        PushSimpleJsonObject(L, hist[i].payload_json);                lua_setfield(L, -2, "data");
        lua_rawseti(L, -2, idx++);
    }
    return 1;
}

int l_events_off(lua_State* L) {
    auto* mod = GetMod(L);
    uint64_t id = static_cast<uint64_t>(luaL_checknumber(L, 1));
    lua_pushboolean(L, mod->host->UnregisterEventBinding(mod, id) ? 1 : 0);
    return 1;
}

int l_events_emit(lua_State* L) {
    auto* mod = GetMod(L);
    const char* ev = luaL_checkstring(L, 1);
    std::ostringstream oss;
    if (lua_gettop(L) >= 2) SerializeLuaValueToJson(L, 2, oss);
    else oss << "{}";
    mod->host->EmitCustomEvent(ev, oss.str());
    return 0;
}

// --- orion.services (sandboxed cross-mod RPC via JSON serialization) ---
int l_services_register(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    int ref = lua_ref(L, 2);
    mod->host->RegisterService(name, mod, ref);
    return 0;
}

int l_services_has(lua_State* L) {
    lua_pushboolean(L, GetMod(L)->host->HasService(luaL_checkstring(L, 1)) ? 1 : 0);
    return 1;
}

int l_services_call(lua_State* L) {
    auto* mod = GetMod(L);
    const char* name = luaL_checkstring(L, 1);
    std::ostringstream req;
    if (lua_gettop(L) >= 2) SerializeLuaValueToJson(L, 2, req);
    else req << "{}";
    std::string resp_json, err;
    if (!mod->host->CallService(name, req.str(), resp_json, err)) {
        lua_pushnil(L);
        lua_pushstring(L, err.c_str());
        return 2;
    }
    PushSimpleJsonObject(L, resp_json);
    return 1;
}

// --- orion.storage (sandboxed per-mod JSON persistence) ---
static std::string SanitizeKey(const std::string& raw) {
    std::string out;
    for (char c : raw) {
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
            (c >= '0' && c <= '9') || c == '_' || c == '-') {
            out.push_back(c);
        }
    }
    return out.empty() ? "default" : out;
}

int l_storage_save(lua_State* L) {
    auto* mod = GetMod(L);
    std::string key = SanitizeKey(luaL_checkstring(L, 1));
    luaL_checktype(L, 2, LUA_TTABLE);
    std::ostringstream oss;
    SerializeLuaValueToJson(L, 2, oss);

    auto dir = mod->host->StorageRoot() / mod->mod_id;
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    std::ofstream f(dir / (key + ".json"), std::ios::binary);
    if (!f.is_open()) {
        lua_pushboolean(L, 0);
        return 1;
    }
    f << oss.str();
    lua_pushboolean(L, 1);
    return 1;
}

int l_storage_load(lua_State* L) {
    auto* mod = GetMod(L);
    std::string key = SanitizeKey(luaL_checkstring(L, 1));
    auto path = mod->host->StorageRoot() / mod->mod_id / (key + ".json");
    if (!std::filesystem::exists(path)) {
        if (lua_gettop(L) >= 2 && lua_istable(L, 2)) {
            lua_pushvalue(L, 2);
        } else {
            lua_newtable(L);
        }
        return 1;
    }
    std::ifstream f(path, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    PushSimpleJsonObject(L, ss.str());
    return 1;
}

// --- orion.runtime & global print ---
int l_print(lua_State* L) {
    auto* mod = GetMod(L);
    int n = lua_gettop(L);
    std::string out;
    for (int i = 1; i <= n; ++i) {
        size_t len = 0;
        const char* s = luaL_tolstring(L, i, &len);
        if (i > 1) {
            out.push_back('\t');
        }
        if (s && len > 0) {
            out.append(s, len);
        }
        lua_pop(L, 1);
    }
    if (mod && mod->host && mod->host->Api()) {
        mod->host->Api()->Log("INFO", mod->mod_id, out);
    }
    return 0;
}

int l_runtime_log(lua_State* L) {
    auto* mod = GetMod(L);
    const char* level = luaL_checkstring(L, 1);
    const char* msg = luaL_checkstring(L, 2);
    mod->host->Api()->Log(level, mod->mod_id, msg);
    return 0;
}

int l_runtime_info(lua_State* L) {
    auto info = GetMod(L)->host->Api()->GetRuntimeInfo();
    lua_newtable(L);
    lua_pushstring(L, info.contract_version.c_str()); lua_setfield(L, -2, "contractVersion");
    lua_pushboolean(L, info.valid ? 1 : 0);           lua_setfield(L, -2, "valid");
    return 1;
}

int l_runtime_getDomainHealth(lua_State* L) {
    lua_pushinteger(L, GetMod(L)->host->Api()->GetDomainHealth(luaL_checkstring(L, 1)));
    return 1;
}

int l_runtime_getNativeTickCount(lua_State* L) {
    lua_pushnumber(L, static_cast<double>(GetMod(L)->host->Api()->GetNativeTickCount()));
    return 1;
}

int l_runtime_getModStats(lua_State* L) {
    auto* mod = GetMod(L);
    const auto* st = mod->host->GetModStats(mod->mod_id);
    lua_newtable(L);
    lua_pushnumber(L, static_cast<double>(mod->allocated_bytes)); lua_setfield(L, -2, "allocatedBytes");
    lua_pushnumber(L, static_cast<double>(mod->max_memory_bytes)); lua_setfield(L, -2, "maxMemoryBytes");
    if (st) {
        lua_pushnumber(L, st->last_frame_ms);  lua_setfield(L, -2, "lastFrameMs");
        lua_pushnumber(L, st->peak_frame_ms);  lua_setfield(L, -2, "peakFrameMs");
        lua_pushnumber(L, static_cast<double>(st->budget_overruns)); lua_setfield(L, -2, "budgetOverruns");
        lua_pushnumber(L, static_cast<double>(st->deferred_tasks));  lua_setfield(L, -2, "deferredTasks");
        lua_pushboolean(L, st->suspended ? 1 : 0); lua_setfield(L, -2, "suspended");
    }
    return 1;
}

} // namespace internal


} // namespace orion::luau
