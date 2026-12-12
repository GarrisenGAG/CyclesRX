# Cycles на gfx803 (Polaris): полное досье — что работает, что падает, что проверено

> Документ для внешнего разбора. Всё описанное — результат реальных запусков на
> одной машине, с командами и цифрами. Задача: найти причину/обход падений
> драйвера (раздел 6) так, чтобы решение работало **именно на этом железе**,
> без переустановки ОС и без второй видеокарты.

**Как читать:** §1–2 — что за система и что уже работает; §5–6 — суть проблемы
(последовательность запусков, дизассемблер, адреса записи); §7 — все проведённые
эксперименты с числами и что ими исключено; §8 — прочие грабли (тулчейн, Blender,
установщик); §9 — что осталось проверить; §10 — ограничения; §11 — вопросы,
на которые нужен ответ; **§12 — второй раунд: минимальный репродьюсер, VEH-дамп,
сравнение с мини-ядром и точная локализация (читать в первую очередь)**; §13 —
карта файлов. Если времени мало — читать §12, §6.4 и §11.

---

## English abstract (for a quick read)

Goal: make Cycles (Blender 5.3, Steam build) render on an AMD RX 580 2048SP —
`gfx803` (Polaris), which AMD removed from ROCm ≥ 4.5 and LLVM ≥ 18.

Working: a 48 KB shim `amdhip64_6.dll` (125 exports = exactly what Blender's
hipew6 requires; 101 generated forwarders to the driver's HIP 5.7 runtime, 24
local implementations for `hipGetDevicePropertiesR0600`, attribute/version
spoofing, and HIP5↔HIP6 struct/enum translation) plus a precompiled
`kernel_gfx803.fatbin.zst` built with clang 17 from the sources Blender ships.
Result: the GPU device appears in Cycles, F12 renders, viewport renders, and a
12-feature test scene matches CPU (max diff 0.0196 ≈ 5/255, 0.02 % pixels).

Hard blocker (now fixed, see §12.8): **≈56 % of processes crashed** with an access violation *inside*
`amdhip64.dll` (HIP 5.7) at a **fixed** offset `+0x3a8d72`, always on the **same
launch** — the first `kernel_gpu_prefix_sum` (launch #7 of the identical
sequence, grid=(1,1,1), block=(1024,1,1), shared=0), from
`PathTraceWorkGPU::compute_sorted_queued_paths`. In successful runs the very
same launch passes. Faulting instruction is a `lock xadd [rcx+8]` reference-count
increment on a bogus `std::shared_ptr`-like object; the written address is always
`0x<heap-hi32>00000000 + 8` (low 32 bits of the pointer are zero).

Ruled out (measured, n≥8 each, see §7): single stream, launch serialization,
sync-after-every-launch, sync copies, no host-mapped memory, runtime warm-up,
`hipDeviceLmemResizeToMax` removal, single-thread render, raw ELF vs clang
bundle, legacy `hipExtModuleLaunchKernel`/`hipHccModuleLaunchKernel`, kernel
metadata warm-up. No GPU watchdog/TDR dumps are produced today (they exist only
from an unrelated earlier session). The same offset was observed in a standalone
Cycles build with the *native* HIP 5 API (no shim), so this is not caused by the
shim's struct translation.

Round 2 (see §12) turned this into a precise instrument: a 60-line C reproducer
(`tools/cyclesrx/repro/`, 1.5 s per process) loads the same gfx803 code object and
launches one kernel. Results: `hipModuleLoadData`, `hipModuleGetFunction` and
`hipStreamSynchronize` are **always** fine (12/12), only the **launch** fails
(1/12). Every kernel that takes `global_buffer` (device pointer) arguments fails
8/8 — `shade_surface`, `init_from_camera`, `intersect_closest`,
`queued_paths_array`, `shade_background` — while `integrator_reset`, whose only
argument is `by_value`, survives 8/8. A VEH dump (RtlVirtualUnwind) shows the
driver's argument-teardown loop at `amdhip64+0x3BED70` calling
`release()` (`+0x3A8D72`) on an array entry equal to the real object pointer
`0x1E4E50A3100` **with its low dword zeroed** (`0x1E400000000`). `extra` is not
supported by this driver at all (`hipErrorInvalidValue` for 20/24/32/280 bytes;
an earlier "12/12" reading was a false positive because the launch return code
was not checked). Metadata parsed from the code object: all 78 Cycles kernels
carry COV5 hidden args, `kernarg_segment_size` 264..400; a minimal 3-arg kernel
built with the same clang has kernarg 20 and **no** hidden args and never crashes
(8/8) — while the *same* 5-line kernel, forced to call `__ockl_get_local_size()`
(which makes clang emit the same 15 hidden args, kernarg 280), crashes 7/8. The
trigger is therefore the presence of COV5 hidden args in the code object, not
Cycles, not module size, not the argument types. Alternate runtimes are a dead
end: `amdhip64_7.dll` from rocm_sdk_core 7.2 crashes inside `DllMain`, and the
2023 build of `amdhip64.dll` bundled in the HIP SDK 5.7.1 installer crashes during
init — only the runtime shipped with the installed KMD works, and Polaris cannot
get a newer driver. Remaining options: a COV4 code object (needs a patched `hip.bc`
module flag) or an AMD bug report, for which an 8 KB reproducer now exists.

---

## 1. Железо и софт (точно)

| Что | Значение |
|---|---|
| GPU | AMD Radeon RX 580 2048SP, **gfx803** (Polaris 20), 4 ГБ, единственная карта в системе, она же выводит изображение |
| CPU | Intel Xeon E5-2650 v2, 8 ядер / 8 потоков |
| RAM | 31.9 ГБ |
| ОС | Windows 11 Pro, build **26200**, 10.0.26200 |
| Драйвер AMD | 31.0.21925.1001 (Adrenalin), `amdhip64.dll` **10.0.3584.0**, 19 435 536 Б, md5 `60838d28c30b1204d5bc57230f90b317` |
| HIP-рантайм | версия **50731541** (HIP 5.7), лежит в `C:\Windows\System32\amdhip64.dll`; другой копии на диске нет (DriverStore — тот же файл) |
| Blender | **5.3.0**, hash `02f0899d78e3`, Steam-сборка: `C:\Program Files (x86)\Steam\steamapps\common\Blender` |
| Компилятор ядра | clang 17.0.6 из HIP SDK 5.7.1 (`C:\Program Files\AMD\ROCm\5.7`), только ROCm-компоненты, без драйвера; STL от VS 17.8 |
| Сборка шима | MSVC (`D:\VisualStudio`), x64 |
| TDR | `TdrDelay=8`, `TdrLevel=3` (`HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers`) |

Важно: **второй видеокарты нет**, поэтому «вынести вывод на другую карту» как
эксперимент недоступно. Переустановка ОС неприемлема.

---

## 2. Что уже работает (проверено запусками)

Blender **не пересобирается** и `blender.exe` **не патчится**. Добавляются два файла:

