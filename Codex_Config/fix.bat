@echo off
setlocal
cd /d "%~dp0"
echo Codex reconnect fix - Windows
echo Writes proxy settings to CODEX_HOME\.env and keeps unrelated keys.
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0fix_reconnect.py" fix %*
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0fix_reconnect.py" fix %*
  goto done
)
echo Python 3.11+ was not found. Install Python from https://www.python.org/downloads/windows/
pause
exit /b 1
:done
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Fix failed. See the error above and fix_reconnect.log.
echo %* | findstr /i /c:"--no-pause" >nul
if errorlevel 1 pause
exit /b %RESULT%
