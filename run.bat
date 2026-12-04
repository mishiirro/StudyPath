@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the StudyPath folder.
    pause
    exit /b 1
)

"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%CD%\backend\bootstrap_node.ps1" %*
set "STUDYPATH_EXIT=%ERRORLEVEL%"
popd
if not "%STUDYPATH_EXIT%"=="0" pause
exit /b %STUDYPATH_EXIT%
