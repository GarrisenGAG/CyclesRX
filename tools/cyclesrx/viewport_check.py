"""Проверка интерактивного вьюпорта Cycles на GPU (запускается в GUI-режиме).

    blender.exe --factory-startup --python viewport_check.py

Скрипт включает HIP-устройство, переводит 3D-вьюпорт в Rendered (это и есть
вьюпортный рендер Cycles), ждёт несколько секунд, делает скриншот окна и
закрывает Blender. Перед скриншотом закрывает стартовый splash: перебирает
все top-level окна процесса и шлёт им Esc, повторяя до 5 раз. В OK-строке
есть `splash=0/1`: 1 — splash не удалось закрыть, снимок сохранён как есть.

Печатает `CYCLESRX_VIEWPORT: OK ...` / `FAIL ...`.

Переменные: CYCLESRX_VIEWPORT_SHOT — путь скриншота, CYCLESRX_VIEWPORT_WAIT —
сколько секунд ждать рендера (по умолчанию 8).
"""

import ctypes
import os
import time

import bpy

OUT = os.environ.get("CYCLESRX_VIEWPORT_SHOT") or os.path.join(
    os.environ.get("TEMP", "."), "cyclesrx_viewport.png")
WAIT = float(os.environ.get("CYCLESRX_VIEWPORT_WAIT", "8"))

# Win32: закрытие splash.
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
VK_ESCAPE = 0x1B
GW_ENABLEDPOPUP = 6
SPLASH_ATTEMPTS = 5       # попыток Esc, после которых сдаёмся
SPLASH_WAIT = 0.4         # пауза между попытками, с (0.3-0.5)
SPLASH_DIFF = 0.02        # порог средней разницы яркости кадров
PROBE = OUT + ".splash.png"   # пробный кадр для проверки, что splash исчез

_WIN32 = {}


def _win32():
    """user32 с явными прототипами.

    На x64 HWND — 64-битный указатель; без argtypes/restype ctypes обрезал бы
    его до int, и PostMessageW уходил бы не в то окно.
    """
    if _WIN32:
        return _WIN32
    from ctypes import wintypes

    u32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    u32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    u32.EnumWindows.restype = wintypes.BOOL
    u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u32.GetWindowThreadProcessId.restype = wintypes.DWORD
    u32.GetLastActivePopup.argtypes = [wintypes.HWND]
    u32.GetLastActivePopup.restype = wintypes.HWND
    u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u32.GetWindow.restype = wintypes.HWND
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostMessageW.restype = wintypes.BOOL
    u32.IsWindowVisible.argtypes = [wintypes.HWND]
    u32.IsWindowVisible.restype = wintypes.BOOL
    u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u32.GetWindowRect.restype = wintypes.BOOL
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.SetForegroundWindow.argtypes = [wintypes.HWND]
    u32.SetForegroundWindow.restype = wintypes.BOOL
    u32.SetFocus.argtypes = [wintypes.HWND]
    u32.SetFocus.restype = wintypes.HWND
    u32.BringWindowToTop.argtypes = [wintypes.HWND]
    u32.BringWindowToTop.restype = wintypes.BOOL
    u32.IsIconic.argtypes = [wintypes.HWND]
    u32.IsIconic.restype = wintypes.BOOL
    u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u32.ShowWindow.restype = wintypes.BOOL
    u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u32.AttachThreadInput.restype = wintypes.BOOL

    # SendInput: настоящая клавиша для GHOST 5.x, который слушает Raw Input.
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD),
                    ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_void_p)]

    class INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_ubyte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]

    u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    u32.SendInput.restype = wintypes.UINT
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    _WIN32.update(u32=u32, wintypes=wintypes, enum_proc=enum_proc,
                  input_type=INPUT, kernel32=kernel32)
    return _WIN32


def _enum_process_windows():
    """Все top-level окна процесса Blender плюс их popup-окна.

    EnumChildWindows не нужен: splash — не child-окно. Но на всякий случай
    добавляем GetLastActivePopup и GetWindow(GW_ENABLEDPOPUP): в некоторых
    сборках splash может быть отдельным owned-popup главного окна.
    """
    win = _win32()
    u32, wintypes = win["u32"], win["wintypes"]
    pid = os.getpid()
    handles = []

    def add(hwnd):
        if not hwnd or hwnd in handles:
            return
        wnd_pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wnd_pid))
        if wnd_pid.value == pid:
            handles.append(hwnd)

    def callback(hwnd, _lparam):
        add(hwnd)
        add(u32.GetLastActivePopup(hwnd))
        add(u32.GetWindow(hwnd, GW_ENABLEDPOPUP))
        return True

    u32.EnumWindows(win["enum_proc"](callback), 0)
    return handles


