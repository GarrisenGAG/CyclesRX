@echo off
rem Build the CyclesRX HIP shim -> amdhip64_6.dll
rem Requires MSVC (cl.exe/link.exe) and the generated files in gen/ (gen_shim.py).
setlocal

set HERE=%~dp0
if not defined CYCLESRX_VCVARS set "CYCLESRX_VCVARS=D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%CYCLESRX_VCVARS%" (
  echo [shim] vcvars64.bat not found: %CYCLESRX_VCVARS%
  exit /b 1
)
call "%CYCLESRX_VCVARS%" >nul || exit /b 1

if not exist "%HERE%gen\shim_forward.c" (
  echo [shim] gen\shim_forward.c is missing - run: python "%HERE%gen_shim.py"
  exit /b 1
)

cd /d "%HERE%"
if not exist obj mkdir obj

cl /nologo /O2 /W3 /MD /D_CRT_SECURE_NO_WARNINGS /I include /I . /I gen ^
   /Foobj\ /c shim.c props5_tu.c props6_tu.c gen\shim_forward.c
if errorlevel 1 exit /b 1

link /nologo /DLL /MACHINE:X64 /RELEASE /OPT:REF ^
     /OUT:amdhip64_6.dll ^
     obj\shim.obj obj\props5_tu.obj obj\props6_tu.obj obj\shim_forward.obj kernel32.lib
if errorlevel 1 exit /b 1

echo [shim] done: %HERE%amdhip64_6.dll
exit /b 0
