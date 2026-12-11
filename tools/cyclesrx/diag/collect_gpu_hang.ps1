#Requires -Version 5.1
<#
.SYNOPSIS
    CyclesRX: сбор диагностики подвисаний и сбросов GPU (TDR) в один ZIP.

.DESCRIPTION
    Собирает в каталог и упаковывает в ZIP:
      * события журнала System за последние 48 часов (Display, amdkmdap,
        WHEA-Logger, Kernel-Power, BugCheck; ID 4101, 141, 117, 1001);
      * сведения о видеокартах (Win32_VideoController) и отчёт dxdiag;
      * ветку реестра GraphicsDrivers (TdrLevel, TdrDelay, TdrDdiDelay,
        TdrLimitCount, TdrLimitTime);
      * список C:\Windows\LiveKernelReports\* и сведения о C:\Windows\MEMORY.DMP;
      * логи шима CyclesRX из %TEMP% (cyclesrx-hip.log, cyclesrx-hook.status
        и остатки логов рендера), если они есть;
      * файл .blend, если он задан через -Blend и меньше 50 МБ (иначе в info.txt
        записывается только путь и размер);
      * info.txt со сводкой: дата, ОС, видеокарта, драйвер, версия Blender, TDR.

    Скрипт ничего не устанавливает и не меняет в системе: только чтение
    журналов, реестра и файлов. Отсутствие любого источника не прерывает сбор —
    ошибка попадает в info.txt. Для полного доступа к журналу System и дампам
    нужны права администратора (скрипт сам их не запрашивает).

.PARAMETER OutDir
    Каталог для сбора. По умолчанию: %TEMP%\cyclesrx-diag-<метка времени>.
    Итоговый архив: <OutDir>.zip.

.PARAMETER Blend
    Путь к файлу сцены .blend (необязательно). Если файл существует и меньше
    50 МБ, он прикладывается к архиву в подкаталог scene\.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File collect_gpu_hang.ps1

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File collect_gpu_hang.ps1 `
        -Blend "D:\scenes\test.blend"
#>

[CmdletBinding()]
param(
    [string]$OutDir,
    [string]$Blend
)

$ErrorActionPreference = 'Stop'

# Консоль в UTF-8: иначе русский текст при cp866 нечитаем.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

# ---------------------------------------------------------------- помощники

function Add-Note {
    param([string]$Text)
    $script:Notes.Add($Text)
    Write-Host ('[diag] ' + $Text)
}

# Пишем текст в UTF-8 с BOM: так его читают «Блокнот», Excel и PowerShell 5.1.
function Write-Utf8Text {
    param([string]$Path, [string[]]$Lines)
    $enc = New-Object System.Text.UTF8Encoding($true)
    [System.IO.File]::WriteAllLines($Path, $Lines, $enc)
}

# Копирование с повтором: лог шима может быть открыт пишущим процессом.
function Copy-IfExists {
    param([string]$Path, [string]$DestDir)
    $leaf = Split-Path -Leaf $Path
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        $script:copyStatus[$leaf] = 'отсутствует'
        return
    }
    $lastErr = $null
    for ($i = 1; $i -le 3; $i++) {
        try {
            Copy-Item -LiteralPath $Path -Destination (Join-Path $DestDir $leaf) -Force -ErrorAction Stop
            $fi = Get-Item -LiteralPath $Path -ErrorAction Stop
            $script:copyStatus[$leaf] = ('скопирован ({0:N0} байт, изменён {1})' -f `
                $fi.Length, $fi.LastWriteTime.ToString('yyyy-MM-dd HH:mm'))
            return
        } catch {
            $lastErr = $_
            Start-Sleep -Milliseconds 300
        }
    }
    $script:copyStatus[$leaf] = 'ошибка копирования: ' + $lastErr.Exception.Message
    Add-Note ('копирование {0}: {1}' -f $leaf, $lastErr.Exception.Message)
}

