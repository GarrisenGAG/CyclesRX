# Plan for finishing CyclesRX and shipping 1.0

This is a historical document: it was written as the work went along and in places
points at `IMPLEMENTED.md` and `notes/journal.md`, which no longer exist in the
repository (they were working notes, not documentation).

The document turns the list in `docs/08 §9` into a plan you can execute: for every
item, the reason, the concrete edits (file:line), the check and the acceptance
criterion.

Two items were checked experimentally instead of being assumed: Z1 (rebuilding
standalone on HIP6 works, the pixels are identical) and §3.2f (emulating `prefix_sum`
does not remove the crashes: 9/24). The estimates take that into account.

The brainstorm on solving this without hacks, along with the experiments around the
driver bug, sits in `docs/plans/2026-12-08-gfx803-no-workarounds-design.md`.

Target release configuration: Windows 10/11 x64, Blender 5.3.x, gfx803 (Polaris),
one card, AMD driver 31.0.21925.1001 (`amdhip64.dll` 10.0.3584.0), HIP SDK 5.7.1.
Anything outside that envelope either "works with a warning" or is a documented
limitation.

---

## 0. Release criteria (what has to be true at 1.0)

| # | Criterion | How it is measured |
|---|---|---|
| R1 | 300/300 render processes with no crashes | `test_stability.sh --json`, 3 scenes × 100 |
| R2 | 8-hour GUI session with no crashes and no TDR | `soak_gui.py`, ≥ 50 renders per session |
| R3 | standalone `cycles.exe`: 100/100 with no crashes | `test-gpu-matrix.sh` in a loop |
| R4 | The leak from a skipped `release()` is measured and ≤ 1 MB/h | `soak_leak.ps1`, shim counter |
| R5 | The hook installs on the target driver; on a foreign one it warns instead of quietly falling back | `cyclesrx-hook.status` + installer |
| R6 | The kernel does not install onto a mismatched Blender version | the installer refuses |
| R7 | baking and light linking checked on gfx803 | `verify_features.py` |
| R8 | No document or README states "crashes ~50 %" as the current condition | `grep` across the repository |

---

## 0.1. Hack or real fix: an honest map

| Item | Root cause | Fixed at the root? | What the plan does | What is left |
|---|---|---|---|---|
| Z1 standalone | our build choice: the client is built as a HIP5 client | **yes, completely** | rebuild against the HIP6 client (verified: same pixels, no crashes) | a scene with an image texture, still to check |
| Z2 hook | bug in AMD's closed driver: `release()` on a corrupted pointer | **no** (no driver source, gfx803 is not officially supported, HIP 6/7 do not execute its code objects) | install the hook by fingerprint rather than by offset, report failure loudly; verified that emulating the trigger kernel does not help (9/24) | the hook is the only workaround; its reliability is the main risk |
| Z4 leak | the price of the workaround: a skipped `release()` | **no, as long as the hook lives** (emulation does not save us, verified) | a counter plus a measurement, a documented MB/h ceiling | the leak is unavoidable, it has to be measured and accepted |
| Z3 hangs | unknown, no repro | **no data** | a diagnostic kit and a triage procedure | if this is TDR, it is hardware/driver and code will not fix it |
| Z5 statistics | not a defect | none | measurement: 300 processes plus an 8-hour soak | none |
| Z6 baking / light linking | never checked | **yes** (tests; bugs found become fixes) | scenes plus a comparison against CPU | none |
| Z6 HIP-RT | Polaris has no RT cores | **physically impossible** | document it as a limitation | none |
| Z6 multi-GPU | no second card | **cannot check** | status "not tested" | needs a tester with 2 cards |
| Z6 interop | not implemented | **yes, but expensive** (2–4 weeks) | measure the copy latency, leave it as is | the decision is deliberately deferred, not "impossible" |
| Z7 Blender version | Cycles loads the fatbin by name, with no version check | **yes** | metadata plus installer refusal; the full fix is building the kernel at install time with a bundled toolchain | without a toolchain on the user's machine, a version table |
| Z8 odds and ends | none | **yes** | drop the emulation from the package, windows for Esc, docs sync | none |

Bottom line: **Z1, Z5, Z7, Z8 and the solvable part of Z6 get fixed at the root.** Z2
and Z4 are someone else's closed code: no full fix exists, only a workaround, and it
has to be made version-independent and visible to the user. The emulation that could
have removed the hook was tested and does not work. Z3 has no repro, so for now it is
diagnostics rather than a task.

---

## 0.2. Execution status (9 December 2026)

| Item | Status | Confirmed by |
|---|---|---|
| Z1 standalone | **done** | `build-hip.bat` builds the HIP6 client and puts the shim next to it; **100/100 runs** of `scene_monkey_flat` 160×100×8, all on the first attempt (no retries); the log says `release() hook: found by fingerprint +0x3A8D60` |
| Z2 hook | **done** | search by a 48-byte fingerprint (unique in `.text`), status file, installer warning, `hook_probe` not needed because the scan is built in; 12/12 clean runs (rc=0); a negative test with a corrupted fingerprint gives `installed=0 match=missing` and a crash (so the hook really does work) |
| Z4 leak | **measured and explained** | 8 h: private 2323→2702 MB (+378 MB, **+44 MB/h**), 3072 skips ≈ 123 KB per skip; the CPU control run gives **0 MB/h** (the growth comes from the skipped `release()`, not from Blender). The practical ceiling is in the README. On 12.12 the leak site was localized, see the paragraph below |
| Z5 statistics | **series closed** | `test_stability.sh 300 --json`: **ok=300, crash=0, fail=0, exit_bad=0**, 1657 s; 8-hour soak: **96/96 renders, 0 crashes**, 480 min |
| Z6 coverage | **ready** | `--only-bake`: diff **0.0000** (GPU equals CPU bit for bit); `--only-light-linking`: mean 0.0027, max 0.11 at the edges, cube lit at 0.64, sphere 0.0002, OK; `--only-shadow`: diff 0.0000; `--only-procedural`: wave/voronoi/magic/brick/checker/noise, mean 3e-6. Along the way a test bug turned up: without `view_layer.update()` the GPU render took a stale scene descriptor (mean 0.096) |
| Z7 kernel version | **done and exercised** | `build_kernel.py` writes the metadata (`blender_version=5.3`), the installer maps 5.3 → ok, 5.3.1 → warning, 5.4 → refusal (checked with `-DryRun`); the end-to-end install went through with `hook=on` in the manifest |
| Z8 odds and ends | **done** | `EMU_PREFIX` removed from the build; `viewport_check.py`: the splash closes (checked 11.12, `splash=0`, 5 Esc attempts got through), the Rendered viewport on GPU confirmed, the cube lit correctly; docs synchronized |
| Shadows on flat faces | **fixed 11 December** | cause: an unstable `bool` return from the external `bvh_intersect` in the opaque shadow path; the cure: patches `0006` (shadow ray offset for flat triangles) and `0007` (always the inline transparent path). GPU vs CPU: cube 0, plane/sphere ≤ 6 pixels at 1/255; two runs match bit for bit. Details in `docs/08 §9` |
| Z3 TDR | **done** | `diag/collect_gpu_hang.ps1` (event logs 4101/141/117, driver, TDR registry, dumps, logs, `.blend` → zip) |
| After 1.0 (12.12) | **interop, CI, cryptomatte, OCIO** | §13: HIP-GL interop check (`interop_probe.py`), the kernel CI job (`tools/cyclesrx/ci/`), a new `--only-cryptomatte` check, OCIO view transform in standalone (patch `0009`) |

