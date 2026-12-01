# Сборка под Windows

> Статус: **инструкция, ещё не прогонялась целиком**. Проверено только то, что помечено
> «проверено»: MSVC, CMake, Ninja, компиляция пробников. Полная сборка Cycles требует
> скачать прекомпилированные библиотеки Blender (~1.5–2 ГБ) — это первый шаг P2.

## 1. Что уже лежит в проекте

| Инструмент | Путь | Статус |
|---|---|---|
| CMake 4.5.1 | `tools/toolchain/cmake-4.5.1-windows-x86_64/bin/cmake.exe` | проверено |
| Ninja 1.13.2 | `tools/toolchain/ninja/ninja.exe` | проверено |
| LLVM/Clang 17.0.6 | `tools/toolchain/llvm17/bin/clang++.exe` | проверено (`clang version 17.0.6`) |
| MSVC 14.52.37025 | `D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat` | проверено |
| Windows SDK | `10.0.26100.0` | проверено |
| HIP-заголовки 5.7 | `tools/third_party/hip-src/include` (+`amd_detail` из clr 5.7.1) | проверено |
| OpenCL-заголовки | `tools/third_party/opencl-headers` | проверено |
| git-lfs | 3.8.1, в PATH | проверено |

## 2. Окружение для сборки (bash → cmd)

Терминал здесь — git-bash. `vcvars64.bat` — это cmd-скрипт, поэтому все сборки идут через

```bash
MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\path\to\build.bat"
```

Шаблон bat-файла (см. рабочий пример `tools/probe/build_probes.bat`):

```bat
@echo off
call "D:\VisualStudio\VC\Auxiliary\Build\vcvars64.bat" >nul
set PATH=C:\Users\gxcea\Projects\Clang\CyclesRx\tools\toolchain\cmake-4.5.1-windows-x86_64\bin;%PATH%
set PATH=C:\Users\gxcea\Projects\Clang\CyclesRx\tools\toolchain\ninja;%PATH%
cd /d "%~dp0"
...
```

## 3. Cycles standalone

Важно: в скачанном tarball `lib/` — пустые каталоги (библиотеки в git-lfs, в архив не
попадают). Поэтому либо клонируем репозиторий, либо добавляем `lib` как submodule в нашу
распакованную копию.

```bash
# вариант 1: клон (рекомендуется для сборки)
git clone --branch v5.3.0 https://projects.blender.org/blender/cycles.git ~/Projects/Clang/CyclesRx/build/cycles-src
cd ~/Projects/Clang/CyclesRx/build/cycles-src
python src/cmake/make_update.py          # скачивает lib/windows_x64 (git-lfs)

# конфигурация
cmake -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DWITH_CYCLES_DEVICE_CUDA=OFF \
  -DWITH_CYCLES_DEVICE_OPTIX=OFF \
  -DWITH_CYCLES_DEVICE_HIP=ON \
  -DWITH_CYCLES_DEVICE_ONEAPI=OFF \
  -DWITH_CYCLES_DEVICE_METAL=OFF \
  -DWITH_CYCLES_HIP_BINARIES=OFF \
  -DWITH_CYCLES_OSL=OFF \
  -DWITH_CYCLES_EMBREE=OFF
cmake --build build -j 8
```

`WITH_CYCLES_HIP_BINARIES=OFF` — важно на первом этапе: не пытаемся собрать fatbin'ы
всеми `hipcc`, а включаем JIT (`CYCLES_HIP_ADAPTIVE_COMPILE=1`), которому всё равно, какой
у нас компилятор — найдёт `hipcc` в `HIP_PATH`.

Запуск:

```bash
CYCLES_HIP_ADAPTIVE_COMPILE=1 HIP_PATH=C:/path/to/hip \
  ./build/bin/cycles.exe --device HIP --samples 32 --output out.png scene.xml
```

(Флаги `cycles` сверить с `cycles --help` — у standalone свой набор.)

## 4. Blender 5.3 с нашим Cycles

```bash
git clone --branch v5.3.0 https://projects.blender.org/blender/blender.git build/blender-src
cd build/blender-src
python build_files/utils/make_update.py
make update
make -j 8            # или cmake -B build && cmake --build build
```

На Windows `make` — это GNUmakefile из репозитория (нужен bash), он сам зовёт cmake.
Собранный Cycles подключается к Blender как обычная библиотека; наши патчи правим в
`build/blender-src/intern/cycles`, затем `cmake --build build --target cycles`.

## 5. OpenCL ICD (нужно для baseline Blender 2.93)

На этой машине `amdocl64.dll` лежит в DriverStore, но **не зарегистрирован** как ICD,
поэтому OpenCL-приложения GPU не видят. Два способа:

1. Переустановить драйвер AMD, выбрав полный пакет (не «Driver Only») — появится
   `C:\Windows\System32\amdocl64.dll` и ключ реестра.
2. Зарегистрировать вручную (права администратора):

```bat
copy "C:\Windows\System32\DriverStore\FileRepository\amdocl.inf_amd64_5fda89f051c7bb83\amdocl64.dll" C:\Windows\System32\
reg add "HKLM\SOFTWARE\Khronos\OpenCL\Vendors" /v "C:\Windows\System32\amdocl64.dll" /t REG_DWORD /d 0 /f
```

После этого проверять: `tools/probe/probe_opencl.exe` должен находить платформу без
указания пути к DLL.

## 6. Известные грабли

- **MSYS-пути**: нативные программы (cl.exe, cmake, ninja) не понимают `/c/...` —
  передавать `C:/...`.
- **`cmd //c`** в git-bash иногда открывает интерактивный cmd; надёжнее
  `MSYS2_ARG_CONV_EXCL='*' cmd.exe /c "C:\abs\path\script.bat"`.
- **vcvars64** нужен каждый раз в новом cmd-процессе; в bat-файле — первой строкой.
- **git-lfs** обязателен: без него `lib/` останется пустым, и CMake упадёт на поиске TBB.
- **Python без pip**: системный Python 3.14.9 без pip; скрипты Blender используют свой
  Python (bundled), поэтому для `make update` хватает stdlib.
