@echo off
rem Render a .blend with retries (workaround for the HIP 5.7 driver race on gfx803).
rem   Render-Retry.cmd scene.blend out.png [attempts] [frame]
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0render_retry.ps1" -Blend "%~1" -Out "%~2" -Attempts %3 -Frame %4
exit /b %ERRORLEVEL%
