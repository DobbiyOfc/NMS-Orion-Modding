#pragma once
#include <sstream>
#include <string>

struct lua_State;

namespace orion::luau {

std::string EscapeJsonStr(const std::string& s);
void SerializeLuaValueToJson(lua_State* L, int idx, std::ostringstream& oss, int depth = 0);
void PushSimpleJsonObject(lua_State* L, const std::string& json);
bool TryPushStrictJson(lua_State* L, const std::string& json, std::string& out_error, int max_depth = 16);

} // namespace orion::luau