# Ищем blender.exe там, где его обычно ставит установщик, Steam или сам Blender.
function Find-BlenderExe {
    $found = New-Object System.Collections.ArrayList
    $patterns = @(
        "$env:ProgramFiles\Blender Foundation\Blender*\blender.exe",
        "${env:ProgramFiles(x86)}\Blender Foundation\Blender*\blender.exe",
        "$env:LOCALAPPDATA\Programs\Blender*\blender.exe",
        "${env:ProgramFiles(x86)}\Steam\steamapps\common\Blender\blender.exe",
        "$env:ProgramFiles\Steam\steamapps\common\Blender\blender.exe",
        "$env:LOCALAPPDATA\Microsoft\WindowsApps\blender.exe"
    )
    foreach ($pat in $patterns) {
        try {
            foreach ($f in @(Get-ChildItem -Path $pat -File -ErrorAction SilentlyContinue)) {
                [void]$found.Add($f.FullName)
            }
        } catch { }
    }
    # Установки, прописанные самим Blender в реестре.
    foreach ($root in @('HKLM:\SOFTWARE\BlenderFoundation\Blender', 'HKCU:\SOFTWARE\BlenderFoundation\Blender')) {
        try {
            foreach ($verKey in @(Get-ChildItem -Path $root -ErrorAction Stop)) {
                $inst = $null
                try { $inst = (Get-ItemProperty -Path $verKey.PSPath -ErrorAction Stop).Install_Dir } catch { }
                if ($inst) {
                    $exe = Join-Path $inst 'blender.exe'
                    if (Test-Path -LiteralPath $exe -PathType Leaf) { [void]$found.Add($exe) }
                }
            }
        } catch { }
    }
    # Blender, доступный через PATH.
    try {
        $cmd = Get-Command blender.exe -ErrorAction SilentlyContinue
        if ($cmd) { [void]$found.Add($cmd.Source) }
    } catch { }
    # Схлопываем одинаковые пути в разном регистре (Steam отдаёт lower-case).
    $seen = @{}
    foreach ($p in $found) {
        $key = $p.ToLowerInvariant()
        if (-not $seen.ContainsKey($key)) { $seen[$key] = $p }
    }
    foreach ($p in $seen.Values) { return $p }
    return $null
}

