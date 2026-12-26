@echo off
setlocal
set "PY="
set "PYW="
set "PYARGS="
if defined NODE_UPDATES_PYTHON set "PY=%NODE_UPDATES_PYTHON%"
if not defined PY if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe"
if not defined PY if defined NODE_UPDATES_PYTHON goto checkpy
if not defined PY (
  where py >nul 2>nul
  if not errorlevel 1 set "PY=py" & set "PYARGS=-3"
)
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
:checkpy
if not defined PY goto nopython
if "%PY%"=="py" goto runpy
if "%PY%"=="python" goto runpython
if not exist "%PY%" goto nopython
for %%F in ("%PY%") do if exist "%%~dpFpythonw.exe" set "PYW=%%~dpFpythonw.exe"
goto run
:runpy
where pyw >nul 2>nul
if not errorlevel 1 set "PYW=pyw"
goto run
:runpython
where pythonw >nul 2>nul
if not errorlevel 1 set "PYW=pythonw"
:run
rem Start in the background. No console window stays open.
if defined PYW (
  start "" "%PYW%" %PYARGS% "%~dp0server.py" %*
  exit /b 0
)
start "" "%PY%" %PYARGS% "%~dp0server.py" %*
exit /b 0
:nopython
echo [ERROR] Python 3.11 or newer was not found.
echo Install Python, or set NODE_UPDATES_PYTHON to a python.exe path.
pause
exit /b 1
