# CI: сборка ядра `kernel_gfx803` на релиз Blender

Задача, которую это закрывает: «обновился Blender — через день есть новый
комплект», вместо ручной пересборки на машине разработчика.

## Что здесь есть

| Файл | Назначение |
|---|---|
| `.github/workflows/kernel-gfx803.yml` | workflow: триггеры, шаги, артефакты, релиз |
| `tools/cyclesrx/ci/kernel_job.py` | вся работа: мета → сборка → установка → проверки → упаковка → манифест |

Сборка идёт через `build_kernel.py --patches auto`: он копирует исходники Cycles
из установленного Blender в `build/tmp/kernel-src` и накладывает kernel-патчи
(`0005` объёмы, `0006`/`0007` тени). Без этого ядро соберётся «чистым» и тени на
плоских гранях будут неверными — именно это поймал первый полный прогон.

Каждая проверка (`--check`) запускается **отдельным процессом Blender**:
`verify_features.py` принимает только один `--only-*` за раз, иначе второй флаг
молча игнорируется.

`kernel_job.py` запускается и руками — это же и локальный сценарий
«пересобрать после обновления Blender»:

```bash
# что уже собрано и совпадает ли с текущим blender.exe
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --skip-build --check none --no-package

# полный цикл с проверкой теней
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow

# несколько проверок сразу (shadow + cryptomatte)
python tools/cyclesrx/ci/kernel_job.py --blender blender-test --check shadow --check cryptomatte

# принудительно пересобрать и прогнать всё
python tools/cyclesrx/ci/kernel_job.py --blender "C:/Program Files/Blender Foundation/Blender 5.3" --force --check full
```

Коды возврата: `0` — ядро собрано и проверки прошли, `2` — сборка/проверка
провалилась, `3` — нет тулчейна или каталога Blender.

## Раннер

Раннер — та же машина с RX 580: сборка ядра упирается в clang 17 (LLVM ≥ 18 не
знает gfx803), а проверки — в реальный GPU. Регистрация (один раз, от админа):

```powershell
mkdir C:\actions-runner; cd C:\actions-runner
Invoke-WebRequest -Uri https://github.com/actions/runner/releases/latest/download/actions-runner-win-x64.zip -OutFile runner.zip
Expand-Archive runner.zip -DestinationPath .
.\config.cmd --url https://github.com/<owner>/<repo> --token <RUNNER_TOKEN> `
             --labels self-hosted,windows,x64,gfx803 --name rx580-gfx803 --runasservice
```

Метки в workflow: `[self-hosted, windows, x64, gfx803]` — если метки не
совпадут, задача просто не найдёт раннер.

Что должно быть на раннере (см. `docs/06`):

- HIP SDK 5.7.1 в `%CYCLESRX_HIP_SDK%` (clang 17 + device-libs; драйвер не нужен);
- STL от VS 17.8 в `tools/third_party/msvc-stl-1438` (лежит в репозитории);
- `zstd_compress.exe` в `build/hip/bin` (собирается вместе с Cycles);
- установленный Blender с исходниками Cycles в `scripts/addons_core/cycles/source`
  (в Windows-релизе они поставляются) и права на запись в его каталог — джоба
  ставит ядро в `lib` и шим рядом с `blender.exe`;
- Python 3.10+ в PATH.

## Как это стыкуется с установщиком

Джоба не заменяет `cyclesrx.ps1`: она собирает и проверяет комплект, а установку
на пользовательской машине по-прежнему делает установщик (мета ядра, отказ на
чужой версии, `-Revert`). Артефакты (`kernel_gfx803.fatbin.zst` + `.meta.json` +
`manifest.json` + zip) можно положить в `dist/CyclesRX/files/` и раздавать как
обычный комплект.

## Что считается успехом

- `manifest.json`: `verify_ok: true`, `kernel_sha256`, версия Blender;
- в `verify.log` есть `CYCLESRX_RESULT: OK` и строки `CYCLESRX_CHECK:` со
  статусами `OK`/`SKIP`;
- ядро в `dist/ci/` совпадает по sha256 с тем, что попало в zip.
