# CyclesRX: long Cycles/HIP render plus a leak check on skipped release() calls.
#
#   .\soak_leak.ps1 -Out C:\tmp\leak.png -Minutes 120
#
# Starts Blender in the background (Cycles/HIP, 4K, 512 spp, no adaptive, no denoise),
# every 60 s writes CSV: time, PrivateMemorySize64, WorkingSet64, Handles.
# After -Minutes we stop the process, then read
# %TEMP%\cyclesrx-hook.status (one key=value line, key skipped) and print
# the summary: N skips, MB/h growth, bytes per skip.
#
# Options:
#   -Blender  path to blender.exe (Steam/Program Files are searched by default)
#   -Out      path to the PNG; .csv, .log and .err.log appear next to it (required)
#   -Minutes  how many minutes to watch the process (120 by default)
#   -IntervalSeconds  memory sample period, seconds (60 by default)
#   -WarmupMinutes  leading minutes ignored when computing growth (10 by default)
#   -Samples / -Width / -Height  long render settings
#   -StatusFile  path to the shim status (default %TEMP%\cyclesrx-hook.status)
[CmdletBinding()]
param(
    [string]$Blender = '',
    [Parameter(Mandatory = $true)][string]$Out,
    [double]$Minutes = 120,
    [int]$IntervalSeconds = 60,
    [int]$WarmupMinutes = 10,
    [int]$Samples = 512,
    [int]$Width = 3840,
    [int]$Height = 2160,
    [string]$StatusFile = ''
)

$ErrorActionPreference = 'Stop'

# UTF-8 in the console: otherwise non-ASCII text is unreadable under cp866.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

# Numbers in the summary use a dot regardless of locale (for parsing and logs).
function Format-Num {
    param([double]$Value, [string]$Spec)
    return $Value.ToString($Spec, [System.Globalization.CultureInfo]::InvariantCulture)
}

# --- blender.exe -----------------------------------------------------------
if (-not $Blender) {
    $candidates = @()
    if (${env:ProgramFiles(x86)}) {
        $candidates += (Join-Path ${env:ProgramFiles(x86)} 'Steam\steamapps\common\Blender\blender.exe')
    }
    if ($env:ProgramFiles) {
        $candidates += (Join-Path $env:ProgramFiles 'Blender Foundation\Blender\blender.exe')
    }
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { $Blender = $candidate; break }
    }
    if (-not $Blender) {
        $cmd = Get-Command blender.exe -ErrorAction SilentlyContinue
        if ($cmd) { $Blender = $cmd.Source }
    }
}
if ($Blender -and (Test-Path $Blender -PathType Container)) { $Blender = Join-Path $Blender 'blender.exe' }
if (-not $Blender -or -not (Test-Path $Blender -PathType Leaf)) {
    Write-Host "[CyclesRX] blender.exe not found: $Blender"
    exit 2
}

# --- paths -----------------------------------------------------------------
$Out = [System.IO.Path]::GetFullPath($Out)
$outDir = Split-Path -Parent $Out
if (-not $outDir) { $outDir = (Get-Location).Path }
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }

$base = [System.IO.Path]::GetFileNameWithoutExtension($Out)
if (-not $base) { $base = 'soak_leak' }
$csvPath = Join-Path $outDir ($base + '.csv')
$logPath = Join-Path $outDir ($base + '.log')
$errPath = Join-Path $outDir ($base + '.err.log')

if (-not $StatusFile) {
    $tempDir = $env:TEMP
    if (-not $tempDir) { $tempDir = [System.IO.Path]::GetTempPath() }
    $StatusFile = Join-Path $tempDir 'cyclesrx-hook.status'
}

if ($IntervalSeconds -lt 1) { $IntervalSeconds = 1 }
if ($Minutes -lt 0) { $Minutes = 0 }

# --- temporary long render script ------------------------------------------
# A separate file to avoid quoting issues with --python-expr.
$pyTemplate = @'
# Created by soak_leak.ps1: long Cycles/HIP render for leak measurement.
import bpy

prefs = None
for key in ("cycles", "Cycles"):
    if key in bpy.context.preferences.addons:
        prefs = bpy.context.preferences.addons[key].preferences
        break
if prefs is None:
    for mod in bpy.context.preferences.addons:
        if mod.module.endswith("cycles"):
            prefs = mod.preferences
            break
if prefs is None:
    raise RuntimeError("no cycles add-on")

prefs.compute_device_type = "HIP"
try:
    prefs.get_devices()
except Exception:
    pass
hip = [d for d in prefs.devices if d.type == "HIP"]
if not hip:
    raise RuntimeError("no HIP device")
