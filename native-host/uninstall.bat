@echo off
chcp 65001 >nul
for /f "delims=" %%i in ('where python 2^>nul') do (
    "%%i" "%~dp0uninstall.py" && goto :done
)
echo Python not found.
:done
echo.
pause
