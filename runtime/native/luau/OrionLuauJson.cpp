#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionStrictJson.h"

#include <cctype>
#include <cmath>
#include <cstdlib>

#include "lua.h"
#include "lualib.h"

namespace orion::luau {

std::string EscapeJsonStr(const std::string& s) {
    std::string dumped = nlohmann::json(s).dump(-1, ' ', false, nlohmann::json::error_handler_t::replace);
    if (dumped.size() >= 2 && dumped.front() == '"' && dumped.back() == '"') {
        return dumped.substr(1, dumped.size() - 2);
    }
    return dumped;
}

void SerializeLuaValueToJson(lua_State* L, int idx, std::ostringstream& oss, int depth) {
    if (depth > 12) {
        oss << "null";
        return;
    }
    int t = lua_type(L, idx);
    if (t == LUA_TNIL) {
        oss << "null";
    } else if (t == LUA_TBOOLEAN) {
        oss << (lua_toboolean(L, idx) ? "true" : "false");
    } else if (t == LUA_TNUMBER) {
        double d = lua_tonumber(L, idx);
        if (std::isfinite(d)) oss << d;
        else oss << "null";
    } else if (t == LUA_TSTRING) {
        size_t len = 0;
        const char* s = lua_tolstring(L, idx, &len);
        oss << '"' << EscapeJsonStr(std::string(s, len)) << '"';
    } else if (t == LUA_TTABLE) {
        int abs_idx = lua_absindex(L, idx);
        bool is_array = true;
        int max_idx = 0;
        int key_count = 0;
        lua_pushnil(L);
        while (lua_next(L, abs_idx) != 0) {
            ++key_count;
            if (lua_type(L, -2) == LUA_TNUMBER) {
                double k = lua_tonumber(L, -2);
                int ki = static_cast<int>(k);
                if (ki < 1 || static_cast<double>(ki) != k) is_array = false;
                else if (ki > max_idx) max_idx = ki;
            } else {
                is_array = false;
            }
            lua_pop(L, 1);
        }
        if (key_count == 0) {
            oss << "{}";
            return;
        }
        if (is_array && max_idx == key_count) {
            oss << '[';
            for (int i = 1; i <= max_idx; ++i) {
                if (i > 1) oss << ',';
                lua_rawgeti(L, abs_idx, i);
                SerializeLuaValueToJson(L, -1, oss, depth + 1);
                lua_pop(L, 1);
            }
            oss << ']';
            return;
        }
        oss << '{';
        bool first = true;
        lua_pushnil(L);
        while (lua_next(L, abs_idx) != 0) {
            if (lua_type(L, -2) == LUA_TSTRING) {
                size_t klen = 0;
                const char* kstr = lua_tolstring(L, -2, &klen);
                if (!first) oss << ',';
                first = false;
                oss << '"' << EscapeJsonStr(std::string(kstr, klen)) << "\":";
                SerializeLuaValueToJson(L, -1, oss, depth + 1);
            }
            lua_pop(L, 1);
        }
        oss << '}';
    } else {
        oss << "null";
    }
}

namespace {

void PushJsonValue(lua_State* L, const nlohmann::json& val, int depth) {
    if (depth > 16 || val.is_null()) {
        lua_pushnil(L);
        return;
    }
    if (val.is_boolean()) {
        lua_pushboolean(L, val.get<bool>() ? 1 : 0);
        return;
    }
    if (val.is_number()) {
        lua_pushnumber(L, val.get<double>());
        return;
    }
    if (val.is_string()) {
        const auto& str = val.get_ref<const std::string&>();
        lua_pushlstring(L, str.data(), str.size());
        return;
    }
    if (val.is_array()) {
        lua_newtable(L);
        int idx = 1;
        for (const auto& elem : val) {
            PushJsonValue(L, elem, depth + 1);
            lua_rawseti(L, -2, idx++);
        }
        return;
    }
    if (val.is_object()) {
        lua_newtable(L);
        for (const auto& [k, v] : val.items()) {
            PushJsonValue(L, v, depth + 1);
            lua_setfield(L, -2, k.c_str());
        }
        return;
    }
    lua_pushnil(L);
}

bool IsWhitespaceOnly(const std::string& s) noexcept {
    for (unsigned char c : s) {
        if (c != ' ' && c != '\t' && c != '\r' && c != '\n') return false;
    }
    return true;
}

} // namespace

bool TryPushStrictJson(lua_State* L, const std::string& json, std::string& out_error, int max_depth) {
    nlohmann::json parsed;
    if (!StrictParseJson(json, parsed, out_error, max_depth)) {
        return false;
    }
    PushJsonValue(L, parsed, 0);
    return true;
}

void PushSimpleJsonObject(lua_State* L, const std::string& json) {
    if (IsWhitespaceOnly(json)) {
        lua_newtable(L);
        return;
    }
    nlohmann::json parsed;
    std::string err;
    if (!StrictParseJson(json, parsed, err, 16) || (!parsed.is_object() && !parsed.is_array())) {
        lua_newtable(L);
        return;
    }
    PushJsonValue(L, parsed, 0);
}

} // namespace orion::luau