# ------------------------------------------------------- каталог и параметры

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$tempRoot = $env:TEMP
if (-not $tempRoot) { $tempRoot = [System.IO.Path]::GetTempPath() }
if (-not $OutDir) {
    $OutDir = Join-Path $tempRoot ('cyclesrx-diag-' + $stamp)
}
try {
    $OutDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
} catch {
    Write-Host ('[diag] некорректный путь OutDir: ' + $_.Exception.Message)
    exit 2
}
$OutDir = $OutDir.TrimEnd([char[]]@('\', '/'))
$zipPath = $OutDir + '.zip'

try {
    if (-not (Test-Path -LiteralPath $OutDir)) {
        New-Item -ItemType Directory -Path $OutDir -Force -ErrorAction Stop | Out-Null
    }
} catch {
    Write-Host ('[diag] не удалось создать каталог {0}: {1}' -f $OutDir, $_.Exception.Message)
    exit 2
}
Write-Host ('[diag] каталог сбора: ' + $OutDir)

$script:Notes = New-Object System.Collections.Generic.List[string]
$script:copyStatus = [ordered]@{}
$since = (Get-Date).AddHours(-48)

# ---------------------------------------------------- ОС, GPU, Blender, права

$os = $null
$osText = 'не удалось получить'
try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    $osText = ('{0} {1} (сборка {2}, {3})' -f $os.Caption, $os.Version, $os.BuildNumber, $os.OSArchitecture)
} catch {
    Add-Note ('Win32_OperatingSystem: ' + $_.Exception.Message)
}

$isAdmin = $false
try {
    $wp = New-Object Security.Principal.WindowsPrincipal -ArgumentList ([Security.Principal.WindowsIdentity]::GetCurrent())
    $isAdmin = $wp.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch { }

$gpus = @()
$primary = $null
try {
    $gpus = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop)
    $rows = @()
    foreach ($g in $gpus) {
        $dd = ''
        try {
            if ($g.DriverDate) {
                if ($g.DriverDate -is [datetime]) { $dd = $g.DriverDate.ToString('yyyy-MM-dd') }
                else { $dd = ([datetime]$g.DriverDate).ToString('yyyy-MM-dd') }
            }
        } catch { $dd = [string]$g.DriverDate }
        $rows += [pscustomobject]@{
            Name          = $g.Name
            DriverVersion = $g.DriverVersion
            DriverDate    = $dd
            AdapterRAM    = $g.AdapterRAM
            PNPDeviceID   = $g.PNPDeviceID
            Status        = $g.Status
        }
    }
    if ($rows.Count -gt 0) {
        $rows | Export-Csv -Path (Join-Path $OutDir 'video_controllers.csv') -NoTypeInformation -Encoding UTF8
    } else {
        Write-Utf8Text (Join-Path $OutDir 'video_controllers.csv') `
            @('Name,DriverVersion,DriverDate,AdapterRAM,PNPDeviceID,Status')
    }
} catch {
    Add-Note ('Win32_VideoController: ' + $_.Exception.Message)
    try {
        Write-Utf8Text (Join-Path $OutDir 'video_controllers.csv') `
            @('Name,DriverVersion,DriverDate,AdapterRAM,PNPDeviceID,Status')
    } catch { }
}
if ($gpus.Count -gt 0) {
    $primary = $gpus | Where-Object { $_.Name -match 'AMD|Radeon' } | Select-Object -First 1
    if (-not $primary) { $primary = $gpus[0] }
}

$blenderExe = $null
$blenderVer = 'не найден'
try {
    $blenderExe = Find-BlenderExe
    if ($blenderExe) {
        $vi = (Get-Item -LiteralPath $blenderExe -ErrorAction Stop).VersionInfo
        $blenderVer = $vi.FileVersion
        if (-not $blenderVer) { $blenderVer = $vi.ProductVersion }
        if (-not $blenderVer) {
            $dir = Split-Path -Parent $blenderExe
            if ((Split-Path -Leaf $dir) -match '(\d+\.\d+(?:\.\d+)?)') { $blenderVer = $Matches[1] }
        }
        if (-not $blenderVer) { $blenderVer = 'версия неизвестна' }
    }
} catch {
    Add-Note ('поиск Blender: ' + $_.Exception.Message)
}

# ------------------------------------------------------------------ dxdiag

$dxPath = Join-Path $OutDir 'dxdiag.txt'
try {
    $dxExe = Join-Path $env:WINDIR 'System32\dxdiag.exe'
    if (-not (Test-Path -LiteralPath $dxExe -PathType Leaf)) { throw ('не найден ' + $dxExe) }
    if (Test-Path -LiteralPath $dxPath) { Remove-Item -LiteralPath $dxPath -Force -ErrorAction SilentlyContinue }
    $dxArgs = '/t "' + $dxPath + '"'
    $dxProc = Start-Process -FilePath $dxExe -ArgumentList $dxArgs -PassThru -WindowStyle Hidden
    # dxdiag иногда зависает (например, если уже запущен другой экземпляр).
    if (-not $dxProc.WaitForExit(90000)) {
        try { $dxProc.Kill() } catch { }
        Add-Note 'dxdiag: превышен таймаут 90 с, процесс остановлен'
    } else {
        Start-Sleep -Milliseconds 500
        if (-not (Test-Path -LiteralPath $dxPath)) {
            Add-Note 'dxdiag: файл отчёта не создан'
        }
    }
} catch {
    Add-Note ('dxdiag: ' + $_.Exception.Message)
}

# --------------------------------------------------------------------- TDR

$tdrKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers'
$tdrNames = @('TdrLevel', 'TdrDelay', 'TdrDdiDelay', 'TdrLimitCount', 'TdrLimitTime')
$tdrValues = [ordered]@{}
$tdrError = $null
foreach ($n in $tdrNames) { $tdrValues[$n] = $null }
try {
    $props = Get-ItemProperty -Path $tdrKey -ErrorAction Stop
    foreach ($n in $tdrNames) {
        $prop = $props.PSObject.Properties[$n]
        if ($prop -and $null -ne $prop.Value) { $tdrValues[$n] = [string]$prop.Value }
    }
} catch {
    $tdrError = $_.Exception.Message
    Add-Note ('реестр TDR: ' + $tdrError)
}
try {
    $tdrLines = New-Object System.Collections.Generic.List[string]
    $tdrLines.Add('Ключ реестра: ' + $tdrKey)
    $tdrLines.Add('')
    foreach ($n in $tdrNames) {
        if ($null -ne $tdrValues[$n]) {
            $tdrLines.Add(('{0,-14} = {1}' -f $n, $tdrValues[$n]))
        } else {
            $tdrLines.Add(('{0,-14} = (не задано — действует умолчание Windows/драйвера)' -f $n))
        }
    }
    $tdrLines.Add('')
    $tdrLines.Add('Значения выше прочитаны только на чтение; скрипт их не меняет.')
    if ($tdrError) { $tdrLines.Add('ОШИБКА чтения ключа: ' + $tdrError) }
    Write-Utf8Text (Join-Path $OutDir 'tdr.txt') $tdrLines.ToArray()
} catch {
    Add-Note ('запись tdr.txt: ' + $_.Exception.Message)
}

# ---------------------------------------------------- дампы LiveKernelReports

$lkCount = 0
$memText = 'нет'
try {
    $dumpLines = New-Object System.Collections.Generic.List[string]
    $lkRoot = Join-Path $env:WINDIR 'LiveKernelReports'
    $dumpLines.Add('Список C:\Windows\LiveKernelReports\* (рекурсивно):')
    $dumpLines.Add('')
    if (Test-Path -LiteralPath $lkRoot) {
        try {
            $lkFiles = @(Get-ChildItem -LiteralPath $lkRoot -Recurse -File -Force -ErrorAction Stop |
                Sort-Object LastWriteTime -Descending)
            $lkCount = $lkFiles.Count
            $lkBytes = 0
            foreach ($f in $lkFiles) { $lkBytes += $f.Length }
            $dumpLines.Add(('Файлов: {0}, суммарно {1:N1} МиБ' -f $lkCount, ($lkBytes / 1MB)))
            $dumpLines.Add('')
            foreach ($f in $lkFiles) {
                $dumpLines.Add(('{0}  {1,10:N1} МиБ  {2}' -f `
                    $f.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'), ($f.Length / 1MB), $f.FullName))
            }
        } catch {
            $dumpLines.Add('не удалось прочитать каталог: ' + $_.Exception.Message)
            Add-Note ('LiveKernelReports: ' + $_.Exception.Message)
        }
    } else {
        $dumpLines.Add('каталог отсутствует: ' + $lkRoot)
    }
    $dumpLines.Add('')
    $dumpLines.Add('MEMORY.DMP:')
    $memPath = Join-Path $env:WINDIR 'MEMORY.DMP'
    try {
        if (Test-Path -LiteralPath $memPath) {
            $memItem = Get-Item -LiteralPath $memPath -Force -ErrorAction Stop
            $memText = ('{0:N1} МиБ, изменён {1}' -f ($memItem.Length / 1MB), $memItem.LastWriteTime.ToString('yyyy-MM-dd HH:mm'))
            $dumpLines.Add(('  {0}  {1:N1} МиБ  {2}' -f $memItem.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'), ($memItem.Length / 1MB), $memItem.FullName))
        } else {
            $dumpLines.Add('  отсутствует: ' + $memPath)
        }
    } catch {
        $memText = 'ошибка: ' + $_.Exception.Message
        $dumpLines.Add('  ошибка чтения: ' + $_.Exception.Message)
        Add-Note ('MEMORY.DMP: ' + $_.Exception.Message)
    }
    $dumpLines.Add('')
    $dumpLines.Add('Сами дампы в архив не копируются: они могут занимать гигабайты.')
    Write-Utf8Text (Join-Path $OutDir 'dumps.txt') $dumpLines.ToArray()
} catch {
    Add-Note ('список дампов: ' + $_.Exception.Message)
}

# ----------------------------------------------------- события System за 48 ч

$events = @()
$eventsError = $null
try {
    try {
        $allEvents = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $since } -ErrorAction Stop)
    } catch {
        # Пустой журнал — это не ошибка: Get-WinEvent бросает NoMatchingEventsFound.
        if ($_.FullyQualifiedErrorId -match 'NoMatchingEventsFound' -or
            $_.Exception.Message -match 'No events were found') {
            $allEvents = @()
        } else {
            throw
        }
    }
    $targetIds = @(4101, 141, 117, 1001)
    $providerPatterns = @(
        'Display',
        'Microsoft-Windows-Display',
        'amdkmdap',
        'WHEA-Logger',
        'Microsoft-Windows-WHEA*',
        'Kernel-Power',
        'Microsoft-Windows-Kernel-Power',
        'BugCheck',
        'Microsoft-Windows-WER-SystemErrorReporting'
    )
    $events = @($allEvents | Where-Object {
        $ev = $_
        if ($targetIds -contains [int]$ev.Id) { return $true }
        if ($ev.ProviderName) {
            foreach ($pat in $providerPatterns) {
                if ($ev.ProviderName -like $pat) { return $true }
            }
        }
        return $false
    })
    if ($events.Count -gt 0) {
        $eventRows = @()
        foreach ($ev in ($events | Sort-Object TimeCreated -Descending)) {
            $data = ''
            try {
                $parts = @()
                foreach ($p in $ev.Properties) {
                    if ($null -eq $p.Value) { continue }
                    $v = $p.Value
                    if ($v -is [System.Array]) {
                        $parts += (($v | ForEach-Object { [string]$_ }) -join ',')
                    } else {
                        $parts += [string]$v
                    }
                }
                $data = ($parts -join ' | ')
            } catch { }
            $eventRows += [pscustomobject]@{
                TimeCreated  = $ev.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
                Id           = $ev.Id
                ProviderName = $ev.ProviderName
                Level        = $ev.LevelDisplayName
                RecordId     = $ev.RecordId
                Data         = $data
                Message      = $ev.Message
            }
        }
        $eventRows | Export-Csv -Path (Join-Path $OutDir 'system_events.csv') -NoTypeInformation -Encoding UTF8
    } else {
        Write-Utf8Text (Join-Path $OutDir 'system_events.csv') `
            @('TimeCreated,Id,ProviderName,Level,RecordId,Data,Message')
    }
} catch {
    $eventsError = $_.Exception.Message
    Add-Note ('журнал System: ' + $eventsError)
    try {
        Write-Utf8Text (Join-Path $OutDir 'system_events.csv') `
            @('TimeCreated,Id,ProviderName,Level,RecordId,Data,Message')
    } catch { }
}

# ------------------------------------------------------- логи шима CyclesRX

$tempDir = $tempRoot
$logCandidates = @(
    (Join-Path $tempDir 'cyclesrx-hip.log'),
    (Join-Path $tempDir 'cyclesrx-hook.status'),
    (Join-Path $tempDir 'cyclesrx_render.log'),
    (Join-Path $tempDir 'cyclesrx_render.log.err'),
    (Join-Path $tempDir 'blender.crash.txt')
)
foreach ($p in $logCandidates) {
    try { Copy-IfExists -Path $p -DestDir $OutDir } catch { Add-Note ('копирование ' + $p + ': ' + $_.Exception.Message) }
}

$hookStatusText = ''
try {
    $hsPath = Join-Path $tempDir 'cyclesrx-hook.status'
    if (Test-Path -LiteralPath $hsPath -PathType Leaf) {
        $hookStatusText = [string](Get-Content -LiteralPath $hsPath -TotalCount 1 -ErrorAction Stop)
    }
} catch { }

# ------------------------------------------------------------- файл сцены

$blendInfo = 'не задан (параметр -Blend не передан)'
if ($Blend) {
    try {
        $blendPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Blend)
        if (-not (Test-Path -LiteralPath $blendPath -PathType Leaf)) {
            $blendInfo = 'не найден: ' + $blendPath
            Add-Note ('файл сцены не найден: ' + $blendPath)
        } else {
            $bfi = Get-Item -LiteralPath $blendPath -Force -ErrorAction Stop
            $sizeMb = $bfi.Length / 1MB
            if ($bfi.Length -lt 50MB) {
                $sceneDir = Join-Path $OutDir 'scene'
                if (-not (Test-Path -LiteralPath $sceneDir)) {
                    New-Item -ItemType Directory -Path $sceneDir -Force -ErrorAction Stop | Out-Null
                }
                Copy-Item -LiteralPath $blendPath -Destination (Join-Path $sceneDir $bfi.Name) -Force -ErrorAction Stop
                $blendInfo = ('приложен: scene\{0} ({1:N1} МиБ); исходный путь: {2}' -f $bfi.Name, $sizeMb, $blendPath)
            } else {
                $blendInfo = ('не приложен: {0:N1} МиБ >= 50 МБ; путь: {1}' -f $sizeMb, $blendPath)
            }
        }
    } catch {
        $blendInfo = 'ошибка обработки: ' + $_.Exception.Message
        Add-Note ('файл сцены: ' + $_.Exception.Message)
    }
}

# ---------------------------------------------------------------- info.txt

try {
    $now = Get-Date
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add('CyclesRX — диагностика подвисаний GPU (TDR)')
    $lines.Add(('=' * 64))
    $lines.Add(('Собрано          : ' + $now.ToString('yyyy-MM-dd HH:mm:ss zzz')))
    $lines.Add(('Компьютер        : {0} (пользователь {1})' -f $env:COMPUTERNAME, $env:USERNAME))
    $lines.Add(('PowerShell       : ' + $PSVersionTable.PSVersion.ToString()))
    $lines.Add(('Права            : ' + $(if ($isAdmin) { 'администратор' } else { 'обычный пользователь (часть источников может быть недоступна)' })))
    $lines.Add(('ОС               : ' + $osText))
    $lines.Add('')
    $lines.Add('Видеокарта:')
    if ($primary) {
        $lines.Add(('  Имя            : ' + $primary.Name))
        $lines.Add(('  Драйвер        : ' + [string]$primary.DriverVersion))
        $driverDate = ''
        try {
            if ($primary.DriverDate) {
                if ($primary.DriverDate -is [datetime]) { $driverDate = $primary.DriverDate.ToString('yyyy-MM-dd') }
                else { $driverDate = ([datetime]$primary.DriverDate).ToString('yyyy-MM-dd') }
            }
        } catch { $driverDate = [string]$primary.DriverDate }
        $lines.Add(('  Дата драйвера  : ' + $driverDate))
        $ram = $primary.AdapterRAM
        if ($ram) {
            $lines.Add(('  AdapterRAM     : {0:N0} байт ({1:N2} ГиБ; поле WMI может упираться в 4 ГиБ)' -f `
                [double]$ram, ([double]$ram / 1GB)))
        } else {
            $lines.Add('  AdapterRAM     : не сообщается')
        }
        if ($gpus.Count -gt 1) { $lines.Add(('  Адаптеров всего: ' + $gpus.Count + ' (все — в video_controllers.csv)')) }
    } else {
        $lines.Add('  не удалось получить список адаптеров')
    }
    $lines.Add('')
    if ($blenderExe) {
        $lines.Add(('Blender          : {0} — {1}' -f $blenderVer, $blenderExe))
    } else {
        $lines.Add('Blender          : не найден (искали Program Files, LocalAppData, Steam, реестр, PATH)')
    }
    $lines.Add(('Файл сцены       : ' + $blendInfo))
    $lines.Add('')
    $lines.Add('TDR (реестр):')
    foreach ($n in $tdrNames) {
        $valText = '(не задано)'
        if ($null -ne $tdrValues[$n]) { $valText = $tdrValues[$n] }
        $lines.Add(('  {0,-14} = {1}' -f $n, $valText))
    }
    if ($tdrError) { $lines.Add('  ошибка чтения ключа: ' + $tdrError) }
    $lines.Add('')
    if ($eventsError) {
        $lines.Add('События System   : ошибка чтения журнала — ' + $eventsError)
    } else {
        $ev4101 = @($events | Where-Object { [int]$_.Id -eq 4101 }).Count
        $ev141 = @($events | Where-Object { [int]$_.Id -eq 141 }).Count
        $ev117 = @($events | Where-Object { [int]$_.Id -eq 117 }).Count
        $ev1001 = @($events | Where-Object { [int]$_.Id -eq 1001 }).Count
        $evOther = $events.Count - ($ev4101 + $ev141 + $ev117 + $ev1001)
        $lines.Add(('События System   : {0} за 48 ч (по ID: 4101={1}, 141={2}, 117={3}, 1001={4}; прочие события выбранных провайдеров: {5})' -f `
            $events.Count, $ev4101, $ev141, $ev117, $ev1001, $evOther))
    }
    $lines.Add(('LiveKernelReports: файлов ' + $lkCount))
    $lines.Add(('MEMORY.DMP       : ' + $memText))
    $lines.Add('')
    $lines.Add('Логи CyclesRX в %TEMP%:')
    foreach ($k in $script:copyStatus.Keys) {
        $lines.Add(('  {0}: {1}' -f $k, $script:copyStatus[$k]))
    }
    if ($hookStatusText) { $lines.Add(('  hook.status: ' + $hookStatusText)) }
    $lines.Add('')
    if ($script:Notes.Count -gt 0) {
        $lines.Add('Проблемы и предупреждения при сборе:')
        foreach ($n in $script:Notes) { $lines.Add('  - ' + $n) }
    } else {
        $lines.Add('Все источники прочитаны без ошибок.')
    }
    $lines.Add('')
    $lines.Add('Содержимое каталога сбора:')
    try {
        $collected = @(Get-ChildItem -LiteralPath $OutDir -Recurse -File -Force -ErrorAction Stop | Sort-Object FullName)
        foreach ($f in $collected) {
            $rel = $f.FullName
            if ($rel.StartsWith($OutDir, [System.StringComparison]::OrdinalIgnoreCase)) {
                $rel = $rel.Substring($OutDir.Length).TrimStart([char[]]@('\', '/'))
            }
            $lines.Add(('  {0}  ({1:N0} байт)' -f $rel, $f.Length))
        }
    } catch { }
    Write-Utf8Text (Join-Path $OutDir 'info.txt') $lines.ToArray()
} catch {
    Add-Note ('info.txt: ' + $_.Exception.Message)
    try {
        Write-Utf8Text (Join-Path $OutDir 'info.txt') @('Не удалось построить сводку: ' + $_.Exception.Message)
    } catch { }
}

# -------------------------------------------------------------------- ZIP

$zipOk = $false
try {
    Compress-Archive -Path (Join-Path $OutDir '*') -DestinationPath $zipPath `
        -CompressionLevel Optimal -Force -ErrorAction Stop
    $zipOk = Test-Path -LiteralPath $zipPath -PathType Leaf
} catch {
    Add-Note ('упаковка ZIP: ' + $_.Exception.Message)
    try {
        Add-Content -LiteralPath (Join-Path $OutDir 'info.txt') -Encoding UTF8 `
            -Value ('ОШИБКА упаковки ZIP: ' + $_.Exception.Message)
    } catch { }
}

Write-Host ''
if ($zipOk) {
    Write-Host ('[diag] готово. Архив: ' + $zipPath)
    Write-Host ('[diag] каталог сбора: ' + $OutDir)
    exit 0
} else {
    Write-Host ('[diag] ZIP не создан. Данные остались в каталоге: ' + $OutDir)
    exit 1
}
