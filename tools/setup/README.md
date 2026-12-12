# CyclesRX-Setup.exe — графический установщик

Один exe: внутри лежат ядро `kernel_gfx803.fatbin.zst`, мета и шим
`amdhip64_6.dll`. Ничего не скачивает и не требует .NET сверх того, что уже есть
в Windows 10/11 (нужен .NET Framework 4.x, он стоит по умолчанию).

## Что умеет

- находит установленный Blender сам: Program Files, `Blender Foundation`,
  библиотеки Steam, `%LOCALAPPDATA%\Programs`, переносной каталог `blender-test`
  рядом с exe;
- показывает версию Blender и сверяет её с метой ядра, при расхождении
  предупреждает и спрашивает подтверждение;
- ставит шим рядом с `blender.exe` и ядро в `scripts/addons_core/cycles/lib`,
  старые файлы кладёт в `.cyclesrx\backup` и пишет `setup.ini`;
- по галочке снимает гейт вьюпортного interop в `blender.exe`, копию держит
  рядом (`blender.exe.cyclesrx-orig`);
- удаляет комплект: возвращает файлы из копий, снимает патч, чистит `.cyclesrx`;
- если каталог Blender защищён, кнопка «От администратора» перезапускает
  установщик с повышением прав.

## Тихий режим

Нужен для проверок и CI, окно не открывается.

```
CyclesRX-Setup.exe /selftest [каталог]
CyclesRX-Setup.exe /install <каталог> [/force] [/patch] [/quiet]
CyclesRX-Setup.exe /uninstall <каталог> [/quiet]
```

`/selftest` печатает найденный каталог, версию, совпадение меты, стоит ли
комплект, пропатчен ли `blender.exe` и есть ли права на запись. `/force` снимает
проверку версии, `/patch` снимает гейт interop.

Коды возврата: `0` — успех, `2` — отказ (версия, мета, не найден Blender),
`3` — ошибка ввода-вывода.

## Сборка

```cmd
tools\setup\build_setup.cmd
```

Скрипт берёт `csc.exe` из .NET Framework, ресурсы — из `dist\CyclesRX\files`
(сначала соберите комплект: `python tools\cyclesrx\package.py`), и кладёт
результат в `dist\CyclesRX-Setup-1.0.0.exe`. Исходник один — `Setup.cs`:
детект Blender, патчер по сигнатуре, установка с бэкапами, WinForms-окно и
тихий режим.

Патчер ищет функцию `HIPDevice::should_use_graphics_interop` по 28-байтной
сигнатуре, поэтому на другой сборке Blender он честно откажется патчить и
скажет об этом в логе. Откат — копия `blender.exe.cyclesrx-orig`.
