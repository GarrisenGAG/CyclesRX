@echo off
rem CyclesRX: install Cycles support for gfx803 (Polaris) into Blender.
rem Double click = install into the detected Blender and verify with a test render.
rem   Install-CyclesRX.cmd                     - install
rem   Install-CyclesRX.cmd -Blender "C:\...\Blender 5.3"
rem   Install-CyclesRX.cmd -Revert             - rollback
rem   Install-CyclesRX.cmd -DryRun             - show the plan only
rem
rem NOTE: keep this file ASCII-only. Changing the console codepage inside a
rem batch file makes cmd re-read the rest of the file in the new encoding and
rem choke on non-ASCII bytes; UTF-8 output is set up inside the .ps1 instead.
setlocal
set "PS=powershell.exe"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0cyclesrx.ps1" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %RC%
