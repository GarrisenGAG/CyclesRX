# CyclesRX: a design without workarounds

Date: December 8, 2026. A brainstorm over every open item in `docs/08 §9`, with one
mandate: "not a workaround, a solution." The document records what actually gets fixed
at the root, what we cannot fix, and which experiments separate one from the other.

Method: inversion ("what would have to be true for the defect to disappear?") plus
constraint removal plus an effect / cost / risk matrix.

---

## 1. Facts obtained from experiments (not from reasoning)

| # | Fact | How it was verified |
|---|---|---|
| F1 | Standalone, rebuilt as a HIP6 client, works with the same shim; pixels match the previous build byte for byte | 170-step build; 320×200×32 render; `md5 599606d1…`; the old build without the shim crashed 4/5 |
| F2 | The crash trigger is the code object's **hidden arguments**, not a particular kernel | `mini_hidden.hsaco` (kernarg 280 B, hidden): 8/8 crashes; `mini_cov4.hsaco` and `mini_cov5.hsaco` (kernarg 80 B, no hidden): 10/10 successes each |
| F3 | The driver rejects a launch through `extra` (packed kernarg): `hipErrorInvalidValue` **even for a simple kernel with no hidden arguments** | `--extra=80` on `mini_cov5.hsaco` → 1; alignment 16 and 256, `size_t*` instead of `int*`: no change |
| F4 | Emulating `kernel_gpu_prefix_sum` on the CPU does not remove the crashes | 24 runs with `HOOK_RELEASE=0 EMU_PREFIX=1`: ok=9, crash=15; the level-2 log confirmed the emulation ran |
| F5 | The `release()` hook gives 24/24 | docs/11 §13.8 plus the run series |

Conclusion from F2 and F3: **the bug lives in the "COV5 + hidden arguments" path**. There
are only two ways around it: (a) do not give the driver hidden arguments (a different
code object), or (b) do not let it enter that path at all (a different runtime). The
`release()` patch is (c), a treatment for the symptom. F3 closes the `extra` route as a
workaround.

### 1.1. What else was verified on the evening of December 8

| # | Fact | How it was verified |
|---|---|---|
| F6 | The driver rejects the `extra` path **even for a kernel with no hidden arguments**: `hipErrorInvalidValue` | `--extra=80` on `mini_cov5.hsaco`; buffer alignment 16 and 256; `size_t*` instead of `int*`: same result |
| F7 | The COV4 build is unblocked: the `amdgpu_code_object_version` module flag conflict in `amdgcn\bitcode` is worked around with a directory copy, `llvm-dis` → edit 500→400 → `llvm-as`, then a build with `--rocm-device-lib-path` pointed at that copy | `mini_priv_cov4.hsaco` built (7.8 KB) |
| F8 | **Open question.** A mini-kernel with a private array (1 KB and 32 B) launches with `r=0` but writes no result (the `0xEFEFEFEF` marker stays); the control kernel with no private memory writes correctly | `mini_priv*.hsaco` plus `repro_prefix.exe --verify` |
| F9 | **A defect outside the list was found and fixed:** the process crashed on exit after a successful render (an AV on execute with no module). The cause is that hipew frees the shim before the driver finishes teardown, so the patch jumped into freed memory. The fix pins the module and restores the `release()` bytes on unload | 12/12 runs with exit code 0 (was rc=139); `test_stability.sh` gained an `exit_bad` counter |

F8 is exactly the question of whether static private memory works on gfx803. While it
stays open, variant A is neither closed nor confirmed. Two causes need telling apart:
(1) the driver does not allocate a static private segment and the wave dies silently;
(2) a test artifact, `threadIdx` or the harness. One experiment separates them: a
kernel without `threadIdx` writing to `out[0]` unconditionally, plus a kernel with
`private_segment_fixed_size > 0` and no array access (to pin the cause on the segment).

---

## 2. The driver problem: what could be a real solution

### Variant A. A COV4 code object (no hidden arguments)

The idea: hidden arguments appear because of the dynamic stack (COV5). COV4 compiles
private memory statically (`private_segment_fixed_size`), so no hidden arguments are
needed, which means the buggy path never comes into play.

