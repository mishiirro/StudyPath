@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the StudyPath folder.
    pause
    exit /b 1
)

where node.exe >nul 2>&1
if errorlevel 1 (
    echo Install Node.js 22.12 or newer from https://nodejs.org/en/download, then run StudyPath again.
    popd
    pause
    exit /b 1
)

node.exe backend\bootstrap_python.mjs %*
set "STUDYPATH_EXIT=%ERRORLEVEL%"
popd
if not "%STUDYPATH_EXIT%"=="0" pause
exit /b %STUDYPATH_EXIT%
