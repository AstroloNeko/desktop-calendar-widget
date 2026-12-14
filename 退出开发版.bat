@echo off
setlocal
chcp 65001 >nul
cscript.exe //nologo "%~dp0启动开发版（静默）.vbs" stop
if errorlevel 1 (
  pause
  exit /b 1
)
