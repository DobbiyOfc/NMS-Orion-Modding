@echo off
setlocal
echo [OrionStudio] Restoring and running unit tests...
dotnet test "%~dp0OrionStudio.sln" -c Release
if errorlevel 1 exit /b 1

echo [OrionStudio] Publishing self-contained single-file OrionStudio.exe...
dotnet publish "%~dp0OrionStudio.UI\OrionStudio.UI.csproj" -c Release -r win-x64 ^
  --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true ^
  -o "%~dp0dist"
if errorlevel 1 exit /b 1

powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%~dp0OrionStudio.lnk'); $s.TargetPath='%~dp0dist\OrionStudio.exe'; $s.WorkingDirectory='%~dp0dist'; $s.IconLocation='%~dp0dist\OrionStudio.exe,0'; $s.Save()" >nul 2>&1

echo [OrionStudio] Build complete: %~dp0dist\OrionStudio.exe (shortcut: %~dp0OrionStudio.lnk)
