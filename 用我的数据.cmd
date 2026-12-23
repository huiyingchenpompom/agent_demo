@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Python environment missing. See README.md
    popd
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m local_ai.workspace %*
set "rc=%errorlevel%"
popd
if "%~1"=="" pause
exit /b %rc%
