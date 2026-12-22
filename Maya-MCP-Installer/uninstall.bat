@echo off
setlocal
cd /d "%~dp0"
echo Maya MCP uninstaller - Windows x64
echo Removes the Maya MCP runtime/source, userSetup.py hooks, and Codex maya registration.
echo Other MCP servers and your own userSetup.py code are kept. Type YES when asked, or pass --yes.
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0uninstall.py" %*
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0uninstall.py" %*
  goto done
)
echo Python 3.11+ was not found. Install Python from https://www.python.org/downloads/windows/
pause
exit /b 1
:done
set "UNINSTALL_RESULT=%ERRORLEVEL%"
if not "%UNINSTALL_RESULT%"=="0" echo Uninstall did not complete successfully. See the message above and uninstall.log.
echo %* | findstr /i /c:"--no-pause" >nul
if errorlevel 1 pause
exit /b %UNINSTALL_RESULT%
