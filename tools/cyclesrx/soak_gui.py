"""Длительный GUI-соак Cycles на gfx803: рендеры по таймеру и замер памяти.

Запуск (GUI-режим, без -b):

    blender.exe --factory-startup --python soak_gui.py -- --duration 480 --interval 5

Скрипт включает HIP-устройство, переводит 3D-вьюпорт в Rendered и каждые
--interval минут рендерит кадр в PNG. На каждый рендер в CSV пишется строка:
время, прошедшие секунды, PrivateBytes и WorkingSet процесса (ctypes + psapi),
число сэмплов, результат. По истечении --duration минут Blender штатно
завершается с кодом 0.

Параметры (только после '--'):
  --duration МИН   сколько всего работать (по умолчанию 60)
  --interval МИН   пауза между рендерами (по умолчанию 5)
  --out КАТАЛОГ    куда писать PNG и CSV (по умолчанию %TEMP%\\cyclesrx-soak)
  --samples N      сэмплов на кадр (по умолчанию 16)
  --width N        ширина кадра (по умолчанию 640)
  --height N       высота кадра (по умолчанию 400)

Внешних модулей нет: argparse, csv, ctypes, datetime, os, sys, time, traceback.
"""

import argparse
import csv
import ctypes
import datetime
import os
import sys
import time
import traceback

import bpy

# На Windows консоль Blender может быть в cp866/cp1251 — не даём печати
# русских строк уронить соак из-за UnicodeEncodeError.
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is None:
        continue
    try:
        _reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# В фоновом режиме вьюпорта нет, а соак задуман как GUI-нагрузка.
if bpy.app.background:
    print("CYCLESRX_SOAK: FAIL нужен GUI-режим (запускать без -b)")
    sys.stdout.flush()
    os._exit(2)


def local_now():
    """Текущее локальное время в ISO 8601 (с часовым поясом)."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def script_argv():
    """Аргументы после '--'; всё до него — аргументы самого Blender."""
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1:]
    return []


def parse_args():
    parser = argparse.ArgumentParser(
        prog="soak_gui.py",
        description="CyclesRX: GUI-соак Cycles/HIP с рендерами и замером памяти.",
    )
    parser.add_argument("--duration", type=float, default=60.0, metavar="МИН",
                        help="сколько всего работать, минут (по умолчанию 60)")
    parser.add_argument("--interval", type=float, default=5.0, metavar="МИН",
                        help="пауза между рендерами, минут (по умолчанию 5)")
    parser.add_argument("--out", default=os.path.join(
                            os.environ.get("TEMP", "."), "cyclesrx-soak"),
                        metavar="КАТАЛОГ", help="каталог для PNG и CSV")
    parser.add_argument("--samples", type=int, default=16, metavar="N",
                        help="сэмплов на кадр (по умолчанию 16)")
    parser.add_argument("--width", type=int, default=640, metavar="N",
                        help="ширина кадра (по умолчанию 640)")
    parser.add_argument("--height", type=int, default=400, metavar="N",
                        help="высота кадра (по умолчанию 400)")
    return parser.parse_args(script_argv())


try:
    ARGS = parse_args()
except SystemExit as ex:
    # argparse уже напечатал ошибку/справку; закрываем Blender с тем же кодом.
    os._exit(ex.code if isinstance(ex.code, int) else 2)

if (ARGS.duration < 0 or ARGS.interval <= 0 or ARGS.samples < 1
        or ARGS.width < 16 or ARGS.height < 16):
    print("CYCLESRX_SOAK: FAIL некорректные параметры (duration>=0, interval>0, "
          "samples>=1, width/height>=16)")
    os._exit(2)

# Состояние соака. Числа и строки, чтобы не заводить лишних сущностей.
STATE = {
    "start": time.monotonic(),
    "configured": False,
    "errors": 0,
    "device": "",
    "out_dir": "",
    "csv_path": "",
    "csv": None,
    "writer": None,
    "render_no": 0,
    "ok": 0,
    "fail": 0,
    "rows": [],
}


class _PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS_EX из psapi.h (x64)."""
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