What stands in the way: in an earlier experiment the COV4 Cycles kernel produced
`private_segment_fixed_size = 16 384 B` and "garbage in the computations plus hangs."
That is an observation, not a verdict: OpenCL kernels on gfx803 use private memory as a
matter of course, so the driver does support it. Hypotheses for why it failed:
1. 16 KB × 1024 threads = 16 MB of scratch per block, above the limit; the driver
   silently allocates less and the kernel writes out of bounds;
2. COV4 code requires `amdhsa_user_sgpr_private_segment_buffer`, which the driver does
   not set for gfx803;
3. the Cycles kernel uses features COV4 does not have (hostcall, for example).

Experiments (2 days, a gate after each one):
- A0. **Done:** unblock the COV4 build. Copy `amdgcn\bitcode`, fix the
  `amdgpu_code_object_version` module flag (500 → 400) through `llvm-dis`/`llvm-as`,
  and build with `--rocm-device-lib-path` pointed at the copy. The recipe is verified:
  `mini_priv_cov4.hsaco` builds.
- A1. Build `kernel.cpp` with `-mcode-object-version=4`; dump the metadata
  (kernarg, private, sgpr flags) and compare it with COV5.
- A2. A mini-kernel with a private array on COV4 and COV5: write a pattern, read it
  back, check the checksum on the CPU. **The first attempt (F8) gave no answer**: the
  kernel with a private segment does not write a result, so "the driver will not grant
  private memory" has to be told apart from "a test artifact." See §1.1.
- A3. If private memory works, run a render on COV4 with blocks of 1024/512/256 and
  compare against the CPU. A smaller block cuts scratch per block by 4x.
- A4. If the garbage remains, take a dump and check whether hostcall or other COV5
  features are in use.

Gate: the COV4 render matches the CPU (max diff within noise) and the series is 24/24.
Then **the hook is deleted**, the leak disappears, and so does the coupling to the driver
version. If the gate fails, record the cause and move to B/C.

Risk: 16 KB of private memory per thread hits both speed (spills) and resource limits.
Even on success COV4 may turn out slower than COV5; the answer then is not to delete the
hook but to keep the choice: COV4 "no patch" against COV5 + hook "faster."

### Variant B. A different HIP runtime (older Adrenalin)

The idea: `amdhip64.dll` is the HIP runtime that ships in the driver package. The
drivers from 2020 to 2022 carry a different version. If that version lacks this race and
accepts our code objects, the hook is not needed.

What stands in the way: COV5 arrived in ROCm 5.7 (LLVM 17), and an old runtime may not
understand COV5 metadata. It will certainly understand COV4, though, so B and A can
combine: an old runtime plus a COV4 object.

Experiment (1 day): take 2 or 3 versions of `amdhip64.dll` from old installers and run
`repro_prefix.exe --dll=...` against the hidden object and the COV4 object. Nothing gets
installed into the system: the reproducer loads the DLL by path.

Gate: the hidden object crashes, the COV4 object passes 20/20 → a candidate for shipping
("the shim plus our bundled amdhip64.dll" instead of the system one).

Risk: legal (redistributing a driver DLL) and compatibility with other games and
applications. So it stays a local option, not a shipping path.

### Variant C. The hook (current) if A and B do not pass

The honest position then: this is a patch on closed code and the only workaround that
works. Bring it to a state we are not ashamed of:
- find the function by signature, not by offset (version independence);
- a status file plus an installer warning;
- a measured leak (Z4) with a recorded ceiling;
- if it works out, patch not `release()` but **the place where the pointer is
  corrupted** (then there is no leak at all). That is a separate RE spike of 1-2 days:
  set a hardware watchpoint on writes to the low dword of the descriptor and catch the
  driver instruction that zeroes it. If the corruption comes from a single instruction,
  hooking that instruction will be both simpler and safer.

---

## 3. Decisions on the remaining items (no workarounds)

