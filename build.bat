@echo off
setlocal EnableDelayedExpansion

:: Locate MSVC x64 environment if cl.exe is not already on PATH
where cl >nul 2>&1
if errorlevel 1 (
    set "VCVARS="
    set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
    if exist "!VSWHERE!" (
        for /f "usebackq tokens=*" %%I in (`"!VSWHERE!" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do (
            if exist "%%I\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%%I\VC\Auxiliary\Build\vcvars64.bat"
        )
    )
    if not defined VCVARS (
        for %%P in (
            "%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
            "%ProgramFiles%\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
            "%ProgramFiles%\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat"
            "%ProgramFiles%\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"
        ) do (
            if not defined VCVARS if exist %%P set "VCVARS=%%~P"
        )
    )
    if not defined VCVARS (
        echo [build] ERROR: Could not locate MSVC x64 tools ^(vcvars64.bat^).
        echo [build] Install Visual Studio 2022 / Build Tools with C++ x64 workload or run from an x64 Native Tools Command Prompt.
        exit /b 1
    )
    call "!VCVARS!"
    if errorlevel 1 exit /b 1
)

set "PATH=%~dp0.venv\Scripts;%PATH%"
cd /d "%~dp0"

where cmake >nul 2>&1
if errorlevel 1 (
    echo [build] ERROR: cmake.exe not found on PATH. Install CMake 3.20+ and retry.
    exit /b 1
)
where ninja >nul 2>&1
if errorlevel 1 (
    echo [build] ERROR: ninja.exe not found on PATH. Install Ninja ^(or pip install ninja in .venv^) and retry.
    exit /b 1
)
where ml64 >nul 2>&1
if errorlevel 1 (
    echo [build] ERROR: ml64.exe ^(MASM x64^) not found on PATH. Ensure Visual Studio C++ x64 tools are installed.
    exit /b 1
)

cmake -S . -B .build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=cl -DCMAKE_CXX_COMPILER=cl
if errorlevel 1 exit /b 1

cmake --build .build --parallel
if errorlevel 1 exit /b 1

echo [build] Compiling runtime\winmm.dll (auto-injector proxy)...
pushd runtime\native\bootstrap
ml64 /nologo /c /FoOrionWinmmStubs.obj OrionWinmmStubs.asm
if errorlevel 1 exit /b 1
cl /nologo /O2 /LD /EHsc /std:c++17 OrionWinmmProxy.cpp OrionWinmmStubs.obj /Fe:"..\..\winmm.dll" /link /DEF:OrionWinmmProxy.def user32.lib
if errorlevel 1 exit /b 1
popd

echo [build] NATIVE C++ RUNTIME AND SDK COMPILER TARGETS BUILT SUCCESSFULLY!
echo [build] (Optional) Run studio\build_studio.bat to build NMS Orion Studio.
