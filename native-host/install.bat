@echo off
chcp 65001 >nul
py -3 "%~dp0install.py"
if errorlevel 1 (
    where python >nul 2>nul
    if not errorlevel 1 python "%~dp0install.py"
)
echo.
pause
