@echo off
rem Build Cycles standalone in the CPU configuration (correctness reference).
call "%~dp0env.bat" || exit /b 1

set "BUILD=%CYCLES_BUILD_ROOT%\cpu"

cmake -S "%CYCLES_SRC%" -B "%BUILD%" -G Ninja ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DCMAKE_C_COMPILER=cl ^
  -DCMAKE_CXX_COMPILER=cl ^
  -DWITH_CYCLES_DEVICE_CUDA=OFF ^
  -DWITH_CYCLES_DEVICE_OPTIX=OFF ^
  -DWITH_CYCLES_DEVICE_HIP=OFF ^
  -DWITH_CYCLES_DEVICE_HIPRT=OFF ^
  -DWITH_CYCLES_DEVICE_METAL=OFF ^
  -DWITH_CYCLES_DEVICE_ONEAPI=OFF ^
  -DWITH_CYCLES_HYDRA_RENDER_DELEGATE=OFF ^
  -DWITH_CYCLES_OSL=OFF ^
  -DWITH_CYCLES_EMBREE=OFF ^
  -DWITH_CYCLES_USD=OFF ^
  -DZLIB_INCLUDE_DIR="%CYCLES_SRC%\lib\windows_x64\zlib\include" ^
  -DZLIB_LIBRARY="%CYCLES_SRC%\lib\windows_x64\zlib\lib\libz_st.lib"
if errorlevel 1 exit /b 1

cmake --build "%BUILD%" --config Release -j 8
if errorlevel 1 exit /b 1

echo.
echo [build-cpu] done: %BUILD%\bin\cycles.exe
