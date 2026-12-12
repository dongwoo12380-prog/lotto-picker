@echo off
rem ---------------------------------------------------------------
rem  Lotto 6/45 analyzer - launcher
rem
rem  NOTE: keep this file ASCII-only. cmd.exe reads batch files by
rem  byte offset, so multi-byte (Korean) characters break line
rem  parsing. All Korean messages are printed by webapp.py instead.
rem ---------------------------------------------------------------
chcp 65001 >nul
cd /d "%~dp0"
title Lotto 6/45
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

set PY=
where py >nul 2>nul && set PY=py
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY goto nopython

%PY% webapp.py
if errorlevel 1 goto failed
goto end

:nopython
echo.
echo   [ERROR] Python was not found on this PC.
echo.
echo   Install Python from https://www.python.org/downloads/
echo   During setup, check "Add Python to PATH".
echo   Then run this file again.
echo.
pause
goto end

:failed
echo.
pause

:end