class ProcessMemory:
    """PrivateBytes и WorkingSet текущего процесса через psapi.dll.

    PrivateUsage — это и есть Private Bytes (commit charge процесса).
    Если psapi недоступен, read() возвращает (0, 0), соак продолжается.
    """

    def __init__(self):
        self.ok = False
        if os.name != "nt":
            return
        try:
            self._psapi = ctypes.WinDLL("psapi.dll")
            self._kernel32 = ctypes.WinDLL("kernel32.dll")
            self._kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            self._kernel32.GetCurrentProcess.argtypes = []
            self._psapi.GetProcessMemoryInfo.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_PROCESS_MEMORY_COUNTERS_EX),
                ctypes.c_ulong,
            ]
            self._psapi.GetProcessMemoryInfo.restype = ctypes.c_int
            self.ok = True
        except Exception as ex:  # noqa: BLE001
            print("CYCLESRX_SOAK: psapi недоступен: %s" % ex)

    def read(self):
        """Возвращает (PrivateBytes, WorkingSet) в байтах или (0, 0)."""
        if not self.ok:
            return (0, 0)
        try:
            pmc = _PROCESS_MEMORY_COUNTERS_EX()
            pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS_EX)
            handle = self._kernel32.GetCurrentProcess()
            if not self._psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return (0, 0)
            return (int(pmc.PrivateUsage), int(pmc.WorkingSetSize))
        except Exception:  # noqa: BLE001
            return (0, 0)


MEM = ProcessMemory()


def cycles_prefs():
    """Настройки аддона Cycles (как в selftest.py)."""
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


def view3d_spaces():
    """Все пространства VIEW_3D во всех окнах."""
    out = []
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D":
                        out.append(space)
    return out


def force_rendered():
    """Перевести все 3D-вьюпорты в Rendered; вернуть число вьюпортов."""
    count = 0
    for space in view3d_spaces():
        try:
            if space.shading.type != "RENDERED":
                space.shading.type = "RENDERED"
            count += 1
        except Exception:  # noqa: BLE001
            pass
    return count


def configure():
    """HIP + Cycles/GPU + Rendered. Возвращает (успех, имя устройства/причина)."""
    prefs = cycles_prefs()
    if prefs is None:
        return False, "нет аддона cycles"

    try:
        prefs.compute_device_type = "HIP"
    except Exception as ex:  # noqa: BLE001
        return False, "compute_device_type=HIP: %s" % ex
    try:
        prefs.get_devices()
    except Exception:  # noqa: BLE001
        pass

    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        return False, "нет HIP-устройства в списке Cycles"
    for dev in prefs.devices:
        dev.use = (dev.type == "HIP")
    try:
        prefs.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa: BLE001
        pass

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = ARGS.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
    scene.render.resolution_x = ARGS.width
    scene.render.resolution_y = ARGS.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = os.path.join(ARGS.out, "soak_0001.png")

    if force_rendered() == 0:
        return False, "не найден 3D-вьюпорт для Rendered"
    return True, hip[0].name


def open_csv(path):
    """Новый CSV на прогон: старый файл перезаписывается."""
    f = open(path, "w", newline="", encoding="utf-8-sig")
    writer = csv.writer(f)
    writer.writerow(["time", "elapsed_s", "private_bytes",
                     "working_set_bytes", "samples", "result"])
    f.flush()
    return f, writer


def flat(text):
    """Убрать переводы строк из текста ошибки (одна строка CSV)."""
    return str(text).replace("\r", " ").replace("\n", " ")


def do_render():
    """Один рендер + строка CSV. Ошибки рендера не останавливают соак."""
    scene = bpy.context.scene
    STATE["render_no"] += 1
    num = STATE["render_no"]
    png = os.path.join(STATE["out_dir"], "soak_%04d.png" % num)
    scene.render.filepath = png
    scene.cycles.samples = ARGS.samples

    started = time.monotonic()
    result = "ok"
    try:
        bpy.ops.render.render(write_still=True)
    except Exception as ex:  # noqa: BLE001
        result = "fail: " + flat(ex)
    else:
        if not os.path.isfile(png):
            result = "fail: PNG не записан"
        else:
            size = os.path.getsize(png)
            if size < 1024:
                result = "fail: PNG %d байт" % size
    took = time.monotonic() - started

    # Рендер мог переключить область на Render Result — возвращаем Rendered.
    force_rendered()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:  # noqa: BLE001
        pass

    private, working = MEM.read()
    row = [
        local_now(),
        int(time.monotonic() - STATE["start"]),
        private,
        working,
        int(scene.cycles.samples),
        result,
    ]
    try:
        STATE["writer"].writerow(row)
        STATE["csv"].flush()
    except Exception as ex:  # noqa: BLE001
        fatal("не удалось записать CSV: %s" % ex)
    STATE["rows"].append(row)

    if result.startswith("ok"):
        STATE["ok"] += 1
    else:
        STATE["fail"] += 1

    print("CYCLESRX_SOAK: рендер %d: %s, %.1f c, private=%.1f МБ, ws=%.1f МБ"
          % (num, result, took, private / 1048576.0, working / 1048576.0))
    sys.stdout.flush()
    return result


