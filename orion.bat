@echo off
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0sdk\cli\orion_cli.py" %*
) else (
    python "%~dp0sdk\cli\orion_cli.py" %*
)
