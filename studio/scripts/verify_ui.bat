@echo off
setlocal
call "%~dp0..\build_studio.bat"
if errorlevel 1 exit /b 1

echo [OrionStudio] Running WPF UI Visual Verification Harness...
"%~dp0..\dist\OrionStudio.exe" --capture-screens "%~dp0..\..\docs\images\studio"
if errorlevel 1 exit /b 1

echo [OrionStudio] Captured WPF screenshots to: %~dp0..\..\docs\images\studio
dir /b "%~dp0..\..\docs\images\studio\*.png"
