@echo off
setlocal
cd /d "%~dp0"
echo After Effects MCP updater - Windows x64
echo Updates @kumoproductions/mcp-aftereffects and refreshes the resident agent and Codex settings.
echo For a first-time installation use install.bat instead.
echo.
set "SERVER_JS=%LOCALAPPDATA%\AEMCP\runtime\node_modules\@kumoproductions\mcp-aftereffects\dist\index.js"
if exist "%SERVER_JS%" (
  py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
  if not errorlevel 1 (
    py -3 "%~dp0update.py" %*
    goto done
  )
  python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
  if not errorlevel 1 (
    python "%~dp0update.py" %*
    goto done
  )
)
if not exist "%SERVER_JS%" (
  echo After Effects MCP runtime not found. Trying system Python to report status...
)
py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0update.py" %*
  goto done
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0update.py" %*
  goto done
)
echo After Effects MCP is not installed and Python 3.11+ was not found.
echo Run install.bat first.
set "UPDATE_RESULT=3"
goto finish
:done
set "UPDATE_RESULT=%ERRORLEVEL%"
:finish
if not "%UPDATE_RESULT%"=="0" echo Update did not complete successfully. See the message above and update.log.
echo %* | findstr /i /c:"--no-pause" >nul
if errorlevel 1 pause
exit /b %UPDATE_RESULT%
