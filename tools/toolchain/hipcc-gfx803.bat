@echo off
rem Обёртка над hipcc из HIP SDK 5.7.1 + подмена STL на версию из VS 17.8 (v143).
rem Зачем: MSVC STL 14.52 (VS 2026) отказывается компилироваться clang'ом 17
rem (error STL1000: expected Clang 22 or newer). Старая STL 14.38 с clang 17 работает.
set "CYCLESRX_ROOT=C:\Users\gxcea\Projects\Clang\CyclesRx"
set "HIPCC=C:\Program Files\AMD\ROCm\5.7\bin\hipcc.bat"
set "OLDSTL=%CYCLESRX_ROOT%\tools\third_party\msvc-stl-1438\stl\inc"
"%HIPCC%" -isystem "%OLDSTL%" %*
exit /b %ERRORLEVEL%
