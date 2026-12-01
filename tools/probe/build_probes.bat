@echo off
rem Сборка пробников MSVC 2022/2026 (x64). Запускать из любой папки.
call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 goto :novs
cd /d "%~dp0"
set INC=%~dp0..\third_party\OpenCL-Headers
cl /nologo /O2 /W3 /I "%INC%" probe_opencl.c /Fe:probe_opencl.exe /link OpenCL.lib
if errorlevel 1 goto :fail
cl /nologo /O2 /W3 probe_hip.c /Fe:probe_hip.exe
if errorlevel 1 goto :fail
echo BUILD_OK
exit /b 0
:novs
echo vcvars64.bat not found — проверь путь к Visual Studio
exit /b 1
:fail
echo BUILD_FAILED
exit /b 1
