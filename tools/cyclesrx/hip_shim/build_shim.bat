@echo off
rem Build the CyclesRX HIP shim -> amdhip64_6.dll
rem Requires MSVC (cl.exe/link.exe) and the generated files in gen/
rem (run gen_shim.py first if they are missing).
setlocal

set "HERE=%~dp0"

where cl >nul 2>nul
if errorlevel 1 (
  if not defined CYCLESRX_VCVARS (
    for %%P in (
      "%ProgramFiles%\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"
      "%ProgramFiles%\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat"
      "%ProgramFiles%\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"
      "%ProgramFiles%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
      "%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
    ) do if exist %%P set "CYCLESRX_VCVARS=%%~P"
  )
  if not defined CYCLESRX_VCVARS (
    echo [shim] cl.exe is not in PATH and vcvars64.bat was not found.
    echo [shim] Install Visual Studio 2022 with the C++ workload or set CYCLESRX_VCVARS.
    exit /b 1
  )
  call "%CYCLESRX_VCVARS%" >nul || exit /b 1
)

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

echo [shim] built: %HERE%amdhip64_6.dll
exit /b 0
