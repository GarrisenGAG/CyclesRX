# CyclesRX: длинный рендер Cycles/HIP + замер утечки от пропущенных release().
#
#   .\soak_leak.ps1 -Out C:\tmp\leak.png -Minutes 120
#
# Запускает Blender в фоне (Cycles/HIP, 4K, 512 spp, без адаптива и денойза),
# каждые 60 с пишет CSV: время, PrivateMemorySize64, WorkingSet64, Handles.
# По истечении -Minutes процесс останавливается, затем читается
# %TEMP%\cyclesrx-hook.status (одна строка key=value, ключ skipped) и
# печатается итог: пропусков N, рост МБ/ч, байт на пропуск.
#
# Параметры:
#   -Blender  путь к blender.exe (по умолчанию ищется Steam/Program Files)
#   -Out      путь к PNG; рядом появятся .csv, .log и .err.log (обязателен)
#   -Minutes  сколько минут следить за процессом (по умолчанию 120)
#   -IntervalSeconds  период снятия памяти, секунд (по умолчанию 60)
#   -WarmupMinutes  сколько первых минут не учитывать в росте (по умолчанию 10)
#   -Samples / -Width / -Height  настройки длинного рендера
#   -StatusFile  путь к статусу шима (по умолчанию %TEMP%\cyclesrx-hook.status)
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

# UTF-8 в консоли: иначе русский текст при cp866 нечитаем.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

# Числа в итогах — с точкой, независимо от локали (для парсинга и логов).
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
    Write-Host "[CyclesRX] не найден blender.exe: $Blender"
    exit 2
}

# --- пути ------------------------------------------------------------------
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

# --- временный скрипт длинного рендера -------------------------------------
# Отдельный файл, чтобы не возиться с кавычками --python-expr.
$pyTemplate = @'
# Создаётся soak_leak.ps1: длинный рендер Cycles/HIP для замера утечки.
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
    raise RuntimeError("нет аддона cycles")

prefs.compute_device_type = "HIP"
try:
    prefs.get_devices()
except Exception:
    pass
hip = [d for d in prefs.devices if d.type == "HIP"]
if not hip:
    raise RuntimeError("нет HIP-устройства")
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
print("CYCLESRX_SOAK_LEAK: рендер завершён")
'@

$py = $pyTemplate.Replace('__SAMPLES__', [string]$Samples)
$py = $py.Replace('__WIDTH__', [string]$Width)
$py = $py.Replace('__HEIGHT__', [string]$Height)
$py = $py.Replace('__OUT__', $Out)
$pyPath = Join-Path ([System.IO.Path]::GetTempPath()) ("cyclesrx_soak_leak_{0}.py" -f $PID)
Set-Content -Path $pyPath -Value $py -Encoding UTF8

# --- запуск ----------------------------------------------------------------
Write-Host "[CyclesRX] Blender: $Blender"
Write-Host ("[CyclesRX] рендер: {0}x{1}, {2} spp, адаптив и денойз выключены" -f $Width, $Height, $Samples)
Write-Host ("[CyclesRX] слежение: {0} мин, память каждые {1} с" -f $Minutes, $IntervalSeconds)
Write-Host "[CyclesRX] CSV: $csvPath"

# Шапка CSV: ровно те величины, которые потом считаются в итоге.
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
    Write-Host ("[CyclesRX] не удалось запустить Blender: {0}" -f $_.Exception.Message)
    Remove-Item -Path $pyPath -Force -ErrorAction SilentlyContinue
    exit 2
}
if (-not $proc) {
    Write-Host '[CyclesRX] Blender не запустился (пустой объект процесса)'
    Remove-Item -Path $pyPath -Force -ErrorAction SilentlyContinue
    exit 2
}

# --- слежение --------------------------------------------------------------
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
        # Финальный снимок прямо перед остановкой — по нему и считается рост.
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

# --- CSV и статус шима -----------------------------------------------------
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
            $statusNote = ' (файл не обновлялся в этом прогоне)'
        }
    } catch {
        $statusNote = ' (не удалось прочитать)'
    }
}

# Рост считаем после прогрева: первая инициализация Cycles/HIP добавляет
# сотни МБ разово и без прогрева выдала бы «утечку» на ровном месте.
$basis = $rows
$basisLabel = 'весь прогон'
if ($rows.Count -ge 2 -and $WarmupMinutes -gt 0) {
    $warmupSeconds = $WarmupMinutes * 60.0
    $after = @($rows | Where-Object { [double]$_.elapsed_s -ge $warmupSeconds })
    if ($after.Count -ge 2) {
        $basis = $after
        $basisLabel = ("после прогрева {0} мин" -f $WarmupMinutes)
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

# Байт на пропуск: делим рост в окне на число пропусков за это же окно.
# В статусе счётчик за весь процесс, поэтому оцениваем пропуски в окне
# пропорционально времени (поток release() примерно постоянный).
$bytesPerSkip = $null
if ($null -ne $skipped -and $skipped -gt 0 -and $basis.Count -ge 2 -and $rows.Count -ge 2) {
    $windowSeconds = [double]$basis[$basis.Count - 1].elapsed_s - [double]$basis[0].elapsed_s
    $totalSeconds = [double]$rows[$rows.Count - 1].elapsed_s
    if ($windowSeconds -gt 0 -and $totalSeconds -gt 0) {
        $skipsInWindow = [double]$skipped * ($windowSeconds / $totalSeconds)
        if ($skipsInWindow -gt 0) { $bytesPerSkip = $deltaPrivate / $skipsInWindow }
    }
}

# --- итог ------------------------------------------------------------------
Write-Host ''
Write-Host '[CyclesRX] итог:'
Write-Host ("  длительность: {0} мин, сэмплов памяти: {1}" -f (Format-Num $sw.Elapsed.TotalMinutes 'F2'), $rows.Count)
if ($null -ne $mbPerHour) {
    Write-Host ("  рост PrivateBytes: {0} МБ/ч (всего {1} МБ, {2})" -f (Format-Num $mbPerHour 'F2'), (Format-Num ($deltaPrivate / 1MB) 'F2'), $basisLabel)
    Write-Host ("  рост WorkingSet:  {0} МБ/ч" -f (Format-Num $wsPerHour 'F2'))
} else {
    Write-Host '  рост: недостаточно данных (нужно >= 2 сэмплов)'
}

$instText = 'installed=?'
if ($null -ne $installed) { $instText = "installed=$installed" }
if ($null -ne $skipped) {
    Write-Host ("  пропусков release(): {0} ({1}){2}" -f $skipped, $instText, $statusNote)
    if ($null -ne $bytesPerSkip) {
        Write-Host ("  байт на пропуск: {0}" -f (Format-Num $bytesPerSkip 'F0'))
    } else {
        Write-Host '  байт на пропуск: н/д (пропусков нет)'
    }
} else {
    Write-Host ("  пропусков release(): н/д (нет файла {0} или ключа skipped){1}" -f $StatusFile, $statusNote)
}

# --- код возврата ----------------------------------------------------------
# 0 — прогон и замер состоялись; 1 — Blender упал сам; 2 — нет данных хука.
$rc = 0
if (-not $killed -and $null -ne $exitCode -and $exitCode -ne 0) {
    Write-Host ("[CyclesRX] Blender завершился с кодом {0} (см. {1})" -f $exitCode, $errPath)
    $rc = 1
}
if ($null -eq $skipped -and $rc -eq 0) { $rc = 2 }
exit $rc