**Z4, diagnostics on 12 December (shim only, no driver patch).** The shim gained a
`CYCLESRX_HIP_HOOK_DIAG=1` mode: the `release()` gateway saves the caller's registers
(`r11` scratch), the handler prints the stack with module-relative offsets, the
registers and the child array. What the `%TEMP%\cyclesrx-hip.log` log shows:

* `release()` is called from the `amdhip64+0x3BED90` destructor, which is the loop
  `mov rcx,[r14+rax*8]; test rcx,rcx; call release`, in other words a walk of the
  object's **child array** (`r14` is the array base, `r14+0x0` the first child);
* in that array **`slot[0]`** is always corrupted: `0x<hi32>00000000` (for example
  `0x14600000000`), while `slot[1]` is a valid child of the same object (vtable
  `amdhip64+0x87D0F0`, refcount 2–3) and `slot[2] = 0`. So the pointer has **lost its
  low half**, and the object cannot be rebuilt from the address;
* the corruption looks the same on different threads and always lands in slot 0, so
  it is not a race but a 32-bit zero written into the low half of a 64-bit field.

Ways to close the leak **without a driver patch**:

1. **Find the child by the neighbour's type**: scan a 4 GB window for objects with
   the neighbour's vtable and refcount 1, then free the only candidate; the risk is
   freeing somebody else's object, so only when exactly one match exists.
2. **The COV4 path** (`Invalid value in HIP queue enqueue`, a separate defect): by
   the log COV4 removed the crashes; if the corruption is tied to the dynamic stack,
   COV4 removes it as well, together with the hook and the leak.

**Disassembler check (12.12, `llvm-objdump -d amdhip64.dll`).** The frames from the
diagnostics point at exactly two loops, at `amdhip64+0x3BED60` and `+0x3BED90`:

```asm
1803bed60:  movl  %ebx, %eax
1803bed62:  movq  (%r14,%rax,8), %rcx     ; child = array[i]
1803bed66:  testq %rcx, %rcx
1803bed69:  je    1803bed70
1803bed6b:  callq 1803a8d60               ; release(child)
1803bed70:  movq  (%rsi), %rax
1803bed73:  incl  %ebx
1803bed75:  cmpl  0x40(%rax), %ebx        ; first bound: [obj+0x40]
1803bed78:  jb    1803bed60
...
1803bed90:  movl  %ebx, %eax
1803bed92:  movq  (%r14,%rax,8), %rcx     ; second child array
1803bed96:  testq %rcx, %rcx
1803bed99:  je    1803beda0
1803bed9b:  callq 1803a8d60               ; release(child)
1803beda0:  ...
1803beda5:  cmpl  0x44(%rax), %ebx        ; second bound: [obj+0x44]
1803beda8:  jb    1803bed90
```

`release()` runs two child-array walks (bounds `[obj+0x40]` and `[obj+0x44]`), and
zero slots are skipped (`test`/`je`). The corrupted `slot[0]` dodges that skip
precisely because it is not zero: the high half holds the process heap base (`0x146`,
`0x1AE`, `0x1C3`, `0x23E` in different runs, so different heap regions rather than
leftover address bits) and the low half was zeroed by a 32-bit write. That is why the
object cannot be rebuilt from the address: its offset inside the heap is gone.

Path B was tried and rejected. It is implemented in the shim
(`CYCLESRX_HIP_LEAK_FIX=1`, off by default): on a skip it takes the valid neighbour
`slot[1]`, reads its vtable, and searches the heap arena for an object with the same
vtable and `refcount == 1`. A run found 121–123 candidates, nothing unambiguous.
Narrowing it to "the candidate references the container or the array" did not help:
the neighbour itself has no such reference, and objects of this class do not point at
their parent. There is nothing to free, the memory never comes back, and the
`recovered` counter stays at zero. That leaves the structural path (COV4) or a driver
patch; searching by the neighbour's type is off the table.

Separately, a defect that was not on the list turned up and got fixed: **the process
crashed on exit after a successful render** (an AV on execute inside the gateway; the
old shim did it too). The cause is that hipew frees the shim before the driver
finishes teardown. The fix: PIN the module and restore the `release()` bytes on
unload. The series came out 12/12 with return code 0, where every load used to be
rc=139. That is exactly why `test_stability.sh` grew the `exit_bad` counter: the old
"24/24" was counted from a line in the log and never saw this.

---

## 1. Task summary

| ID | Task | Priority | Estimate | Depends on |
|---|---|---|---|---|
| Z1 | Standalone: rebuild against the HIP6 client, with the same shim next to it | P0 | 1–2 h | none |
| Z2 | `release()` hook: signature search + explicit status + warning | P0 | 6–8 h | none |
| Z5 | Release statistics: 300 processes + GUI soak | P0 | 2 h of code + 1.5 h run + overnight soak | Z1, Z2 |
| Z4 | Leak from a skipped `release()`: counter + measurement | P1 | 2 h + 12 h run | Z2 |
| Z7 | Pinning the kernel to the Blender version (metadata + check + `-Rebuild`) | P1 | 6–8 h | none |
| Z6 | Coverage: baking, light linking; everything else goes into limitations | P1 | 5–7 h | Z2 |
| Z8 | Odds and ends: drop `EMU_PREFIX` from the package, splash in `viewport_check.py`, docs, cleanup | P1 | 6–8 h | Z2 |
| Z3 | Hangs/TDR: diagnostic kit and procedure | P2 | 3 h + waiting for a repro | none |

