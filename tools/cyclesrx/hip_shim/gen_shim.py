#!/usr/bin/env python3
"""Generator of shims for amdhip64_6.dll (CyclesRX HIP shim).

Blender 5.3 builds Cycles against HIP 6 (hipew6): it loads `amdhip64_6.dll` and
requires exactly 125 functions, including `hipGetDevicePropertiesR0600` (absent
in HIP 5.7) and the version 6 layout of `hipDeviceProp_t`. The driver runtime on
older Radeon cards is HIP 5.7 (`C:\\Windows\\System32\\amdhip64.dll`): it executes
gfx803 code objects but exports 124 of the 125 names and understands only the
HIP 5 layout.

The script reads the hipew headers from the Cycles tree and generates:
  gen/rx_hipew6.h      - hipew6.h without the extern variable declarations
  gen/rx_api6.h        - hipew.h (HIP 6) without extern, with rx_hipew6.h pulled in
  gen/shim_forward.c   - 108 forwarder functions to the real amdhip64.dll
                         (signatures come from the typedefs, the compiler checks them)
  gen/rx_attrs.h       - hipDeviceAttribute_t values (HIP 6) and the
                         "HIP 6 -> HIP 5" map by name
  gen/shim_exports.def - export manifest (for reference)
  gen/rx_signatures.txt - prototypes of the local functions (for cross-checking)

Usage:
  python gen_shim.py [--cycles <path to work/cycles>]
"""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CYCLES = os.path.abspath(os.path.join(HERE, "..", "..", "..", "work", "cycles"))

# Functions the shim implements itself (everything else is a forwarder).
LOCAL = [
    "hipGetDevicePropertiesR0600",
    "hipDeviceGetAttribute",
    "hipDriverGetVersion",
    "hipInit",
    "hipCtxCreate",
    "hipStreamCreate",
    "hipStreamCreateWithFlags",
    "hipStreamDestroy",
    "hipStreamSynchronize",
    "hipMemcpyHtoDAsync",
    "hipMemcpyDtoHAsync",
    "hipMemcpyDtoDAsync",
    "hipDrvMemcpy2DUnaligned",
    "hipMemcpyParam2D",
    "hipDrvMemcpy3D",
    "hipPointerGetAttributes",
    "hipMemcpyParam2DAsync",
    "hipDrvMemcpy3DAsync",
    "hipMemsetD8Async",
    "hipMemsetD16Async",
    "hipMemsetD32Async",
    "hipModuleLaunchKernel",
    "hipModuleLoadData",
    "hipModuleGetFunction",
]
# The HIP 5.7 name for device properties (absent in hipew6, forwarder by hand).
EXTRA_FORWARD = ["hipGetDeviceProperties"]

SKIP_ATTRS = {"hipDeviceAttributeCudaCompatibleBegin", "hipDeviceAttributeCudaCompatibleEnd",
              "hipDeviceAttributeAmdSpecificBegin", "hipDeviceAttributeAmdSpecificEnd",
              "hipDeviceAttributeVendorSpecificBegin"}


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def strip_externs(text):
    return re.sub(r"^[ \t]*extern[^\n]*\n", "", text, flags=re.M)


def parse_enum(text, enum_name):
    """name -> value for a C enum with implicit values."""
    m = re.search(r"enum\s+" + re.escape(enum_name) + r"\s*\{(.*?)\}", text, flags=re.S)
    if not m:
        raise SystemExit("enum %s not found" % enum_name)
    body = strip_comments(m.group(1))
    out = {}
    value = 0
    for raw in body.split(","):
        item = raw.strip()
        if not item:
            continue
        if "=" in item:
            name, val = item.split("=", 1)
            name = name.strip()
            val = val.strip()
            try:
                value = int(val, 0)
            except ValueError:
                value = out.get(val, value)
        else:
            name = item
        if re.fullmatch(r"[A-Za-z_]\w*", name):
            out[name] = value
            value += 1
    return out


def parse_typedefs(text):
    """hipName -> (ret, params) from hipew.h."""
    text = strip_comments(text)
    out = {}
    pat = r"typedef\s+([A-Za-z_][A-Za-z0-9_\s\*]*?)\s+HIPAPI\s+t(hip\w+)\s*\(([^;]*?)\)\s*;"
    for m in re.finditer(pat, text, flags=re.S):
        ret, name, params = m.group(1).strip(), m.group(2), " ".join(m.group(3).split())
        out[name] = (ret, params)
    return out


