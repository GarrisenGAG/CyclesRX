@echo off
call "%~dp0env.bat" >nul || exit /b 1
pushd "%CYCLESRX_ROOT%\tools\exp-gfx803"
cl /nologo /O2 /Fe:host_launch_check.exe host_launch_check.c
popd
