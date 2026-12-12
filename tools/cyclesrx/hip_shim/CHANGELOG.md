# Shim changelog (`amdhip64_6.dll`)

## 1.2, 2026-12-12 (evening)

- Interop calls show up in the log now. `hipGraphicsGLRegisterBuffer` (with the
  buffer and flags), `hipGraphicsMapResources`, `UnmapResources`,
  `RegisterImage` and `hipGLGetDevices` write `interop: <name> -> rc=N`, first
  eight calls. That log is how the Blender viewport turned out to reach PBO
  registration and get `rc=1` from the driver.
- Added the experimental path B for the `release()` leak
  (`CYCLESRX_HIP_LEAK_FIX=1`, off by default). On a skip it looks for the child
  by the neighbour vtable and refcount 1. It did not fire: 121 to 123
  candidates, and the neighbour holds no back reference to the container. The
  code stays as a diagnostic, and the status file gained a `recovered=` counter.
- `rx_log` is no longer `static`: the generated forwarders need it.

## 1.1, 2026-12-12

Added

- Diagnostic mode `CYCLESRX_HIP_HOOK_DIAG=1`: the `release()` gate saves the
  caller registers (through an `r11` scratch, the stack is left alone), and on a
  skip the handler prints the stack with module offsets, the registers and the
  child array. That is what localised the leak: `release()` is called from the
  destructor at `amdhip64+0x3BED90` (`mov rcx,[r14+rax*8]; call release`), and
  `slot[0]` in the array is always `0x<hi32>00000000`. Details in `docs/12`,
  the 12 December diagnostics section. With `DIAG` unset the behaviour is
  unchanged.

## 1.0, 2026-12-09

Tested on: Windows 11 26200, RX 580 2048SP (gfx803), driver 31.0.21925.1001
(`amdhip64.dll` 10.0.3584.0), Blender 5.3.1.

Fixed

- Crash on exit after a successful render (`EXCEPTION_ACCESS_VIOLATION`,
  execute at the gate address, no module). Cause: hipew calls
  `FreeLibrary(shim)` on exit, the driver then finishes its teardown and calls
  `release()`, and the patch jumped into shim code that was already unloaded.
  The shim now pins itself in the process (`GET_MODULE_HANDLE_EX_FLAG_PIN`), and
  on unload the original `release()` bytes are restored. A 12 out of 12 series
  returned 0.
- `AddDllDirectory` received a `char*` instead of `PCWSTR` (C4133), so the
  runtime folder from `CYCLESRX_HIP_RUNTIME` was never actually added to the
  dependency search.

Changed

- The `release()` hook is placed by fingerprint (48 bytes, unique in `.text`)
  instead of the hard coded `+0x3A8D60`. On the tested build it lands on the same
  address; on another one the hook is not installed and the status reads
  `match=missing|ambiguous`.
- Status in `%TEMP%\cyclesrx-hook.status` (`installed/offset/match/skipped`),
  read by the installer and the leak soak. The export `CyclesRxGetHookStats` is
  for measurements from inside the process.
- The driver is loaded only by the absolute path
  `%SystemRoot%\System32\amdhip64.dll` with a "this is not me" check, so the shim
  can be named `amdhip64.dll` (standalone) without recursing.
- The `kernel_gpu_prefix_sum` emulation (`CYCLESRX_HIP_EMU_PREFIX`) is out of the
  build: the experiment showed it does not stop the crashes (24 runs, 9 fine, 15
  crashed). The code stays behind `-DCYCLESRX_ENABLE_EMU` for diagnostics.

## 0.9, 2026-12-06

- First working `release()` hook at `+0x3A8D60` with a 5 byte prologue check.
- HIP6 to HIP5 translation: device properties, `hipMemoryType`, `HIP_MEMCPY2D/3D`,
  attributes, driver version and compute capability spoofing.
- Compatibility mode: synchronous copies, `hipStreamSynchronize` polling.