```
<Blender>\amdhip64_6.dll                                              (48–52 КБ, шим)
<Blender>\5.3\scripts\addons_core\cycles\lib\kernel_gfx803.fatbin.zst (1.53 МБ, ядро)
<Blender>\.cyclesrx\manifest.json                                     (что добавлено, бэкапы)
```

Проверено:

| Проверка | Результат |
|---|---|
| устройство в Cycles | `AMD Radeon RX 580 2048SP` появляется как **HIP** и включается |
| F12 / `blender -b` | рендерит; сцена из 12 функций проходит целиком |
| вьюпорт | `Rendered` рендерит на GPU (за 18-секундную GUI-сессию — **1288 запусков ядер**) |
| компоузер, денойз OIDN (CPU), пассы, motion blur, волосы, point cloud, объём, subdivision, shadow catcher, light tree, image-текстуры | всё ✅ в одной сцене |
| точность против CPU | 320×200×32 spp: **max 0.0196 (≈5/255), mean 1.8·10⁻⁵, выше порога 0.02 % пикселей** |
| скорость | та же сцена: GPU **4.64 с**, CPU 7.97 с (1.7×); 64×64×4 spp: GPU 1.95 с (разброс 1.95–48 с из-за драйвера), CPU 4.90 с |
| установщик | находит Blender (Steam VDF/реестр/типовые пути), ставит, проверяет рендером, `-Revert` полностью откатывает (после отката CPU-рендер даёт те же mean/peak, 19 чужих `kernel_gfx*.fatbin.zst` целы) |

Ядро: собрано из `.../5.3/scripts/addons_core/cycles/source` (Blender поставляет
исходники ядра!), clang 17, флаги `-x hip --offload-arch=gfx803 --cuda-device-only
-O2 … -D CCL_NAMESPACE_BEGIN= -D CCL_NAMESPACE_END= -D HIPCC -D WITH_NANOVDB`,
плюс обязательные `-mllvm -amdgpu-early-inline-all=true -mllvm
-amdgpu-function-calls=false`. Итог: ELF 9 821 736 Б, `.zst` 1 565 187 Б,
**78 точек входа** `kernel_gpu_*` (156 записей в dynsym). Для сравнения: штатный
`kernel_gfx1030.fatbin.zst` — 1 088 711 Б.

---

## 3. Как устроен шим `amdhip64_6.dll` (суть, без лишнего)

Blender 5.3 собран с **hipew6**: грузит `amdhip64_6.dll`, требует **ровно 125**
функций и символ `hipGetDevicePropertiesR0600`. Драйверный `amdhip64.dll` (HIP 5.7)
экспортирует **124 из 125** — не хватает только `hipGetDevicePropertiesR0600`.
Поэтому полный слой совместимости не нужен.

- **101 форвардер** сгенерирован из typedef'ов `hipew.h` на C (не через `.def` —
  линковщик MSVC из тулчейна отказывается принимать `name=amd64.name`, LNK2001).
  Компилятор проверяет сигнатуры.
- **24 локальные функции**:
  - `hipGetDevicePropertiesR0600` — две раскладки `hipDeviceProp_t` (HIP5 и HIP6)
    в разных TU, обмен через нейтральную `rx_props`. Сверено с живым драйвером:
    `gcnArchName` в HIP5-раскладке по смещению **396**;
  - `hipDeviceGetAttribute` — значения из свойств устройства (часть атрибутов
    HIP 5.7 не поддерживает и возвращает ошибку: `TotalGlobalMem`,
    `PciDomainID`), плюс подмена compute capability на **10.0** для `gfx80x`
    (иначе апстрим-гейт `major >= 10` не пускает Polaris);
  - `hipDriverGetVersion` — отдаёт **60241512** (реальный 50731541 пишется в лог);
  - `hipDrvMemcpy2DUnaligned`, `hipMemcpyParam2D(Async)`, `hipDrvMemcpy3D(Async)`,
    `hipPointerGetAttributes` — **перекладка `hipMemoryType`** (HIP5: Host=0,
    Device=1, Array=2, Unified=3, Managed=4; HIP6: Unregistered=0, Host=1,
    Device=2, Managed=3, Array=10, Unified=11) и `HIP_MEMCPY3D`
    (`unsigned int` → `size_t`). Без этого падали image-текстуры:
    `hipErrorInvalidValue` в `hipDrvMemcpy2DUnaligned`;
  - `hipStreamCreate*`, `hipStreamSynchronize`, `hipMemcpy*Async`,
    `hipMemset*Async`, `hipModuleLoadData`, `hipModuleGetFunction`,
    `hipModuleLaunchKernel`, `hipInit`, `hipCtxCreate` — режим совместимости и
    диагностика (см. §7).
- Режим совместимости по умолчанию: `hipStreamDefault` вместо non-blocking,
  синхронные копии вместо async, поллинг `hipStreamQuery` вместо
  `hipStreamSynchronize` (в standalone-порте это давало более стабильный рендер).

Переменные окружения шима: `CYCLESRX_HIP_COMPAT`, `_LOG` (0/1/2), `_SERIALIZE`,
`_SINGLE_STREAM`, `_NO_HOSTMAP`, `_CC_SPOOF`, `_WARMUP`, `_NO_LMEM_RESIZE`,
`_SYNC_LAUNCH`, `_WARM_KERNELS`, `_LAUNCH_API=ext|hcc`, `_RUNTIME=<путь к dll>`.

---

## 4. Как это воспроизвести (команды)

```bat
:: шим
python tools\cyclesrx\hip_shim\gen_shim.py
cmd /c tools\cyclesrx\hip_shim\build_shim.bat

:: ядро из исходников установленного Blender (~8 мин)
python tools\cyclesrx\build_kernel.py --blender "C:\Program Files (x86)\Steam\steamapps\common\Blender" ^
       --out build\tmp\kernel_gfx803_elf.fatbin.zst

:: комплект и установка
python tools\cyclesrx\package.py --kernel build\tmp\kernel_gfx803_elf.fatbin.zst
dist\CyclesRX\Install-CyclesRX.cmd            :: + -DryRun / -Revert

:: измерения
bash tools\cyclesrx\test_stability.sh 16      :: доля успешных процессов
bash tools\cyclesrx\diag_crash_sites.sh 8     :: смещение RIP, адрес записи, последний kernel
bash tools\cyclesrx\verify_features_gpu.sh 6  :: сцена на 12 функций + сравнение с CPU
```

Самотест внутри Blender: `tools/cyclesrx/selftest.py` (печатает
`CYCLESRX_RESULT: OK|FAIL ...`). Диагностика: `%TEMP%\cyclesrx-hip.log`,
`%TEMP%\blender.crash.txt`.

---

## 5. Где именно ломается: последовательность

Логи шима с `CYCLESRX_HIP_LOG=2` (полный список запусков) показывают **идентичную**
последовательность первых семи запусков в каждом прогоне:

| # | kernel | grid | block | shared |
|---|---|---|---|---|
| 1 | `kernel_gpu_integrator_shade_surface` | (1,1,1) | (1024,1,1) | 0 |
| 2 | `kernel_gpu_integrator_reset` | (1024,1,1) | (1024,1,1) | 0 |
| 3 | `kernel_gpu_integrator_init_from_camera` | (63,1,1) | (1024,1,1) | 0 |
| 4 | `kernel_gpu_integrator_intersect_closest` | (63,1,1) | (1024,1,1) | 0 |
| 5 | `kernel_gpu_integrator_queued_paths_array` | (63,1,1) | (1024,1,1) | 4100 |
| 6 | `kernel_gpu_integrator_shade_background` | (53,1,1) | (1024,1,1) | 0 |
| **7** | **`kernel_gpu_prefix_sum`** | **(1,1,1)** | **(1024,1,1)** | **0** |

- В **успешном** прогоне эта же седьмая строка проходит, и дальше идут ещё 34
  запуска (всего 41), `prefix_sum` встречается **3 раза** и все три успешны.
- В **падающем** прогоне падение происходит **внутри седьмого запуска**
  (`prefix_sum`), в 12 зафиксированных падениях — одна и та же позиция, одно и
  то же значение grid/block/shared.

### 5.1 Уточнение (эксперимент с прогревом, `CYCLESRX_HIP_WARM_PREFIX=1`)

Поскольку `prefix_sum` — седьмой запуск, была гипотеза «виновато состояние,
оставленное первыми шестью». Прогрев переносит запуск `prefix_sum` **в момент
`hipModuleGetFunction`**, то есть до всех остальных запусков. Результат:

| Режим | n | Успехов | Что видно в логе |
|---|---|---|---|
| без прогрева | 54 | 30 (56 %) | падение на 7-м запуске, имя `prefix_sum` |
| с прогревом | 12 | 3 (25 %) | падения **при 0 запусках**: процесс умирает внутри прогрева, ещё до первого настоящего запуска |
| с прогревом + `LOG=2` | 6 | 1 | 5 падений, у всех «запусков до падения = 0», `RIP+0x3a8d72` |

Следствия, которые надо принять как факт:

1. Дело **не** в состоянии после первых шести запусков и **не** в очереди/stream:
   падение воспроизводится в «чистом» процессе сразу после загрузки модуля.
2. Триггер — **сам запуск именно этой функции**: перенос на другое место по
   времени ничего не меняет, риск переезжает вместе с запуском.
3. Риск на процесс примерно один: в удачных процессах `prefix_sum` затем
   запускается ещё 2 раза и оба проходят. То есть «первый запуск функции в
   процессе» — точка принятия решения (похоже на ленивую инициализацию
   per-function состояния драйвера, где проигравший поток работает с уже
   освобождённым объектом; см. §6.3 — это ровно `++refcount` у `shared_ptr`).
4. Почему выбрана именно эта функция — открытый вопрос (§11, вопрос 2).

Источник вызова (стек Blender, `tools/cyclesrx/selftest.py`, 320×200, 16 spp):

```
amdhip64.dll        hipMemUnmap            (символизация Blender'а: неверно, это середина функции)
amdhip64.dll        hipPeekAtLastError     (то же)
amdhip64.dll        hipModuleLaunchKernelExt
amdhip64.dll        hipModuleLaunchKernel
amdhip64_6.dll      hipModuleLaunchKernel  ← наш шим
blender.exe         ccl::HIPDeviceQueue::enqueue
blender.exe         ccl::PathTraceWorkGPU::compute_sorted_queued_paths
blender.exe         ccl::PathTraceWorkGPU::enqueue_path_iteration
blender.exe         ccl::PathTraceWorkGPU::render_samples
tbb12.dll           tbb::detail::d1::start_for<…>
blender.exe         ccl::PathTrace::render_pipeline
blender.exe         ccl::Session::render_samples
```

В Cycles 5.3 это место выглядит так (`src/integrator/path_trace_work_gpu.cpp`):

```cpp
int sort_buckets = device_scene_->data.max_shaders * num_sort_partitions_;
const DeviceKernelArguments args(&d_counter, &d_prefix_sum, &sort_buckets);
queue_->enqueue(DEVICE_KERNEL_PREFIX_SUM, work_size, args);
```

Сигнатура ядра (`src/kernel/device/gpu/kernel.h:673`):

```cpp
kernel_gpu_prefix_sum(ccl_global int *counter, ccl_global int *prefix_sum,
                      const int num_values)
{ gpu_parallel_prefix_sum(ccl_gpu_global_id_x(), counter, prefix_sum, num_values); }
```

То есть аргументы: два device-указателя (8+8) и int — всего 20 Б kernarg.
`prefix_sum` — единственный в этой последовательности запуск с **маленьким
kernarg и одним блоком на 1024 нити**.

---

## 6. Форензика падения (главное)

### 6.1 Точный блок из лога Blender

```
Error   : EXCEPTION_ACCESS_VIOLATION
Address : 0x00007FFC13018D72
Module  : amdhip64.dll
Thread  : 00004164
```

В другом прогоне: `Address : 0x00007FFC2A568D72`, `Module : amdhip64.dll`,
`Parameters[0] (action) : 0x0000000000000001 (write)`,
`Parameters[1] (address) : 0x000001D700000008`.

### 6.2 Смещение — фиксированное

База модуля берётся из журнала шима (`init: amdhip64.dll=0x…`), и для всех
падений получается **ровно `+0x3a8d72`** (ImageBase DLL `0x180000000` → VA
`0x1803a8d72`). Разброса нет.

### 6.3 Дизассемблер в точке падения (поправка: это `release()`, а не `retain()`)

`llvm-objdump -d --start-address=0x1803a8d60 --stop-address=0x1803a8db8 amdhip64.dll`:

```asm
1803a8d6a:  movq   %rcx, %rbx
1803a8d6d:  movl   $0xffffffff, %edi        ; -1
1803a8d72:  lock
1803a8d73:  xaddl  %edi, 0x8(%rcx)          ; <-- ЗАПИСЬ ЗДЕСЬ: refcount += (-1)
1803a8d77:  subl   $0x1, %edi               ; было 1 → стало 0 ?
1803a8d7a:  jne    0x1803a8d92              ;   нет — выходим
1803a8d7c:  movq   (%rcx), %rdx             ;   да — берём vptr
1803a8d7f:  callq  *0x8(%rdx)               ;   и вызываем деструктор (vtable+8)
1803a8d92:  movq   0x30(%rsp), %rbx
1803a8d97:  movl   %edi, %eax
1803a8d99:  addq   $0x20, %rsp
1803a8d9d:  popq   %rdi
1803a8d9e:  retq
```

Читается однозначно: это **`release()`** — уменьшение счётчика ссылок на объекте
и, если счётчик дошёл до нуля, вызов виртуального деструктора. `retain()` — это
соседняя функция по `+0x3a8da0` (`movl $0x1` / `lock xaddl` / `incl`), и она тут
не участвует.

