@echo off
rem Build the minimal reproducer (MSVC).
setlocal
call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 (
    echo vcvars64.bat not found
  exit /b 1
)
cd /d "%~dp0"
cl /nologo /O2 /W3 /EHa /Fe:repro_prefix.exe repro_prefix.c /link /SUBSYSTEM:CONSOLE
if errorlevel 1 (
    echo BUILD FAILED
  exit /b 1
)
echo [repro] done: %~dp0repro_prefix.exe
