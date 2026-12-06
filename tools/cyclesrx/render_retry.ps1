# CyclesRX: рендер файла .blend с повторами (обход падений драйверного HIP 5.7).
#
# Драйверный HIP на gfx803 падает примерно в половине запусков процесса
# (гонка в completion-пути amdhip64.dll). Падение всегда раннее, поэтому
# повтор процесса даёт практически гарантированный результат.
#
#   Render-Retry.cmd scene.blend out.png 3 12
#     scene.blend  — файл сцены
#     out.png      — куда писать (последний кадр/сиквенс)
#     attempts     — сколько попыток (по умолчанию 6)
#     frame        — номер кадра (по умолчанию берётся из файла)
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Blend,
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$Attempts = 6,
    [int]$Frame = 0,
    [string]$BlenderExe,
    [int]$Samples = 0
)

$ErrorActionPreference = 'Stop'

# UTF-8 в консоли: иначе русский текст при cp866 нечитаем.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $BlenderExe) {
    $BlenderExe = Join-Path $env:ProgramFiles 'Blender Foundation\Blender\blender.exe'
    if (-not (Test-Path $BlenderExe)) {
        $exe = Get-Command blender.exe -ErrorAction SilentlyContinue
        if ($exe) { $BlenderExe = $exe.Source }
    }
}
if (-not (Test-Path $BlenderExe)) {
    $steam = Join-Path ${env:ProgramFiles(x86)} 'Steam\steamapps\common\Blender\blender.exe'
    if (Test-Path $steam) { $BlenderExe = $steam }
}
if (-not (Test-Path $BlenderExe)) { Write-Host '[CyclesRX] не найден blender.exe'; exit 2 }
if (-not (Test-Path $Blend)) { Write-Host "[CyclesRX] нет файла сцены: $Blend"; exit 2 }

$Out = [System.IO.Path]::GetFullPath($Out)
$Blend = [System.IO.Path]::GetFullPath($Blend)
$outDir = Split-Path -Parent $Out
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }

for ($i = 1; $i -le $Attempts; $i++) {
    if (Test-Path $Out) { Remove-Item $Out -Force }
    $template = Join-Path $outDir (([System.IO.Path]::GetFileNameWithoutExtension($Out)) + '_####')
    $argList = @('-b', $Blend, '-o', $template, '-F', 'PNG')

    # Переводим сцену на Cycles + GPU (если пользователь не попросил иное через env).
    $forceGpu = Join-Path $ScriptDir 'force_gpu.py'
    if (Test-Path $forceGpu) {
        $argList += @('--python', $forceGpu)
    }
    if ($Samples -gt 0) { $env:CYCLESRX_RENDER_SAMPLES = "$Samples" }
    if ($Frame -gt 0) { $argList += @('-f', $Frame) } else { $argList += @('-f', '1') }

    Write-Host ("[CyclesRX] попытка {0}/{1}: {2}" -f $i, $Attempts, $Blend)
    $log = Join-Path $env:TEMP 'cyclesrx_render.log'
    $p = Start-Process -FilePath $BlenderExe -ArgumentList $argList -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $text = ''
    if (Test-Path $log) { $text += (Get-Content -Raw $log) }
    if (Test-Path "$log.err") { $text += (Get-Content -Raw "$log.err") }

    $produced = Get-ChildItem -Path $outDir -Filter ((Split-Path -Leaf $Out) -replace '\.\w+$', '*') -ErrorAction SilentlyContinue
    if ($produced -and $produced.Count -gt 0) {
        Write-Host ("[CyclesRX] готово: {0}" -f ($produced | Select-Object -Last 1).FullName)
        exit 0
    }
    if ($text -match 'EXCEPTION_ACCESS_VIOLATION') {
        Write-Host '[CyclesRX] драйвер HIP упал (известная гонка на gfx803), повторяю...'
    } else {
        Write-Host '[CyclesRX] рендер не дал файла, подробности в логе:'
        Get-Content -Path $log -Tail 12 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" }
    }
}

Write-Host '[CyclesRX] все попытки исчерпаны.'
exit 1