for d in prefs.devices:
    d.use = (d.type == "HIP")

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = __SAMPLES__
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.render.resolution_x = __WIDTH__
scene.render.resolution_y = __HEIGHT__
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = r"__OUT__"
bpy.ops.render.render(write_still=True)
print("CYCLESRX_SOAK_LEAK: render finished")
'@

$py = $pyTemplate.Replace('__SAMPLES__', [string]$Samples)
$py = $py.Replace('__WIDTH__', [string]$Width)
$py = $py.Replace('__HEIGHT__', [string]$Height)
$py = $py.Replace('__OUT__', $Out)
$pyPath = Join-Path ([System.IO.Path]::GetTempPath()) ("cyclesrx_soak_leak_{0}.py" -f $PID)
Set-Content -Path $pyPath -Value $py -Encoding UTF8

# --- launch ----------------------------------------------------------------
Write-Host "[CyclesRX] Blender: $Blender"
Write-Host ("[CyclesRX] render: {0}x{1}, {2} spp, adaptive and denoise off" -f $Width, $Height, $Samples)
Write-Host ("[CyclesRX] watch: {0} min, memory every {1} s" -f $Minutes, $IntervalSeconds)
Write-Host "[CyclesRX] CSV: $csvPath"

# CSV header: the same values the summary works from.
Set-Content -Path $csvPath -Value 'time,elapsed_s,private_bytes,working_set_bytes,handles' -Encoding ASCII