Отсюда важное следствие для диагноза: **испорчен не объект, а сам указатель на
него** — `rcx = 0x<hi32>00000000`, и запись `[rcx+8]` уходит в несуществующую
страницу. То есть кто-то вызывает `release()` (или разрушает объект, владеющий
им) по указателю, у которого **обнулён младший dword**. Атомарная 8-байтная
запись такого дать не может — это либо 4-байтовая запись нуля в младшую половину
слота указателя, либо поле, прочитанное по неверному смещению.

### 6.4 Адрес записи: всегда «половина указателя»

Собраны все адреса записи из падений:

```
0x1D700000008  0x29A00000008  0x1C600000008  0x1F100000008  0x19A00000008
0x21400000008  0x1C700000008  0x17200000008  0x2A500000008  0x1E500000008
0x20600000008  0x25200000008  0x25500000008  0x26700000008  0x17C00000008
0x1B500000008  0x15500000008  0x1EF00000008  0x19A00000008  0x1D700000008
```

Во всех случаях: **верхние 32 бита — настоящий адрес кучи процесса** (в тех же
процессах потоки/буферы жили в `0x155…0x2A5…`), а **младшие 32 бита — нули**, и
снизу прибавлено 8 (смещение счётчика). Это подпись не «мусора вообще», а
**частично записанного 64-битного указателя** (или указателя, у которого обнулён
нижний dword).

### 6.5 Что исключено на уровне «это GPU повис»