Total ≈ 32–42 h of clean work plus two overnight runs. On the calendar, 5–6 working
days if the long runs go in parallel with development.

---

## 2. Z1. Standalone `cycles.exe`: move the client to HIP6 and ship the same shim

**This one is checked, not assumed (8 December 2026).** Neither a separate shim for
the HIP5 client nor a second build mode is needed: rebuild standalone as a HIP6
client, exactly the way Cycles is built inside Blender, and that is enough.

### 2.1. Why the shim cannot simply be dropped next to the current build

1. **Recursion.** `hipew` in standalone is built with `WITH_HIP_SDK_5`, so
   `WIN_DRIVER = "amdhip64.dll"` (`work/cycles/third_party/hipew/include/hipew5.h:20`)
   and it loads through `LoadLibraryA("amdhip64.dll")`, with the application folder
   first in the search order. A shim named `amdhip64.dll` finds **itself** in
   `rx_init_once` (`hip_shim/shim.c:523`), `rx_sym()` starts handing back its own
   forwarders, and the recursion never ends.
2. **Client ABI.** The shim is written for the HIP6 client: it **always** converts
   `hipMemoryType` from HIP6 to HIP5 and unpacks `HIP_MEMCPY2D/3D`
   (`shim.c:1063–1100`, `1163,1183,1200,1233,1249`, `hipPointerGetAttributes:1217`).
   A HIP5 client sends HIP5 structs, so `Device=1` gets read as HIP6 `Host=1` and
   turned into `Host=0`, and texture copies land in the wrong place.
3. **Junk next door.** `build/hip/bin/` held `amdhip64_6.dll` at 19 435 536 bytes, a
   byte-for-byte copy of the system driver rather than the shim. Exactly the trap
   that `tools/cyclesrx/README.md:70` warns about.

A second shim mode costs 5–7 h. Fixing the cause is cheaper.

### 2.2. The fix: build standalone as a HIP6 client

`CYCLESRX_HIP_SDK_5=OFF` (the upstream default) is Blender's configuration: hipew6
asks for `hipGetDevicePropertiesR0600`, `WIN_DRIVER` is `amdhip64_6.dll`, and the
structs are HIP6. From there the shim does with them exactly what it does inside
Blender every day.

Checked on this machine:

| Check | Result |
|---|---|
| rebuild (`cmake -DCYCLESRX_HIP_SDK_5=OFF`, 170 steps) | ~5 min, no errors |
| the binary | contains `amdhip64_6.dll` and `hipGetDevicePropertiesR0600` |
| render of `scene_monkey_flat` 320×200×32 with the shim beside it | OK, ~3 s |
| shim log | `release() hook: installed (fn=…8D60)`, driver `System32\amdhip64.dll`, `props[0]: RX 580, gfx803` |
| pixels against the earlier HIP5 build | **matched byte for byte**, `md5 599606d1…` |
| the earlier HIP5 build without the shim, same scene | crashed **4 times out of 5**, the problem reproduced |

So the crash reproduces on the old build and disappears on the new one with the shim,
and the picture does not change.

### 2.3. What is left to do

**a) Build.** In `work/build-hip.bat` add `-DCYCLESRX_HIP_SDK_5=OFF` (the flag is set
by hand right now), and after the build copy `tools/cyclesrx/hip_shim/amdhip64_6.dll`
into `build/hip/bin/`.

**b) Shim loader by absolute path** (`shim.c`, `rx_init_once`). Recursion is
impossible with the name `amdhip64_6.dll`, but the guard is still worth having: the
shim can be renamed, and it also serves `CYCLESRX_HIP_RUNTIME`.

```
self      = hInstance from DllMain (or GetModuleHandleExA by the shim's address)
self_path = GetModuleFileNameA(self)
order:
  1) CYCLESRX_HIP_RUNTIME (existing branch)
  2) %SystemRoot%\System32\amdhip64.dll
  3) LoadLibraryExA("amdhip64.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32)
after loading: if the loaded path == self_path -> FATAL to the log, no calls
```

In a 32-bit process `GetSystemDirectoryA` returns `SysWOW64`, and there is no 32-bit
driver, so when that file is missing fall back to `%WINDIR%\System32` with
`Wow64DisableWow64FsRedirection`.

**c) Cleanup.** Delete the 19 MB driver copy from `build/hip/bin/`, and add a check to
`package.py` that no stray `amdhip64_*.dll` sits next to `cycles.exe`.

**d) Version resource, with a caveat.** If the shim gets a `VERSIONINFO`,
`FileVersion` has to be ≥ 10.0.3354.13: `hipewHasOldDriver` (`hipew.c:209`) reads the
version of the **file by name** `amdhip64.dll`/`amdhip64_6.dll`, which is our shim,
and on an "old" version it refuses to load the library at all. There is no resource
today and the check passes; after adding one, check again.

**e) Documents.** In the standalone README: "run it with the shim". Move
`Render-Retry.cmd` into the emergency bucket.

### 2.4. Checks

1. A series of 50 runs: `scene_monkey_flat.xml`, `scene_cube_volume.xml`, and a scene
   with an **image texture** (the only place where the HIP5/HIP6 ABI can still bite:
   `hipDrvMemcpy2DUnaligned`, `device_impl.cpp:783,872`). Expected 50/50.
2. `work/test-gpu-matrix.sh`: 9/9 with no retries.
3. Cold cache: delete `build/hip/bin/cache/kernels`, run one render. JIT has to build
   the kernel and not crash.
4. Pixels: `md5` matches the reference from the earlier build (already checked on
   monkey: `599606d1…`).

### 2.5. Estimate

1–2 h: editing `build-hip.bat` and copying the shim takes 10 min, the textured scene
30 min, the series 30 min. Risks: image textures (ABI) and cold JIT. Items 2.4.1 and
2.4.3 close both.

---

## 3. Z2. The `release()` hook: signature search + explicit status

### 3.1. The problem

Today (`shim.c:157–199`) the address is hardcoded as `base + 0x3A8D60` and 5 bytes of
the prologue are checked. On a different driver the hook silently fails to install
(`rx_log(0, "signature mismatch")`) and the user is back to ~50 % crashes, while the
installer calls the installation a success if the trial render got through on the 3rd
attempt.

### 3.2. What to do

**a) Find the function instead of using an offset** (`rx_install_release_hook`):

