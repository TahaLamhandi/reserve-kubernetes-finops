@echo off
setlocal
set "rex_python=%~dp0..\.venv\Scripts\python.exe"
if not exist "%rex_python%" set "rex_python=python"
"%rex_python%" "%~dp0rex.py" %*
