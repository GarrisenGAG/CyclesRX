                      
"""CI job for the gfx803 kernel: build it for a given Blender, run the checks and publish the bundle.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))
KERNEL_NAME = "kernel_gfx803.fatbin.zst"
SHIM_NAME = "amdhip64_6.dll"
PY = sys.executable

def say(msg):
    print("CYCLESRX_CI: %s" % msg, flush=True)

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def find_blender_exe(path):
    path = os.path.abspath(path)
    for cand in (path, os.path.join(path, "blender.exe"),
                 os.path.join(os.path.dirname(path), "blender.exe")):
        if os.path.isfile(cand) and cand.lower().endswith(".exe"):
            return cand
    raise SystemExit("no blender.exe in %s" % path)

def find_source(blender_exe):
    """cycles/source folder next to the exe: <root>/<ver>/scripts/addons_core/..."""
    root = os.path.dirname(blender_exe)
    cands = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        p = os.path.join(root, name, "scripts", "addons_core", "cycles", "source")
        if os.path.isdir(p):
            cands.append(p)
    p = os.path.join(root, "scripts", "addons_core", "cycles", "source")
    if os.path.isdir(p):
        cands.append(p)
    if not cands:
        raise SystemExit("no scripts/addons_core/cycles/source next to %s" % blender_exe)
                                                         
    for c in cands:
        if os.path.isfile(os.path.join(c, "kernel", "device", "hip", "kernel.cpp")):
            return c
    return cands[0]

def cycles_lib(blender_exe):
    root = os.path.dirname(blender_exe)
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        p = os.path.join(root, name, "scripts", "addons_core", "cycles", "lib")
        if os.path.isdir(p):
            return p
    raise SystemExit("no cycles/lib next to %s" % blender_exe)

def file_version(exe):
    sys.path.insert(0, TOOLS)
    try:
        from build_kernel import read_file_version
        return read_file_version(exe) or "?"
    finally:
        sys.path.pop(0)

def meta_matches(meta_path, exe, source):
    """Was the kernel built for exactly this blender.exe and these sources?"""
    if not os.path.isfile(meta_path):
        return False, "no metadata"
    try:
        meta = json.load(open(meta_path, encoding="utf-8"))
    except Exception as ex:
        return False, "metadata unreadable: %s" % ex

    if meta.get("blender_exe_sha256") != sha256(exe):
        return False, "blender.exe sha256 differs"

    nfiles = 0
    nbytes = 0
    for base, _dirs, files in os.walk(source):
        for f in files:
            nfiles += 1
            nbytes += os.path.getsize(os.path.join(base, f))
    if meta.get("source_files") != nfiles or meta.get("source_bytes") != nbytes:
        return False, "sources changed (%s/%s against %s/%s)" % (
            meta.get("source_files"), meta.get("source_bytes"), nfiles, nbytes)
    return True, "metadata matches (%s)" % meta.get("blender_version", "?")

def run(cmd, log_path, env=None, timeout=3600):
    say("$ %s" % " ".join(cmd))
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           env=env or os.environ.copy(), timeout=timeout)
        out = p.stdout.decode("utf-8", "replace")
        log.write(out)
    say("  -> rc=%d, %.1f s, log %s" % (p.returncode, time.time() - t0, log_path))
    return p.returncode, out

def install_kernel(blender_exe, kernel, meta_path):
    lib = cycles_lib(blender_exe)
    dst = os.path.join(lib, KERNEL_NAME)
    shutil.copy2(kernel, dst)
    if os.path.isfile(meta_path):
        shutil.copy2(meta_path, dst + ".meta.json")
    shim_src = os.path.join(TOOLS, "hip_shim", SHIM_NAME)
    shim_dst = os.path.join(os.path.dirname(blender_exe), SHIM_NAME)
    if os.path.isfile(shim_src) and not os.path.isfile(shim_dst):
        shutil.copy2(shim_src, shim_dst)
    say("kernel installed: %s" % dst)
    return dst

CHECK_ARGS = {
    "shadow": "--only-shadow",
    "bake": "--only-bake",
    "light-linking": "--only-light-linking",
    "procedural": "--only-procedural",
    "cryptomatte": "--only-cryptomatte",
}

def verify(blender_exe, checks, outdir, timeout):
    if checks == ["none"]:
        say("checks disabled (--check none)")
        return True, []

                                                                     
                                                                              
    if "full" in checks:
        runs = [("full", [])]
    else:
        runs = []
        for c in checks:
            if c not in CHECK_ARGS:
                raise SystemExit("unknown check %r (known: %s, full)" %
                                 (c, ", ".join(sorted(CHECK_ARGS))))
            runs.append((c, [CHECK_ARGS[c]]))

    results = []
    ok_all = True
    for name, args in runs:
        cmd = [blender_exe, "-b", "--factory-startup", "--python",
               os.path.join(TOOLS, "verify_features.py")]
        if args:
            cmd += ["--"] + args
        env = os.environ.copy()
        env["CYCLESRX_FEAT_OUT"] = os.path.join(outdir, "verify_%s.png" % name)
        env.setdefault("CYCLESRX_FEAT_X", "320")
        env.setdefault("CYCLESRX_FEAT_Y", "200")
        t_check = time.time()
        rc, out = run(cmd, os.path.join(outdir, "verify_%s.log" % name), env, timeout)

        found = re.findall(r"CYCLESRX_CHECK:\s+(\S+)\s+(OK|SKIP|FAIL)", out)
        results.extend(found)
        verdict = re.search(r"CYCLESRX_RESULT:\s+(\S+)", out)
        ok = rc == 0 and bool(verdict) and verdict.group(1).startswith("OK")
        ok_all = ok_all and ok
        say("check %-14s %s (rc=%d, %.0f s)" %
            (name, "OK" if ok else "FAIL", rc, time.time() - t_check))

    say("checks: %s | verdict: %s" %
        (", ".join("%s=%s" % (n, s) for n, s in results) or "no lines",
         "OK" if ok_all else "FAIL"))
    return ok_all, [{"name": n, "status": s} for n, s in results]

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="CI: build and verify the gfx803 Cycles kernel for an installed Blender")
    ap.add_argument("--blender", required=True,
                    help="Blender install folder (or blender.exe itself)")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "ci"),
                    help="where to put the kernel, logs, manifest and bundle")
    ap.add_argument("--force", action="store_true", help="rebuild even when the metadata matches")
    ap.add_argument("--skip-build", action="store_true",
                    help="skip the build, verify and package what is already built")
    ap.add_argument("--check", action="append", default=None,
                    help="verify_features check: shadow|bake|light-linking|procedural|cryptomatte|full "
                         "(shadow by default)")
    ap.add_argument("--no-package", action="store_true", help="do not build the zip bundle")
    ap.add_argument("--json", help="where to write the manifest (default <out>/manifest.json)")
    ap.add_argument("--timeout", type=int, default=3600, help="timeout of one stage, seconds")
    args = ap.parse_args(argv)

    checks = args.check or ["shadow"]
    os.makedirs(args.out, exist_ok=True)
    started = datetime.datetime.now().astimezone()

    exe = find_blender_exe(args.blender)
    source = find_source(exe)
    version = file_version(exe)
    say("Blender: %s" % exe)
    say("version: %s, sources: %s" % (version, source))

    kernel = os.path.join(args.out, KERNEL_NAME)
    meta_path = kernel + ".meta.json"

                             
    fresh, why = meta_matches(meta_path, exe, source)
    say("metadata: %s" % why)
    build_needed = args.force or not fresh
    if args.skip_build:
        build_needed = False
        if not os.path.isfile(kernel):
            say("--skip-build, but there is no kernel at %s, taking it from dist/CyclesRX" % kernel)
            kernel = os.path.join(ROOT, "dist", "CyclesRX", "files", KERNEL_NAME)
            meta_path = kernel + ".meta.json"
            if not os.path.isfile(kernel):
                raise SystemExit(3)

    built = False
    t_build = 0.0
    if build_needed:
        if not os.path.isfile(os.path.join(ROOT, "tools", "toolchain", "hipcc", "hipcc.py")):
            say("no toolchain (tools/toolchain/hipcc), cannot build")
            return 3
        t0 = time.time()
        rc, _ = run([PY, os.path.join(TOOLS, "build_kernel.py"),
                     "--blender", exe, "--source", source, "--out", kernel],
                    os.path.join(args.out, "build.log"), timeout=args.timeout)
        t_build = time.time() - t0
        if rc != 0 or not os.path.isfile(kernel):
            say("BUILD FAILED (rc=%d)" % rc)
            return 2
        built = True
        say("kernel: %s (%.1f KB, %.1f min)" %
            (os.path.basename(kernel), os.path.getsize(kernel) / 1024, t_build / 60))
    else:
        say("no build needed: the kernel already matches this Blender build")

                             
    if args.skip_build and os.path.dirname(kernel) != args.out:
        staged = os.path.join(args.out, KERNEL_NAME)
        shutil.copy2(kernel, staged)
        kernel = staged
    install_kernel(exe, kernel, meta_path)
    ok, results = verify(exe, checks, args.out, args.timeout)

                      
    package_path = None
    if not args.no_package:
        dist_dir = os.path.join(args.out, "dist")
        rc, _ = run([PY, os.path.join(TOOLS, "package.py"), "--kernel", kernel,
                     "--out", dist_dir],
                    os.path.join(args.out, "package.log"), timeout=args.timeout)
        if rc != 0:
            say("packaging failed (rc=%d)" % rc)
        else:
                                                                          
            import zipfile

            pkg_dir = os.path.join(dist_dir, "CyclesRX")
            if os.path.isdir(pkg_dir):
                stamp = datetime.datetime.now().strftime("%Y.%m.%d")
                package_path = os.path.join(dist_dir, "CyclesRX-%s-%s.zip" % (version, stamp))
                with zipfile.ZipFile(package_path, "w", zipfile.ZIP_DEFLATED) as z:
                    for base, _dirs, files in os.walk(pkg_dir):
                        for f in sorted(files):
                            full = os.path.join(base, f)
                            z.write(full, os.path.relpath(full, dist_dir))
                say("bundle: %s (%.1f KB)" %
                    (package_path, os.path.getsize(package_path) / 1024))

    manifest = {
        "schema": 1,
        "built": (started.isoformat() if built else None),
        "finished": datetime.datetime.now().astimezone().isoformat(),
        "blender_exe": exe,
        "blender_version": version,
        "blender_exe_sha256": sha256(exe),
        "kernel": os.path.basename(kernel),
        "kernel_sha256": sha256(kernel),
        "kernel_bytes": os.path.getsize(kernel),
        "build_seconds": round(t_build, 1),
        "checks_requested": checks,
        "checks": results,
        "verify_ok": ok,
        "package": package_path,
        "host": os.environ.get("COMPUTERNAME", "?"),
    }
    out_json = args.json or os.path.join(args.out, "manifest.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    say("manifest: %s" % out_json)

    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("kernel_sha256=%s\n" % manifest["kernel_sha256"])
            f.write("kernel=%s\n" % os.path.abspath(kernel))
            f.write("manifest=%s\n" % os.path.abspath(out_json))
            f.write("package=%s\n" % (package_path or ""))

    if not ok:
        say("RESULT: checks failed")
        return 2
    say("RESULT: OK (%s, kernel %s...)" % (version, manifest["kernel_sha256"][:12]))
    return 0

if __name__ == "__main__":
    sys.exit(main())
