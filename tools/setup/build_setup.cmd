@echo off
setlocal

set "HERE=%~dp0"
set "ROOT=%HERE%..\.."
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "FILES=%ROOT%\dist\CyclesRX\files"
set "OUT=%ROOT%\dist\CyclesRX-Setup-1.0.0.exe"

if not exist "%CSC%" (
  echo [setup] csc.exe not found: %CSC%
  exit /b 1
)
if not exist "%FILES%\kernel_gfx803.fatbin.zst" (
  echo [setup] payload missing in %FILES%: run python tools\cyclesrx\package.py first
  exit /b 1
)

"%CSC%" /nologo /target:winexe /platform:anycpu /optimize+ /debug- /out:"%OUT%" ^
  /win32manifest:"%HERE%app.manifest" ^
  /resource:"%FILES%\kernel_gfx803.fatbin.zst",payload_kernel ^
  /resource:"%FILES%\kernel_gfx803.meta.json",payload_meta ^
  /resource:"%FILES%\amdhip64_6.dll",payload_shim ^
  /r:System.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll ^
  "%HERE%Setup.cs"

if errorlevel 1 exit /b 1
echo [setup] built: %OUT%