function Write-MemorySample {
    param(
        [System.Diagnostics.Process]$Proc,
        [double]$ElapsedSeconds
    )
    try {
        $Proc.Refresh()
        if ($Proc.HasExited) { return }
        $private = $Proc.PrivateMemorySize64
        $working = $Proc.WorkingSet64
        $handles = $Proc.HandleCount
    } catch {
        return
    }
    $line = '{0},{1},{2},{3},{4}' -f (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss'), [int][Math]::Floor($ElapsedSeconds), $private, $working, $handles
    Add-Content -Path $csvPath -Value $line -Encoding ASCII
}

$argLine = '-b --factory-startup --python-exit-code 1 --python "{0}"' -f $pyPath
$startTime = Get-Date
$proc = $null
try {
    $proc = Start-Process -FilePath $Blender -ArgumentList $argLine -NoNewWindow -PassThru `
        -RedirectStandardOutput $logPath -RedirectStandardError $errPath
} catch {
    Write-Host ("[CyclesRX] failed to start Blender: {0}" -f $_.Exception.Message)
    Remove-Item -Path $pyPath -Force -ErrorAction SilentlyContinue
    exit 2
}
if (-not $proc) {
    Write-Host '[CyclesRX] Blender did not start (empty process object)'
    Remove-Item -Path $pyPath -Force -ErrorAction SilentlyContinue
    exit 2
}

# --- watch -----------------------------------------------------------------
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$killed = $false
try {
    Write-MemorySample -Proc $proc -ElapsedSeconds 0
    $nextSample = [double]$IntervalSeconds
    while ($true) {
        if ($proc.HasExited) { break }
        if ($sw.Elapsed.TotalMinutes -ge $Minutes) { break }
        if ($sw.Elapsed.TotalSeconds -ge $nextSample) {
            Write-MemorySample -Proc $proc -ElapsedSeconds $sw.Elapsed.TotalSeconds
            $nextSample += $IntervalSeconds
        }
        Start-Sleep -Milliseconds 500
    }

    if (-not $proc.HasExited) {
# Final sample right before the stop: growth is measured up to this point.
        Write-MemorySample -Proc $proc -ElapsedSeconds $sw.Elapsed.TotalSeconds
        $killed = $true
        try { $proc.Kill() } catch { }
        $null = $proc.WaitForExit(30000)
    }
} finally {
    if ($proc -and -not $proc.HasExited) {
        try { $proc.Kill() } catch { }
        $null = $proc.WaitForExit(10000)
    }
    $sw.Stop()
    Remove-Item -Path $pyPath -Force -ErrorAction SilentlyContinue
}

$exitCode = $null
try { $exitCode = $proc.ExitCode } catch { $exitCode = $null }

# --- CSV and shim status ---------------------------------------------------
$rows = @()
if (Test-Path $csvPath) {
    try { $rows = @(Import-Csv -Path $csvPath) } catch { $rows = @() }
}

$skipped = $null
$installed = $null
$statusNote = ''
if (Test-Path $StatusFile) {
    try {
        $text = Get-Content -Path $StatusFile -Raw -ErrorAction Stop
        foreach ($token in ($text -split '\s+')) {
            if ($token -match '^([^=]+)=(.*)$') {
                $key = $Matches[1]
                $value = $Matches[2]
                if ($key -eq 'skipped') {
                    $parsed = 0L
                    if ([long]::TryParse($value, [ref]$parsed)) { $skipped = $parsed }
                } elseif ($key -eq 'installed') {
                    $installed = $value
                }
            }
        }
        $statusTime = (Get-Item $StatusFile).LastWriteTime
        if ($statusTime -lt $startTime.AddSeconds(-5)) {
            $statusNote = ' (file was not updated in this run)'
        }
    } catch {
        $statusNote = ' (read failed)'
    }
}

# We measure growth after warmup: the first Cycles/HIP init adds hundreds
# of MB at once, which without warmup would look like a leak out of nowhere.
$basis = $rows
$basisLabel = 'whole run'
if ($rows.Count -ge 2 -and $WarmupMinutes -gt 0) {
    $warmupSeconds = $WarmupMinutes * 60.0
    $after = @($rows | Where-Object { [double]$_.elapsed_s -ge $warmupSeconds })
    if ($after.Count -ge 2) {
        $basis = $after
        $basisLabel = ("after {0} min warmup" -f $WarmupMinutes)
    }
}

$elapsedHours = 0.0
$deltaPrivate = 0.0
$deltaWorking = 0.0
$mbPerHour = $null
$wsPerHour = $null
if ($basis.Count -ge 2) {
    $first = $basis[0]
    $last = $basis[$basis.Count - 1]
    $e0 = [double]$first.elapsed_s
    $e1 = [double]$last.elapsed_s
    $elapsedHours = ($e1 - $e0) / 3600.0
    $deltaPrivate = [double]$last.private_bytes - [double]$first.private_bytes
    $deltaWorking = [double]$last.working_set_bytes - [double]$first.working_set_bytes
    if ($elapsedHours -gt 0) {
        $mbPerHour = ($deltaPrivate / 1MB) / $elapsedHours
        $wsPerHour = ($deltaWorking / 1MB) / $elapsedHours
    }
}

# Bytes per skip: growth in the window divided by the skips in that window.
# The status counter covers the whole process, so we estimate the skips in the
# window proportionally to time (the release() stream is roughly constant).
$bytesPerSkip = $null
if ($null -ne $skipped -and $skipped -gt 0 -and $basis.Count -ge 2 -and $rows.Count -ge 2) {
    $windowSeconds = [double]$basis[$basis.Count - 1].elapsed_s - [double]$basis[0].elapsed_s
    $totalSeconds = [double]$rows[$rows.Count - 1].elapsed_s
    if ($windowSeconds -gt 0 -and $totalSeconds -gt 0) {
        $skipsInWindow = [double]$skipped * ($windowSeconds / $totalSeconds)
        if ($skipsInWindow -gt 0) { $bytesPerSkip = $deltaPrivate / $skipsInWindow }
    }
}

# --- summary ---------------------------------------------------------------
Write-Host ''
Write-Host '[CyclesRX] summary:'
Write-Host ("  duration: {0} min, memory samples: {1}" -f (Format-Num $sw.Elapsed.TotalMinutes 'F2'), $rows.Count)
if ($null -ne $mbPerHour) {
    Write-Host ("  PrivateBytes growth: {0} MB/h (total {1} MB, {2})" -f (Format-Num $mbPerHour 'F2'), (Format-Num ($deltaPrivate / 1MB) 'F2'), $basisLabel)
    Write-Host ("  WorkingSet growth:  {0} MB/h" -f (Format-Num $wsPerHour 'F2'))
} else {
    Write-Host '  growth: not enough data (>= 2 samples needed)'
}

$instText = 'installed=?'
if ($null -ne $installed) { $instText = "installed=$installed" }
if ($null -ne $skipped) {
    Write-Host ("  skipped release(): {0} ({1}){2}" -f $skipped, $instText, $statusNote)
    if ($null -ne $bytesPerSkip) {
        Write-Host ("  bytes per skip: {0}" -f (Format-Num $bytesPerSkip 'F0'))
    } else {
        Write-Host '  bytes per skip: n/a (no skips)'
    }
} else {
    Write-Host ("  skipped release(): n/a (no file {0} or no skipped key){1}" -f $StatusFile, $statusNote)
}

# --- return code -----------------------------------------------------------
# 0: the run and the sampling happened; 1: Blender crashed by itself; 2: no hook data.
$rc = 0
if (-not $killed -and $null -ne $exitCode -and $exitCode -ne 0) {
    Write-Host ("[CyclesRX] Blender exited with code {0} (see {1})" -f $exitCode, $errPath)
    $rc = 1
}
if ($null -eq $skipped -and $rc -eq 0) { $rc = 2 }
exit $rc
