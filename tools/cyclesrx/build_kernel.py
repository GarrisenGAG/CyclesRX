#!/usr/bin/env python3
"""Build the Cycles gfx803 kernel from the sources shipped with Blender.

Cycles in the Windows build of Blender cannot JIT (the release carries only
precompiled `lib/kernel_<arch>.fatbin.zst`), so for gfx803 such a file has to be
built from `.../scripts/addons_core/cycles/source`.

The script repeats exactly the command line Cycles itself would use to compile
the kernel (`device_impl.cpp::compile_kernel` + `common_cflags`) and puts the
result next to the other fatbins.

Usage:
  python build_kernel.py --blender "C:/.../Blender"        # find source itself
  python build_kernel.py --source "C:/.../cycles/source" --out build/kernel_gfx803.fatbin.zst

Next to the result <out>.meta.json is written (Blender version, version
directory, architecture, build time, source statistics); the installer uses it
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
PATCH_DIR = os.path.join(ROOT, "patches", "cycles-gfx803")


def kernel_patches(patch_dir=PATCH_DIR):
    """Patches that change the kernel itself (`src/kernel/...`).

    Blender ships the Cycles sources as is, without our gfx803 fixes:
    without 0006/0007 shadows on flat faces are computed incorrectly, without
    0005 volumes do not compile. Patches 0001-0004, 0008, 0009 are the host
    side (`src/device`, `src/app`, CMake) and have nothing to do with the kernel.
    """
    result = []
    if not os.path.isdir(patch_dir):
        return result
    for name in sorted(os.listdir(patch_dir)):
        if not name.endswith(".patch"):
            continue
        path = os.path.join(patch_dir, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        files = []
        for line in text.splitlines():
            if line.startswith("diff --git "):
                parts = line.split(" b/")
                if len(parts) == 2:
                    files.append(parts[1].strip())
        if files and all(f.startswith("src/kernel/") for f in files):
            result.append((name, path))
    return result


CR = chr(13)
LF = chr(10)
CRLF = CR + LF


def _read_text_keep_eol(path):
    with open(path, "rb") as f:
        data = f.read()
    crlf = (CR.encode() + LF.encode()) in data
    text = data.decode("utf-8", "surrogateescape")
    return text.replace(CRLF, LF), crlf


def _write_text_keep_eol(path, text, crlf):
    if crlf:
        text = text.replace(LF, CRLF)
    with open(path, "wb") as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def apply_unified_patch(dest_root, patch_path, strip=2):
    """Apply a unified diff to the files in dest_root by hand.

    Why not `git apply`: inside a working tree git treats patch paths relative
    to the repository root and silently skips those that did not match; the
    command returns 0 while the files stay unchanged. Besides, our patches are
    in LF and the Blender sources are in CRLF, so the context does not match
    byte for byte. Here the context is compared ignoring trailing spaces and
    CR, and the file EOL is preserved.
    """
    import re as _re

    with open(patch_path, encoding="utf-8", errors="surrogateescape") as f:
        lines = f.read().splitlines()

    i = 0
    touched = []
    while i < len(lines):
        if not lines[i].startswith("diff --git "):
            i += 1
            continue
        i += 1
        while i < len(lines) and not lines[i].startswith("--- "):
            i += 1
        if i >= len(lines):
            break
        old_path = lines[i][4:].split("\t")[0].strip()
        i += 1
        new_path = lines[i][4:].split("\t")[0].strip()
        i += 1
        rel = "/".join(new_path.split("/")[strip:])
        target = os.path.join(dest_root, rel)
        if not os.path.isfile(target):
            raise SystemExit("patch %s: no such file %s" % (os.path.basename(patch_path), target))

        text, crlf = _read_text_keep_eol(target)
        src = text.split("\n")
        delta = 0
        while i < len(lines) and lines[i].startswith("@@"):
            m = _re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[i])
            if not m:
                raise SystemExit("patch %s: cannot parse header %r" %
                                 (os.path.basename(patch_path), lines[i]))
            old_start = int(m.group(1))
            old_count = int(m.group(2) or 1)
            i += 1
            body = []
            while i < len(lines) and lines[i][:1] in (" ", "+", "-", "\\"):
                body.append(lines[i])
                i += 1

            pos = old_start - 1 + delta
            consumed = 0
            for hl in body:
                tag, content = hl[:1], hl[1:]
                if tag == "\\":
                    continue
                if tag == " ":
                    if pos >= len(src) or src[pos].rstrip() != content.rstrip():
                        raise SystemExit(
                            "patch %s did not apply: %s:%d\n  expected: %r\n  in file:   %r"
                            % (os.path.basename(patch_path), rel, pos + 1,
                               content.rstrip(), src[pos].rstrip() if pos < len(src) else None))
                    pos += 1
                    consumed += 1
                elif tag == "-":
                    if pos >= len(src) or src[pos].rstrip() != content.rstrip():
                        raise SystemExit(
                            "patch %s did not apply: %s:%d (deletion)\n  expected: %r\n  in file:   %r"
                            % (os.path.basename(patch_path), rel, pos + 1,
                               content.rstrip(), src[pos].rstrip() if pos < len(src) else None))
                    del src[pos]
                    consumed += 1
                    delta -= 1
                elif tag == "+":
                    src.insert(pos, content)
                    pos += 1
                    delta += 1
            if consumed != old_count:
                raise SystemExit("patch %s: hunk expected %d lines, parsed %d"
                                 % (os.path.basename(patch_path), old_count, consumed))

        _write_text_keep_eol(target, "\n".join(src), crlf)
        touched.append(rel)
    return touched


def prepare_patched_source(src, work_dir):
    """Copy of the sources with the kernel patches applied (a/src/... -> kernel/...).

    The Blender sources must not be touched (this is the user's installation),
    so we build from a copy. If a patch does not apply, that is an error and not
    a reason to build the kernel without the fixes: otherwise you silently get
    a kernel with wrong shadows.
    """
    import shutil

    dest = os.path.join(work_dir, "src-patched")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(work_dir, exist_ok=True)
    shutil.copytree(src, dest)
    applied = []
    for name, path in kernel_patches():
        touched = apply_unified_patch(dest, path, strip=2)
        applied.append("%s (%s)" % (name, ", ".join(touched)))
    return dest, applied


def find_source_from_blender(blender_dir):
    # blender_dir: either the installation root (where blender.exe is) or already cycles/source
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
    .exe itself: in a Blender installation on Windows the exe is in the root and
    the sources are in <version>/.
    """
    if not blender_dir:
        return None
    base = os.path.abspath(blender_dir)
    cands = [base] if base.lower().endswith(".exe") else []
    cands.append(os.path.join(base, "blender.exe"))
    # a version directory was passed, the exe is one level up
    cands.append(os.path.join(os.path.dirname(base), "blender.exe"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def read_file_version(exe_path):
    """FileVersion from the PE version resource.

    Returns exactly the string PowerShell reports as
    (Get-Item <exe>).VersionInfo.FileVersion: first StringFileInfo\\...\\FileVersion
    (that is what .NET shows), otherwise "a.b.c.d" from VS_FIXEDFILEINFO. On any
    error or when the resource is missing, None: metadata must not break the build.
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
            # the resource may hold several languages; like .NET we take the first
            words = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * (n.value // 2))).contents
            count = n.value // 2
            for i in range(0, count - 1, 2):
                sub = "\\StringFileInfo\\%04x%04x\\FileVersion" % (words[i], words[i + 1])
                if ver.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(n)) and n.value:
                    text = ctypes.wstring_at(ptr, n.value).rstrip("\x00").strip()
                    if text:
                        return text
        return fixed
    except Exception:  # noqa: BLE001 - the version is only needed for metadata
        return None


def looks_like_version(name):
    """Does the directory name look like a Blender version: "5.3", "4.2.1"."""
    left, dot, right = name.partition(".")
    return bool(dot) and left.isdigit() and right.replace(".", "").isdigit()


def detect_version_dir(src, blender_arg=None):
    """Version directory name ("5.3") from the source or installation path.

    Blender layout: <install>/<version>/scripts/addons_core/cycles/source, so the
    version is the path component right before scripts. A fallback is an
    installation directory like "Blender 5.3". If it cannot be determined, None.
    """
    for path in (src, blender_arg):
        if not path:
            continue
        parts = [p for p in os.path.abspath(path).replace("\\", "/").split("/") if p]
        for i, part in enumerate(parts[:-1]):
            if part.lower() == "scripts" and parts[i + 1] == "addons_core" and i > 0:
                return parts[i - 1]
        for part in parts:
            # "Blender 5.3" is the installation directory name, not the version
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
    """SHA-256 of blender.exe (in chunks: it is ~127 MB).

    Needed to tell apart builds that have the same FileVersion: Steam updates
    Blender silently and replaces blender.exe, while the version string of 5.3.0
    and 5.3.1 is identical ("5.3"). By the hash the installer sees the swap.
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
    """Writes <out>.meta.json, the binding of the kernel to the Blender version (docs/12 §8).

    blender_version is taken from the FileVersion of blender.exe so the string
    literally matches the one the installer shows (cyclesrx.ps1 Get-BlenderVersion).
    If there is no blender.exe (for example only --source is given), "unknown".
    blender_exe_sha256 is the exact binding to a specific build (see exe_sha256).
    """
    exe = find_blender_exe(args.blender)
    version = read_file_version(exe)
    if args.blender and not version:
        sys.stderr.write("warning: cannot read FileVersion of %s, "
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
    # --meta-only does not rebuild the kernel: keep the original build time and
    # the list of applied patches (they are not recomputed in this mode).
    path = out + ".meta.json"
    old = {}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("built"):
                meta["built"] = old["built"]
        except (OSError, ValueError):
            old = {}
    patches = getattr(args, "source_patches", None) or old.get("source_patches") or []
    if patches:
        meta["source_patches"] = patches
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
                    help="code object version (4 or 5); 0 means the compiler default")
    ap.add_argument("--extra-flag", action="append", default=[],
                    help="extra clang flag (may be repeated)")
    ap.add_argument("--meta-only", action="store_true",
                    help="do not compile: only rewrite <out>.meta.json "
                         "(for example after a Blender update)")
    ap.add_argument("--patches", choices=("auto", "none"), default="auto",
                    help="auto - apply the kernel patches from patches/cycles-gfx803 to a copy "
                         "of the sources (default), none - build as is")
    ap.add_argument("--patch-dir", default=PATCH_DIR, help="directory with the patches")
    args = ap.parse_args(argv)

    src = args.source or (find_source_from_blender(args.blender) if args.blender else None)
    if not src or not os.path.isfile(os.path.join(src, "kernel", "device", "hip", "kernel.cpp")):
        sys.stderr.write("No cycles/source directory with kernel/device/hip/kernel.cpp found\n")
        return 2

    # The metadata describes the Blender sources as is (the installer checks the
    # version against it), while we compile a copy with our kernel patches.
    stats_src = src
    args.source_patches = []
    if args.patches == "auto" and not args.meta_only:
        src, args.source_patches = prepare_patched_source(
            src, os.path.join(ROOT, "build", "tmp", "kernel-src"))
        if args.source_patches:
            print("Kernel patches: %s" % ", ".join(args.source_patches))
        else:
            print("Kernel patches: none (nothing to apply in %s)" % args.patch_dir)

    out = args.out or os.path.join(ROOT, "build", "tmp", "kernel_%s.fatbin.zst" % args.arch)
    if args.meta_only:
        if not os.path.isfile(out):
            sys.stderr.write("--meta-only: no existing kernel %s\n" % out)
            return 2
        print("Metadata without rebuild: %s" % out)
        return 0 if write_meta(out, args, stats_src) else 3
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
    # zstd_compress.exe <in> <out> - the same tool Cycles uses to compress its fatbin
    proc = subprocess.run([ZSTD, raw, out])
    if proc.returncode != 0:
        sys.stderr.write("Compression failed (code %d)\n" % proc.returncode)
        return proc.returncode
    print("Compressed: %s (%d bytes)" % (out, os.path.getsize(out)))
    try:
        write_meta(out, args, stats_src)
    except OSError as ex:
        # without the metadata the kernel stays valid, but the installer cannot
        # check the Blender version
        sys.stderr.write("warning: cannot write metadata %s.meta.json: %s\n"
                         % (out, ex))
    if not args.keep_raw:
        try:
            os.remove(raw)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
