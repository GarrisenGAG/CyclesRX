# gfx803 stability: brainstorm, facts, experiment plan

> **Historical document (6 December 2026).** It describes the state **before** the `release()`
> hook: at that time about 50 % of runs crashed. The hook was found on 9 December and ships
> with the product, so there are no crashes (300/300 processes). Current status is in
> `docs/12 §0.2` and `docs/08 §3.1`. The numbers below are measurements from that period, not
> the current state.

Subject: Cycles rendering on gfx803 (about 50 % of process runs crash inside `amdhip64.dll`).
The document records what is already proven, which hypotheses exist, how each one is tested,
and what to do with each possible outcome.

Date: 6 December 2026. Card: RX 580 2048SP (gfx803), Windows 11 26200, driver
Adrenalin 31.0.21925.1001 (HIP runtime 5.7, `C:\Windows\System32\amdhip64.dll`,
md5 `60838d28…`), Blender 5.3 + the CyclesRX shim.

---

## 1. Established facts (with verification)

| # | Fact | Evidence |
|---|---|---|
| F1 | The crash is an **access violation on write** in `amdhip64.dll`, RIP is **always** `+0x3a8d72` | `blender.crash.txt`, 2 crashes from a recent series: `RIP+0x3a8d72`, `RIP+0x3a8d72` |
| F2 | At that point there is a **refcount increment**: `+0x3a8da0: mov eax,1` / `+0x3a8da6: lock xadd [rcx+8],eax` / `inc eax`, reached through an indirect `callq *(%r8)` a little above | `llvm-objdump -d --start-address=0x1803a8d40` on `amdhip64.dll` (ImageBase `0x180000000`) |
| F3 | The write address always has the form `0x<hi32>00000000 + 8`: `0x1D700000008`, `0x29A00000008`, `0x1C600000008`, so the **low 32 bits of the pointer are zero** | `Parameters[1]` in the crash logs; in these same processes the heap lives at `0x1C6…/0x1D7…/0x29A…` |
| F4 | Crash rate ≈ **50-60 % of processes** (summary of all series below) | `tools/cyclesrx/test_stability.sh` |
| F5 | No effect: number or type of streams, one shared stream, serializing launches with a mutex, synchronous copies, dropping host-mapped memory, `hipInit` warm-up (malloc/memset/sync), removing `hipDeviceLmemResizeToMax`, rendering on one thread (`-t 1`), kernel format (bundle ↔ raw ELF), **synchronization after every launch** | table in §2 |
| F6 | Today's ~40 crashes **left not a single live kernel dump**. The `AMD_WATCHDOG`/`WATCHDOG` dumps (including a full 7.6 GB one) exist only for **4 December** 17:06-19:49 | `C:\Windows\LiveKernelReports\*`; the System event log has no 4101/141 events at all |
| F7 | The same crash offset appeared in the standalone build (hipew5, no shim, with the synchronous copy patch) | `docs/11-full-dossier.md`, the `gfx803-hip-code-objects` skill |

What follows from this:

- F1+F2+F3 mean **not memory corruption in general but a specific code path**: somewhere the
  driver copies a `std::shared_ptr` (or an equivalent with the counter at `+8`) from an object
  whose pointer is "half corrupted" (the upper half is real, the lower half is zeros).
- F6 rules out the most popular external theory, "the GPU hung, TDR fired, the state fell
  apart": today the GPU was not reset. There were hangs on 4 December, but that is a separate
  phenomenon (the heavy volume experiments of that day).
- F7 clears the shim: the bug reproduced on the native HIP 5 API without our structure
  remapping.

---

## 2. Measurement summary (all series, with verdicts)

The baseline series is accumulated from all runs: 22/38 (early series) + 8/16 (today) =
**30/54 ≈ 56 %**.

