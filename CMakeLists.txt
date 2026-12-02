cmake_minimum_required(VERSION 3.20)
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/VERSION" ORION_VERSION_RAW)
string(STRIP "${ORION_VERSION_RAW}" ORION_VERSION)
project(NMSOrion VERSION ${ORION_VERSION} LANGUAGES CXX)
if(MSVC)
    enable_language(ASM_MASM)
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(ORION_ENABLE_ASAN "Enable MSVC AddressSanitizer on Orion C++ targets" OFF)

# Link static MSVC CRT (/MT) for release/portable builds so OrionCore.dll & winmm.dll
# do not require VCRUNTIME140.dll / MSVCP140.dll on clean Windows or Wine/Proton PCs.
if(MSVC AND NOT ORION_ENABLE_ASAN)
    set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()

if(MSVC AND ORION_ENABLE_ASAN)
    add_compile_options("$<$<OR:$<COMPILE_LANGUAGE:C>,$<COMPILE_LANGUAGE:CXX>>:/fsanitize=address>")
endif()

function(orion_configure_target target_name)
    if(MSVC)
        target_compile_definitions(${target_name} PRIVATE _CRT_SECURE_NO_WARNINGS)
        target_compile_options(${target_name} PRIVATE
            "$<$<COMPILE_LANGUAGE:CXX>:/O2>"
            "$<$<COMPILE_LANGUAGE:CXX>:/EHsc>"
            "$<$<COMPILE_LANGUAGE:CXX>:/W4>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:anglebrackets>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:W0>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:I${CMAKE_CURRENT_SOURCE_DIR}/runtime/third_party>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:I${CMAKE_CURRENT_SOURCE_DIR}/runtime/third_party/luau/VM/include>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:I${CMAKE_CURRENT_SOURCE_DIR}/runtime/third_party/luau/Compiler/include>"
            "$<$<COMPILE_LANGUAGE:CXX>:/external:I${CMAKE_CURRENT_SOURCE_DIR}/runtime/third_party/luau/CodeGen/include>"
            "$<$<AND:$<BOOL:${ORION_ENABLE_ASAN}>,$<COMPILE_LANGUAGE:CXX>>:/fsanitize=address>"
        )
        if(ORION_ENABLE_ASAN)
            target_link_options(${target_name} PRIVATE /DEBUG /INCREMENTAL:NO)
        endif()
    endif()
endfunction()

# Embed Luau statically (VM + Compiler + Selective CodeGen)
set(LUAU_BUILD_CLI OFF CACHE BOOL "" FORCE)
set(LUAU_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LUAU_BUILD_WEB OFF CACHE BOOL "" FORCE)
set(LUAU_BUILD_SHARED OFF CACHE BOOL "" FORCE)
set(LUAU_WERROR OFF CACHE BOOL "" FORCE)
add_subdirectory(runtime/third_party/luau)

set(ORION_LUAU_HOST_SOURCES
    runtime/native/luau/host/LuauRuntimeHost.cpp
    runtime/native/luau/host/ModInstance.cpp
    runtime/native/luau/host/ModLifecycle.cpp
    runtime/native/luau/permissions/CapabilityManager.cpp
    runtime/native/luau/packages/OrionPackageLoader.cpp
    runtime/native/luau/bindings/RuntimeBindings.cpp
    runtime/native/luau/bindings/MemoryBindings.cpp
    runtime/native/luau/bindings/HookBindings.cpp
    runtime/native/luau/bindings/EventBindings.cpp
)

# Ensure all targets share identical ABI flags and header-change rebuilds
set(ORION_ABI_HEADERS
    runtime/native/api_contract/OrionApiV1.h
    runtime/native/api_contract/LiveOrionApiV1.h
    runtime/native/api_contract/MockOrionApiV1.h
    runtime/native/diagnostics/CrashGuard.h
)

