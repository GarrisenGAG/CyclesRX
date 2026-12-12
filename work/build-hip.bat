@echo off
rem Build Cycles with the HIP backend for gfx803 (after the toolchain install and patches).
call "%~dp0env.bat" || exit /b 1

set "BUILD=%CYCLES_BUILD_ROOT%\hip"
if not exist "%CYCLESRX_HIP_SDK%\bin\clang++.exe" (
  echo [build-hip] HIP SDK not found: %CYCLESRX_HIP_SDK%
  echo            install the HIP SDK / build the toolchain, see docs/06-build-windows.md
  exit /b 1
)

cmake -S "%CYCLES_SRC%" -B "%BUILD%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCYCLESRX_HIP_SDK_5=OFF ^
  -DWITH_CYCLES_DEVICE_CUDA=OFF ^
  -DWITH_CYCLES_DEVICE_OPTIX=OFF ^
  -DWITH_CYCLES_DEVICE_HIP=ON ^
  -DWITH_CYCLES_DEVICE_HIPRT=OFF ^
  -DWITH_CYCLES_HIP_BINARIES=OFF ^
  -DWITH_CYCLES_DEVICE_METAL=OFF ^
  -DWITH_CYCLES_DEVICE_ONEAPI=OFF ^
  -DWITH_CYCLES_HYDRA_RENDER_DELEGATE=OFF ^
  -DWITH_CYCLES_OSL=OFF ^
  -DWITH_CYCLES_EMBREE=OFF ^
  -DWITH_CYCLES_USD=OFF ^
  -DHIP_ROOT_DIR="%CYCLESRX_HIP_SDK%"
if errorlevel 1 exit /b 1

cmake --build "%BUILD%" --config Release -j 8
if errorlevel 1 exit /b 1

rem Standalone builds as a HIP6 client (hipew6 -> amdhip64_6.dll), so we put the shim
rem next to cycles.exe. Otherwise it loads the driver directly and loses the crash
rem workaround. The shim finds the system file on its own, by absolute path.
copy /y "%~dp0..\tools\cyclesrx\hip_shim\amdhip64_6.dll" "%BUILD%\bin\amdhip64_6.dll" >nul
if errorlevel 1 (
  echo [build-hip] warning: could not copy the shim next to cycles.exe
)

echo.
echo [build-hip] done: %BUILD%\bin\cycles.exe
