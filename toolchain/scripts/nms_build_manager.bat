@echo off
cd /d "%~dp0..\.."
set PYTHONPATH=%CD%
if exist "%CD%\.venv\Scripts\python.exe" (
    "%CD%\.venv\Scripts\python.exe" "%CD%\toolchain\scripts\nms_build_manager.py" %*
) else (
    python "%CD%\toolchain\scripts\nms_build_manager.py" %*
)
pause