- Сегодняшние ~40 падений **не оставили ни одного** live-kernel-dump.
- `C:\Windows\LiveKernelReports\` содержит `AMD_WATCHDOG` (1 МБ) и `WATCHDOG`
  (0.43–1.07 МБ) + один полный 7.6 ГБ дамп — и все они от **4 декабря**
  17:06–19:49 (эпоха тяжёлых volume-экспериментов), не от 6 декабря.
- В System-логе событий 4101/4102/141 (сброс/остановка дисплея) **нет вообще**.
- Vulkan/OpenCL-стек на этой машине работает (OpenCL-ядро исполнялось стабильно,
  1048.7 GFLOP/s fp32) — значит GPU и «обычные» пути драйвера живы.

Вывод: текущий AV — **host-side баг драйверного рантайма**, не TDR/hang.

### 6.6 Это не наш шим

Тот же офсет `amdhip64+0x3a8d72` наблюдался в **standalone-сборке Cycles 5.3**
(`build/hip/bin/cycles.exe`), собранной с hipew5 (нативный HIP 5 API, без
перекладок структур, с патчем синхронных копий). Значит баг воспроизводится на
«родном» API и не является следствием нашей трансляции.

### 6.7 Не зависит от сцены и устройства

Воспроизводится на дефолтной сцене Blender (куб+лампа+камера) и на сложной сцене
из 12 функций; на 320×200×16 spp, на 64×64×4 spp; при 4 ГБ VRAM и 31.9 ГБ RAM.
То есть это не нехватка памяти и не конкретный шейдер.

---

## 7. Все проведённые эксперименты по стабильности

Базовая линия накоплена из всех прогонов: **30/54 ≈ 56 %** успешных процессов.
Каждый «запуск» = отдельный процесс `blender -b --factory-startup --python
selftest.py` (320×200, 16 spp, денойз, компоузер); успех = `CYCLESRX_RESULT: OK`.

| Конфигурация | n | Успехов | % | Вердикт |
|---|---|---|---|---|
| база (режим совместимости: sync-копии, default stream, поллинг) | 54 | 30 | 56 % | референс |
| `hipStreamNonBlocking` → `hipStreamDefault` (уже в базе) | — | — | — | оставлено |
| один общий stream для всех очередей (`_SINGLE_STREAM=1`) | 8 | 3 | 38 % | хуже, в пределах шума |
| сериализация запусков мьютексом (`_SERIALIZE=1`) | 8 | 4 | 50 % | нет эффекта |
| синхронизация **после каждого** запуска (`_SYNC_LAUNCH=1`) | 8 | 2 | 25 % | **гипотеза «аргументы на стеке» закрыта** |
| без host-mapped памяти (`_NO_HOSTMAP=1`) | 8 | 6 | 75 % | шум (SE ≈ 17 п.п.) |
| без host-mapped + один stream | 8 | 5 | 62 % | шум |
| без `hipDeviceLmemResizeToMax` (`_NO_LMEM_RESIZE=1`) | 8 | 4 | 50 % | нет эффекта |
| прогрев рантайма malloc/memset/sync в `hipInit` (`_WARMUP=1`) | 8 | 5 | 62 % | шум |
| рендер в один поток Blender (`-t 1`) | 8 | 3 | 38 % | хуже, шум |
| ядро сырым ELF вместо clang-bundle | 8 | 4 | 50 % | нет эффекта |
| `hipExtModuleLaunchKernel` (`_LAUNCH_API=ext`) | 24 | 15 | 62 % | **закрыто**: +6 п.п. при SE ≈ 12; кадр медленнее (5–7 с vs 3–4) |
| `hipHccModuleLaunchKernel` (`_LAUNCH_API=hcc`) | 8 | 3 | 38 % | хуже, шум |
| прогрев метаданных функций `hipFuncGetAttribute`+occupancy (`_WARM_KERNELS=1`) | 12 | 5 | 42 % | **закрыто** |
| прогрев `prefix_sum` при загрузке (`_WARM_PREFIX=1`, `n=0`) | 12 | 3 | 25 % | **закрыто**: падение переехало в момент загрузки (см. §5.1) — триггер сам запуск функции |

Что этим **исключено**:

1. Число/тип stream и конкурентность очередей.
2. Гонка в обработке завершения (`hipStreamSynchronize` vs поллинг) — и то, и то.
3. Синхронные vs асинхронные копии, host-mapped/pinned память.
4. Ленивая инициализация контекста/устройства (прогрев) и LDS-резерв.
5. Время жизни `kernelParams` (стек `enqueue()`).
6. Ветка запуска (`hipModuleLaunchKernel` / `…Ext` / легаси `hipExt…` / `hipHcc…`).
7. Формат код-объекта (bundle vs ELF) и число потоков Blender.
8. Ленивая инициализация per-function метаданных.
9. Состояние, оставленное первыми шестью запусками, и привязка к очереди/stream
   (прогрев переносит падение в момент загрузки, §5.1).

Главное, что **не** исключено и на что стоит смотреть: падение вызывает **сам
запуск `kernel_gpu_prefix_sum`**, причём первый в процессе. Всё остальное
(сцена, размер кадра, сэмплы, объёмы) не влияет.

Что ещё **не** проверено: другой рантайм (HIP 6.x/7.x), minidumps + резолв стека,
ядро, собранное с `-O1` / иной code-object version, VRAM-стресс, TdrDelay, «чистая
загрузка» ОС, вторая карта (её нет).

Статистика: при 56 % и n = 8 доверительный интервал ±35 п.п. Чтобы отличать 56 %
от 75 %, нужно ≥ 24–30 запусков на плечо; чтобы поймать 56 % против 40 % —
порядка 130. Одиночная серия 6/8, которая выглядела «находкой», на n = 24
растворилась в 62 % против 56 %.

---

## 8. Остальные проблемы проекта (не про стабильность, но важно знать)

### 8.1 Тулчейн gfx803
- **LLVM ≥ 18 выпилил gfx803** → нужен clang **17** из HIP SDK 5.7.x.
- **MSVC STL новее ~14.4x не компилируется clang 17** (`error STL1000`) → подложен STL
  от VS 2022 17.8 через `-isystem`.
- `--genco` — патч ROCm, которого нет в Windows-сборке clang → собираем через `-c`,
  драйвер принимает clang-bundle (и сырой ELF тоже).
- `ld.lld -shared` непригоден: `hipModuleLoadData` → `hipErrorSharedObjectInitFailed`.
- **Без `-amdgpu-early-inline-all`** драйвер загружает модуль, но выдаёт **чёрный кадр**.
- `GPU_KERNEL_BLOCK_NUM_THREADS`/`MAX_REGISTERS` менять нельзя (1024/64 работают,
  256/128 → `Launch failed`).
- **JIT-хэш ядра считается по всему `src`** (в `CYCLES_KERNEL_PATH`): правка любого
  host-файла → перекомпиляция ядра 3.5–10 мин (в standalone-сборке).

### 8.2 Blender-интеграция
- hipew6 требует `hipGetDevicePropertiesR0600` (в HIP 5.7 нет) и грузит
  `amdhip64_6.dll` (у драйвера — `amdhip64.dll`).
- `hipewHasOldDriver` смотрит **версию файла** DLL: DLL без version-resource
  проходит проверку; `hipSupportsDriver` требует ≥ 60241512 — подменяется.
- Гейт `hipSupportsDevice` (`major >= 10`) — подменяется compute capability.
- **`hipDeviceProp_t` в HIP 6 переставлен** (uuid/luid в начале) — нельзя
  передавать буфер напрямую; нужна перекладка по полям (сверено по смещению
  `gcnArchName = 396` в HIP5).
- **`hipMemoryType` разный** (Array=2 vs 10) и **`HIP_MEMCPY3D` разный**
  (`unsigned int` vs `size_t`) — без перекладки падают image-текстуры
  (`hipErrorInvalidValue in hipDrvMemcpy2DUnaligned`).
- Enum `hipDeviceAttribute_t` в этих заголовках совпал (проверено опросом живой
  карты: 23→8, 87→64, 63→32), но значения всё равно берутся из свойств устройства,
  потому что часть атрибутов HIP 5.7 не поддерживает.
- **MSVC link.exe не принимает forwarders в `.def`** (`name=amd64.name` → LNK2001)
  → форвардеры генерируются на C.
- **JIT в Windows-сборке Blender отключён**: нужен файл
  `lib/kernel_<arch>.fatbin.zst`; ядро собирается из `.../cycles/source`
  установленного Blender. **При смене минорной версии Blender ядро надо
  пересобирать** (другой ABI `KernelGlobals`).
- **Steam-обновление** стирает добавленные файлы → запустить установщик снова.
- PowerShell 5.1: `.ps1` без BOM читается как ANSI и ломается на кириллице;
  `.cmd` с `chcp 65001` и кириллицей ниже — ломается (cmd перечитывает файл).
- Blender 5.3: компоузер переехал на `scene.compositing_node_group` (в 4.x —
  `scene.node_tree`) — самотест поддерживает оба.
- Компоузерные отчёты «compositor=0» в старых логах — артефакт той правки API,
  в финальной версии `compositor=1`.

### 8.3 Из истории standalone-порта (полезно как контекст)
- Компиляция ядра при первом рендере: 3.5 мин (volume-набор ~10 мин).
- Были падения на `sky_texture` + сложный шейдер — лечились патчем
  `shade_volume.h` (albedo безусловно).
- Обход гонки драйвера там же: `render-retry.bat` (повторы процесса),
  «падения всегда ранние, 5–10 попыток дают результат».

---

## 9. Гипотезы, которые ещё живы (с механизмом и тестом)

### H4. Use-after-free/гонка на объекте, который копируется при запуске ядра

Дано: падение — `++refcount` у объекта с «половинчатым» указателем; адрес
записи указывает на блок кучи, где лежал верхний dword настоящего указателя. Это
классика «блок освободили, память переиспользовали, а кто-то ещё держит
`shared_ptr`».

Проверить: включить `LocalDumps` для `blender.exe`
(`HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\blender.exe`,
`DumpFolder=%TEMP%\cyclesrx_dumps`, `DumpType=2`), поймать падение, затем
резолвить адреса стека в «экспорт+смещение» по таблице 554 экспортов
`amdhip64.dll` (скрипт для этого уже есть). Дополнительно — PageHeap для
`blender.exe`: UAF станет падением в момент освобождения.

### H5. Баг конкретной версии рантайма (5.7), починенный в 6.x/7.x

Проверить **без установки драйвера**: шим умеет грузить указанный DLL —
`set CYCLESRX_HIP_RUNTIME=C:\path\amdhip64.dll`. Нужен `amdhip64.dll` из свежего
Adrenalin или HIP SDK 6.x/7.x для Windows. Проверять: (1) `hipGetDeviceCount`,
(2) загрузится ли наш gfx803-ELF (`hipModuleLoadData`), (3) частота падений на
серии из 16–24 запусков. Если новый рантайм откажется грузить gfx803 — это тоже
ответ (тупик по этой ветке).

### H6 — **закрыта**. Триггер — сам запуск `kernel_gpu_prefix_sum`

Гипотеза была: «виновато состояние после первых шести запусков» (в логе видно два
stream-хэндла). Проверка: `CYCLESRX_HIP_WARM_PREFIX=1` запускает `prefix_sum`
сразу при `hipModuleGetFunction`, до всего остального, с `n=0` (безопасно: тело
ядра целиком под `if (num_values >= local_size)`, при `n=0` не исполняется).

Результат: 3/12 успехов, и все падения — **при нуле запусков в журнале**, то есть
процесс умирает внутри прогрева, в самом начале. Значит:

- состояние после первых шести запусков ни при чём;
- привязка к конкретному stream/очереди ни при чём (в compat-режиме все копии и
  запуски и так идут через `hipStreamDefault`);
- **триггер — запуск именно этой функции** (первый её запуск в процессе; в
  удачных процессах последующие два проходят).

### H10. Что в этой функции особенное (новый вопрос)

Надо объяснить, почему ломается именно `kernel_gpu_prefix_sum`:

- аргументы: `(ccl_global int *counter, ccl_global int *prefix_sum, int num_values)`
  — 8 + 8 + 4 = 20 Б kernarg, и это **самый маленький** kernarg в раннем наборе;
- запуск: `grid=(1,1,1)`, `block=(1024,1,1)`, `shared=0`, work_size = `sort_buckets`
  (десятки), то есть больше половины нитей ничего не делают (`num_values <
  local_size` — тело пропускается);
- вызывается из `PathTraceWorkGPU::compute_sorted_queued_paths` (компакция).

Кандидаты: (а) маршалинг маленького kernarg в HIP 5.7; (б) ленивое создание
per-function объекта, который в этот раз освобождается другим потоком;
(в) какой-то путь оптимизации для «заведомо пустого» запуска. Проверяемые
следствия: если дело в kernarg — добавление неиспользуемого 4-го аргумента
(24 Б, кратно 8) или запуск с `extra` вместо `kernelParams` должны менять
частоту; если дело в per-function объекте — смена порядка `hipModuleGetFunction`
(получать `prefix_sum` первым) сместит падение на другую функцию.

### H7. Код-объект (наш clang 17) как триггер
Собрать ядро с `-O1` (Blender сам советует `-O1` для Vega) и/или с другим
`--mcode-object-version`, прогнать 16 запусков на вариант.

### H8. Железо (VRAM/питание)
Стресс VRAM через HIP: аллокация 6 ГБ, запись/чтение с проверкой, 30–60 мин.
Плюс — если появится доступ ко второй gfx803-карте.

### H9. TDR
`TdrDelay` поднять до 60 и перезагрузиться. Приоритет низкий: сегодняшние
падения дампов не оставляют, то есть сброса, похоже, нет.

---

## 10. Ограничения, которые надо соблюсти в решении

1. Работать должно на **этом** железе: одна RX 580 (gfx803), Windows 11 26200,
   драйвер 31.0.21925.1001 (HIP 5.7). Второй карты нет.
2. **Нельзя** требовать переустановки ОС; перезагрузка — можно (согласие есть).
3. **Нельзя** править `blender.exe` и файлы Blender (кроме добавления двух новых
   файлов и манифеста) — иначе ломается штатная работа и обновления.
4. Пользователь — не только автор, но и «обычный пользователь»: решение должно
   ставиться установщиком (`Install-CyclesRX.cmd`) и откатываться (`-Revert`).
5. Драйвер и его файлы не модифицируются; допустима **подмена загрузки** рантайма
   шимом (`CYCLESRX_HIP_RUNTIME`) и добавление своих файлов рядом с Blender.
6. Фоновые рендеры допускают повтор процесса (`Render-Retry.cmd`), интерактив —
   нет: падение в интерактиве теряет сессию.

---

## 11. Вопросы к внешнему разбору

1. Есть ли у `amdhip64.dll` HIP 5.7 на gfx803 **известный** баг с refcount/UAF в
   `hipModuleLaunchKernel` (офсет `+0x3a8d72`), и лечится ли он конкретной
   версией рантайма/флагом? Если да — какой минимальный набор файлов подменить.
2. Почему отказ строго на **первом** `prefix_sum` (седьмой запуск), если
   синхронизация после каждого запуска не помогает, а перенос запуска в момент
   загрузки модуля лишь переносит падение туда же (прогрев, §5.1)? Какие
   структуры драйвера создаются/уничтожаются именно при первом запуске
   конкретной функции (kernarg-шаблон, code-object mapping, «signal»/«queue»
   объекты hsa)?
3. Прогрев `prefix_sum` при загрузке уже проверен и не помог (падение просто
   переехало в момент загрузки, §5.1). Какие **ещё** точки ленивой инициализации
   имеет смысл прогреть или, наоборот, изолировать — до того, как Blender начнёт
   звать `prefix_sum`?
4. Есть ли способ заставить Cycles **не** вызывать `compute_sorted_queued_paths` /
   `prefix_sum` (настройка, env, особенность сцены), и чем это грозит по качеству?
5. Если менять только то, что под нашим контролем (шим), — какие API-последовательности
   стоит попробовать: `hipMemAdvise`/`hipMemPrefetchAsync` перед запуском,
   `hipStreamCreateWithPriority`, `hipGraph*`, `hipModuleLoadDataEx` с опциями,
   `hipFuncSetAttribute`, `hipDeviceSetLimit`? Что из этого реально меняет
   внутренний путь command-submission в HIP 5.7?
6. Какой самый дешёвый способ получить символизированный стек падения без
   установки WinDbg (`cdb` в системе, вероятно, нет) — чтобы понять, какой
   объект освобождён?
7. Приемлемо ли для «обычного пользователя» решение вида «положить рядом с
   Blender свой amdhip64.dll и включить его через env в лаунчере», или лучше
   искать обход в пределах штатного рантайма?

---

## 12. Второй раунд: минимальный репродьюсер и точная локализация

Ниже — то, что удалось выяснить после первого досье. Это меняет постановку задачи:
падение воспроизводится **без Blender и без рендера**, за 1.5 секунды на процесс.

### 13.1 Репродьюсер (инструмент, которого не хватало)

`tools/cyclesrx/repro/repro_prefix.c` (+ `repro_run.py`, `build_repro.bat`):
`hipInit → hipModuleLoadData(наш gfx803 код-объект) → hipModuleGetFunction →
hipMalloc ×2 → один hipModuleLaunchKernel → выход`. Серия из 8–12 процессов
занимает 15–20 секунд, то есть разрешение по частоте в 10–30 раз лучше, чем на
полных рендерах.

| Стадия (`--stage=`) | Что делает | Результат (n=12) |
|---|---|---|
| `load` | только загрузка модуля | 12/12 OK |
| `get` | + `hipModuleGetFunction` | 12/12 OK |
| `sync` | + 5 × `hipStreamSynchronize` | 12/12 OK |
| `launch` | + запуск `kernel_gpu_prefix_sum` | **1/12 OK (92 % падений)** |

То есть загрузка, поиск функции и синхронизация безопасны — ломается **только
запуск**.

### 13.2 Падает любой запуск с device-указателями (n=8 на ядро)

| Ядро первым запуском | OK |
|---|---|
| `kernel_gpu_integrator_shade_surface` | 0/8 |
| `kernel_gpu_integrator_init_from_camera` | 0/8 |
| `kernel_gpu_integrator_intersect_closest` | 0/8 |
| `kernel_gpu_integrator_queued_paths_array` | 0/8 |
| `kernel_gpu_integrator_shade_background` | 0/8 |
| **`kernel_gpu_integrator_reset`** | **8/8** |

Разгадка — в метаданных: у `integrator_reset` **нет ни одного `global_buffer`**
(единственный аргумент — `by_value`), поэтому драйверу нечего искать в таблице
объектов памяти. У остальных есть device-указатели, и именно их teardown падает.

### 13.3 Что говорит VEH (точный виновник)

Шим умеет ставить vectored exception handler (`CYCLESRX_HIP_VEH=1`): он пишет
регистры и стек, развёрнутый по `.pdata` через `RtlVirtualUnwind`. Реальный дамп:

```
VEH: AV ЗАПИСЬ addr=0x1E400000008 rip=amdhip64.dll+0x3A8D72
  rbx=0x1E400000000   rcx=0x1E400000000      <- испорченный указатель
  rdx=0x1E4E50A3100   rbp=0x1E4E50A3100      <- НАСТОЯЩИЙ указатель на объект
  rsi=0x1E4E50FAF80                          <- объект «параметры ядра»
  #01 amdhip64+0x3BED70   #02 amdhip64+0x3BADA4   #03 amdhip64+0x11CAD8
