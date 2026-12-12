"""Проверка HIP-GL interop на драйверном рантайме (без ROCm, без сборки).

Что делает, по шагам:
  1. создаёт скрытое окно + WGL-контекст (тот же GL-драйвер AMD, что у Blender);
  2. печатает GL_VENDOR/RENDERER/VERSION — доказывает, что контекст живой;
  3. поднимает HIP через amdhip64.dll, сверяет устройство через hipGLGetDevices;
  4. создаёт VBO (GL), регистрирует его как hipGraphicsResource;
  5. map → hipGraphicsResourceGetMappedPointer → пишет с GPU → unmap →
     читает обратно через glGetBufferSubData и сверяет байты;
  6. меряет цену двух путей для кадра 1920x1080 RGBA:
       copy   : hipMemcpy D2H + H2D с синхронизацией (сегодняшний путь вьюпорта);
       interop: map/unmap того же размера (то, что даёт interop).

Запуск:
    python tools/cyclesrx/interop_probe.py [--w 1920] [--h 1080] [--reps 20]

Код возврата: 0 — interop работает и данные сходятся; 2 — GL/HIP поднялись, но
interop не работает (в stderr печатается код ошибки HIP); 3 — не поднялся GL
или HIP (тогда interop проверить нечем).

ВАЖНО: создаёт настоящий WGL-контекст на дискретной карте. На машинах с больным
WGL-путём (см. docs/12 §4) это может уронить драйвер в Code 31 — перед запуском
снять `Win32_VideoController.Status`, после — сверить.
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
opengl32 = ctypes.WinDLL("opengl32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# wglGetProcAddress возвращает указатель: без restype ctypes обрежет его до int32.
opengl32.wglGetProcAddress.restype = ctypes.c_void_p
opengl32.wglGetProcAddress.argtypes = [ctypes.c_char_p]
opengl32.wglCreateContext.restype = ctypes.c_void_p
opengl32.wglCreateContext.argtypes = [wt.HDC]
opengl32.wglMakeCurrent.argtypes = [wt.HDC, ctypes.c_void_p]
opengl32.wglDeleteContext.argtypes = [ctypes.c_void_p]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU,
                                  wt.HINSTANCE, ctypes.c_void_p]
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
gdi32.ChoosePixelFormat.restype = ctypes.c_int
gdi32.ChoosePixelFormat.argtypes = [wt.HDC, ctypes.c_void_p]
gdi32.SetPixelFormat.restype = ctypes.c_int
gdi32.SetPixelFormat.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_void_p]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_ssize_t]

# ---------------------------------------------------------------- WGL / окно

PFD_DRAW_TO_WINDOW = 0x00000004
PFD_SUPPORT_OPENGL = 0x00000020
PFD_DOUBLEBUFFER = 0x00000001
PFD_TYPE_RGBA = 0
PFD_MAIN_PLANE = 0


class PIXELFORMATDESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("nSize", wt.WORD),
        ("nVersion", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("iPixelType", ctypes.c_ubyte),
        ("cColorBits", ctypes.c_ubyte),
        ("cRedBits", ctypes.c_ubyte),
        ("cRedShift", ctypes.c_ubyte),
        ("cGreenBits", ctypes.c_ubyte),
        ("cGreenShift", ctypes.c_ubyte),
        ("cBlueBits", ctypes.c_ubyte),
        ("cBlueShift", ctypes.c_ubyte),
        ("cAlphaBits", ctypes.c_ubyte),
        ("cAlphaShift", ctypes.c_ubyte),
        ("cAccumBits", ctypes.c_ubyte),
        ("cAccumRedBits", ctypes.c_ubyte),
        ("cAccumGreenBits", ctypes.c_ubyte),
        ("cAccumBlueBits", ctypes.c_ubyte),
        ("cAccumAlphaBits", ctypes.c_ubyte),
        ("cDepthBits", ctypes.c_ubyte),
        ("cStencilBits", ctypes.c_ubyte),
        ("cAuxBuffers", ctypes.c_ubyte),
        ("iLayerType", ctypes.c_ubyte),
        ("bReserved", ctypes.c_ubyte),
        ("dwLayerMask", wt.DWORD),
        ("dwVisibleMask", wt.DWORD),
        ("dwDamageMask", wt.DWORD),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


def make_gl_context():
    """Скрытое окно + WGL-контекст. Возвращает (hwnd, hdc, hglrc, wndproc)."""
    hinst = kernel32.GetModuleHandleW(None)

    def _proc(hwnd, msg, wparam, lparam):
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    proc = WNDPROC(_proc)
    cls_name = "CyclesRxInteropProbe"
    wc = WNDCLASSW()
    wc.style = 0
    wc.lpfnWndProc = proc
    wc.cbClsExtra = 0
    wc.cbWndExtra = 0
    wc.hInstance = hinst
    wc.hIcon = None
    wc.hCursor = None
    wc.hbrBackground = None
    wc.lpszMenuName = None
    wc.lpszClassName = cls_name
    if not user32.RegisterClassW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err not in (0, 1410):  # 1410 = class already exists
            raise OSError("RegisterClassW failed: %d" % err)

    WS_POPUP = 0x80000000
    hwnd = user32.CreateWindowExW(
        0, cls_name, "probe", WS_POPUP, 0, 0, 64, 64, None, None, hinst, None
    )
    if not hwnd:
        raise OSError("CreateWindowExW failed: %d" % ctypes.get_last_error())

    hdc = user32.GetDC(hwnd)
    if not hdc:
        raise OSError("GetDC failed: %d" % ctypes.get_last_error())

    pfd = PIXELFORMATDESCRIPTOR()
    pfd.nSize = ctypes.sizeof(PIXELFORMATDESCRIPTOR)
    pfd.nVersion = 1
    pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER
    pfd.iPixelType = PFD_TYPE_RGBA
    pfd.cColorBits = 32
    pfd.cAlphaBits = 8
    pfd.cDepthBits = 24
    pfd.iLayerType = PFD_MAIN_PLANE

    fmt = gdi32.ChoosePixelFormat(hdc, ctypes.byref(pfd))
    if not fmt:
        raise OSError("ChoosePixelFormat failed: %d" % ctypes.get_last_error())
    if not gdi32.SetPixelFormat(hdc, fmt, ctypes.byref(pfd)):
        raise OSError("SetPixelFormat failed: %d" % ctypes.get_last_error())

    hglrc = opengl32.wglCreateContext(hdc)
    if not hglrc:
        raise OSError("wglCreateContext failed: %d" % ctypes.get_last_error())
    if not opengl32.wglMakeCurrent(hdc, hglrc):
        raise OSError("wglMakeCurrent failed: %d" % ctypes.get_last_error())

    return hwnd, hdc, hglrc, proc


def gl_proc(name, restype, *argtypes):
    addr = opengl32.wglGetProcAddress(name.encode())
    if not addr:
        raise OSError("GL function %s not found (не GL 1.1?)" % name)
    return ctypes.CFUNCTYPE(restype, *argtypes)(addr)


# ---------------------------------------------------------------- HIP

HIP_SUCCESS = 0
HIP_ERROR_INVALID_GRAPHICS_CONTEXT = 219
HIP_ERROR_INVALID_VALUE = 1
HIP_ERROR_NOT_SUPPORTED = 801

hip = ctypes.WinDLL(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                "System32", "amdhip64.dll"))


def hip_check(rc, what):
    if rc != 0:
        print("  %-52s -> HIP rc=%d" % (what, rc))
    else:
        print("  %-52s -> ok" % what)
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--w", type=int, default=1920)
    ap.add_argument("--h", type=int, default=1080)
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--thread", action="store_true",
                    help="зарегистрировать буфер из другого потока (без current GL-контекста)")
    ap.add_argument("--storage", action="store_true",
                    help="создать буфер через glBufferStorage (immutable) — так делает Blender")
    ap.add_argument("--stability", type=int, default=300,
                    help="сколько циклов map/write/unmap прогнать (0 — не гонять)")
    args = ap.parse_args()

    frame_bytes = args.w * args.h * 4
    print("== GL ==")
    hwnd, hdc, hglrc, proc = make_gl_context()
    glGetString = opengl32.glGetString
    glGetString.restype = ctypes.c_char_p
    for name, val in (("GL_VENDOR", 0x1F00), ("GL_RENDERER", 0x1F01),
                      ("GL_VERSION", 0x1F02)):
        print("  %-12s %s" % (name, (glGetString(val) or b"?").decode("latin1")))

    glGenBuffers = gl_proc("glGenBuffers", None, ctypes.c_int, ctypes.POINTER(ctypes.c_uint))
    glBindBuffer = gl_proc("glBindBuffer", None, ctypes.c_uint, ctypes.c_uint)
    glBufferData = gl_proc("glBufferData", None, ctypes.c_uint, ctypes.c_ssize_t,
                           ctypes.c_void_p, ctypes.c_uint)
    glBufferSubData = gl_proc("glBufferSubData", None, ctypes.c_uint, ctypes.c_ssize_t,
                              ctypes.c_ssize_t, ctypes.c_void_p)
    glGetBufferSubData = gl_proc("glGetBufferSubData", None, ctypes.c_uint, ctypes.c_ssize_t,
                                 ctypes.c_ssize_t, ctypes.c_void_p)
    glFinish = opengl32.glFinish

    GL_ARRAY_BUFFER = 0x8892
    GL_STREAM_DRAW = 0x88E0
    GL_READ_ONLY = 0x88B8

    vbo = ctypes.c_uint(0)
    glGenBuffers(1, ctypes.byref(vbo))
    print("  VBO id         %d" % vbo.value)
    glBindBuffer(GL_ARRAY_BUFFER, vbo.value)
    if args.storage:
        glBufferStorage = gl_proc("glBufferStorage", None, ctypes.c_uint, ctypes.c_ssize_t,
                                  ctypes.c_void_p, ctypes.c_uint)
        GL_DYNAMIC_STORAGE_BIT = 0x0100
        glBufferStorage(GL_ARRAY_BUFFER, 16 << 20, None, GL_DYNAMIC_STORAGE_BIT)
        print("  storage        immutable (glBufferStorage), как PBO Blender 5.x")
    else:
        glBufferData(GL_ARRAY_BUFFER, 16 << 20, None, GL_STREAM_DRAW)
    glFinish()

    print("== HIP ==")
    hip.hipInit.argtypes = [ctypes.c_uint]
    hip.hipGetDeviceCount.argtypes = [ctypes.POINTER(ctypes.c_int)]
    hip.hipSetDevice.argtypes = [ctypes.c_int]
    hip.hipGetDeviceProperties.argtypes = [ctypes.c_void_p, ctypes.c_int]

    if hip_check(hip.hipInit(0), "hipInit"):
        return 3
    n = ctypes.c_int(0)
    hip.hipGetDeviceCount(ctypes.byref(n))
    print("  device count   %d" % n.value)
    if n.value < 1:
        return 3
    hip_check(hip.hipSetDevice(0), "hipSetDevice(0)")

    # hipDeviceProp_t не нужен: имя через hipDeviceGetName (проще по char*)
    hip.hipDeviceGetName.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    buf = ctypes.create_string_buffer(256)
    if hip.hipDeviceGetName(buf, 256, 0) == 0:
        print("  device 0       %s" % buf.value.decode("latin1"))

    # hipGLGetDevices: сопоставление GL-контекста и HIP-устройства
    hip.hipGLGetDevices.argtypes = [ctypes.POINTER(ctypes.c_uint),
                                    ctypes.POINTER(ctypes.c_int),
                                    ctypes.c_uint, ctypes.c_int]
    cnt = ctypes.c_uint(0)
    ids = (ctypes.c_int * 8)(*([-1] * 8))
    rc = hip.hipGLGetDevices(ctypes.byref(cnt), ids, 8, 1)  # hipGLDeviceListAll
    print("  hipGLGetDevices               -> rc=%d count=%d ids=%s"
          % (rc, cnt.value, list(ids)[: max(cnt.value, 0)]))

    # ---- регистрация VBO
    print("== interop ==")
    resource = ctypes.c_void_p(0)
    hip.hipGraphicsGLRegisterBuffer.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                               ctypes.c_uint, ctypes.c_uint]
    if args.thread:
        import threading
        box = {}

        def worker():
            r = ctypes.c_void_p(0)
            box["rc"] = hip.hipGraphicsGLRegisterBuffer(ctypes.byref(r), vbo.value, 0)
            box["res"] = r

        t = threading.Thread(target=worker)
        t.start()
        t.join()
        rc = box["rc"]
        resource = box["res"]
        print("  (регистрация из другого потока: current GL-контекста там нет)")
    else:
        rc = hip.hipGraphicsGLRegisterBuffer(ctypes.byref(resource), vbo.value, 0)
    hip_check(rc, "hipGraphicsGLRegisterBuffer(VBO)")
    if rc != 0:
        print("\nВЕРДИКТ: interop НЕ работает (rc=%d); путь копированием остаётся." % rc)
        return 2

    hip.hipGraphicsMapResources.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                            ctypes.c_void_p]
    hip.hipGraphicsUnmapResources.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                              ctypes.c_void_p]
    hip.hipGraphicsResourceGetMappedPointer.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                                        ctypes.POINTER(ctypes.c_size_t),
                                                        ctypes.c_void_p]
    hip.hipGraphicsUnregisterResource.argtypes = [ctypes.c_void_p]
    hip.hipMemsetD32.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t]
    hip.hipDeviceSynchronize.argtypes = []

    rc = hip_check(hip.hipGraphicsMapResources(1, ctypes.byref(resource), None),
                   "hipGraphicsMapResources")
    if rc != 0:
        return 2
    devptr = ctypes.c_void_p(0)
    size = ctypes.c_size_t(0)
    rc = hip_check(hip.hipGraphicsResourceGetMappedPointer(ctypes.byref(devptr),
                                                           ctypes.byref(size), resource),
                   "hipGraphicsResourceGetMappedPointer")
    if rc != 0:
        return 2
    print("  mapped ptr     %#x, size=%d" % (devptr.value or 0, size.value))

    # пишем с GPU: 8 МБ узора 0xA5A5A5A5 в первые 2M dwords
    nwords = min(size.value // 4, 2 << 20)
    rc = hip_check(hip.hipMemsetD32(devptr, 0xA5A5A5A5, nwords), "hipMemsetD32 (GPU -> VBO)")
    rc |= hip_check(hip.hipDeviceSynchronize(), "hipDeviceSynchronize")
    rc |= hip_check(hip.hipGraphicsUnmapResources(1, ctypes.byref(resource), None),
                    "hipGraphicsUnmapResources")
    if rc != 0:
        return 2

    # читаем через GL и сверяем
    got = (ctypes.c_ubyte * (nwords * 4))()
    glGetBufferSubData(GL_ARRAY_BUFFER, 0, nwords * 4, ctypes.byref(got))
    ok = got[0] == 0xA5 and got[1] == 0xA5 and got[2] == 0xA5 and got[3] == 0xA5
    bad = sum(1 for i in range(0, min(len(got), 4096), 4) if got[i] != 0xA5)
    print("  байты в VBO    %s (первые 4 = %s, расхождений в 1-й странице: %d)"
          % ("совпали" if ok else "НЕ совпали", list(got[:4]), bad))

    # обратно: GL -> GPU (запись из GL, чтение с GPU в host-буфер)
    glBufferSubData(GL_ARRAY_BUFFER, 0, 16, struct.pack("<4I", 1, 2, 3, 4))
    glFinish()
    hip.hipGraphicsMapResources(1, ctypes.byref(resource), None)
    hip.hipGraphicsResourceGetMappedPointer(ctypes.byref(devptr), ctypes.byref(size), resource)
    out = (ctypes.c_uint * 4)()
    hip.hipMemcpy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    rc = hip.hipMemcpy(out, devptr, 16, 3)  # hipMemcpyDeviceToHost
    print("  GL -> HIP      %s (rc=%d, значения %s)"
          % ("видно" if list(out) == [1, 2, 3, 4] else "НЕ видно", rc, list(out)))
    hip.hipGraphicsUnmapResources(1, ctypes.byref(resource), None)
    ok = ok and list(out) == [1, 2, 3, 4]

    # ---- текстурный путь (hipGraphicsGLRegisterImage)
    print("== image interop ==")
    glGenTextures = gl_proc("glGenTextures", None, ctypes.c_int,
                            ctypes.POINTER(ctypes.c_uint))
    glBindTexture = gl_proc("glBindTexture", None, ctypes.c_uint, ctypes.c_uint)
    glTexImage2D = gl_proc("glTexImage2D", None, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
                           ctypes.c_void_p)
    GL_TEXTURE_2D, GL_RGBA8, GL_RGBA, GL_UNSIGNED_BYTE = 0x0DE1, 0x8058, 0x1908, 0x1401
    tex = ctypes.c_uint(0)
    glGenTextures(1, ctypes.byref(tex))
    glBindTexture(GL_TEXTURE_2D, tex.value)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, args.w, args.h, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, None)
    glFinish()
    img_res = ctypes.c_void_p(0)
    hip.hipGraphicsGLRegisterImage.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                               ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
    rc_img = hip.hipGraphicsGLRegisterImage(ctypes.byref(img_res), tex.value,
                                           0x0DE1, 0)
    print("  hipGraphicsGLRegisterImage(tex %dx%d)  -> rc=%d"
          % (args.w, args.h, rc_img))
    if rc_img == 0:
        hip.hipGraphicsSubResourceGetMappedArray.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                                             ctypes.c_void_p,
                                                             ctypes.c_uint, ctypes.c_uint]
        marr = ctypes.c_void_p(0)
        rc2 = hip.hipGraphicsSubResourceGetMappedArray(ctypes.byref(marr), img_res, 0, 0)
        print("  hipGraphicsSubResourceGetMappedArray   -> rc=%d ptr=%#x"
              % (rc2, marr.value or 0))
        hip.hipGraphicsUnregisterResource(img_res)
    else:
        rc2 = rc_img

    # ---- стабильность: много циклов map/write/unmap
    if args.stability > 0:
        print("== stability: %d циклов map/write/unmap ==" % args.stability)
        t0 = time.perf_counter()
        fails = 0
        for i in range(args.stability):
            rc = hip.hipGraphicsMapResources(1, ctypes.byref(resource), None)
            if rc != 0:
                fails += 1
                continue
            dp = ctypes.c_void_p(0)
            sz = ctypes.c_size_t(0)
            rc = hip.hipGraphicsResourceGetMappedPointer(ctypes.byref(dp),
                                                         ctypes.byref(sz), resource)
            if rc == 0:
                rc = hip.hipMemsetD32(dp, 0x5A5A5A5A, min(sz.value // 4, 2 << 20))
            rc |= hip.hipDeviceSynchronize()
            rc |= hip.hipGraphicsUnmapResources(1, ctypes.byref(resource), None)
            if rc != 0:
                fails += 1
        dt = time.perf_counter() - t0
        print("  циклов %d, ошибок %d, %.2f мс/цикл" % (args.stability, fails,
                                                       dt / args.stability * 1000))

    # ---- цена двух путей
    print("== latency, кадр %dx%d RGBA = %.1f МБ ==" % (args.w, args.h,
                                                        frame_bytes / 1024 / 1024))
    hostbuf = ctypes.create_string_buffer(frame_bytes)
    hip.hipMalloc.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_size_t]
    dev = ctypes.c_void_p(0)
    hip.hipMalloc(ctypes.byref(dev), frame_bytes)
    hip.hipFree.argtypes = [ctypes.c_void_p]

    # прогревы
    for _ in range(3):
        hip.hipMemcpy(hostbuf, dev, frame_bytes, 4)  # D2H
        hip.hipMemcpy(dev, hostbuf, frame_bytes, 5)  # H2D
    hip.hipDeviceSynchronize()

    t0 = time.perf_counter()
    for _ in range(args.reps):
        hip.hipMemcpy(hostbuf, dev, frame_bytes, 4)
        hip.hipMemcpy(dev, hostbuf, frame_bytes, 5)
    hip.hipDeviceSynchronize()
    copy_ms = (time.perf_counter() - t0) / args.reps * 1000

    # interop: map/unmap 8 МБ (регистрация уже сделана; буфер 16 МБ)
    for _ in range(3):
        hip.hipGraphicsMapResources(1, ctypes.byref(resource), None)
        hip.hipGraphicsUnmapResources(1, ctypes.byref(resource), None)
    t0 = time.perf_counter()
    for _ in range(args.reps):
        hip.hipGraphicsMapResources(1, ctypes.byref(resource), None)
        hip.hipGraphicsResourceGetMappedPointer(ctypes.byref(devptr), ctypes.byref(size),
                                              resource)
        hip.hipGraphicsUnmapResources(1, ctypes.byref(resource), None)
    map_ms = (time.perf_counter() - t0) / args.reps * 1000

    print("  copy  (D2H+H2D, синхронно)     %7.2f мс" % copy_ms)
    print("  interop (map+ptr+unmap)        %7.2f мс" % map_ms)
    print("  выигрыш                        %7.2f мс на кадр" % (copy_ms - map_ms))

    hip.hipGraphicsUnregisterResource(resource)
    hip.hipFree(dev)
    opengl32.wglMakeCurrent(None, None)
    opengl32.wglDeleteContext(hglrc)
    user32.ReleaseDC(hwnd, hdc)
    user32.DestroyWindow(hwnd)

    print("\nВЕРДИКТ: interop %s" % ("РАБОТАЕТ (данные сходятся в обе стороны)" if ok
                                    else "регистрируется, но данные не сходятся"))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