def memory_drift():
    """Дрейф PrivateBytes по строкам CSV, без первого рендера (прогрев).

    Возвращает (базовая_строка, последняя_строка, номер_базового_рендера,
    дельта_МБ, МБ/ч) или None, если данных мало.
    """
    rows = STATE["rows"]
    if len(rows) < 2:
        return None
    base_index = 1 if len(rows) >= 3 else 0
    base = rows[base_index]
    last = rows[-1]
    if base[2] <= 0 or last[2] <= 0:
        return None
    hours = (last[1] - base[1]) / 3600.0
    if hours <= 0:
        return None
    delta_mb = (last[2] - base[2]) / 1048576.0
    return base, last, base_index + 1, delta_mb, delta_mb / hours


def finish():
    """Сводка и штатный выход с кодом 0."""
    total_min = (time.monotonic() - STATE["start"]) / 60.0
    print("CYCLESRX_SOAK: DONE рендеров=%d ok=%d fail=%d за %.1f мин, CSV: %s"
          % (STATE["render_no"], STATE["ok"], STATE["fail"], total_min,
             STATE["csv_path"]))
    drift = memory_drift()
    if drift:
        base, last, base_no, delta_mb, mb_per_hour = drift
        print("CYCLESRX_SOAK: память PrivateBytes %.1f -> %.1f МБ, "
              "дрейф %+.2f МБ (%+.2f МБ/ч, учёт с рендера %d)"
              % (base[2] / 1048576.0, last[2] / 1048576.0, delta_mb,
                 mb_per_hour, base_no))
    else:
        print("CYCLESRX_SOAK: память: мало данных для оценки дрейфа")
    print("CYCLESRX_SOAK: RESULT: DONE renders=%d ok=%d fail=%d"
          % (STATE["render_no"], STATE["ok"], STATE["fail"]))
    sys.stdout.flush()

    if STATE["csv"] is not None:
        try:
            STATE["csv"].close()
        except Exception:  # noqa: BLE001
            pass
    try:
        bpy.ops.wm.quit_blender()
    except Exception:  # noqa: BLE001
        pass
    # Гарантия кода 0: даже если штатный выход Blender не сработал.
    os._exit(0)


def fatal(message, code=3):
    """Критическая ошибка: закрыть CSV и выйти с ненулевым кодом."""
    print("CYCLESRX_SOAK: FAIL " + message)
    sys.stdout.flush()
    sys.stderr.flush()
    if STATE.get("csv") is not None:
        try:
            STATE["csv"].close()
        except Exception:  # noqa: BLE001
            pass
    # os._exit, а не quit_blender: код возврата должен быть ненулевым.
    os._exit(code)


def tick_impl():
    if not STATE["configured"]:
        ok, info = configure()
        if not ok:
            fatal("конфигурация: " + info)
        STATE["configured"] = True
        STATE["device"] = info
        try:
            STATE["out_dir"] = os.path.abspath(ARGS.out)
            os.makedirs(STATE["out_dir"], exist_ok=True)
        except Exception as ex:  # noqa: BLE001
            fatal("каталог вывода: %s" % ex)
        STATE["csv_path"] = os.path.join(STATE["out_dir"], "soak_gui.csv")
        try:
            STATE["csv"], STATE["writer"] = open_csv(STATE["csv_path"])
        except Exception as ex:  # noqa: BLE001
            fatal("CSV: %s" % ex)
        force_rendered()
        print("CYCLESRX_SOAK: старт: device=%s, %dx%d, %d spp, "
              "интервал %.1f мин, длительность %.1f мин"
              % (info, ARGS.width, ARGS.height, ARGS.samples,
                 ARGS.interval, ARGS.duration))
        print("CYCLESRX_SOAK: CSV: %s" % STATE["csv_path"])
        sys.stdout.flush()
        # Небольшая пауза, чтобы GUI и HIP успели инициализироваться.
        return 3.0

    force_rendered()
    elapsed = time.monotonic() - STATE["start"]
    if elapsed >= ARGS.duration * 60.0:
        return finish()

    do_render()
    # Следующий рендер — через interval минут после окончания текущего.
    return max(1.0, ARGS.interval * 60.0)


def tick():
    """Обёртка таймера: одна ошибка не должна убивать многочасовой соак."""
    try:
        interval = tick_impl()
        STATE["errors"] = 0
        return interval
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        STATE["errors"] += 1
        print("CYCLESRX_SOAK: ошибка таймера (%d)" % STATE["errors"])
        sys.stdout.flush()
        if STATE["errors"] >= 3:
            fatal("три ошибки таймера подряд")
        return max(1.0, ARGS.interval * 60.0)


# Первый тик — через секунду: Blender должен успеть открыть окно и вьюпорт.
bpy.app.timers.register(tick, first_interval=1.0)
