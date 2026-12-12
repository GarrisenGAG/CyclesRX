# CI: сборка ядра `kernel_gfx803` на релиз Blender

Смысл: обновился Blender — через день есть новый комплект, руками ничего
собирать не надо.

## Что здесь есть

| Файл | Назначение |
|---|---|
| `.github/workflows/kernel-gfx803.yml` | триггеры, шаги, артефакты, релиз |
| `tools/cyclesrx/ci/kernel_job.py` | мета, сборка, установка, проверки, упаковка, манифест |

Ядро собирается через `build_kernel.py --patches auto`: скрипт копирует исходники
Cycles из установленного Blender в `build/tmp/kernel-src` и накладывает
kernel-патчи (`0005` объёмы, `0006` и `0007` тени). Без них ядро выйдет чистым,
а тени на плоских гранях будут неверными. Первый полный прогон так и поймал
этот дефект.

Каждая проверка (`--check`) идёт отдельным процессом Blender: `verify_features.py`
принимает один `--only-*` за запуск, второй флаг молча теряется.

## Запуск руками

Этот же скрипт запускается руками, это локальный сценарий «пересобрать после
обновления Blender».

```bash
# что уже собрано и совпадает ли с текущим blender.exe
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --skip-build --check none --no-package

# полный цикл с проверкой теней
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow

# несколько проверок сразу
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow --check cryptomatte

# принудительно пересобрать и прогнать всё
python tools/cyclesrx/ci/kernel_job.py --blender "C:/Program Files/Blender Foundation/Blender 5.3" --force --check full
```

Коды возврата: `0` — ядро собрано и проверки прошли, `2` — сборка или проверка
провалилась, `3` — нет тулчейна или каталога Blender.

## Раннер

Раннер — та же машина с RX 580. Сборке нужен clang 17 (LLVM 18 и новее не знают
gfx803), проверкам нужен реальный GPU. Регистрация один раз, от администратора:

```powershell
mkdir C:\actions-runner; cd C:\actions-runner
Invoke-WebRequest -Uri https://github.com/actions/runner/releases/latest/download/actions-runner-win-x64.zip -OutFile runner.zip
Expand-Archive runner.zip -DestinationPath .
.\config.cmd --url https://github.com/<owner>/<repo> --token <RUNNER_TOKEN> `
             --labels self-hosted,windows,x64,gfx803 --name rx580-gfx803 --runasservice
```

Метки в workflow: `[self-hosted, windows, x64, gfx803]`. Не совпали — задача не
найдёт раннер.

Что должно быть на раннере (подробности в `docs/06`):

- HIP SDK 5.7.1 в `%CYCLESRX_HIP_SDK%`: clang 17 и device-libs, драйвер не нужен;
- STL от VS 17.8 в `tools/third_party/msvc-stl-1438`, лежит в репозитории;
- `zstd_compress.exe` в `build/hip/bin`, собирается вместе с Cycles;
- установленный Blender с исходниками Cycles в
  `scripts/addons_core/cycles/source` (в Windows-релизе они есть) и права на
  запись в его каталог: джоба ставит ядро в `lib` и шим рядом с `blender.exe`;
- Python 3.10+ в PATH.

## Как это стыкуется с установщиком

`cyclesrx.ps1` джоба не заменяет. Она собирает и проверяет комплект, установку
на машине пользователя по-прежнему делает установщик со своей метой, отказом на
чужой версии и `-Revert`. Артефакты (`kernel_gfx803.fatbin.zst` с метой,
`manifest.json` и zip) можно положить в `dist/CyclesRX/files/` и раздавать как
обычный комплект.

## Что считается успехом

В `manifest.json` стоит `verify_ok: true` и записаны sha256 ядра и версия
Blender. В `verify_<проверка>.log` есть `CYCLESRX_RESULT: OK` и строки
`CYCLESRX_CHECK:` со статусами `OK` или `SKIP`. Ядро в `dist/ci/` совпадает по
sha256 с тем, что попало в zip.
