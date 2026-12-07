"""Проверка интерактивного вьюпорта Cycles на GPU (запускается в GUI-режиме).

    blender.exe --factory-startup --python viewport_check.py

Скрипт включает HIP-устройство, переводит 3D-вьюпорт в Rendered (это и есть
вьюпортный рендер Cycles), ждёт несколько секунд, делает скриншот окна и
закрывает Blender. Печатает `CYCLESRX_VIEWPORT: OK ...` / `FAIL ...`.

Переменные: CYCLESRX_VIEWPORT_SHOT — путь скриншота, CYCLESRX_VIEWPORT_WAIT —
сколько секунд ждать рендера (по умолчанию 8).
"""

import os
import time

import bpy

OUT = os.environ.get("CYCLESRX_VIEWPORT_SHOT") or os.path.join(
    os.environ.get("TEMP", "."), "cyclesrx_viewport.png")
WAIT = float(os.environ.get("CYCLESRX_VIEWPORT_WAIT", "8"))


def close_splash():
    """Закрывает стартовое окно Blender (иначе скриншот показывает его, а не вьюпорт).

    Отдельного оператора «спрятать splash» в API нет, поэтому посылаем Esc окну
    процесса через Win32. Если не получилось — просто пишем в лог.
    """
    try:
        import ctypes

        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return
        WM_KEYDOWN, WM_KEYUP, VK_ESCAPE = 0x0100, 0x0101, 0x1B
        u32.PostMessageW(hwnd, WM_KEYDOWN, VK_ESCAPE, 0)
        u32.PostMessageW(hwnd, WM_KEYUP, VK_ESCAPE, 0)
        time.sleep(0.7)
    except Exception as ex:  # noqa: BLE001
        print("CYCLESRX_VIEWPORT: splash не закрыт: %s" % ex)

state = {"t0": time.time(), "shot": False, "configured": False}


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
        state["shot"] = True
        states = force_rendered()
        print("CYCLESRX_VIEWPORT: состояние перед скриншотом: %s" % states)
        close_splash()
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        except Exception as ex:
            print("CYCLESRX_VIEWPORT: redraw не сработал: %s" % ex)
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
            print("CYCLESRX_VIEWPORT: OK shot=%s bytes=%d engine=%s device=%s samples=%d"
                  % (OUT, os.path.getsize(OUT), scene.render.engine, scene.cycles.device, samples))
        else:
            print("CYCLESRX_VIEWPORT: FAIL скриншот не получен")
        bpy.ops.wm.quit_blender()
        return None
    return 0.5


bpy.app.timers.register(tick, first_interval=0.5)