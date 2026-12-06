@echo off
rem Render a .blend with retries (workaround for the HIP 5.7 driver race on gfx803).
rem   Render-Retry.cmd scene.blend out.png [attempts] [frame]
setlocal
set "ARGS=-Blend ""%~1"" -Out ""%~2"""
if not "%~3"=="" set "ARGS=%ARGS% -Attempts %~3"
if not "%~4"=="" set "ARGS=%ARGS% -Frame %~4"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0render_retry.ps1" %ARGS%
exit /b %ERRORLEVEL%
