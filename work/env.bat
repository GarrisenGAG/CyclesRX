@echo off
rem Окружение сборки CyclesRX. Вызывать из любого bat: call "%~dp0..\env.bat"
rem После вызова доступны: cmake, ninja, cl (MSVC), переменные CYCLES_SRC/CYCLES_BUILD_ROOT.

call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 (
  echo [env] vcvars64.bat не найден
  exit /b 1
)

set "CYCLESRX_ROOT=C:\Users\gxcea\Projects\Clang\CyclesRx"
set "PATH=%CYCLESRX_ROOT%\tools\toolchain\cmake-4.5.1-windows-x86_64\bin;%CYCLESRX_ROOT%\tools\toolchain\ninja;%PATH%"
set "CYCLES_SRC=%CYCLESRX_ROOT%\work\cycles"
set "CYCLES_BUILD_ROOT=%CYCLESRX_ROOT%\build"

rem DLL-зависимости Cycles (tbb12, OpenImageIO, OpenVDB, OIDN...) лежат в lib\<dep>\bin
rem (через подпрограмму: иначе %PATH% раскрывается один раз на весь блок for)
for /d %%D in ("%CYCLES_SRC%\lib\windows_x64\*") do call :CyclesRxAddPath "%%~fD"

rem --- HIP SDK 5.7.1 (clang 17, поддерживает gfx803) ---
set "CYCLESRX_HIP_SDK=C:\Program Files\AMD\ROCm\5.7"
set "HIP_ROOT_DIR=%CYCLESRX_HIP_SDK%"
rem hipew ищет компилятор как `perl %HIP_ROCCLR_HOME%\bin\hipcc` — там наша обёртка
set "HIP_ROCCLR_HOME=%CYCLESRX_ROOT%\tools\toolchain\hipcc"
rem JIT-компиляция HIP-ядер (иначе на Windows нужен предкомпилированный fatbin)
set "CYCLES_HIP_ADAPTIVE_COMPILE=1"
rem Где искать исходники ядра для JIT (path_get("source") → $CYCLES_KERNEL_PATH)
set "CYCLES_KERNEL_PATH=%CYCLES_SRC%\src"
rem Разрешаем gfx803 в патченном Cycles (см. patches/)
set "CYCLESRX_GFX8=1"

echo [env] MSVC:  & where cl
echo [env] cmake: & cmake --version | findstr /r "[0-9]"
echo [env] ninja: & ninja --version
exit /b 0

:CyclesRxAddPath
if exist "%~1\bin" set "PATH=%~1\bin;%PATH%"
exit /b 0
