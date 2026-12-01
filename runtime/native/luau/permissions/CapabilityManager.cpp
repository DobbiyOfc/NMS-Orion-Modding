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
using namespace internal;

void OrionLuauHost::ApproveUnsafeMemoryForMod(const std::string& mod_id, bool allow) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    if (allow) approved_unsafe_memory_.insert(mod_id);
    else approved_unsafe_memory_.erase(mod_id);
}

void OrionLuauHost::ApproveUnsafeHooksForMod(const std::string& mod_id, bool allow) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    if (allow) approved_unsafe_hooks_.insert(mod_id);
    else approved_unsafe_hooks_.erase(mod_id);
}

void OrionLuauHost::ApproveUnsafeForMod(const std::string& mod_id, bool allow) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    if (allow) {
        approved_unsafe_memory_.insert(mod_id);
        approved_unsafe_hooks_.insert(mod_id);
    } else {
        approved_unsafe_memory_.erase(mod_id);
        approved_unsafe_hooks_.erase(mod_id);
    }
}

void OrionLuauHost::ApproveExtensionsForMod(const std::string& mod_id, bool allow) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    if (allow) approved_extensions_.insert(mod_id);
    else approved_extensions_.erase(mod_id);
}


} // namespace orion::luau
