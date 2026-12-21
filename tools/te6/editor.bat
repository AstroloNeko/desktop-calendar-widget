@echo off
node "%~dp0run.cjs" %1
if "%~1"=="--verify-window" exit /b %errorlevel%
if errorlevel 1 pause