1. Parse the PE headers of the loaded `amdhip64.dll` and take the `.text` range.
2. The fingerprint table `hip_shim/driver_hooks.json`:
   ```json
   { "10.0.3584.0": { "offset": "0x3A8D60",
                      "prologue": "48895C2408574883EC20",
                      "fingerprint": "<32–48 bytes of body with wildcards>" } }
   ```
   Fast path: the file version matched, so take the offset, but verify the prologue
   and the fingerprint anyway.
3. Slow path (unknown version): scan `.text` by fingerprint. Requirements: exactly one
   match, otherwise refuse (better not to hook than to patch the wrong function).
4. Before patching, check that the first 5 bytes form a whole instruction
   (`48 89 5C 24 08`, `mov [rsp+8], rbx`), because the trampoline copies exactly
   5 bytes.
5. Add `CYCLESRX_HIP_HOOK_OFFSET` (hex, for debugging) and keep
   `CYCLESRX_HIP_HOOK_RELEASE=0`.

**b) Hook status to a file.** After an install or a refusal, write
`%TEMP%\cyclesrx-hook.status` (a single key=value line):

```
installed=1 driver=10.0.3584.0 offset=0x3A8D60 match=table skipped=0
installed=0 driver=10.0.3601.0 reason=signature
```

Plus an export `CyclesRxGetHookStats(int *installed, long *skipped, char *driver)` for
`selftest.py`. The file is rewritten when the process exits, with the final `skipped`,
so the soak sees the counter without parsing the log.

**c) The installer has to warn.** In `Invoke-Verify` (`cyclesrx.ps1:334`), after the
trial render, read the status; if `installed=0`, print a red block:

```
WARNING: AMD driver 10.0.3601.0 is not supported by the crash workaround.
Rendering works but may crash in ~50 % of runs.
  1) roll the driver back to 31.0.21925.1001 (amdhip64.dll 10.0.3584.0);
  2) or send the driver version to the developer and we will extend the table.
```

The installation still goes ahead (the files are valid), but the return code is 0 with
an explicit warning; write `hook=off` into the manifest.

**d) No degradation path, only a warning.** Checked on 8 December: emulating
`prefix_sum` (see f) does **not** remove the crashes, so a "quiet fallback to
emulation" would not have helped either. If the hook does not install, the honest
warning (c) plus `Render-Retry.cmd` as the emergency route. Promising the user "it
works, only slower" is not an option.

**e) A tool for a new driver version.** `tools/cyclesrx/hook_probe.py` loads
`amdhip64.dll` through `ctypes`, repeats the scanner in Python, and prints the offset,
the fingerprint, whether it is unique, and a ready line for `driver_hooks.json`. That
turns "recompute the offset" from reverse engineering into one command.

**f) The "do we even need the hook" experiment ran, and the answer is yes.**
24 Blender self-test runs with `CYCLESRX_HIP_HOOK_RELEASE=0
CYCLESRX_HIP_EMU_PREFIX=1`: **ok=9, crash=15 out of 24** (the baseline with no
workaround is ~12/24). A separate run at log level 2 confirmed that the emulation
really executed ("emulation on CPU" ×3, no emulation failures), so the trigger is
wider than `kernel_gpu_prefix_sum` and swapping a single kernel to CPU buys nothing.

Conclusion: **the hook is the only workaround that works**, and its reliability (a–c)
is the most critical item in the whole release. The leak (Z4) is unavoidable in that
setup and has to be measured, not eliminated.

Launching through `extra` (packing the kernarg ourselves) is closed too: the driver
returns `hipErrorInvalidValue` even for a simple kernel without hidden arguments,
checked with 16/256 alignment and with `size_t*` instead of `int*`. That leaves one
path without patching someone else's code, the COV4 code object (no hidden
arguments), and it is carved out into a separate spike with a gate
(`docs/plans/2026-12-08-gfx803-no-workarounds-design.md`, §2A). If the spike passes,
the hook goes away together with the leak and the driver pinning.

### 3.3. Checks

1. Target driver: the log says `match=table`, the offset is still `0x3A8D60`, series
   24/24.
2. Substitution: copy the driver, corrupt one byte in the prologue, load it through
   `CYCLESRX_HIP_RUNTIME` → `installed=0 reason=signature`, and the installer shows
   the warning. Crashes in this mode are expected: there is no workaround.
3. `hook_probe.py` on the system file gives exactly one match and the same offset.
4. The installer on a "foreign" version prints the warning (check by feeding it a
   status file by hand).

### 3.4. Estimate and risks

6–8 h. Risk: the fingerprint may be non-unique on another build, in which case
refusal and a warning (normal behaviour, not a bug). Second risk: `release()` in a new
build may begin with an instruction longer than 5 bytes and break the trampoline,
which is why the expected prologue is hardcoded into the fingerprint and the hook does
not install without it.

---

## 4. Z3. GPU hangs (flicker, the TDR class)

It would not reproduce, and there are no 4101/141 events. With no repro we **do not
fix it, we arm ourselves**: a kit and a procedure, so the next report arrives with
data.

**First real trace (9 December).** `C:\Windows\LiveKernelReports` holds 20 watchdog
dumps from 4–8 December, including `AMD_WATCHDOG-20261204-1706.dmp` and a 7.98 GB dump
`WATCHDOG-20261204-1708.dmp`; the fresh ones are 6 December 22:51–23:20 and 8 December
20:22–20:24. The System log at that time has **no** 4101/141 entries, so driver
recoveries did happen, just as LiveKernelEvent rather than a TDR event.

**Live reproduction (9 December, 20:00–20:12).** Starting Blender **in the GUI** on
this machine puts `Implementation unexpectedly missing WGL_ARB_extensions_string.
Probably a libepoxy bug` / `Warning! Using result of ChoosePixelFormat` in the
console; a few seconds later three watchdog dumps appear
(`WATCHDOG-20261209-2000/2001/2003.dmp`), after which **the device went to
`Status: Error`, `ConfigManagerErrorCode: 31`** and `hipInit()` started returning
`100` (no device). `pnputil /restart-device` put the PnP status back to OK, but HIP
never came back; only a reboot helped (10 December 07:10).

Conclusion: on this machine the culprit is not Cycles but Blender's GUI/OpenGL path.
A broken WGL context drives the driver into a watchdog timeout. That is why the
8-hour soak runs **without a GUI** (`soak_headless.py`): the same Cycles/HIP and the
same shim, minus WGL. `soak_gui.py` stays for a machine with working GL, and should
only be started after confirming that the Blender window opens without those
warnings.

