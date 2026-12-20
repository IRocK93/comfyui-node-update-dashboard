@echo off
setlocal
set "PY="
set "PYARGS="
if defined NODE_UPDATES_PYTHON set "PY=%NODE_UPDATES_PYTHON%"
if not defined PY if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe"
if not defined PY (
  where py >nul 2>nul
  if not errorlevel 1 set "PY=py" & set "PYARGS=-3"
)
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto nopython
if "%PY%"=="py" goto run
if "%PY%"=="python" goto run
if not exist "%PY%" goto nopython
:run
echo Starting the Node Update Dashboard...
echo Close this window or press Ctrl+C to stop the server.
"%PY%" %PYARGS% "%~dp0server.py" %*
if errorlevel 1 pause
exit /b 0
:nopython
echo [ERROR] Python 3.11 or newer was not found.
echo Install Python, or set NODE_UPDATES_PYTHON to a python.exe path.
pause
exit /b 1
