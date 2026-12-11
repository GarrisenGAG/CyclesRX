#!/usr/bin/env python3
"""Build the gfx803 Cycles kernel from the sources shipped with Blender.

Cycles in the Windows build of Blender can NOT JIT (the release ships only
precompiled `lib/kernel_<arch>.fatbin.zst`), so for gfx803 we have to build
such a file ourselves from `.../scripts/addons_core/cycles/source`.

The script repeats exactly the command line Cycles itself would use to compile
its kernel (`device_impl.cpp::compile_kernel` + `common_cflags`) and puts the
result next to the other fatbins.

Usage:
  python build_kernel.py --blender "C:/.../Blender"        # find source automatically
  python build_kernel.py --source "C:/.../cycles/source" --out build/kernel_gfx803.fatbin.zst

Next to the result, <out>.meta.json is written (Blender version, version
directory, architecture, build time, source statistics) — the installer uses it
to check that the kernel was built for the same Blender version (docs/12 §8).
"""

import argparse
import ctypes
import datetime
import json
import os
import subprocess
import sys
import time

ROOT = os.environ.get("CYCLESRX_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
HIPCC = os.path.join(ROOT, "tools", "toolchain", "hipcc", "hipcc.py")
ZSTD = os.path.join(ROOT, "build", "hip", "bin", "zstd_compress.exe")


def find_source_from_blender(blender_dir):
    # blender_dir: either the installation root (where blender.exe is) or cycles/source itself
    cands = []
    base = os.path.abspath(blender_dir)
    if os.path.isdir(os.path.join(base, "scripts", "addons_core", "cycles", "source")):
        cands.append(os.path.join(base, "scripts", "addons_core", "cycles", "source"))
    for ver in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        p = os.path.join(base, ver, "scripts", "addons_core", "cycles", "source")
        if os.path.isdir(p):
            cands.append(p)
    if os.path.isdir(os.path.join(base, "source", "kernel", "device", "hip")):
        cands.append(base)
    return cands[0] if cands else None


def find_blender_exe(blender_dir):
    """Path to blender.exe from the installation directory.

    Accepts the installation root, the version directory (<Blender>/5.3) or the
    .exe itself: in a Windows Blender install the exe sits in the root and the
    sources live in <version>/.
    """
    if not blender_dir:
        return None
    base = os.path.abspath(blender_dir)
    cands = [base] if base.lower().endswith(".exe") else []
    cands.append(os.path.join(base, "blender.exe"))
    # a version directory was passed — the exe is one level up
    cands.append(os.path.join(os.path.dirname(base), "blender.exe"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def read_file_version(exe_path):
    """FileVersion from the PE version resource.

    Returns exactly the string PowerShell reports as
    (Get-Item <exe>).VersionInfo.FileVersion: first StringFileInfo\\...\\FileVersion
    (the one .NET shows), otherwise "a.b.c.d" from VS_FIXEDFILEINFO. On any
    error or a missing resource — None: metadata must not break the build.
    """
    if not exe_path or os.name != "nt":
        return None
    try:
        from ctypes import wintypes

        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(exe_path, None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(exe_path, 0, size, buf):
            return None
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        fixed = None
        if ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(n)) and n.value >= 52:
            vals = ctypes.cast(ptr, ctypes.POINTER(wintypes.DWORD * 13)).contents
            if vals[0] == 0xFEEF04BD:  # VS_FFI_SIGNATURE
                ms, ls = vals[2], vals[3]
                fixed = "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
        if (ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr),
                               ctypes.byref(n)) and n.value >= 4):
            # the resource may hold several languages — like .NET, take the first
            words = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * (n.value // 2))).contents
            count = n.value // 2
            for i in range(0, count - 1, 2):
                sub = "\\StringFileInfo\\%04x%04x\\FileVersion" % (words[i], words[i + 1])
                if ver.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(n)) and n.value:
                    text = ctypes.wstring_at(ptr, n.value).rstrip("\x00").strip()
                    if text:
                        return text
        return fixed
    except Exception:  # noqa: BLE001 — the version is needed only for metadata
        return None


def looks_like_version(name):
    """Whether a directory name looks like a Blender version: "5.3", "4.2.1"."""
    left, dot, right = name.partition(".")
    return bool(dot) and left.isdigit() and right.replace(".", "").isdigit()


def detect_version_dir(src, blender_arg=None):
    """Version directory name ("5.3") from the source or installation path.

    Blender layout: <install>/<version>/scripts/addons_core/cycles/source,
    so the version is the path component right before scripts. The fallback is
    an installation directory named "Blender 5.3". If undetermined — None.
    """
    for path in (src, blender_arg):
        if not path:
            continue
        parts = [p for p in os.path.abspath(path).replace("\\", "/").split("/") if p]
        for i, part in enumerate(parts[:-1]):
            if part.lower() == "scripts" and parts[i + 1] == "addons_core" and i > 0:
                return parts[i - 1]
        for part in parts:
            # "Blender 5.3" is an installation directory name, not a version
            name = part[len("blender "):] if part.lower().startswith("blender ") else part
            if looks_like_version(name):
                return name
    return None


def source_stats(src):
    """Number of files and the total size of the source tree (for metadata)."""
    files = size = 0
    for dirpath, _dirnames, filenames in os.walk(src):
        for name in filenames:
            try:
                size += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                continue
            files += 1
    return files, size


def exe_sha256(exe_path):
    """SHA-256 of the blender.exe file (in chunks: it is ~127 MB).

    Needed to tell builds apart when their FileVersion is the same: Steam
    updates Blender silently and swaps blender.exe, while the version string of
    5.3.0 and 5.3.1 is identical ("5.3"). The hash lets the installer see the swap.
    """
    if not exe_path or not os.path.isfile(exe_path):
        return None
    import hashlib

    h = hashlib.sha256()
    try:
        with open(exe_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def write_meta(out, args, src):
    """Writes <out>.meta.json — the kernel's tie to the Blender version (docs/12 §8).

    blender_version comes from the blender.exe FileVersion so the string matches
    literally the one the installer shows (cyclesrx.ps1 Get-BlenderVersion).
    With no blender.exe (e.g. only --source was given) — "unknown".
    blender_exe_sha256 — an exact tie to a specific build (see exe_sha256).
    """
    exe = find_blender_exe(args.blender)
    version = read_file_version(exe)
    if args.blender and not version:
        sys.stderr.write("warning: could not read the FileVersion of %s — "
                         "metadata will say unknown\n" % (exe or args.blender))
    files, size = source_stats(src)
    meta = {
        "schema": 1,
        "blender_version": version or "unknown",
        "blender_dir": detect_version_dir(src, args.blender),
        "arch": args.arch,
        "built": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "toolchain": "hipcc+clang17",
        "source_files": files,
        "source_bytes": size,
    }
    # --meta-only does not rebuild the kernel: keep the original build time.
    path = out + ".meta.json"
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("built"):
                meta["built"] = old["built"]
        except (OSError, ValueError):
            pass
    digest = exe_sha256(exe)
    if digest:
        meta["blender_exe_sha256"] = digest
    path = out + ".meta.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("Metadata: %s" % path)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", help="Blender installation directory (where blender.exe is)")
    ap.add_argument("--source", help="cycles/source directory (overrides --blender)")
    ap.add_argument("--arch", default="gfx803")
    ap.add_argument("--out", help="output .fatbin.zst")
    ap.add_argument("--keep-raw", action="store_true", help="do not delete the uncompressed fatbin")
    ap.add_argument("--code-object-version", type=int, default=0,
                    help="code object version (4 or 5); 0 — the compiler default")
    ap.add_argument("--extra-flag", action="append", default=[],
                    help="extra clang flag (may be given more than once)")
    ap.add_argument("--meta-only", action="store_true",
                    help="do not compile: only rewrite <out>.meta.json "
                         "(for example, after a Blender update)")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("cycles/source directory with kernel/device/hip/kernel.cpp not found\n")
        return 2

    out = args.out or os.path.join(ROOT, "build", "tmp", "kernel_%s.fatbin.zst" % args.arch)
    if args.meta_only:
        if not os.path.isfile(out):
            sys.stderr.write("--meta-only: no built kernel %s\n" % out)
            return 2
        print("Metadata without a rebuild: %s" % out)
        return 0 if write_meta(out, args, src) else 3
    raw = out[:-4] if out.endswith(".zst") else out + ".fatbin"
    os.makedirs(os.path.dirname(os.path.abspath(raw)), exist_ok=True)

    kernel_cpp = os.path.join(src, "kernel", "device", "hip", "kernel.cpp")
    cflags = [
        "python", HIPCC,
        "-Wno-parentheses-equality",
        "-Wno-unused-value",
        "-ffast-math",
        "-std=c++17",
        "--offload-arch=" + args.arch,
        "--genco",
        kernel_cpp,
        "-D", "CCL_NAMESPACE_BEGIN=",
        "-D", "CCL_NAMESPACE_END=",
        "-D", "HIPCC",
        "-D", "WITH_NANOVDB",
        "-I", src,
        "-Wno-parentheses-equality",
        "-Wno-unused-value",
        "-ffast-math",
        "-std=c++17",
        "-o", raw,
    ]
    if args.code_object_version:
        cflags += ["-mcode-object-version=%d" % args.code_object_version]
    for extra in args.extra_flag:
        cflags.append(extra)
    print("Kernel: %s" % kernel_cpp)
    print("Architecture: %s" % args.arch)
    t0 = time.time()
    proc = subprocess.run(cflags)
    if proc.returncode != 0:
        sys.stderr.write("Kernel compilation failed (code %d)\n" % proc.returncode)
        return proc.returncode
    print("Compiled in %.1f s: %s (%d bytes)" % (time.time() - t0, raw, os.path.getsize(raw)))

    if not os.path.isfile(ZSTD):
        sys.stderr.write("zstd_compress.exe not found: %s\n" % ZSTD)
        return 3
    # zstd_compress.exe <in> <out> — the same tool Cycles uses to compress its fatbin
    proc = subprocess.run([ZSTD, raw, out])
    if proc.returncode != 0:
        sys.stderr.write("Compression failed (code %d)\n" % proc.returncode)
        return proc.returncode
    print("Compressed: %s (%d bytes)" % (out, os.path.getsize(out)))
    try:
        write_meta(out, args, src)
    except OSError as ex:
        # without metadata the kernel stays valid, but the installer cannot check the Blender version
        sys.stderr.write("warning: could not write metadata %s.meta.json: %s\n"
                         % (out, ex))
    if not args.keep_raw:
        try:
            os.remove(raw)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