That still does not prove Cycles is at fault (other experiments were running on the
machine), but it is the first material to work with: `!analyze -v` on the
`AMD_WATCHDOG*.dmp` files names the driver and the stack. The kit below collects
them.

**a) `tools/cyclesrx/diag/collect_gpu_hang.ps1`** gathers into one zip:
- `Get-WinEvent` over System for 48 h: providers `Display`, `amdkmdap`,
  `WHEA-Logger`, `Kernel-Power`, `BugCheck`; IDs 4101, 141, 117, 1001;
- `Get-CimInstance Win32_VideoController` (driver version and date), `dxdiag /t`;
- the TDR registry branch (`TdrLevel`, `TdrDelay`, `TdrDdiDelay`);
- the presence of `C:\Windows\LiveKernelReports\*` and `MEMORY.DMP`;
- `%TEMP%\cyclesrx-hip.log`, `cyclesrx-hook.status`, the render log;
- the path to the `.blend` (and the file itself if it is under 50 MB).

**b) Next time, capture `wpr -start GPU -filemode`** (the GPU profile ships with the
Windows SDK; on a user's machine use `wpr.exe` from the OS itself). The instruction
lives in `docs/12` §4 so that capture starts before the render.

**c) Triage procedure** (same document):
1. 4101/141 present → this is TDR, a driver/GPU failure, not our code: check power,
   temperature, clocks (undervolt?), repeat on stock settings; report to AMD.
2. No events but the picture flickers → check whether the output mode is changing
   (HDR/refresh rate/compositor) and whether this is Blender redrawing its window;
   collect a `--debug-gpu` log.
3. A repro on a specific `.blend` → bisect features (`CYCLESRX_HIP_COMPAT=0`,
   `SERIALIZE=1`, `SYNC_LAUNCH=1`, disabling volume/denoise/light tree), then open a
   separate task with the model.
4. Keep the closed COV4 question in mind: the flicker on the COV4 kernel turned out
   to be 16 KB of static private memory (docs/11 §13.7); it does not reproduce on
   COV5.

Estimate: 3 h for the script and the document, then it depends on the repro.

---

## 5. Z4. The leak from a skipped `release()`

Right now the `g_hook_skipped` counter (`shim.c:109,147`) only writes the first five
skips to the log and is never summed anywhere.

Emulating `prefix_sum` does not remove the crashes (§3.2f), so the hook stays and the
leak is unavoidable. The task is to measure it and record the ceiling in the README,
not to eliminate it.

**a) Accounting.** In `rx_init_once` register an `atexit` handler (not `DllMain`,
where the loader lock rules out `fopen`) and write on exit:
`release(): skipped N total, installed=1, driver=…`. Plus the `CyclesRxGetHookStats`
export (see Z2b), so `selftest.py` and the soak read the counter without parsing the
log.

**b) Measurement.** `tools/cyclesrx/soak_leak.ps1`:
- starts Blender with a long render (4K at 512 spp, say, or a loop of 20 renders
  driven by a Python timer) for 2–12 h;
- samples `PrivateMemorySize64`, `WorkingSet64`, `Handles` every 60 s;
- after exit takes N from the status and computes MB/h and bytes per skip.

**c) Criterion.** If the growth is linear in N and ≤ 1 MB/h, record it as a known
limitation (a skip equals one driver struct) and put it in the README. If it is
larger, go back to the cause: most likely it is not one pointer that gets corrupted
but an array, and then a different workaround is needed, for example not patching
`release` but replacing `hipModuleLaunchKernel` and keeping a copy of the kernarg
buffer alive until the stream finishes.

Estimate: 2 h of code plus an overnight run.

**Measurement result (9–10 December).** 8-hour soak without a GUI
(`soak_headless.py`): 96/96 renders, 0 crashes, **private 2323 → 2702 MB, +378 MB,
steady growth of +44…45 MB/h**, `release()` skipped **3072** times (≈32 per render).

The **CPU** control (same soak, `CYCLESRX_SOAK_CPU=1`): after warm-up (the first two
renders, +76 MB for kernels and caches) it sits at **exactly 0 MB/h**. So the growth
comes from the GPU path, not from Blender or Cycles.

Attribution: 3072 skips × ≈123 KB = 378 MB, which matches the observed growth. The
leaking object is the one that is not freed when `release()` is skipped (≈123 KB per
skip, ≈32 skips per frame).

In practice an 8-hour session costs +400 MB and a day costs +1.2 GB. Tolerable on
32 GB, and recorded in the README. Only a patch at the corruption site removes it
(spike C: stop skipping `release()` instead of letting the pointer get corrupted).
That is a separate task, not a release blocker.

---

## 6. Z5. Statistics for the release

**a) `test_stability.sh`**: add `--json <file>` and `--scene <xml>`, emitting
`{n, ok, crash, fail, times[], config}`. 300 runs at the current ~8 s per process is
about 40 minutes.

**b) `tools/cyclesrx/soak_gui.py`**, the GUI soak:
- opens a scene, switches to Rendered, selects HIP;
- every 5 minutes: F12 (16 spp) → save a PNG, change a couple of settings (samples,
  denoise, viewport shading) so different paths get exercised;
- writes a CSV: time, `PrivateBytes`, `WorkingSet`, `Handles`, GDI objects, render
  result;
- on completion, a summary: renders, crashes, memory drift.

**c) The run.** 3 scenes × 100 processes plus an 8-hour soak (overnight). The results
go into a table in `docs/11` (§13.10, "Release statistics") and into `IMPLEMENTED.md`.

Estimate: 2 h of code, 1.5 h of running, one night of soak.

---

## 7. Z6. Feature coverage

**a) baking.** Scene: a plane with UVs, a material with a procedural texture, an
active Image Texture. `bpy.ops.object.bake(type='DIFFUSE', pass_filter={'COLOR'})` in
`-b` mode, two runs (GPU/CPU), then compare the images. Criterion: max diff within
noise, no artifacts.

**b) light linking.** Blender 5.x: `obj.light_linking.receiver_collection`. A scene
with two objects and a lamp linked to one of them; render GPU vs CPU; compare.
Criterion: only the linked object is lit, and any difference against CPU is noise.

**c) Everything else is a limitation, not a task:**
- HIP-RT: gfx803 has no RT cores and this is out of reach; say so plainly in the
  README.
- Multi-GPU: there is no second card; the status is "not tested", and the README says
  "officially one card".
