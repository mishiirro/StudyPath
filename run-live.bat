@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 (
    echo Could not open the StudyPath folder.
    pause
    exit /b 1
)

py -3.12 -c "import venv" >nul 2>&1
if errorlevel 1 goto check_python
py -3.12 -m backend.launcher %*
goto done

:check_python
python -c "import sys, venv; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto missing_python
python -m backend.launcher %*
goto done

:missing_python
echo StudyPath requires Python 3.12. Install it from https://www.python.org/downloads/windows/
popd
pause
exit /b 1

:done
set "STUDYPATH_EXIT=%ERRORLEVEL%"
popd
if not "%STUDYPATH_EXIT%"=="0" pause
exit /b %STUDYPATH_EXIT%