| Item | Decision | Why this is a solution, not a workaround |
|---|---|---|
| Z1 standalone | rebuild on HIP6 plus the same shim (F1) | the cause is removed: the client ABI mismatch |
| Z4 leak | disappears in variant A; in C it is measured and documented | a knowingly corrupted pointer cannot be freed; the ceiling has to be known |
| Z5 statistics | 300 processes plus an 8-hour GUI soak, automated | a measurement, not a defect |
| Z7 kernel version | **kernel build at install time** from the sources of the installed Blender | the "version table" itself disappears; the ABI always matches |
| Z6 baking / light linking | scenes plus comparison against the CPU | a check, not an assumption |
| Z6 interop | either implement `graphics_interop` (2-4 weeks) or declare it a limitation | copying is a workaround; a real solution exists and is estimated |
| Z6 HIP-RT | impossible (no RT cores) | physics |
| Z6 multi-GPU | cannot be tested without a second card | no hardware |
| Z8 EMU_PREFIX | remove (F4) | it does not help and was never validated for parity |
| Z8 splash | window enumeration plus a screenshot check | a direct fix |
| Z3 hangs | a diagnostic kit plus a runbook | without a repro there is no task |

### Z7 in more detail: building the kernel at install time

Right now Cycles looks for `lib/kernel_gfx803.fatbin.zst` by name and checks neither the
version nor the hash of the sources. Any version table is a compromise. The real solution
is to build the kernel on the user's machine from `scripts/addons_core/cycles/source` of
the Blender we are installing into:

- the package ships a **minimal toolchain** (clang 17 plus amdgcn bitcode plus zstd,
  about 150-250 MB) and `cyclesrx-kernel-builder.exe` (a PyInstaller wrapper around
  `build_kernel.py`, so Python is not required);
- the installer builds the kernel (about 5-8 minutes) and puts a `.meta.json` next to it;
- if the build cannot happen (no rights, no space, antivirus), it falls back to prebuilt
  kernels for supported versions, with a warning.

The coupling to the Blender version then stops being a risk: the kernel always comes
from the same sources as Blender itself.

---

## 4. Target architecture

```
Blender 5.3
  └─ amdhip64_6.dll (our shim)
       ├─ loads System32\amdhip64.dll by absolute path
       ├─ translates HIP6 → HIP5 (properties, memcpy, attributes)
       ├─ [A] COV4 kernel → no hook
       └─ [C] COV5 kernel → release() hook by signature plus status
  └─ lib/kernel_gfx803.fatbin.zst (+ .meta.json)
       └─ built by the installer from this Blender's sources

standalone cycles.exe (HIP6 client)
  └─ the same shim, the same rules
```

Installer: check the Blender version → build the kernel (or use a prebuilt one) →
install the shim → test render → read `cyclesrx-hook.status` → final report.

---

## 5. Order and gates

| Step | What | Time | Gate |
|---|---|---|---|
| 0 | Z1 into the build (build-hip.bat plus shim plus a scene with a texture) | 2 h | 50/50, pixels matched |
| 1 | Spike A (COV4): A1 to A4 | 2 days | render = CPU, 24/24 → the hook goes away |
| 2 | Spike B (old runtime), if A did not pass | 1 day | hidden crashes, COV4 20/20 |
| 3 | Spike C-RE (the corruption site), if A/B did not pass | 1-2 days | the writing instruction is found |
| 4 | Signature hook plus status plus installer | 1 day | the warning works |
| 5 | Z7: kernel builder plus metadata | 2 days | an install on a mismatched version is rejected |
| 6 | Z5/Z4: 300 processes, soak, leak | 1 day plus a night | R1-R4 |
| 7 | Z6: baking/light linking; interop is a decision | 1 day | R7 |
| 8 | Z8: splash, docs, removing EMU_PREFIX | 1 day | R8 |

If A passes, steps 2 through 4 get struck out, and with them the leak and the driver
coupling. If it does not, the product ships with the hook, but with a measured leak and
an explicit warning. That is the most anyone can do with a closed driver.

---

## 6. Open questions

1. **COV4 and private memory.** Does static private memory work at all for gfx803 on this
   driver (a mini-kernel with a 16 KB array)? The answer decides whether we have a path
   with no patch.
2. **The old runtime.** Is there a version of `amdhip64.dll` that understands COV5 (or
   COV4) and lacks this race? It takes a day to check, with nothing installed into the system.
3. **Interop.** Do we implement `graphics_interop` in 1.x, or declare it a limitation?
   The cost is 2-4 weeks; the payoff is an interactive viewport.
