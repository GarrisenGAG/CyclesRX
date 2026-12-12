# CyclesRX-Setup.exe

A single exe. The kernel `kernel_gfx803.fatbin.zst`, its metadata and the shim
`amdhip64_6.dll` are embedded, so nothing is downloaded. It needs .NET Framework
4.x, which ships with Windows 10 and 11.

## What it does

- Finds an installed Blender: Program Files, the Blender Foundation folder, Steam
  libraries, `%LOCALAPPDATA%\Programs`, and a portable `blender-test` folder next
  to the exe.
- Shows the Blender version and compares it with the kernel metadata. On a
  mismatch it warns and asks before going on.
- Copies the shim next to `blender.exe` and the kernel into
  `scripts/addons_core/cycles/lib`. Files it replaces go to `.cyclesrx\backup`,
  and it writes `setup.ini`.
- With the checkbox on, it removes the viewport interop gate in `blender.exe` and
  keeps a copy as `blender.exe.cyclesrx-orig`.
- Removal puts the original files back from the backups, reverts the patch and
  deletes the marker folder.
- If the Blender folder is protected, the "As administrator" button restarts the
  installer elevated.

## Quiet mode

Used by tests and CI. No window opens.

```
CyclesRX-Setup.exe /selftest [folder]
CyclesRX-Setup.exe /install <folder> [/force] [/patch] [/quiet]
CyclesRX-Setup.exe /uninstall <folder> [/quiet]
```

`/selftest` prints the folder it resolved, the Blender version, whether the
metadata matches, whether the bundle is installed, whether `blender.exe` is
patched and whether the folder is writable. `/force` skips the version check,
`/patch` removes the interop gate.

Exit codes: `0` success, `2` refused (version, metadata, no Blender found),
`3` input or output error.

## Build

```cmd
tools\setup\build_setup.cmd
```

The script takes `csc.exe` from the .NET Framework and the payload from
`dist\CyclesRX\files` (build the bundle first with
`python tools\cyclesrx\package.py`), then writes
`dist\CyclesRX-Setup-1.0.0.exe`. The source is one file, `Setup.cs`: Blender
detection, the signature patcher, install with backups, the WinForms window and
the quiet mode.

The patcher looks for `HIPDevice::should_use_graphics_interop` by a 28 byte
signature. On a different Blender build it refuses to patch and says so in the
log. The revert is the `blender.exe.cyclesrx-orig` copy.
