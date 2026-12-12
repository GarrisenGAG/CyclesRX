                      
"""Enable HIP-GL interop in a ready blender.exe without rebuilding Blender.
"""

import argparse
import os
import shutil
import struct
import sys

                                                                        
                                                                              
                                   
_SIG_TOKENS = ("56 48 83 EC 30 48 8B 05 ?? ?? ?? ?? 48 31 E0 48 89 44 24 28 "
               "80 B9 18 01 00 00 00 75 18").split()
SIGNATURE = bytes(0 if t == "??" else int(t, 16) for t in _SIG_TOKENS)
SIG_MASK = [t != "??" for t in _SIG_TOKENS]

                                                                               
PATCH = bytes.fromhex("833A01" "7503" "B001" "C3" "31C0" "C3")
PATCH_LEN = len(PATCH)

def find_blender_exe(path):
    path = os.path.abspath(path)
    for cand in (path, os.path.join(path, "blender.exe")):
        if os.path.isfile(cand) and cand.lower().endswith(".exe"):
            return cand
    raise SystemExit("no blender.exe: %s" % path)

def mask_matches(data, pos):
    for i, b in enumerate(SIGNATURE):
        if not SIG_MASK[i]:
            continue
        if data[pos + i] != b:
            return False
    return True

def find_signature(data):
    hits = []
    start = 0
    first = SIGNATURE[0]
    while True:
        pos = data.find(first.to_bytes(1, "big"), start)
        if pos < 0:
            break
        if pos + len(SIGNATURE) <= len(data) and mask_matches(data, pos):
            hits.append(pos)
        start = pos + 1
    return hits

def main(argv=None):
    ap = argparse.ArgumentParser(description="HIP-GL interop in a ready blender.exe")
    ap.add_argument("--blender", required=True, help="Blender folder or blender.exe itself")
    ap.add_argument("--revert", action="store_true", help="restore the original blender.exe")
    ap.add_argument("--check", action="store_true", help="check the state only")
    ap.add_argument("--no-backup", action="store_true", help="do not keep a backup copy")
    args = ap.parse_args(argv)

    exe = find_blender_exe(args.blender)
    backup = exe + ".cyclesrx-orig"
    data = bytearray(open(exe, "rb").read())

    hits = find_signature(bytes(data))
    already = bytes(data).find(PATCH) >= 0

    print("Blender: %s (%d bytes)" % (exe, len(data)))
    print("unpatched function signature: %d matches" % len(hits))
    print("patch already applied: %s" % ("yes" if already and not hits else "no"))

    if args.check:
        return 2 if (not hits and not already) else 0

    if args.revert:
        if not os.path.isfile(backup):
            print("no backup %s, nothing to revert" % backup)
            return 2
        shutil.copy2(backup, exe)
        print("restored from %s" % backup)
        return 0

    if already and not hits:
        print("nothing to do: the patch is already applied")
        return 0
    if len(hits) == 0:
        print("signature not found, this is a different Blender build. Get a new fingerprint:\n"
              "  run a disassembler (llvm-pdbutil dump -publics blender.pdb | grep\n"
              "  should_use_graphics_interop@HIPDevice) and update SIGNATURE.")
        return 2
    if len(hits) > 1:
        print("signature found %d times, not patching to keep the binary intact" % len(hits))
        return 2

    off = hits[0]
                                                                                  
    rva = None
    try:
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        nsec = struct.unpack_from("<H", data, pe + 6)[0]
        opt = pe + 24
        so = opt + struct.unpack_from("<H", data, pe + 20)[0]
        for i in range(nsec):
            o = so + i * 40
            vsz, va, rsz, ra = struct.unpack_from("<IIII", data, o + 8)
            if ra <= off < ra + rsz:
                rva = va + (off - ra)
                break
    except Exception:
        pass

    print("function found at file offset 0x%X%s" %
          (off, (" (RVA 0x%X)" % rva) if rva else ""))
    print("before: %s" % " ".join("%02X" % b for b in data[off:off + PATCH_LEN]))
    data[off:off + PATCH_LEN] = PATCH
    print("after:  %s" % " ".join("%02X" % b for b in data[off:off + PATCH_LEN]))

    if not args.no_backup and not os.path.isfile(backup):
        shutil.copy2(exe, backup)
        print("backup: %s" % backup)

    try:
        with open(exe, "r+b") as f:
            f.seek(off)
            f.write(PATCH)
    except OSError as ex:
        print("cannot write %s: %s (is Blender running?)" % (exe, ex))
        return 3

    print("done. Check: restart Blender and look at the viewport;\n"
          "revert: --revert (copy %s)." % os.path.basename(backup))
    print("note: the patch changes the blender.exe sha256, update the kernel metadata:\n"
          "  python tools/cyclesrx/build_kernel.py --blender \"%s\" --meta-only"
          % os.path.dirname(exe))
    return 0

if __name__ == "__main__":
    sys.exit(main())