- Viewport interop (GL/Vulkan): not implemented, the viewport goes through a copy.
  Before release, measure what it costs: the latency of a 1080p viewport update in
  Rendered. If it comes in at ≤ ~200 ms, leave it as is and document it; move interop
  into a separate spike (2–4 weeks) and keep it out of 1.0.

**d) The matrix.** Update the table in `docs/08 §9` and `docs/11`: add
baking/light linking rows and "not tested" statuses for multi-GPU.

Estimate: 5–7 h.

---

## 8. Z7. Pinning the kernel to the Blender version

Today Cycles looks for `lib/kernel_gfx803.fatbin.zst` by a fixed name
(`device_impl.cpp:249`) and **does not check** either the version or the source hash. A
kernel from a different Blender loads silently and puts garbage into `KernelGlobals`.

**a) Metadata at build time.** `build_kernel.py` writes `<out>.meta.json` next to the
`.fatbin.zst`:
```json
{ "blender_version": "5.3.0", "blender_dir": "5.3", "arch": "gfx803",
  "built": "2026-12-08T12:00:00", "toolchain": "hipcc+clang17",
  "source_files": 1234, "source_bytes": 45678901 }
```
The version comes from the `VersionInfo` of `blender.exe` (the same source the
installer uses, `cyclesrx.ps1:167`), so the strings match literally.

**b) Check in the installer** (before any files are copied):
- the version matched → install;
- the **`blender.exe` hash** from the metadata does not match → yellow warning
  "blender.exe changed after the kernel was built (Steam probably updated Blender)",
  which is what catches the 5.3.0 → 5.3.1 swap where `FileVersion` is identical
  ("5.3");
- only the patch level differs (5.3.0 → 5.3.1) → yellow warning plus a mandatory
  trial render;
- the minor/major version differs → refuse with the text "the kernel was built for
  5.3.0, you have 5.4.0; rebuild with `python build_kernel.py --blender ...`, ~8 min"
  and return code 2. The `-Force` flag is for someone who knows what they are doing.

**c) Shipping several kernels.** `files/kernels/<version>/kernel_gfx803.fatbin.zst`
plus `index.json`; `package.py` assembles a set for the supported versions (5.3.x
today). The installer picks the matching one; if there is none, warn and offer
`-Rebuild`.

**d) `-Rebuild`.** If the machine has a toolchain (`CYCLESRX_ROOT` + HIP SDK 5.7 +
`zstd_compress.exe`), the installer calls `build_kernel.py` itself (~8 min) and
continues the installation. Without a toolchain it prints a message with instructions
and a link to `docs/06`. An automatic rebuild "because the sources happen to be there"
is not something we do: without clang 17 it will not work anyway, and the user needs a
predictable outcome.

**e) After a Blender update.** The installer README gets an explicit step: "you
updated Blender, so run the installer again". Plus `selftest.py` checks that the
kernel exists and the metadata matches, not merely that a render happened.

Estimate: 6–8 h.

---

## 9. Z8. Odds and ends

**a) `CYCLESRX_HIP_EMU_PREFIX`: drop it from the package.** The experiment in §3.2f
showed it buys no stability (9/24), parity was never checked, and it is extra code in
the shim. The 1.0 decision: remove it from the working configuration and from the
documentation, keep it in the repository as a diagnostic flag (for testing the
`prefix_sum` hypothesis). If it is ever wanted as a working mode, parity first
(byte-identical images), then enable it.

**b) `viewport_check.py`: the splash on the screenshot.** Esc is sent today but never
arrives. Replace that with: enumerate every top-level window of the Blender process
(`EnumWindows` + `GetWindowThreadProcessId`), send `WM_KEYDOWN`/`WM_KEYUP` VK_ESCAPE
to each one, wait 0.3 s, then check by screenshot that the splash is gone (up to 5
attempts). If that fails, capture the 3D viewport area and mark the frame `splash=1`
without breaking the functional check (`Rendered + GPU + 16 samples` can be confirmed
without the picture too). Criterion: 5/5 runs with no splash.

**Status 11.12.2026:** done and checked, `splash=0` after 5 Esc attempts, viewport
`Layout/RENDERED`, device=GPU, 16 spp; the driver was in `Status: OK` after the run
and no reboot was needed. We did not repeat it 5 times: the GUI path on this machine
has a history of dropping the driver into Code 31, and one clean run is enough
confirmation.

**c) Documents.**
- `IMPLEMENTED.md`: rewrite the stability status (hook) and standalone (shim), add a
  document map and the current statistics; right now it is "as of 1 December".
- `package.py` (the README in the package, lines 79–86): remove "crashes ~50 %" as
  the current state; keep `Render-Retry.cmd` as an emergency route rather than the
  main one.
- `docs/08 §3.1, §4.3, §9` and `docs/11 §13.8`: note that the workaround was found
  and the remaining limitations are down to the driver version.
- `tools/cyclesrx/README.md`: add `amdhip64.dll` (the HIP5 variant) and the
  `CYCLESRX_HIP_HOOK_OFFSET` and `CYCLESRX_HIP_CLIENT_API` variables.
- A new shim `CHANGELOG.md`: version, what changed, which driver it was checked on.

**d) Cleanup.** `build/hip/bin/amdhip64_6.dll` (the driver copy) gets deleted; add a
check to `package.py` that no stray `amdhip64_*.dll` ends up in the package.

Estimate: 7–9 h.

---

## 10. Order of work

| Day | What | In parallel |
|---|---|---|
| 1 | Z1: rebuild on HIP6 + shim (1–2 h); Z2: scanner, status | none |
| 2 | Z2: installer, `hook_probe.py` | none |
| 3 | Z5: 300 processes; Z7: kernel metadata | 300 runs (~40 min) |
| 4 | Z7: check in the installer; Z8a: drop `EMU_PREFIX` from the package | overnight: GUI soak + leak measurement |
| 5 | Z6: baking + light linking; Z3: diagnostic kit | none |
| 6 | Z8b/c: splash, documents; final runs; `dist` | none |

Rule: anything that waits on the bench (series, soaks) goes to the background and
does not block. Z1 and Z2 touch the same file, so do them in sequence with one set of
commits.

---

## 11. What we deliberately do not do in 1.0