| Configuration | n | Successes | % | Verdict |
|---|---|---|---|---|
| baseline (compatibility mode) | 54 | 30 | 56 % | reference |
| one shared stream for all queues | 8 | 3 | 38 % | worse, n.s. |
| serializing launches with a mutex | 8 | 4 | 50 % | no effect |
| no host-mapped memory | 8 | 6 | 75 % | n.s. (CI ±30 pp) |
| no host-mapped + one stream | 8 | 5 | 62 % | n.s. |
| no `hipDeviceLmemResizeToMax` | 8 | 4 | 50 % | no effect |
| runtime warm-up in `hipInit` | 8 | 5 | 62 % | n.s. |
| `-t 1` (one Blender thread) | 8 | 3 | 38 % | worse, n.s. |
| raw ELF instead of a clang bundle | 8 | 4 | 50 % | no effect |
| **synchronization after every launch** (`SYNC_LAUNCH=1`) | 8 | 2 | 25 % | **H1 closed** |
| **`hipExtModuleLaunchKernel`** (`LAUNCH_API=ext`) | 24 | 15 | 62 % | **H2 closed**: against the 56 % baseline the difference is within noise |
| `hipHccModuleLaunchKernel` (`LAUNCH_API=hcc`) | 8 | 3 | 38 % | worse, n.s. |
| **function metadata warm-up** (`WARM_KERNELS=1`) | 12 | 5 | 42 % | **H3 closed** |
| **`prefix_sum` warm-up at load** (`WARM_PREFIX=1`) | 12 | 3 | 25 % | **H6 closed**: the crash moved to the moment the module loads → the trigger is the very first launch of that function |

Conclusion from the table: **no manipulation at the API level moves the rate beyond noise.**
With n ≤ 24 and a baseline of ~56 %, half of the "75 %" and "38 %" rows are the same random
variable. One more sign: the frame time grew with `ext` (5-7 s against 3-4 s), so there is a
cost and no gain.

Statistical caveat: to tell 56 % from 75 % with power 0.8 you need **≥ 24-30 runs per arm**;
for 56 % against 40 %, around 130 per arm. So single series of 8 are only good for screening
out crude ideas.

---

## 3. Hypotheses (in descending order of probability × testability)

### H1. The driver reads `kernelParams` asynchronously while Cycles keeps the arguments on the `enqueue()` stack: **rejected**

Mechanism: `HIPDeviceQueue::enqueue` builds `args.values` on the stack, calls
`hipModuleLaunchKernel` and returns; if the driver unpacks the arguments later (in a completion
thread), it reads a stack that is already freed, which yields garbage pointers of the "upper
half real, lower half zeros" kind.

Test: `CYCLESRX_HIP_SYNC_LAUNCH=1` waits for the kernel to finish while the stack is still
alive. Result: **2/8, no better**. The hypothesis is closed (which is useful: a whole class of
lifetime explanations drops out).

### H2. A specific `hipModuleLaunchKernelExt` branch is buggy while the legacy entry takes different code: **closed, no difference**

The driver has three entry points: `hipModuleLaunchKernel` (which goes through `…Ext`),
`hipExtModuleLaunchKernel`, `hipHccModuleLaunchKernel`.

Test: `CYCLESRX_HIP_LAUNCH_API=ext|hcc`, 24 runs in total on `ext` and 8 on `hcc`. Result:
`ext` **15/24 = 62 %**, baseline **30/54 = 56 %**, `hcc` **3/8 = 38 %**. The ext↔baseline
difference is 6 pp with SE ≈ 12 pp, which is noise; the frame on `ext` also takes 5-7 s
instead of 3-4 s. The hypothesis is closed: the bug is not tied to the `Ext` branch, because
the legacy wrappers pass through the same problem code.

### H3. A race in per-function state initialization on the first launch of a function: **closed**

Mechanism: the module has 78 functions; on the first launch of each one the driver creates a
table entry (kernarg template, code object mapping) and a second thread can see a
half-initialized entry.

Test: `CYCLESRX_HIP_WARM_KERNELS=1` touches the function metadata right after
`hipModuleGetFunction` (`hipFuncGetAttribute` + `hipModuleOccupancyMaxPotentialBlockSize`)
without launching it. Result: **5/12 = 42 %** against the 56 % baseline, no effect. The
hypothesis is closed.

### H4. Use-after-free or a race on the object itself (shared_ptr on the module cache, a stream or a command)

The mechanism is exactly what the disassembly shows: copying a `shared_ptr` from an object
that is being destroyed in parallel (the module function map, the completion queue, the
allocation cache).

