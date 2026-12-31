@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo 找不到 Python 3，请先安装：winget install -e --id Python.Python.3.13
  pause
  exit /b 1
)
%PY% "native-host\install.py"
if errorlevel 1 (
  echo.
  echo 安装失败，请按上面提示处理后重试。
  pause
  exit /b 1
)
echo.
echo 下一步：打开 chrome://extensions，开启「开发者模式」，
echo 点「加载已解压的扩展程序」，选择：
echo   %~dp0extension
echo.
pause
