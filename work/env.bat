@echo off
rem CyclesRX build environment. Call from any bat: call "%~dp0..\env.bat"
rem After the call these are available: cmake, ninja, cl (MSVC), the CYCLES_SRC/CYCLES_BUILD_ROOT variables.

call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 (
  echo [env] vcvars64.bat not found
  exit /b 1
)

set "CYCLESRX_ROOT=C:\Users\gxcea\Projects\Clang\CyclesRx"
set "PATH=%CYCLESRX_ROOT%\tools\toolchain\cmake-4.5.1-windows-x86_64\bin;%CYCLESRX_ROOT%\tools\toolchain\ninja;%PATH%"
set "CYCLES_SRC=%CYCLESRX_ROOT%\work\cycles"
set "CYCLES_BUILD_ROOT=%CYCLESRX_ROOT%\build"

rem Cycles DLL dependencies (tbb12, OpenImageIO, OpenVDB, OIDN...) live in lib\<dep>\bin
rem (through a subroutine: otherwise %PATH% is expanded once for the whole for block)
for /d %%D in ("%CYCLES_SRC%\lib\windows_x64\*") do call :CyclesRxAddPath "%%~fD"

rem --- HIP SDK 5.7.1 (clang 17, supports gfx803) ---
set "CYCLESRX_HIP_SDK=C:\Program Files\AMD\ROCm\5.7"
set "HIP_ROOT_DIR=%CYCLESRX_HIP_SDK%"
rem hipew looks for the compiler as `perl %HIP_ROCCLR_HOME%\bin\hipcc`; our wrapper sits there
set "HIP_ROCCLR_HOME=%CYCLESRX_ROOT%\tools\toolchain\hipcc"
rem JIT compilation of HIP kernels (otherwise Windows needs a precompiled fatbin)
set "CYCLES_HIP_ADAPTIVE_COMPILE=1"
rem Where to look for the kernel sources for JIT (path_get("source") maps to CYCLES_KERNEL_PATH)
set "CYCLES_KERNEL_PATH=%CYCLES_SRC%\src"
rem Allow gfx803 in the patched Cycles (see patches/)
set "CYCLESRX_GFX8=1"

echo [env] MSVC:  & where cl
echo [env] cmake: & cmake --version | findstr /r "[0-9]"
echo [env] ninja: & ninja --version
exit /b 0

:CyclesRxAddPath
if exist "%~1\bin" set "PATH=%~1\bin;%PATH%"
exit /b 0