# Orion Core: OrionCore.dll — Native C++17 + Embedded Luau Runtime (Zero Python)
add_library(OrionCore SHARED
    runtime/OrionCore.cpp
    runtime/native/core/InlineDetour.cpp
    ${ORION_LUAU_HOST_SOURCES}
    ${ORION_ABI_HEADERS}
    runtime/native/luau/OrionLuauInspector.cpp
    runtime/native/luau/OrionLuauJson.cpp
)
target_include_directories(OrionCore PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
target_link_libraries(OrionCore PRIVATE
    Luau.VM
    Luau.Compiler
    Luau.CodeGen
    user32
    gdi32
    ole32
    bcrypt
)
if(MSVC)
    target_compile_options(OrionCore PRIVATE /Zi)
    target_link_options(OrionCore PRIVATE /DEBUG)
endif()
orion_configure_target(OrionCore)
set_target_properties(OrionCore PROPERTIES
    OUTPUT_NAME "OrionCore"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime"
)

# Orion SDK: orion_luauc.exe — Offline Luau Bytecode Compiler & Closed .orionmod Packager
add_executable(orion_luauc
    sdk/compiler/orion_luauc/main.cpp
)
target_include_directories(orion_luauc PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
target_link_libraries(orion_luauc PRIVATE
    Luau.Compiler
    bcrypt
)
orion_configure_target(orion_luauc)
set_target_properties(orion_luauc PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/sdk/compiler"
)

# Orion Audio Toolchain: wav2wem.exe — Open-Source (MIT) WAV to Wwise .WEM Encoder
add_executable(wav2wem
    toolchain/audio/wav2wem.cpp
)
orion_configure_target(wav2wem)
set_target_properties(wav2wem PROPERTIES
    OUTPUT_NAME "wav2wem"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/toolchain/audio"
)

# Orion Core Helper: OrionInjector.exe
add_executable(OrionInjector
    runtime/native/bootstrap/OrionInjector.cpp
)
target_include_directories(OrionInjector PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
target_link_libraries(OrionInjector PRIVATE kernel32 user32 bcrypt)
orion_configure_target(OrionInjector)
set_target_properties(OrionInjector PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime"
)

# Player Bootstrapper: OrionModInstaller.exe (1-click end-user installer)
add_executable(OrionModInstaller WIN32
    runtime/native/bootstrap/OrionModInstaller.cpp
)
target_link_libraries(OrionModInstaller PRIVATE kernel32 user32 advapi32)
orion_configure_target(OrionModInstaller)
set_target_properties(OrionModInstaller PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/sdk/compiler"
)

# Headless Luau Runtime Verification Suite
add_executable(orion_luau_tests
    runtime/tests/test_luau_runtime.cpp
    runtime/native/core/InlineDetour.cpp
    ${ORION_LUAU_HOST_SOURCES}
    runtime/native/luau/OrionLuauInspector.cpp
    runtime/native/luau/OrionLuauJson.cpp
)
target_include_directories(orion_luau_tests PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
target_link_libraries(orion_luau_tests PRIVATE
    Luau.VM
    Luau.Compiler
    Luau.CodeGen
    bcrypt
)
orion_configure_target(orion_luau_tests)
set_target_properties(orion_luau_tests PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/tests"
)

add_library(orion_test_ext SHARED
    runtime/tests/test_ext_dummy.cpp
)
target_include_directories(orion_test_ext PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
orion_configure_target(orion_test_ext)
set_target_properties(orion_test_ext PROPERTIES
    OUTPUT_NAME "orion_test_ext"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/tests"
)

add_library(orion_test_ext_crash_shutdown SHARED
    runtime/tests/test_ext_crash_shutdown.cpp
)
target_include_directories(orion_test_ext_crash_shutdown PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
orion_configure_target(orion_test_ext_crash_shutdown)
set_target_properties(orion_test_ext_crash_shutdown PROPERTIES
    OUTPUT_NAME "orion_test_ext_crash_shutdown"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/tests"
)

add_library(orion_test_ext_no_abi SHARED
    runtime/tests/test_ext_no_abi.cpp
)
target_include_directories(orion_test_ext_no_abi PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime
    ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native
)
orion_configure_target(orion_test_ext_no_abi)
set_target_properties(orion_test_ext_no_abi PROPERTIES
    OUTPUT_NAME "orion_test_ext_no_abi"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime/tests"
)

if(MSVC)
    # Auto-injector proxy: winmm.dll
    add_library(winmm SHARED
        runtime/native/bootstrap/OrionWinmmProxy.cpp
        runtime/native/bootstrap/OrionWinmmStubs.asm
        runtime/native/bootstrap/OrionWinmmProxy.def
    )
    target_include_directories(winmm PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/runtime/native/bootstrap
    )
    target_link_libraries(winmm PRIVATE kernel32 user32)
    orion_configure_target(winmm)
    set_target_properties(winmm PROPERTIES
        OUTPUT_NAME "winmm"
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/runtime"
    )
endif()

enable_testing()
add_test(NAME orion_luau_tests COMMAND orion_luau_tests WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