def _visible_windows():
    """[(HWND, площадь)] видимых top-level окон процесса (мелкие пропускаем)."""
    win = _win32()
    u32, wintypes = win["u32"], win["wintypes"]
    out = []
    for hwnd in _enum_process_windows():
        if not u32.IsWindowVisible(hwnd):
            continue
        rect = wintypes.RECT()
        if not u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            continue
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w < 100 or h < 100:
            continue
        out.append((hwnd, w * h))
    return out


def _extra_window_open():
    """True, если у процесса есть лишнее видимое окно (splash отдельным окном)."""
    return len(_visible_windows()) > 1


def _main_window():
    """Самое крупное видимое окно процесса — главное окно Blender."""
    wins = _visible_windows()
    if not wins:
        return None
    return max(wins, key=lambda item: item[1])[0]


def _force_foreground(hwnd):
    """Выводит окно Blender на передний план (SendInput шлёт клавишу активному окну)."""
    win = _win32()
    u32 = win["u32"]
    if u32.GetForegroundWindow() == hwnd:
        return True
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = u32.GetForegroundWindow()
    cur_tid = win["kernel32"].GetCurrentThreadId()
    fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = False
    if fg_tid and fg_tid != cur_tid:
        # Обход ограничения SetForegroundWindow: подключаемся к потоку
        # текущего активного окна на время перевода фокуса.
        attached = bool(u32.AttachThreadInput(cur_tid, fg_tid, True))
    try:
        u32.BringWindowToTop(hwnd)
        u32.SetForegroundWindow(hwnd)
        u32.SetFocus(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(cur_tid, fg_tid, False)
    return u32.GetForegroundWindow() == hwnd


def _send_escape_input(hwnd):
    """Настоящий Esc через SendInput; True — оба события приняты.

    GHOST в Blender 5.x обрабатывает клавиатуру через Raw Input (WM_INPUT),
    а WM_KEYDOWN/WM_KEYUP игнорирует. Поэтому одного PostMessage недостаточно:
    дублируем Esc реальным вводом в активное окно.
    """
    if hwnd is None or not _force_foreground(hwnd):
        return False
    win = _win32()
    u32, input_type = win["u32"], win["input_type"]
    events = (input_type * 2)()
    for i, flags in ((0, 0), (1, 0x0002)):  # 0x0002 — KEYEVENTF_KEYUP
        events[i].type = 1  # INPUT_KEYBOARD
        events[i].u.ki.wVk = VK_ESCAPE
        events[i].u.ki.wScan = 0
        events[i].u.ki.dwFlags = flags
        events[i].u.ki.time = 0
        events[i].u.ki.dwExtraInfo = None
    return u32.SendInput(2, events, ctypes.sizeof(input_type)) == 2


def _post_escape(hwnd):
    """Esc (нажатие и отпускание) конкретному окну."""
    u32 = _win32()["u32"]
    # GHOST Blender разбирает VK_ESCAPE из wParam; для Esc lParam не нужен.
    u32.PostMessageW(hwnd, WM_KEYDOWN, VK_ESCAPE, 0)
    u32.PostMessageW(hwnd, WM_KEYUP, VK_ESCAPE, 0)


def _probe_shot(path):
    """Пробный снимок вьюпорта в файл: проверяем, исчез ли splash.

    Используем bpy.ops.screen.screenshot_area. В таймере у контекста нет
    активной area, поэтому подставляем 3D-вьюпорт через temp_override.
    Если оператор недоступен или упал — откатываемся на screen.screenshot
    (снимок всего окна).
    """
    try:
        win, area, _space = find_view3d()
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: не нашёл вьюпорт для пробы: %s" % ex)
        win, area = None, None
    try:
        op = getattr(bpy.ops.screen, "screenshot_area", None)
        if op is not None and win is not None and area is not None:
            region = None
            for reg in area.regions:
                if reg.type == "WINDOW":
                    region = reg
                    break
            kwargs = {"window": win, "screen": win.screen, "area": area}
            if region is not None:
                kwargs["region"] = region
            with bpy.context.temp_override(**kwargs):
                op(filepath=path)
            if os.path.isfile(path):
                return True
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: screenshot_area (проба) не сработал: %s" % ex)
    try:
        bpy.ops.screen.screenshot(filepath=path)
        return os.path.isfile(path)
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: screenshot (проба) не сработал: %s" % ex)
    return False


def _probe_signature():
    """Пробный кадр и его уменьшённая яркостная подпись (64x64)."""
    try:
        if not _probe_shot(PROBE):
            return None
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: проба кадра не удалась: %s" % ex)
        return None
    img = None
    try:
        img = bpy.data.images.load(PROBE, check_existing=False)
        img.scale(64, 64)
        px = img.pixels[:]
        # RGBA -> яркость; порядок строк не важен, главное — одинаковый.
        return [px[i] * 0.3 + px[i + 1] * 0.6 + px[i + 2] * 0.1
                for i in range(0, len(px), 4)]
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: не удалось сравнить кадры: %s" % ex)
        return None
    finally:
        if img is not None:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass


def _frames_differ(before, after):
    """True/False — заметно ли кадры отличаются; None — сравнить нельзя."""
    if not before or not after or len(before) != len(after):
        return None
    total = 0.0
    changed = 0
    for x, y in zip(before, after):
        diff = abs(x - y)
        total += diff
        if diff > 0.12:
            changed += 1
    n = len(before)
    # Оба признака сразу: splash — крупная статичная область, а шум рендера
    # между кадрами даёт лишь мелкие разрозненные изменения.
    return (total / n > SPLASH_DIFF) and (changed / n > 0.08)


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


state = {
    "t0": time.time(),
    "shot": False,
    "configured": False,
    "splash_tries": 0,     # сколько попыток Esc уже отправлено
    "splash_base": None,   # подпись кадра до первой попытки
    "splash_last": None,   # подпись последнего пробного кадра
    "splash": 0,           # 1, если splash не удалось закрыть
}


def close_splash():
    """Одна итерация закрытия splash; вызывается из таймера.

    Возвращает SPLASH_WAIT, если нужна ещё попытка, и None, когда решение
    принято (state["splash"] = 0/1).

    Почему по одной попытке за тик: PostMessageW/SendInput только кладут Esc
    в очередь потока, а Blender разбирает её в главном цикле. Спать внутри
    таймера бессмысленно — пока спим, очередь не обрабатывается.

    В Blender 5.x splash рисуется как popup внутри главного окна, поэтому
    закрытие проверяем по пробным кадрам; отдельное popup-окно — резервный
    признак для сборок, где splash всё-таки является отдельным окном.
    """
    try:
        if state["splash_tries"] == 0:
            # Кадр до первого Esc — база для сравнения «был/стал».
            state["splash_base"] = _probe_signature()
        else:
            # SPLASH_WAIT уже прошёл в главном цикле — фиксируем состояние.
            state["splash_last"] = _probe_signature()

        if state["splash_tries"] >= SPLASH_ATTEMPTS:
            diff = _frames_differ(state["splash_base"], state["splash_last"])
            if diff is None:
                # Сравнить кадры не вышло; остаётся проверить отдельное окно.
                state["splash"] = 1 if _extra_window_open() else 0
            else:
                state["splash"] = 0 if diff else 1
            if state["splash"]:
                print("CYCLESRX_VIEWPORT: splash не закрылся за %d попыток" % SPLASH_ATTEMPTS)
            else:
                print("CYCLESRX_VIEWPORT: splash закрыт (Esc отправлен %d раз)"
                      % state["splash_tries"])
            return None

        handles = _enum_process_windows()
        if not handles:
            print("CYCLESRX_VIEWPORT: окна процесса не найдены, splash не трогаем")
            state["splash"] = 0
            return None
        for hwnd in handles:
            _post_escape(hwnd)
        # Blender 5.x GHOST слушает Raw Input и игнорирует WM_KEYDOWN,
        # поэтому дополнительно инжектим настоящий Esc в главное окно.
        _send_escape_input(_main_window())
        state["splash_tries"] += 1
        return SPLASH_WAIT
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: splash: ошибка Win32: %s" % ex)
        state["splash"] = 0
        return None


def cycles_prefs():
    addons = bpy.context.preferences.addons
    for key in ("cycles", "Cycles"):
        if key in addons:
            return addons[key].preferences
    for mod in addons:
        if mod.module.endswith("cycles"):
            return mod.preferences
    return None


def find_view3ds():
    out = []
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D":
                        out.append((win, area, space))
    return out


def find_view3d():
    spaces = find_view3ds()
    return spaces[0] if spaces else (None, None, None)


def force_rendered():
    """Перевести все 3D-вьюпорты в Rendered (возвращает список состояний)."""
    states = []
    for win, area, space in find_view3ds():
        try:
            if space.shading.type != "RENDERED":
                space.shading.type = "RENDERED"
            states.append("%s/%s" % (win.screen.name, space.shading.type))
        except Exception as ex:
            states.append("err:%s" % ex)
    return states


def configure():
    prefs = cycles_prefs()
    if prefs is None:
        print("CYCLESRX_VIEWPORT: FAIL нет аддона cycles")
        return False
    try:
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
    except Exception as ex:
        print("CYCLESRX_VIEWPORT: FAIL prefs HIP: %s" % ex)
        return False
    hip = [d for d in prefs.devices if d.type == "HIP"]
    if not hip:
        print("CYCLESRX_VIEWPORT: FAIL нет HIP-устройства")
        return False
    for d in prefs.devices:
        d.use = d.type == "HIP"

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = True

    win, area, space = find_view3d()
    if space is None:
        print("CYCLESRX_VIEWPORT: FAIL не нашёл 3D-вьюпорт")
        return False
    states = force_rendered()
    print("CYCLESRX_VIEWPORT: вьюпорты -> %s" % states)
    if not any(s.endswith("/RENDERED") for s in states):
        print("CYCLESRX_VIEWPORT: FAIL не удалось включить Rendered")
        return False
    try:
        space.overlay.show_overlays = False
    except Exception:
        pass
    print("CYCLESRX_VIEWPORT: вьюпорт переведён в Rendered, device=%s (%s), engine=%s"
          % (scene.cycles.device, hip[0].name, scene.render.engine))
    return True


def tick():
    if not state["configured"]:
        state["configured"] = True
        if not configure():
            bpy.ops.wm.quit_blender()
            return None
        return 0.5

    # Держим Rendered включённым: файл/воркспейс могут перерисоваться поверх.
    force_rendered()
    try:
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:
        pass

    if time.time() - state["t0"] < WAIT:
        return 0.2

    if not state["shot"]:
        # Splash закрываем по одной попытке за тик: и PostMessageW, и SendInput
        # доставляются, только когда главный цикл Blender разберёт очередь.
        delay = close_splash()
        if delay is not None:
            return delay

        state["shot"] = True
        states = force_rendered()
        print("CYCLESRX_VIEWPORT: состояние перед скриншотом: %s" % states)
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        except Exception as ex:
            print("CYCLESRX_VIEWPORT: redraw не сработал: %s" % ex)
        splash = state.get("splash", 0)
        if splash:
            print("CYCLESRX_VIEWPORT: ВНИМАНИЕ: splash остался, снимок сохранён как есть")
        ok = False
        for op_name in ("screenshot", "screenshot_area"):
            op = getattr(bpy.ops.screen, op_name, None)
            if op is None:
                continue
            try:
                op(filepath=OUT)
                ok = True
                break
            except Exception as ex:
                print("CYCLESRX_VIEWPORT: %s не сработал: %s" % (op_name, ex))
        scene = bpy.context.scene
        samples = scene.cycles.samples
        if ok and os.path.isfile(OUT):
            print("CYCLESRX_VIEWPORT: OK shot=%s bytes=%d engine=%s device=%s samples=%d splash=%d"
                  % (OUT, os.path.getsize(OUT), scene.render.engine, scene.cycles.device,
                     samples, splash))
        else:
            print("CYCLESRX_VIEWPORT: FAIL скриншот не получен")
        _remove_quietly(PROBE)
        bpy.ops.wm.quit_blender()
        return None
    return 0.5


bpy.app.timers.register(tick, first_interval=0.5)