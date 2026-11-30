#include "native/luau/OrionLuauJson.h"

#include <cctype>
#include <cmath>
#include <cstdlib>

#include "lua.h"
#include "lualib.h"

namespace orion::luau {

std::string EscapeJsonStr(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (char c : s) {
        if (c == '"' || c == '\\') {
            out.push_back('\\');
            out.push_back(c);
        } else if (c == '\n') {
            out += "\\n";
        } else if (c == '\r') {
            out += "\\r";
        } else if (c == '\t') {
            out += "\\t";
        } else {
            out.push_back(c);
        }
    }
    return out;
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

struct JsonParser {
    const std::string& s;
    size_t i = 0;

    void SkipWs() {
        while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n')) ++i;
    }

    bool ParseString(std::string& out) {
        SkipWs();
        if (i >= s.size() || s[i] != '"') return false;
        ++i;
        out.clear();
        while (i < s.size() && s[i] != '"') {
            if (s[i] == '\\' && i + 1 < s.size()) {
                char esc = s[++i];
                if (esc == 'n') out.push_back('\n');
                else if (esc == 'r') out.push_back('\r');
                else if (esc == 't') out.push_back('\t');
                else out.push_back(esc);
                ++i;
            } else {
                out.push_back(s[i++]);
            }
        }
        if (i < s.size() && s[i] == '"') ++i;
        return true;
    }

    bool PushValue(lua_State* L, int depth = 0) {
        if (depth > 16) {
            lua_pushnil(L);
            return true;
        }
        SkipWs();
        if (i >= s.size()) {
            lua_pushnil(L);
            return false;
        }
        char c = s[i];
        if (c == '"') {
            std::string str;
            ParseString(str);
            lua_pushlstring(L, str.data(), str.size());
            return true;
        }
        if (c == '{') {
            ++i;
            lua_newtable(L);
            SkipWs();
            if (i < s.size() && s[i] == '}') {
                ++i;
                return true;
            }
            while (i < s.size()) {
                SkipWs();
                if (i >= s.size() || s[i] == '}') {
                    if (i < s.size()) ++i;
                    break;
                }
                std::string key;
                if (!ParseString(key)) break;
                SkipWs();
                if (i < s.size() && s[i] == ':') ++i;
                PushValue(L, depth + 1);
                lua_setfield(L, -2, key.c_str());
                SkipWs();
                if (i < s.size() && s[i] == ',') {
                    ++i;
                    continue;
                }
                if (i < s.size() && s[i] == '}') {
                    ++i;
                    break;
                }
            }
            return true;
        }
        if (c == '[') {
            ++i;
            lua_newtable(L);
            SkipWs();
            if (i < s.size() && s[i] == ']') {
                ++i;
                return true;
            }
            int idx = 1;
            while (i < s.size()) {
                SkipWs();
                if (i >= s.size() || s[i] == ']') {
                    if (i < s.size()) ++i;
                    break;
                }
                PushValue(L, depth + 1);
                lua_rawseti(L, -2, idx++);
                SkipWs();
                if (i < s.size() && s[i] == ',') {
                    ++i;
                    continue;
                }
                if (i < s.size() && s[i] == ']') {
                    ++i;
                    break;
                }
            }
            return true;
        }
        if (s.compare(i, 4, "true") == 0) {
            i += 4;
            lua_pushboolean(L, 1);
            return true;
        }
        if (s.compare(i, 5, "false") == 0) {
            i += 5;
            lua_pushboolean(L, 0);
            return true;
        }
        if (s.compare(i, 4, "null") == 0) {
            i += 4;
            lua_pushnil(L);
            return true;
        }
        size_t start = i;
        while (i < s.size() && (std::isdigit(static_cast<unsigned char>(s[i])) ||
               s[i] == '-' || s[i] == '+' || s[i] == '.' || s[i] == 'e' || s[i] == 'E')) {
            ++i;
        }
        if (i > start) {
            try {
                double num = std::stod(s.substr(start, i - start));
                lua_pushnumber(L, num);
                return true;
            } catch (...) {
            }
        }
        lua_pushnil(L);
        return false;
    }
};

} // namespace

void PushSimpleJsonObject(lua_State* L, const std::string& json) {
    JsonParser p{json, 0};
    p.SkipWs();
    if (p.i >= json.size() || (json[p.i] != '{' && json[p.i] != '[')) {
        lua_newtable(L);
        return;
    }
    p.PushValue(L, 0);
}

} // namespace orion::luau
