@echo off
rem Сборка минимального репродьюсера (MSVC).
setlocal
call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 (
  echo Не найден vcvars64.bat
  exit /b 1
)
cd /d "%~dp0"
cl /nologo /O2 /W3 /EHa /Fe:repro_prefix.exe repro_prefix.c /link /SUBSYSTEM:CONSOLE
if errorlevel 1 (
  echo СБОРКА НЕ УДАЛАСЬ
  exit /b 1
)
echo [repro] готово: %~dp0repro_prefix.exe