Test: collect **full dumps** of the crashes and resolve the stack.
1. Enable `LocalDumps` for `blender.exe` (HKLM, `DumpType=2`, folder
   `%TEMP%\cyclesrx_dumps`); reversible, requires administrator rights.
2. Resolve the stack addresses into "export + offset" against the table of 554 `amdhip64.dll`
   exports (the `nearest_export.py` script already exists), which shows which public functions
   surround the crash point.
3. Optionally PageHeap/Application Verifier on `blender.exe`: a UAF then turns into a crash at
   the moment of free, with the block named.

This is the only way to understand the cause instead of working around it.

### H5. A bug in this specific runtime version (5.7), fixed in 6.x/7.x: **the most likely path to a real fix**

Mechanism: HIP 5.7 is the last branch where gfx803 still executes, so it is plausible that
races in command submission were fixed later.

Test: swap the runtime **without touching the system**. The shim has a
`CYCLESRX_HIP_RUNTIME=<path to amdhip64.dll>` variable: the shim loads the given DLL instead
of the system one. Candidates:
- the `amdhip64.dll` from a recent Adrenalin (25.x): extract it from the installer, put it
  next to Blender, point the path at it;
- the `amdhip64.dll` from ROCm/HIP SDK 6.x for Windows (it has its own `bin\amdhip64.dll`).

What to check first: (a) does `hipGetDeviceCount` see the card, (b) does our gfx803 ELF load
(`hipModuleLoadData`), (c) the crash rate. If the new runtime refuses to load gfx803, record
it as a dead end, but that is an answer too.

Risk: a foreign runtime may conflict with the KMD (its driver version is below the required
one), so this is an experiment, not a default solution.

### H6. WDDM/TDR interaction (GPU reset during a frame)

For: the watchdog dumps exist for 4 December. Against: today there are no dumps at all across
~40 crashes (F6). Test if wanted: raise `TdrDelay` (currently 8 s, `TdrLevel=3`) to 60 and
reboot; if the rate does not change, the theory is closed. It requires a reboot, hence low
priority.

### H7. Hardware (VRAM, power, overclock)

For: the card is old Polaris hardware and errors can look like the driver going mad. Against:
the crash is strictly host side and always at the same place; there were GPU hangs on
4 December, which hardware is not immune to.
Test: VRAM stress through HIP (allocate 6 GB, write and read back with verification, 30-60
min); if errors appear outside rendering, that is the cause. Also test the behaviour on
**another** gfx803 card (the system has one).

### H8. Our kernel (clang 17 codegen) as the trigger

Mechanism: a specific set or size of kernargs, or the code object, leads the driver into a
buggy branch.
Test: rebuild the kernel with `-O1` (Blender recommends `-O1` for Vega as well) and with
`--mcode-object-version` at the default/3, then run 16 launches per variant.
Also build a trimmed kernel (`-D__KERNEL_FEATURES__=<mask>`) to check the dependence on the
number of functions in the module.

### H9. External factors (antivirus, overlay, another process on the GPU)

Mechanism: a third-party process or overlay touches the WDDM context.
Test: clean boot (msconfig/`bcdedit`, needs a reboot), close the browser and the Steam
overlay. Low priority but cheap: run a series after a reboot on a clean machine.

---

## 3.1 Second round: minimal reproducer (new facts)

A test bench was made in `tools/cyclesrx/repro/`: 1.5 s per process, only loading our code
object and **one** kernel launch. It replaced the series of 8-16 full renders.

| What was tested | Result |
|---|---|
| `--stage=load` / `get` / `sync` (no launch) | 12/12 OK each, only the launch breaks |
| launch of `prefix_sum` right after load | 1/12 OK (92 % crashes) |
| `shade_surface`, `init_from_camera`, `intersect_closest`, `queued_paths_array`, `shade_background` as the first launch | 0/8 each |
| `integrator_reset` as the first launch (the only kernel **without** device pointers) | **8/8 OK** |
| `extra` 20/24/32/280 B | `hipErrorInvalidValue` every time, the driver does not support `extra` |
| pause 50/200/1000 ms, all 78 functions in advance, `HIP_LAUNCH_BLOCKING`, `HIP_ENABLE_DEFERRED_LOADING=0`, `AMD_DIRECT_DISPATCH=0`, `HIP_FORCE_DEV_KERNARG=1` | 0-1/12, no effect |
| mini kernel with the same signature (20 B kernarg, no hidden arguments) | **8/8 OK** |
| real kernel (280 B kernarg, 10 hidden arguments) | 0/8 |

