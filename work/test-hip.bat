@echo off
rem Смоук-тест: рендер сцены Cycles standalone на HIP (gfx803).
rem Использование: test-hip.bat [scene.xml] [samples]
setlocal
call "%~dp0env.bat" || exit /b 1

set "BIN=%CYCLES_BUILD_ROOT%\hip\bin\cycles.exe"
if not exist "%BIN%" (
  echo [test-hip] нет %BIN% — сначала work\build-hip.bat
  exit /b 1
)

set "SCENE=%~1"
if "%SCENE%"=="" set "SCENE=%CYCLES_SRC%\examples\scene_monkey.xml"
set "SAMPLES=%~2"
if "%SAMPLES%"=="" set "SAMPLES=32"

set "OUT=%CYCLESRX_ROOT%\build\tmp\hip_test_%%s.png"
echo [test-hip] scene=%SCENE% samples=%SAMPLES%
echo [test-hip] device list:
"%BIN%" --help | findstr /i "device"
"%BIN%" --device HIP --samples %SAMPLES% --output "%OUT%" "%SCENE%"
echo [test-hip] exit=%ERRORLEVEL%
endlocal
