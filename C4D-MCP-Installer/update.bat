@echo off
setlocal
cd /d "%~dp0"
echo Cinema 4D MCP updater - Windows x64
echo Refreshes the Cinema 4D MCP token, port and Codex settings.
echo For a first-time setup use install.bat instead.
echo.
set "RECORD=%LOCALAPPDATA%\C4DMCP\installed.json"
if exist "%RECORD%" (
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
if not exist "%RECORD%" (
  echo Cinema 4D MCP install record not found. Trying system Python to report status...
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
echo Cinema 4D MCP is not configured and Python 3.11+ was not found.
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
