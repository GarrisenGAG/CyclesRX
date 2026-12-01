@echo off
rem Сборка Cycles standalone в CPU-конфигурации (эталон корректности).
call "%~dp0env.bat" || exit /b 1

set "BUILD=%CYCLES_BUILD_ROOT%\cpu"

cmake -S "%CYCLES_SRC%" -B "%BUILD%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DWITH_CYCLES_DEVICE_CUDA=OFF ^
  -DWITH_CYCLES_DEVICE_OPTIX=OFF ^
  -DWITH_CYCLES_DEVICE_HIP=OFF ^
  -DWITH_CYCLES_DEVICE_HIPRT=OFF ^
  -DWITH_CYCLES_DEVICE_METAL=OFF ^
  -DWITH_CYCLES_DEVICE_ONEAPI=OFF ^
  -DWITH_CYCLES_HYDRA_RENDER_DELEGATE=OFF ^
  -DWITH_CYCLES_OSL=OFF ^
  -DWITH_CYCLES_EMBREE=OFF ^
  -DWITH_CYCLES_USD=OFF
if errorlevel 1 exit /b 1

cmake --build "%BUILD%" --config Release -j 8
if errorlevel 1 exit /b 1

echo.
echo [build-cpu] готово: %BUILD%\bin\cycles.exe