def split_params(params):
    if params.strip() in ("", "void"):
        return []
    out, depth, cur = [], 0, ""
    for ch in params:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def param_name(param):
    t = re.sub(r"\[[^\]]*\]", "", param).strip()
    m = re.search(r"([A-Za-z_]\w*)\s*$", t)
    return m.group(1) if m else None


INTEROP_API = ("hipGraphicsGLRegisterBuffer", "hipGraphicsGLRegisterImage",
               "hipGraphicsMapResources", "hipGraphicsUnmapResources",
               "hipGraphicsUnregisterResource", "hipGraphicsResourceGetMappedPointer",
               "hipGraphicsSubResourceGetMappedArray", "hipGLGetDevices")


def emit_forwarder(name, ret, params):
    ps = split_params(params)
    decls, args = [], []
    for i, p in enumerate(ps):
        nm = param_name(p)
        if nm is None:
            nm = "a%d" % i
            decls.append("%s %s" % (p, nm))
        else:
            decls.append(p)
        args.append(nm)
    decl = ", ".join(decls)
    argl = ", ".join(args)
    out = []
    out.append("typedef %s (HIPAPI *rx_t_%s)(%s);" % (ret, name, params))
    out.append("static rx_t_%s rx_fw_%s;" % (name, name))
    out.append("__declspec(dllexport) %s HIPAPI %s(%s)" % (ret, name, decl))
    out.append("{")
    out.append("  if (!rx_fw_%s) {" % name)
    out.append('    rx_fw_%s = (rx_t_%s)rx_fw_lookup("%s");' % (name, name, name))
    out.append("  }")
    if ret == "void":
        out.append("  if (rx_fw_%s) {" % name)
        out.append("    rx_fw_%s(%s);" % (name, argl))
        out.append("  }")
    elif ret.strip() == "const char*":
        out.append("  if (!rx_fw_%s) {" % name)
        out.append('    return "unavailable";')
        out.append("  }")
        out.append("  return rx_fw_%s(%s);" % (name, argl))
    else:
        out.append("  if (!rx_fw_%s) {" % name)
        out.append('    rx_missing("%s");' % name)
        out.append("    return hipErrorNotSupported;")
        out.append("  }")
        if name in INTEROP_API:
            # interop calls are visible in the log: they are what shows that the
            # viewport really took the PBO registration path and not copying
            out.append("  {")
            out.append("    static int seen;")
            out.append("    hipError_t rc = rx_fw_%s(%s);" % (name, argl))
            out.append("    if (seen++ < 8) {")
            out.append('      rx_log(1, "interop: %s -> rc=%%d", (int)rc);' % name)
            out.append("    }")
            out.append("    return rc;")
            out.append("  }")
        else:
            out.append("  return rx_fw_%s(%s);" % (name, argl))
    out.append("}")
    out.append("")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", default=DEFAULT_CYCLES)
    args = ap.parse_args(argv)

    hip_dir = os.path.join(args.cycles, "third_party", "hipew")
    hipew_c = read(os.path.join(hip_dir, "src", "hipew.c"))
    hipew_h = read(os.path.join(hip_dir, "include", "hipew.h"))
    hipew5 = read(os.path.join(hip_dir, "include", "hipew5.h"))
    hipew6 = read(os.path.join(hip_dir, "include", "hipew6.h"))

    required = list(dict.fromkeys(re.findall(r"HIP_LIBRARY_FIND(?:_CHECKED)?\((hip\w+)\)", hipew_c)))
    typedefs = parse_typedefs(hipew_h)

    gen = os.path.join(HERE, "gen")
    os.makedirs(gen, exist_ok=True)
    local_set = set(LOCAL)

    # --- type headers ----------------------------------------------------
    h6 = strip_externs(hipew6)
    h6 = re.sub(r"^[ \t]*#define[ \t]+hipGetDeviceProperties[ \t]+hipGetDevicePropertiesR0600[^\n]*\n",
                "", h6, flags=re.M)
    with open(os.path.join(gen, "rx_hipew6.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write("/* Generated by gen_shim.py from hipew6.h - do not edit by hand. */\n" + h6)

    h_api = strip_externs(hipew_h)
    h_api = re.sub(r"#[ \t]*ifdef[ \t]+WITH_HIP_SDK_5.*?#[ \t]*endif[^\n]*\n",
                   '#include "rx_hipew6.h"\n', h_api, flags=re.S)
    with open(os.path.join(gen, "rx_api6.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write("/* Generated by gen_shim.py from hipew.h - do not edit by hand. */\n" + h_api)

    # --- .def (reference manifest) ---------------------------------------
    lines = ["; Generated by gen_shim.py - reference export manifest.",
             "; Not used in linking: the export is set by __declspec(dllexport).",
             "LIBRARY amdhip64_6",
             "EXPORTS"]
    for name in required:
        lines.append("    %s" % name)
    with open(os.path.join(gen, "shim_exports.def"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")

    # --- attributes ------------------------------------------------------
    a5 = {n: v for n, v in parse_enum(hipew5, "hipDeviceAttribute_t").items() if n not in SKIP_ATTRS}
    a6 = {n: v for n, v in parse_enum(hipew6, "hipDeviceAttribute_t").items() if n not in SKIP_ATTRS}

    out = ["/* Generated by gen_shim.py - do not edit by hand. */", "#pragma once", ""]
    for n, v in a6.items():
        out.append("#define RX6_ATTR_%s %d" % (n[len("hipDeviceAttribute"):], v))
    out.append("")
    out.append("static int rx5_attr_value(int attr6)")
    out.append("{")
    out.append("  switch (attr6) {")
    unknown = []
    for n, v in a6.items():
        if n in a5:
            out.append("  case %d: return %d;" % (v, a5[n]))
        else:
            unknown.append(n)
            out.append("  case %d: return -1;" % v)
    out.append("  default: return -1;")
    out.append("  }")
    out.append("}")
    out.append("")
    out.append("static const char *rx6_attr_name(int attr6)")
    out.append("{")
    out.append("  switch (attr6) {")
    for n, v in a6.items():
        out.append('  case %d: return "%s";' % (v, n))
    out.append('  default: return "unknown";')
    out.append("  }")
    out.append("}")
    out.append("")
    with open(os.path.join(gen, "rx_attrs.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")

    # --- forwarders ------------------------------------------------------
    fwd_names = [n for n in required if n not in local_set and n in typedefs]
    no_typedef = [n for n in required if n not in local_set and n not in typedefs
                  and n not in EXTRA_FORWARD]
    if no_typedef:
        print("WARNING: forwarder without a typedef: %s" % no_typedef, file=sys.stderr)

    parts = ["/* Generated by gen_shim.py - do not edit by hand.",
             " *",
             " * Forwarders to the real driver amdhip64.dll (HIP 5.7).",
             " * Signatures are taken from the typedefs of hipew.h, so each one is",
             " * checked by the compiler: a mismatch with the header means a build error.",
             " */",
             '#include "rx_api6.h"',
             "",
             "extern void *rx_fw_lookup(const char *name);",
             "extern void rx_log(int level, const char *fmt, ...);",
             "extern void rx_missing(const char *name);",
             ""]
    for name in fwd_names:
        ret, params = typedefs[name]
        parts.append(emit_forwarder(name, ret, params))

    parts.append("typedef hipError_t (HIPAPI *rx_t_hipGetDeviceProperties)(void *props, int deviceId);")
    parts.append("static rx_t_hipGetDeviceProperties rx_fw_hipGetDeviceProperties;")
    parts.append("__declspec(dllexport) hipError_t HIPAPI hipGetDeviceProperties(void *props, "
                 "int deviceId)")
    parts.append("{")
    parts.append("  if (!rx_fw_hipGetDeviceProperties) {")
    parts.append("    rx_fw_hipGetDeviceProperties = (rx_t_hipGetDeviceProperties)rx_fw_lookup("
                 "\"hipGetDeviceProperties\");")
    parts.append("  }")
    parts.append("  if (!rx_fw_hipGetDeviceProperties) {")
    parts.append('    rx_missing("hipGetDeviceProperties");')
    parts.append("    return hipErrorNotSupported;")
    parts.append("  }")
    parts.append("  return rx_fw_hipGetDeviceProperties(props, deviceId);")
    parts.append("}")
    parts.append("")
    with open(os.path.join(gen, "shim_forward.c"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(parts))

    # --- prototypes of the local functions (for cross-checking) ------------
    sig = []
    for name in LOCAL:
        if name in typedefs:
            ret, params = typedefs[name]
            sig.append("%s %s(%s);" % (ret, name, params))
        else:
            sig.append("/* %s: implemented in shim.c by hand */" % name)
    with open(os.path.join(gen, "rx_signatures.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sig) + "\n")

    print("exports total: %d, local: %d, forwarders: %d"
          % (len(required), len(local_set), len(fwd_names) + len(EXTRA_FORWARD)))
    print("HIP 6 attributes: %d, without a HIP 5 counterpart: %d" % (len(a6), len(unknown)))
    print("without a counterpart: %s" % ", ".join(unknown[:12]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
