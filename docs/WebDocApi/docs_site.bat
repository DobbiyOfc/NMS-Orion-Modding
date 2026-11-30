@echo off
setlocal
cd /d "%~dp0..\.."
if exist "..\NMS Modding Python\.venv\Scripts\python.exe" (
    "..\NMS Modding Python\.venv\Scripts\python.exe" toolchain\scripts\docs_server.py %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" toolchain\scripts\docs_server.py %*
) else (
    python toolchain\scripts\docs_server.py %*
)