```

Дизассемблер `amdhip64+0x3BED20` показывает, что это **освобождение аргументов
ядра**: три массива указателей с базами `rbp + *(u32*)(rsi+0x34)`,
`+0x38`, `+0x3c` и счётчиками в `*(u32*)(rax+0x40)`, `+0x44`, `+0x48`; для каждой
непустой записи вызывается `release()` (тот самый `+0x3A8D60`, где `edi = -1`).
В массиве лежит `0x1E400000000` = `0x1E4E50A3100` **с обнулённым младшим dword**.

Вывод: драйвер обходит свой массив объектов памяти с неверным счётчиком/шагом и
вызывает `release()` на записи, которой там быть не должно.

### 13.4 Что проверено и не работает

| Попытка | Результат |
|---|---|
| `extra` (упакованный kernarg) 20 / 24 / 32 / 280 байт | **hipErrorInvalidValue во всех случаях** — этот драйвер вообще не принимает `extra` (первый замер «12/12» был ложноположительным: процесс не падал, но запуск не выполнялся; в репродьюсер добавлен `--strict`) |
| пауза 50 / 200 / 1000 мс перед запуском | 0–1/12 — не гонка со временем |
| сначала получить все 78 функций | 0/12 |
| `HIP_LAUNCH_BLOCKING=1` | 0/12 |
| `HIP_ENABLE_DEFERRED_LOADING=0` | 1/12 |
| `AMD_DIRECT_DISPATCH=0` | 0/12 |
| `HIP_FORCE_DEV_KERNARG=1` | 1/12 |
| прогрев `prefix_sum` при загрузке | падение переезжает в момент загрузки (3/12) |
| CPU-эмуляция `prefix_sum` в шиме | эмуляция выполняется (128 значений), но падение переезжает на первый `hipStreamSynchronize` — доказывает, что портятся и остальные запуски |
| VEH-пропуск «мусорного» `release()` | первый AV удаётся пропустить, но следующий AV — **execute** (`ExceptionInformation[0] = 8`) по адресу внутри `amdhip64+0x12292D0`, то есть испорчена уже vtable/указатель на функцию |

### 13.5 Мини-ядро: где проходит граница (гипотеза подтверждена)

Собраны мини-ядра тем же компилятором и тулчейном
(`tools/cyclesrx/repro/mini_prefix.cpp`): форма аргументов `(int*, int*, int)`,
но без зависимостей Cycles — 8 КБ кода.

| Вариант | kernarg | hidden-аргументы | Запуск |
|---|---|---|---|
| мини-ядро, без `__ockl` | **20 Б** | нет | **8/8 OK** |
| мини-ядро, с `__ockl_get_local_size(0)` в неисполняемой ветке | **280 Б** | те же 15, что у Cycles | **0/8 (7 падений + 1 ошибка)** |
| реальное `kernel_gpu_prefix_sum` | **280 Б** | 15 | 0/8 |

Это ключевой результат: **дело не в Cycles и не в размере модуля** — восьмикилобайтное
ядро с hidden-аргументами падает точно так же, а без них работает всегда. Значит
триггер — метаданные код-объекта: наличие hidden-аргументов COV5
(`kernarg_segment_size` 280 вместо 20).

`tools/cyclesrx/gen_kernargs.py` подтверждает: у всех 78 ядер Cycles есть
hidden-аргументы, `kernarg_segment_size` от 264 до 400 Б (272 ×7, 280 ×15,
288 ×17, 392 ×14, 400 ×14, …).

Практическое следствие: обойти это на уровне отдельного ядра нельзя — hidden-аргументы
есть у **всех** ядер Cycles (они появляются из-за использования `blockDim`/`get_local_size`,
которые нужны всему ядру рендера). Остаются только варианты «другой драйвер»,
«другой рантайм» (закрыто, см. 12.7) или «другой формат код-объекта» (COV4).

### 13.6 Другой рантайм: закрыто

| Что пробовали | Результат |
|---|---|
| `amdhip64_7.dll` из `rocm_sdk_core` 7.2 (607 МБ, `repo.radeon.com`) | AV **внутри DllMain** при `LoadLibraryA` (`amdhip64_7.dll+0x4C7FE1`, чтение 0x8660), до `hipInit` — рантайму 7.x нужен драйвер 7.x |
| `amdhip64.dll` из установщика HIP SDK 5.7.1 (`Packages/Drivers/Display/WT6A_INF/AMDOCL/`, 21,7 МБ, сборка от 2023-12-22 — другая, не та, что в системе) | AV в инициализации (`amdhip64.dll+0x44ACD7`, чтение 0x10) |

Вывод: с установленным KMD работает только его собственная сборка рантайма
(`10.0.3584.0`), а переход на более новый драйвер для Polaris недоступен (legacy).
Ветка H5 закрыта.

**Ловушка, на которую я сам наступил (важно для пользователя):** если каталог с
`amdhip64_7.dll` попадает в `PATH`, Blender 5.3 подхватывает его **вместо** нашего
шима (hipew6 перебирает имена `amdhip64_6.dll` → `amdhip64_7.dll`) и падает в его
DllMain — внешне это выглядит ровно как наша проблема, но ею не является. Проверка:
`echo %PATH% | findstr /i rocm`. После чистки `PATH` серия снова дала 6/12 (50 %),
а `Render-Retry.cmd` отрендерил с 3-й попытки.

### 13.7 COV4: падений нет, но считать не годится

Конфликт module flags обойдён: в копии SDK (`tools/cyclesrx/make_cov4_sdk.py`)
флаг `amdgpu_code_object_version` в `amdgcn\bitcode\*.bc` правится с `500` (COV5)
на `400` (COV4) через `llvm-dis` → правка → `llvm-as` (59 файлов), а `bin`,
`include`, `lib` подключаются junction'ами на настоящий SDK. Дальше сборка идёт с
`CYCLESRX_HIP_SDK=<копия>` и `--code-object-version=4`.

Результат на минимальном примере (то же 5-строчное ядро, те же исходники):

| Код-объект | Метаданные | kernarg | hidden | Запуск (n=8) |
|---|---|---|---|---|
| COV5 | `amdhsa.version = [1, 2]` | 280 Б | 15 | **7 падений из 8** |
| **COV4** | `amdhsa.version = [1, 1]` | **80 Б** | **7** | **8/8 OK** |

То есть падения связаны именно с COV5-путём драйвера. **Но** COV4 меняет модель
памяти, и для настоящего ядра это неприемлемо:

| Поле метаданных | COV5 | COV4 |
|---|---|---|
| `private_segment_fixed_size` | **0** | **16 384 Б на поток** |
| `uses_dynamic_stack` | **true** | поля нет |
| `kernarg_segment_size` | 280 | 80 |

В COV5 ядро берёт приватную память из динамического стека (её выделяет рантайм по
`hidden_private_base`), а в COV4 компилятор зашивает статические 16 КБ на поток —
драйвер такую приватную память для gfx803 не предоставляет, отсюда мусор в
вычислениях и подвисания (у пользователя это выглядело как «свет считается
неправильно» и мигание экрана). Поэтому COV4 как рабочий вариант закрыт; файлы и
скрипт оставлены для истории вопроса.

**Закрыто 11 декабря: COV4 для теней не понадобился.** Настоящая причина теней —
не динамический стек, а путь `integrate_intersect_shadow_opaque` →
`scene_intersect_shadow` → внешняя (noinline) `bvh_intersect` из `bvh/traversal.h`:
на gfx803 она возвращает нестабильный результат (два одинаковых прогона
расходятся на 11 % пикселей), из-за чего плоские грани теряют весь прямой свет.
Инлайновый путь прозрачных теней (`bvh/shadow_all.h`) считает верно. Лечение —
патчи `0006-shadow-ray-offset-flat` и `0007-shadow-transparent-path`
(см. `docs/08 §9`).

### 13.8 ИСПРАВЛЕНИЕ: хук `release()` — падений нет, картинка не изменилась

**Что сделано.** В шиме подменяется в памяти одна функция драйвера —
`release()` по `amdhip64+0x3A8D60` (переменная `CYCLESRX_HIP_HOOK_RELEASE`,
по умолчанию включено):

1. на входе в `release()` проверяется указатель: если `(ptr & 0xFFFFFFFF) == 0`
   (ровно наша подпись порчи) или страница не читается (`VirtualQuery`), функция
   возвращает 0, **не трогая память**;
2. во всех остальных случаях управление уходит в трамплин, который выполняет
   скопированный 5-байтовый пролог (`48 89 5C 24 08` — `mov [rsp+8], rbx`) и
   прыгает на `+5`, то есть оригинальный код работает как раньше.

Установка: страница-«шлюз» выделяется рядом с драйвером (`VirtualAlloc` в пределах
±1 ГБ, чтобы влез `E9 rel32`), шлюз делает абсолютный `jmp` на обработчик
(`FF 25 00 00 00 00` + адрес), пролог драйвера патчится на `E9 rel32` на шлюз,
страница возвращается в исходную защиту, `FlushInstructionCache`. Перед патчем
сверяется сигнатура пролога — если драйвер другой сборки, хук просто не ставится
(в журнал пишется «сигнатура не совпала»).

Почему это корректно: мусорный указатель (у которого обнулён младший dword) —
это уже не объект, освобождать там нечего; пропуск даёт лишь утечку одной
структуры драйвера на запуск. Настоящие объекты по-прежнему освобождаются через
трамплин.

**Результаты (та же машина, тот же драйвер, COV5-ядро):**

| Проверка | До хука | С хуком |
|---|---|---|
| серия запусков | 6/12 (50 %) | **12/12, crash=0** |
| паритет с CPU на сцене из 12 функций | `max=0.0196`, `mean=1.8e-5`, 0.02 % пикселей | **точно те же числа** |
| функция-тесты | 12/12 OK | **12/12 OK** |
| скорость (320×200, 32 spp) | 4.64 с | 4.61 с |

В журнале видно сам момент: `release(): пропущен мусорный указатель
0x2B900000000` — то есть то самое значение, которое раньше валило процесс.

**Что это значит.** Падения на gfx803 больше не блокируют работу: GPU-рендер
Cycles стабилен, результат совпадает с прежним (хук влияет только на аварийную
ветку). Ограничение одно: обход привязан к конкретной сборке драйвера
(`amdhip64.dll` 10.0.3584.0) через смещение `+0x3A8D60`; для другой версии нужно
пересчитать смещение (сигнатура пролога проверяется, при несовпадении хук
отключается и мы возвращаемся к прежним 50 %).

### 13.9 Следующие шаги (по цене и вероятности)

1. **COV4-код-объект.** `clang++ -mcode-object-version=4` упирается в конфликт
   module flags с `amdgcn\bitcode\hip.bc` (он COV5). Обход: скопировать каталог
   `bitcode` в temp, поправить в `hip.bc` флаг `amdgpu_code_object_version` через
   `llvm-dis` → правка → `llvm-as` (оба есть в SDK), и собрать ядро с
   `-mcode-object-version=4`, подсунув этот каталог. Это единственный оставшийся
   способ проверить, что дело именно в COV5-пути драйвера.
2. **Отчёт в AMD.** Теперь есть минимальный репродьюсер на 8 КБ и 5 строк исходника
   (`tools/cyclesrx/repro/mini_prefix.cpp` + `mini_hidden.hsaco`) — это готовый
   bug report: «HIP 5.7, gfx803, Windows 11: `hipModuleLaunchKernel` падает в
   `amdhip64+0x3A8D72` при `release()` для ядра, у которого в метаданных есть
   hidden-аргументы COV5; без hidden-аргументов — не падает».
3. **Практика сейчас** — `Render-Retry.cmd`: повтор процесса выводит рендер
   (проверено, 1–4 попытки), интерактив требует перезапуска Blender после падения.
4. ~~Перебрать env-флаги, `extra`, прогревы, stream/sync~~ — закрыто, эффекта нет.

---

## 13. Карта артефактов (где что лежит)

```
CyclesRx/
├── docs/09-blender-integration.md      архитектура интеграции и результаты
├── docs/10-stability-brainstorm.md     брейншторм по стабильности (9 гипотез)
├── docs/11-full-dossier.md             ЭТОТ документ (в §12 — второй раунд)
├── tools/cyclesrx/repro/                минимальный репродьюсер (1.5 с/процесс):
│                                        repro_prefix.c, build_repro.bat, mini_prefix.cpp
├── tools/cyclesrx/repro_run.py          серии запусков репродьюсера + 95% ДИ
├── tools/cyclesrx/gen_kernargs.py       разбор метаданных код-объекта (kernarg-раскладки)
├── tools/cyclesrx/
│   ├── hip_shim/  gen_shim.py, shim.c, props5_tu.c, props6_tu.c,
│   │              gen/shim_forward.c, gen/rx_attrs.h, include/hipew*.h,
│   │              build_shim.bat → amdhip64_6.dll (125 экспортов)
│   ├── build_kernel.py    ядро gfx803 из исходников Blender
│   ├── cyclesrx.ps1       установщик (+ -Revert / -DryRun)
│   ├── selftest.py        самотест (device/рендер/денойз/компоузер/PNG)
│   ├── verify_features.py сцена на 12 функций + сравнение с CPU
│   ├── viewport_check.py  GUI-проверка вьюпорта
│   ├── test_stability.sh  серии запусков и статистика падений
│   ├── diag_crash_sites.sh смещение RIP, адрес записи, последний kernel
│   ├── Render-Retry.cmd    фоновый рендер с повторами (+ принудительный GPU)
│   └── package.py          сборка dist/CyclesRX
├── dist/CyclesRX/         готовый комплект (установщик + files/)
├── patches/cycles-gfx803/ 5 патчей для standalone-сборки Cycles
└── work/cycles/           дерево Cycles 5.3 (для standalone)
```

Логи: `%TEMP%\cyclesrx-hip.log` (шим), `%TEMP%\blender.crash.txt` (стек),
`build/tmp/crashsite/shim_*.log` (последовательности запусков по прогонам).