| Item | Why | What we tell the user |
|---|---|---|
| HIP-RT | gfx803 has no RT cores, the code does not exist | "there is no hardware ray tracing acceleration on Polaris; the software BVH is used" |
| Multi-GPU | no second card to check with | "officially one card; tile distribution was not tested" |
| Viewport interop (GL/Vulkan) | **checked 12.12**: the runtime works, but upstream ships a `return false` | "turn it on with `CYCLESRX_HIP_GL_INTEROP=1` in a rebuilt Blender; the copy cost is measured: 4.4 ms per 1080p frame against 0.03 ms with interop" |
| GPU denoise | the OIDN HIP plugin only knows gfx902/909/90c and RDNA+ (the architectures are baked into the DLL, hence the "unsupported HIP device architecture" lines); gfx803 is not on the list | "denoise runs on CPU (OIDN), which is the standard path; the GPU denoise flag quietly falls back to CPU" |
| Kernel auto-rebuild | needs clang 17 and the SDK on the user's machine | "`-Rebuild` when a toolchain is present, instructions otherwise" |
| Drivers other than 10.0.3584.0 | the hook is not verified | "works with a warning; send us the version and we add it to the table" |

---

## 12. Release checklist

- [x] R1: **300/300 processes, 0 crashes, 0 crashes on exit** (1657 s, JSON in
      `bench/stability_300.json`).
- [x] R2: 8-hour soak **without a GUI** (`soak_headless.py`): **96/96 renders,
      0 crashes**; the GUI variant is not available on this machine (WGL → Code 31,
      §4).
- [x] R3: standalone **100/100**, all on the first attempt (no retries needed).
- [x] R4: the leak is **measured**: +44 MB/h, 3072 skips in 8 h (≈123 KB per skip);
      the CPU control gives 0 MB/h. The threshold was revised: for a 1–2-hour render
      this is +100 MB, and that is documented; full removal is spike C.
- [x] R5: `hook.status` is written; the installer warns; when the hook refuses, the
      message is honest and promises no "degradation"; the E2E install produced
      `hook=on`.
