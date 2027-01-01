@echo off
setlocal

rem ==========================================================
rem  MailFlow Email - reusable Windows MSI build
rem  Needs dist\MailFlowEmail.exe and WiX Toolset 3.x
rem  Result: dist\MailFlowEmail.msi
rem          MailFlowEmail.msi
rem ==========================================================

cd /d "%~dp0"

echo.
echo  MailFlow Email - building reusable MSI installer
echo  ================================================
echo.

if not exist "dist\MailFlowEmail.exe" (
    echo EXE not found. Building it first...
    call BUILD_EXE.bat --ci
    if errorlevel 1 goto :fail
)

if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto :fail
)

".venv\Scripts\python.exe" build_msi.py
if errorlevel 1 goto :fail

copy /y "dist\MailFlowEmail.msi" "MailFlowEmail.msi" >nul

echo.
echo  DONE.
echo    %~dp0dist\MailFlowEmail.msi
echo    %~dp0MailFlowEmail.msi
echo.
echo  Install with: msiexec /i MailFlowEmail.msi
echo  This MSI is only for MailFlow Email. Use the Domain MSI for panel mail.
echo.
if /I not "%~1"=="--ci" pause
exit /b 0

:fail
echo.
echo  MSI BUILD FAILED.
echo  Install WiX Toolset 3.14, then run BUILD_MSI.bat again.
if /I not "%~1"=="--ci" pause
exit /b 1