The cause is visible in the VEH dump: the argument teardown in the driver
(`amdhip64+0x3BED70`) calls `release()` for an array entry equal to the real pointer
`0x1E4E50A3100` with the **low dword zeroed** (`0x1E400000000`). The working hypothesis: the
driver walks the array of memory objects incorrectly for kernels with COV5 hidden arguments.

What this changes: previously the problem was thought to be in `prefix_sum`; now it is clear
that **any** launch with device pointers crashes, and `prefix_sum` simply happened to be
first. Next steps: a kernel with `-mcode-object-version=4`, then a runtime swap through
`CYCLESRX_HIP_RUNTIME`. Details are in `docs/11-full-dossier.md`, §12.

---

## 4. Plan (by cost and value)

| Step | What | Cost | Status |
|---|---|---|---|
| 1 | series `LAUNCH_API=ext` x24 and `=hcc` x8 against baseline x54 | ~10 min | **done, H2 closed** |
| 2 | `CYCLESRX_HIP_WARM_KERNELS=1` x12 | ~10 min | **done, H3 closed** |
| 3 | **LocalDumps + stack resolution against the exports**: the only way to understand instead of working around | ~30 min | next step |
| 4 | **`CYCLESRX_HIP_RUNTIME` pointed at another runtime** (needs an `amdhip64.dll` from a recent Adrenalin or HIP SDK 6.x) | ~30-60 min | next step, needs the file |
| 5 | kernel with `-O1` / another code object version (H8) | ~10 min of building + 16 launches | not done |
| 6 | VRAM stress + (if one appears) a second card (H7) | 30-60 min | not done |
| 7 | `TdrDelay=60` + reboot (H6) | 20 min + reboot | not done, low priority |

Working rule: any series shorter than 16 runs is screening, not a conclusion; before
concluding that things got better, collect ≥ 24 runs per arm and compare the proportions.

---

## 5. Decision tree

```
The API level is exhausted (H1/H2/H3 closed, the rest is noise)
   → from here only "understand" (H4: dumps + resolution) or "replace" (H5: another runtime).

H5 worked (another runtime loads gfx803 and is stable)
   → recommend "ship amdhip64.dll next to Blender + CYCLESRX_HIP_RUNTIME",
     or (if the license and the size allow) include it in the package as an option.
     This is the only path to a real fix without reboots or system changes.

H4 answered "a race in a specific driver structure"
   → look for a way to avoid that structure through an API call (as tried with ext/hcc),
     that is, go back to H2 with the new knowledge, but now with an addressable target.

H5 did not work (the new runtime does not load gfx803) and H4 has no leads
   → record it as a known driver limitation, keep the retry wrapper,
     and in the installer give honest statistics and advice (background renders only through
     Render-Retry.cmd).
```

---

## 6. What can be done right now (without new research)

1. `Render-Retry.cmd`: 4-8 attempts, the crashes are early, the result is practically
   guaranteed.
2. Viewport and interactive work: on a crash, restart Blender; the scene is not damaged.
3. Diagnostics on a crash: `%TEMP%\cyclesrx-hip.log` (`CYCLESRX_HIP_LOG=2`),
   `tools/cyclesrx/diag_crash_sites.sh` (collects the RIP offset and the write address).
4. Do not try to cure this by rearranging Cycles settings: it is verified that the cause is
   not the thread count, not tile/spp and not the copy type.

---

## 7. What is missing to continue

- **Network access**: download the installer of a recent Adrenalin or HIP SDK 6.x to pull
  `amdhip64.dll` out of it (H5 is the only path to a real fix).
- **Agreement to reboot**, for the TdrDelay experiment (H6) and the clean boot (H9).
- **A second gfx803 card** (if possible), to separate software from hardware (H7).