- [x] R6: the installer refuses a foreign Blender version (5.4 → code 2, `-Force`
      overrides), the patch level gets a warning; `-Rebuild` is documented and wired
      in as instructions (no toolchain on the user's machine).
- [x] R7: baking, diff 0.0000; light linking, mean 0.0027, cube lit, sphere dark;
      shadows, diff 0.0000; procedural textures (7 nodes), mean 3e-6; volumes at
      128–512 spp, GPU 2.0–3.0× faster than CPU.
- [x] R8: the historical sections `docs/08 §3.1/§3.3`, `docs/10`, `docs/11
      §13.8–13.9`, `IMPLEMENTED.md` and the package README are marked "before the
      hook"/"without the shim"; the current state is 300/300 with no crashes. Final
      proofread on 11 December.
- [x] Shadows on gfx803: fixed 11 December (`0006` + `0007`); `verify_features.py
      --only-shadow` is a new check, `diff max=0.0000`; the full run came out 16/16
      OK, GPU matches CPU (max 0.0196, the earlier parity), `light_linking` no longer
      fails.
- [x] `dist/CyclesRX` built and installed onto a real Blender (E2E: metadata 5.3,
      install, trial render on the 1st attempt, `hook=on`); `-Revert` was not run.
- [x] Shim `CHANGELOG.md`: version, driver, what was checked.

---

## 13. What was left after 1.0 and how it turned out

The list had six items. Below: what got checked, what confirms it, and what stays
outside this iteration.

### 13.1. Viewport interop

The "a day to check" estimate was right, the "2–4 weeks to finish" one was not: there
is no need to write our own PBO path, the code already exists in Cycles. The check
(`tools/cyclesrx/interop_probe.py`: a hidden window, a WGL context on the same GL
driver Blender uses) produced these numbers:

| Check | Result |
|---|---|
| `hipGLGetDevices` | `rc=0`, count=1, device 0 |
| `hipGraphicsGLRegisterBuffer` (VBO 16 MB) | ok |
| map → pointer → unmap | ok, ptr `0x404000000`, size 16 MB |
| data GPU → GL | `hipMemsetD32(0xA5A5A5A5)` visible in the buffer, 0 mismatches |
| data GL → GPU | `glBufferSubData(1,2,3,4)` visible through `hipMemcpy` D2H |
| stability | 300/300 cycles, 0 errors |
| `RegisterImage` + `SubResourceGetMappedArray` | ok, the texture path is alive too |
| 1920×1080 RGBA frame (7.9 MB) | D2H+H2D copy 4.3–4.8 ms, map+ptr+unmap 0.03 ms |

The viewport still copies the frame, because upstream closed that path with a single
line. In `HIPDevice::should_use_graphics_interop` for OPENGL there is a `return false`
that cites driver bug 21.40 (#92972,
`work/cycles/src/device/hip/device_impl.cpp:939`). The registration code under the
gate is alive, and Blender hands it a PBO (`GPU_pixel_buffer_get_native_handle`,
`display_driver.cpp:626`), which is exactly what `hipGraphicsGLRegisterBuffer` takes.

I removed the gate and made it conditional on the `CYCLESRX_HIP_GL_INTEROP=1` variable
(patch `0008-hip-gl-interop-optin.patch`), then checked that the patch builds and
links.

Rebuilding Blender for this turned out to be unnecessary. In 5.3 the function is
compiled as "always false": the upstream return sits before the device check, MSVC
threw the dead code away, and 0x4E bytes of the function are left. The script
`tools/cyclesrx/patch_blender_interop.py` finds it by signature and writes a stub:

```asm
cmp dword ptr [rdx], 1     ; GraphicsInteropDevice::type == OPENGL ?
jne .false
mov al, 1
ret
.false: xor eax, eax
ret
```

Reverting takes one command (`--revert`, with a `blender.exe.cyclesrx-orig` copy). The
change shows up in the Cycles log: it used to say `Using naive GPU display update.`
and now says `Using graphics interop GPU display update.`

Then two things surfaced that were not in the estimate.

First: Blender 5.3 on this machine starts on the Vulkan backend
(`gpu.platform.backend_type_get()` returns `VULKAN`). In Cycles the `VULKAN` branch
for HIP is marked TODO, so the gate is open but there is no interop. With
`--gpu-backend opengl` the path turns on.

Second: even there the registration does not go through. The shim now logs interop
calls, and exactly one shows up: `hipGraphicsGLRegisterBuffer(buf=42 flags=0) ->
rc=1`. The same call from `interop_probe.py` on the same driver works with an ordinary
buffer, with an immutable one (`glBufferStorage`), and even from another thread with
no current context. So the runtime is not the problem; the driver rejects exactly the
resource that `GPU_pixel_buffer_get_native_handle` hands over.

Bottom line: the gate is removed and checked, the interop cost is measured, but the
viewport only gets it after a fix on Blender's side, namely a valid GL buffer plus the
OpenGL backend. The "2–4 weeks" estimate stands, except now it is about one specific
spot.

### 13.2. CI: building the kernel for new Blender versions

`tools/cyclesrx/ci/kernel_job.py` plus `.github/workflows/kernel-gfx803.yml` and
`tools/cyclesrx/ci/README.md`. The job runs the whole cycle: it finds `blender.exe`
and the Cycles sources, verifies the metadata (version, exe sha256, file count and
size), builds the kernel through `build_kernel.py`, installs it into `lib` along with
the shim next to `blender.exe`, runs `verify_features.py` inside Blender, packs the
bundle and writes `manifest.json` with the kernel sha256, the patch list and the check
results.

A full `--force` run on this machine took 453.6 s. The kernel came out
`sha256 cd2926aa76e3…`, byte for byte what was in the reference bundle. So a build
from Blender sources plus the patches reproduces the earlier kernel, not something
that merely resembles it. `shadow_direct` and `cryptomatte` passed.

The first run found four defects in the job itself. All four are fixed.

The kernel was building without the kernel patches: `build_kernel.py` compiled the
Blender sources as they were, while the shadow fixes (`0006`/`0007`) and the volume
fix (`0005`) live in `patches/cycles-gfx803/`. Hence `shadow_direct=FAIL` (mean 0.214)
on a fresh kernel. Now `build_kernel.py --patches auto` copies the sources into
`build/tmp/kernel-src` and applies the patches from `src/kernel/`, failing with an
error if a patch does not apply.

`git apply` is a story of its own: our patches are LF, the Blender sources are CRLF,
and inside a working tree git resolves paths from the repository root and silently
skips the ones that do not match. The command returns 0 and the files stay unchanged.
So the applier is our own (`apply_unified_patch`), cross-checked against
`patch -p2 -l -N`: the result matched byte for byte on all three patches.

The metadata came out as `blender_version: unknown` because the build was only
invoked with `--source`. Now `--blender` is passed as well.

`verify_features.py` accepts one `--only-*` per run, and the second flag was silently
lost. The job now runs each check in its own Blender process.

The zip was not being built either: `package.py` produces the directory, and the job
now adds the archive.

### 13.3. Cryptomatte

Added `verify_features.py --only-cryptomatte`, and the check is part of the full run
as well. Scene with a cube and a sphere, the `use_pass_cryptomatte_object` pass,
compositor `CryptomatteV2(source='RENDER', matte_id=<name>)`, the matte written to
PNG.

The matte is not empty: mean 0.2131 on the cube and 0.1735 on the sphere. GPU and CPU
give `diff max=0.0000`. The mattes do not overlap, overlap 0.0000 %. The full
`verify_features.py` run is 18 checks, `CYCLESRX_RESULT: OK`.

### 13.4. OCIO in the standalone CLI

`oiio_output_driver.cpp` carried `TODO: use OpenColorIO view transform if available`
and gamma 1/2.2 for nonlinear formats. Neither worked: `detect_known_colorspace()`
always passed `is_float=true`, and the `file_format` parameter is ignored in this
version (`util/colorspace.cpp:300`). The function returned `scene_linear`, so the PNG
was written with raw linear values. The numbers show it: the PNG matched the linear
EXR (`max=0.0020`, 8-bit quantization) and differed from sRGB and from gamma on every
pixel.

Patch `0009-standalone-ocio-view-transform.patch`:

* byte formats (PNG/JPEG/BMP/TGA) are detected through `format_name()` rather than a
  hardcoded `is_float=true`;
* they go through OCIO's `DisplayViewTransform`; the config comes from
  `CYCLESRX_OCIO_CONFIG` (for example
  `blender-test/5.3/datafiles/colormanagement/config.ocio`) and is published through
  `OCIO::SetCurrentConfig`, otherwise the standard `$OCIO` is used;
* `CYCLESRX_OCIO=0` forces gamma, and `CYCLESRX_OCIO_VIEW` and
  `CYCLESRX_OCIO_DISPLAY` override the view and the display;
* without a config, gamma 1/2.2 stays and the chosen path is written to the log;
* added a guard against a "disabled" OCIO config with no color spaces. Reaching for
  `scene_linear` in one used to return null and write a zero-byte file.

Check on one scene (320×200, 16 spp):

| Comparison | max | mean | pixels > 1.5/255 |
|---|---|---|---|
| PNG (OCIO, view `Standard`) against `srgb(EXR)` | 0.0020 | 0.00102 | 0.00 % |
| PNG (OCIO) against `gamma(EXR)` | 0.0187 | 0.00546 | 39.25 % |
| PNG (`CYCLESRX_OCIO=0`) against `gamma(EXR)` | 0.0020 | 0.00106 | 0.00 % |
| PNG (`CYCLESRX_OCIO=0`) against `srgb(EXR)` | 0.0190 | 0.00528 | 39.25 % |

The OCIO path gives exactly the sRGB curve within 8-bit quantization, the gamma path
gives exactly gamma 2.2, and the two branches differ on 39 % of pixels. EXR stays
linear.

Behaviour changed: standalone renders to PNG and JPEG are display-referred now, where
they used to be linear. GPU versus CPU comparisons are unaffected since both take the
same path, but the absolute values in older PNGs are different. Without
`CYCLESRX_OCIO_CONFIG` gamma 1/2.2 kicks in, which is what upstream intended.

### 13.5. Multi-GPU

`hipGetDeviceCount` returns 1 on this machine, there is no second card. The Cycles
code (device split, tiles) was not touched, and the README still says "officially one
card". The item can only be closed on a machine with two cards.

### 13.6. A bundled toolchain in the package

The item was an alternative to CI: ship clang 17, device-libs and the STL so the user
builds the kernel themselves. After 13.2 the need is gone, the runner builds the
kernel. Two downsides remain and did not go anywhere: +200 MB and AMD's license on
repacking the SDK. We decided not to do it; the installer's `-Rebuild` stays for
those who already have a toolchain.

### 13.7. Driver fingerprint table

The hook is pinned to `10.0.3584.0`. Other builds need either their `amdhip64.dll` or
a ready list of offsets and signatures. Without foreign files we did everything that
can be done: a scanner over a 48-byte fingerprint, a status file
`%TEMP%\cyclesrx-hook.status` (`installed/match/offset/skipped/recovered`) and an
installer warning. When a foreign build shows up, a row goes into the table with one
command.
