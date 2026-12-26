@echo off
setlocal
title CYBER PATROL
cd /d "%~dp0"
call :find
if defined PY goto go
echo PYTHON IS MISSING. INSTALLING IT NOW.
where winget >nul 2>nul
if errorlevel 1 goto manual
winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements
call :find
if defined PY goto go
:manual
echo INSTALL PYTHON 3.12, TICK "ADD PYTHON TO PATH", THEN OPEN THIS FILE AGAIN.
start "" https://www.python.org/downloads/windows/
pause
exit /b 1
:go
%PY% install.py %*
if errorlevel 1 pause
exit /b %errorlevel%
:find
set "PY="
for %%C in ("py -3" "python" "python3") do if not defined PY call :try %%~C
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
goto :eof
:try
%* -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if not errorlevel 1 set "PY=%*"
goto :eof
