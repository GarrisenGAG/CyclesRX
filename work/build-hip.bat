@echo off
rem Сборка Cycles с HIP-бекендом под gfx803 (после установки тулчейна и патчей).
call "%~dp0env.bat" || exit /b 1

set "BUILD=%CYCLES_BUILD_ROOT%\hip"
if not exist "%CYCLESRX_HIP_SDK%\bin\clang++.exe" (
  echo [build-hip] HIP SDK не найден: %CYCLESRX_HIP_SDK%
  echo            поставь HIP SDK / собери тулчейн, см. docs/06-build-windows.md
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

rem Standalone собран как HIP6-клиент (hipew6 -> amdhip64_6.dll): кладём шим
rem рядом с cycles.exe, иначе он загрузит драйвер напрямую и потеряет обход
rem падений. Системный файл шим находит сам, по абсолютному пути.
copy /y "%~dp0..\tools\cyclesrx\hip_shim\amdhip64_6.dll" "%BUILD%\bin\amdhip64_6.dll" >nul
if errorlevel 1 (
  echo [build-hip] предупреждение: не удалось положить шим рядом с cycles.exe
)

echo.
echo [build-hip] готово: %BUILD%\bin\cycles.exe
