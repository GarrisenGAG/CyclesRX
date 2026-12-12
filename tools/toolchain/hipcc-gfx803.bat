@echo off
rem Wrapper around hipcc from HIP SDK 5.7.1 plus an STL swap to the VS 17.8 (v143) one.
rem Why: MSVC STL 14.52 (VS 2026) refuses to compile with clang 17
rem (error STL1000: expected Clang 22 or newer). The older STL 14.38 works with clang 17.
set "CYCLESRX_ROOT=C:\Users\gxcea\Projects\Clang\CyclesRx"
set "HIPCC=C:\Program Files\AMD\ROCm\5.7\bin\hipcc.bat"
set "OLDSTL=%CYCLESRX_ROOT%\tools\third_party\msvc-stl-1438\stl\inc"
"%HIPCC%" -isystem "%OLDSTL%" %*
exit /b %ERRORLEVEL%
