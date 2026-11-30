@echo off
cd /d "%~dp0.."
set PYTHONPATH=%CD%
"%CD%\.venv\Scripts\python.exe" "%CD%\tools\nms_build_manager.py" %*
pause
