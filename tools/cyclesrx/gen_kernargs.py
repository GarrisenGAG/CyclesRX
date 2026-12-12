#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Extraction of kernarg layouts from the gfx803 code object.

Why: the driver HIP 5.7 rejects a launch through `extra` when the buffer size does
not match `kernarg_segment_size` from the kernel metadata (`hipErrorInvalidValue`).
So the layout has to be taken from the metadata instead of guessed.

How: clang-offload-bundle -> ELF for gfx803 -> .note section with NT_AMDGPU_METADATA
(msgpack) -> for each kernel `kernarg_segment_size` and the argument list
(`.offset`, `.size`, `.value_kind`).

Output: tools/cyclesrx/hip_shim/rx_kernargs.h (table for the shim) and a printed summary.

Run: python tools/cyclesrx/gen_kernargs.py [--bundle build/tmp/kernel_gfx803_elf.fatbin]
"""

import argparse
import struct
import sys

BUNDLE_MAGIC = b"__CLANG_OFFLOAD_BUNDLE__"
NT_AMDGPU_METADATA = 32


# --------------------------------------------------------------- msgpack
class MP:
    def __init__(self, buf, pos=0):
        self.b = buf
        self.p = pos

    def u8(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def take(self, n):
        v = self.b[self.p:self.p + n]
        self.p += n
        return v

    def unpack(self):
        c = self.u8()
        if c <= 0x7F:
            return c
        if 0x80 <= c <= 0x8F:
            return {self.unpack(): self.unpack() for _ in range(c & 0x0F)}
        if 0x90 <= c <= 0x9F:
            return [self.unpack() for _ in range(c & 0x0F)]
        if 0xA0 <= c <= 0xBF:
            return self.take(c & 0x1F).decode("utf-8", "replace")
        if c == 0xC0:
            return None
        if c == 0xC2:
            return False
        if c == 0xC3:
            return True
        if c == 0xC4:
            return self.take(self.u8())
        if c == 0xC5:
            return self.take(struct.unpack(">H", self.take(2))[0])
        if c == 0xC6:
            return self.take(struct.unpack(">I", self.take(4))[0])
        if c == 0xCA:
            return struct.unpack(">f", self.take(4))[0]
        if c == 0xCB:
            return struct.unpack(">d", self.take(8))[0]
        if c == 0xCC:
            return self.u8()
        if c == 0xCD:
            return struct.unpack(">H", self.take(2))[0]
        if c == 0xCE:
            return struct.unpack(">I", self.take(4))[0]
        if c == 0xCF:
            return struct.unpack(">Q", self.take(8))[0]
        if c == 0xD0:
            return struct.unpack(">b", self.take(1))[0]
        if c == 0xD1:
            return struct.unpack(">h", self.take(2))[0]
        if c == 0xD2:
            return struct.unpack(">i", self.take(4))[0]
        if c == 0xD3:
            return struct.unpack(">q", self.take(8))[0]
        if c == 0xD9:
            return self.take(self.u8()).decode("utf-8", "replace")
        if c == 0xDA:
            return self.take(struct.unpack(">H", self.take(2))[0]).decode("utf-8", "replace")
        if c == 0xDB:
            return self.take(struct.unpack(">I", self.take(4))[0]).decode("utf-8", "replace")
        if c == 0xDC:
            return [self.unpack() for _ in range(struct.unpack(">H", self.take(2))[0])]
        if c == 0xDD:
            return [self.unpack() for _ in range(struct.unpack(">I", self.take(4))[0])]
        if c == 0xDE:
            return {self.unpack(): self.unpack()
                    for _ in range(struct.unpack(">H", self.take(2))[0])}
        if c == 0xDF:
            return {self.unpack(): self.unpack()
                    for _ in range(struct.unpack(">I", self.take(4))[0])}
        raise ValueError("msgpack: unknown code 0x%02X at offset %d" % (c, self.p - 1))


# --------------------------------------------------------------- bundle/ELF
def extract_gfx803(bundle):
    if not bundle.startswith(BUNDLE_MAGIC):
        # already ELF
        return bundle, "raw-elf"
    p = len(BUNDLE_MAGIC)
    n = struct.unpack("<Q", bundle[p:p + 8])[0]
    p += 8
    entries = []
    for _ in range(n):
        off, size, tlen = struct.unpack("<QQQ", bundle[p:p + 24])
        p += 24
        triple = bundle[p:p + tlen].decode("ascii", "replace")
        p += tlen
        entries.append((triple, off, size))
    for triple, off, size in entries:
        if "gfx803" in triple and "host" not in triple:
            return bundle[off:off + size], triple
    raise SystemExit("no gfx803 in the bundle: %s" % [e[0] for e in entries])


def elf_sections(elf):
    """List of (name, type, offset, size) from the ELF64 section headers."""
    if elf[:4] != b"\x7fELF":
        raise SystemExit("not an ELF")
    e_shoff = struct.unpack("<Q", elf[0x28:0x30])[0]
    e_shentsize = struct.unpack("<H", elf[0x3A:0x3C])[0]
    e_shnum = struct.unpack("<H", elf[0x3C:0x3E])[0]
    e_shstrndx = struct.unpack("<H", elf[0x3E:0x40])[0]
    raw = []
    for i in range(e_shnum):
        base = e_shoff + i * e_shentsize
        sh_name, sh_type = struct.unpack("<II", elf[base:base + 8])
        sh_offset, sh_size = struct.unpack("<QQ", elf[base + 0x18:base + 0x28])
        raw.append((sh_name, sh_type, sh_offset, sh_size))
    strtab_off = raw[e_shstrndx][2]

    def name_of(nm):
        end = elf.index(b"\x00", strtab_off + nm)
        return elf[strtab_off + nm:end].decode("ascii", "replace")

    return [(name_of(r[0]), r[1], r[2], r[3]) for r in raw]


def note_metadata(elf, sections):
    """Pulls the msgpack kernel description out of .note (NT_AMDGPU_METADATA)."""
    blobs = []
    for name, sh_type, off, size in sections:
        if sh_type != 7:  # SHT_NOTE
            continue
        p = off
        end = off + size
        while p + 12 <= end:
            namesz, descsz, ntype = struct.unpack("<III", elf[p:p + 12])
            p += 12
            nm = elf[p:p + namesz].rstrip(b"\x00")
            p += (namesz + 3) & ~3
            desc = elf[p:p + descsz]
            p += (descsz + 3) & ~3
            if ntype == NT_AMDGPU_METADATA or nm == b"AMDGPU":
                blobs.append((name, ntype, desc))
    return blobs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default="build/tmp/kernel_gfx803_elf.fatbin")
    ap.add_argument("--header", default="tools/cyclesrx/hip_shim/rx_kernargs.h")
    args = ap.parse_args()

    blob = open(args.bundle, "rb").read()
    elf, triple = extract_gfx803(blob)
    print("code object: %s, %d bytes" % (triple, len(elf)))
    secs = elf_sections(elf)
    print("sections: %d" % len(secs))

    metas = note_metadata(elf, secs)
    print("notes with metadata: %d" % len(metas))
    if not metas:
        print("no metadata found; sections: %s" % [s[0] for s in secs][:20])
        return 1

    kernels = []
    for name, ntype, desc in metas:
        try:
            mp = MP(desc)
            doc = mp.unpack()
        except Exception as ex:  # noqa: BLE001
            print("  note %s type=%d: parsing failed (%s)" % (name, ntype, ex))
            continue
        if not isinstance(doc, dict):
            continue
        kern = doc.get("amdhsa.kernels") or doc.get(b"amdhsa.kernels")
        if not kern:
            continue
        for k in kern:
            kn = k.get(".name") or k.get(b".name")
            if not isinstance(kn, str):
                continue
            size = k.get(".kernarg_segment_size") or k.get(b".kernarg_segment_size")
            align = k.get(".kernarg_segment_align") or k.get(b".kernarg_segment_align")
            args = k.get(".args") or k.get(b".args") or []
            spec = []
            for a in args:
                an = a.get(".name") or a.get(b".name") or ""
                ao = a.get(".offset") or a.get(b".offset")
                asz = a.get(".size") or a.get(b".size")
                avk = a.get(".value_kind") or a.get(b".value_kind") or ""
                spec.append((an, ao, asz, avk))
            kernels.append({"name": kn, "size": size, "align": align, "args": spec})

    kernels.sort(key=lambda k: k["name"])
    print("kernels with metadata: %d" % len(kernels))

    ps = [k for k in kernels if k["name"] == "kernel_gpu_prefix_sum"]
    if ps:
        k = ps[0]
        print("\nkernel_gpu_prefix_sum: kernarg_segment_size=%s align=%s" % (k["size"], k["align"]))
        for an, ao, asz, avk in k["args"]:
            print("   %-24s offset=%-4s size=%-4s kind=%s" % (an, ao, asz, avk))
    else:
        print("\nkernel_gpu_prefix_sum not found in the metadata!")

    # summary by size
    from collections import Counter
    cnt = Counter(k["size"] for k in kernels)
    print("\nkernarg_segment_size distribution: %s" % dict(sorted(cnt.items())))

    # table for the shim
    lines = []
    lines.append("/* Generated by tools/cyclesrx/gen_kernargs.py - do not edit by hand.")
    lines.append(" *")
    lines.append(" * Kernarg layouts from the metadata of the gfx803 code object. Needed to")
    lines.append(" * launch kernels through `extra` (a packed buffer), bypassing the HIP 5.7")
    lines.append(" * bug in the `kernelParams` path. The buffer size must match")
    lines.append(" * kernarg_segment_size, otherwise the driver returns hipErrorInvalidValue.")
    lines.append(" */")
    lines.append("#define RX_KARG_MAX_ARGS 8")
    lines.append("")
    lines.append("typedef struct {")
    lines.append("  const char *name;")
    lines.append("  int n;")
    lines.append("  unsigned int off[RX_KARG_MAX_ARGS];")
    lines.append("  unsigned int size[RX_KARG_MAX_ARGS];")
    lines.append("  unsigned int total;")
    lines.append("} rx_karg_t;")
    lines.append("")
    lines.append("static const rx_karg_t g_kargs[] = {")
    skipped = 0
    for k in kernels:
        kargs = [a for a in k["args"] if a[1] is not None and a[2] is not None]
        # the driver adds the internal hidden_* arguments itself
        kargs = [a for a in kargs if not str(a[0]).startswith("hidden_")]
        if not kargs or k["size"] is None:
            skipped += 1
            continue
        if len(kargs) > 8:
            skipped += 1
            continue
        offs = ", ".join(str(int(a[1])) for a in kargs)
        sizes = ", ".join(str(int(a[2])) for a in kargs)
        lines.append('    {"%s", %d, {%s}, {%s}, %d},' % (k["name"], len(kargs), offs, sizes,
                                                          int(k["size"])))
    lines.append("};")
    lines.append("")
    with open(args.header, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("\nwrote %s (kernels skipped: %d)" % (args.header, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
