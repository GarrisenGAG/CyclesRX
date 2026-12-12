@echo off
rem CyclesRX: render with retries.
rem On gfx803 the HIP 5.7 driver sometimes crashes (access violation in amdhip64) in
rem the completion path, roughly every other attempt. This script restarts cycles.exe
rem until the PNG shows up on disk.
rem
rem Usage:
rem   work\render-retry.bat <scene.xml> [samples] [width] [height] [out.png]
setlocal
call "%~dp0env.bat" >nul || exit /b 1

set "BIN=%CYCLES_BUILD_ROOT%\hip\bin\cycles.exe"
if not exist "%BIN%" (
  echo [render-retry] missing %BIN%, run work\build-hip.bat first
  exit /b 1
)

set "SCENE=%~1"
if "%SCENE%"=="" (
  echo usage: render-retry.bat ^<scene.xml^> [samples] [width] [height] [out.png]
  exit /b 2
)
set "SAMPLES=%~2"
if "%SAMPLES%"=="" set "SAMPLES=16"
set "WIDTH=%~3"
set "HEIGHT=%~4"
set "OUT=%~5"
if "%OUT%"=="" set "OUT=%CYCLESRX_ROOT%\build\tmp\render.png"

set "SIZE="
if not "%WIDTH%"=="" if not "%HEIGHT%"=="" set "SIZE=--width %WIDTH% --height %HEIGHT%"

set "MAX=10"
set "N=0"
:retry
set /a N+=1
if exist "%OUT%" del "%OUT%"
echo [render-retry] attempt %N%/%MAX%: %SCENE%
"%BIN%" --device HIP --samples %SAMPLES% %SIZE% --log-level error --output "%OUT%" "%SCENE%"
if exist "%OUT%" goto done
echo [render-retry] attempt %N% failed ^(driver crash^), retrying...
if %N% LSS %MAX% (
  ping -n 2 127.0.0.1 >nul
  goto retry
)
echo [render-retry] all %MAX% attempts failed
exit /b 1

:done
for %%F in ("%OUT%") do echo [render-retry] OK on attempt %N%: %%~fF ^(%%~zF bytes^)
exit /b 0
