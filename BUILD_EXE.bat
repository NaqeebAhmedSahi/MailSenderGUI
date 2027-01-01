@echo off
setlocal

rem ==========================================================
rem  MailFlow Email - reusable Windows EXE build
rem  Result: dist\MailFlowEmail.exe
rem          MailFlowEmail.exe  (copy in this folder)
rem          MailFlowEmail.zip
rem ==========================================================

cd /d "%~dp0"

echo.
echo  MailFlow Email - building single-file Windows EXE
echo  =================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python is not installed or not on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    echo and tick "Add Python to PATH" during installation.
    if /I not "%~1"=="--ci" pause
    exit /b 1
)

:check_running
tasklist /FI "IMAGENAME eq MailFlowEmail.exe" 2>nul | find /I "MailFlowEmail.exe" >nul
if not errorlevel 1 (
    echo  MailFlowEmail.exe is open. Please CLOSE it, then press any key.
    if /I "%~1"=="--ci" exit /b 1
    pause >nul
    goto :check_running
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto :fail
) else (
    echo [1/4] Using existing virtual environment.
)

echo [2/4] Installing dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt pillow
if errorlevel 1 goto :fail

echo [3/4] Building EXE...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean mail-sender-gui.spec
if errorlevel 1 goto :fail

echo [4/4] Packaging...
copy /y "dist\MailFlowEmail.exe" "MailFlowEmail.exe" >nul
if exist "MailFlowEmail.zip" del /q "MailFlowEmail.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'MailFlowEmail.exe' -DestinationPath 'MailFlowEmail.zip' -Force"

echo.
echo  DONE.
echo    %~dp0dist\MailFlowEmail.exe
echo    %~dp0MailFlowEmail.exe
echo    %~dp0MailFlowEmail.zip
echo.
echo  Next: run BUILD_MSI.bat to make the reusable installer.
echo.
if /I not "%~1"=="--ci" pause
exit /b 0

:fail
echo.
echo  BUILD FAILED - see the messages above.
if /I not "%~1"=="--ci" pause
exit /b 1
