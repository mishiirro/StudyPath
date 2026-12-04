@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the StudyPath folder.
    pause
    exit /b 1
)

if not exist "frontend\offline\index.html" (
    echo Offline demo files are missing. Download the complete repository archive from GitHub.
    popd
    pause
    exit /b 1
)

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-offline.ps1"
set "STUDYPATH_EXIT=%ERRORLEVEL%"
popd
if not "%STUDYPATH_EXIT%"=="0" pause
exit /b %STUDYPATH_EXIT%
