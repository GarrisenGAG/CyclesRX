# CyclesRX — установка поддержки Cycles на старых Radeon (gfx803 / Polaris) в Blender.
#
# Что делает:
#   1. находит установленный Blender (или берёт указанный путь);
#   2. проверяет, что это сборка с исходниками ядра Cycles (Blender 4.2+ / 5.x);
#   3. кладёт рядом с blender.exe шим amdhip64_6.dll (переходник HIP 6 → драйверный HIP 5.7);
#   4. кладёт предкомпилированное ядро kernel_gfx803.fatbin.zst в lib Cycles;
#   5. проверяет результат пробным рендером на GPU;
#   6. умеет полностью откатиться (-Revert) — исходные файлы Blender не меняются.
#
# Ничего в самой установке Blender не правится: только добавляются два файла,
# оба под контролем манифеста .cyclesrx\manifest.json.

[CmdletBinding()]
param(
    [string]$Blender,
    [switch]$Revert,
    [switch]$DryRun,
    [switch]$NoVerify,
    [int]$VerifyAttempts = 4,
    [string]$FilesDir,
    [switch]$Elevated,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

# UTF-8 в консоли: иначе русский текст при cp866 нечитаем.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Marker = '.cyclesrx'
$ShimName = 'amdhip64_6.dll'
$KernelName = 'kernel_gfx803.fatbin.zst'

function Write-Info($msg) { Write-Host "[CyclesRX] $msg" }
function Write-Warn2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Yellow }
function Write-Err2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Red }

# ---------------------------------------------------------------- обнаружение

function Get-SteamRoots {
    $roots = @()
    $steamPath = $null
    foreach ($key in @('HKCU:\Software\Valve\Steam', 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam', 'HKLM:\SOFTWARE\Valve\Steam')) {
        try {
            $item = Get-ItemProperty -Path $key -ErrorAction Stop
            if ($item.SteamPath) { $steamPath = $item.SteamPath }
            elseif ($item.InstallPath) { $steamPath = $item.InstallPath }
        } catch { }
        if ($steamPath) { break }
    }
    if ($steamPath) { $roots += $steamPath }
    foreach ($p in @("$env:ProgramFiles\Steam", "$env:ProgramFiles(x86)\Steam")) {
        if (Test-Path $p) { $roots += $p }
    }

    $libraries = @()
    foreach ($root in $roots) {
        if (Test-Path $root) { $libraries += $root }
        $vdf = Join-Path $root 'steamapps\libraryfolders.vdf'
        if (Test-Path $vdf) {
            $text = Get-Content -Raw -Path $vdf
            foreach ($m in [regex]::Matches($text, '"path"\s+"([^"]+)"')) {
                $lib = $m.Groups[1].Value -replace '\\\\', '\'
                if (Test-Path $lib) { $libraries += $lib }
            }
        }
    }
    return ($libraries | Select-Object -Unique)
}

function Test-BlenderExe($path) {
    if (-not $path) { return $null }
    if (Test-Path $path -PathType Leaf) {
        if ((Split-Path -Leaf $path) -ine 'blender.exe') { return $null }
        # канонизируем регистр букв, иначе из Steam VDF приходит весь путь в нижнем регистре
        $parent = Split-Path -Parent $path
        $found = Get-ChildItem -LiteralPath $parent -Filter 'blender.exe' -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($found) { return $found }
        return (Get-Item $path)
    }
    if (Test-Path $path -PathType Container) {
        $candidate = Join-Path $path 'blender.exe'
        if (Test-Path $candidate) { return (Test-BlenderExe $candidate) }
    }
    return $null
}

function Find-BlenderCandidates {
    $found = New-Object System.Collections.ArrayList

    if ($Blender) {
        $item = Test-BlenderExe $Blender
        if ($item) { [void]$found.Add($item.FullName) }
        else { throw "По пути '$Blender' blender.exe не найден." }
        return $found
    }

    foreach ($lib in Get-SteamRoots) {
        $p = Join-Path $lib 'steamapps\common\Blender\blender.exe'
        if (Test-Path $p) { [void]$found.Add($p) }
    }

    $patterns = @(
        "$env:ProgramFiles\Blender Foundation\Blender*\blender.exe",
        "${env:ProgramFiles(x86)}\Blender Foundation\Blender*\blender.exe",
        "$env:LOCALAPPDATA\Programs\Blender*\blender.exe",
        "$env:LOCALAPPDATA\Microsoft\WindowsApps\blender.exe"
    )
    foreach ($pat in $patterns) {
        foreach ($f in Get-ChildItem -Path $pat -ErrorAction SilentlyContinue) { [void]$found.Add($f.FullName) }
    }

    foreach ($regRoot in @('HKLM:\SOFTWARE\BlenderFoundation\Blender', 'HKCU:\SOFTWARE\BlenderFoundation\Blender')) {
        try {
            foreach ($ver in Get-ChildItem -Path $regRoot -ErrorAction Stop) {
                $inst = (Get-ItemProperty -Path $ver.PSPath -ErrorAction SilentlyContinue).Install_Dir
                if ($inst) {
                    $item = Test-BlenderExe $inst
                    if ($item) { [void]$found.Add($item.FullName) }
                }
            }
        } catch { }
    }

    $cmd = Get-Command blender.exe -ErrorAction SilentlyContinue
    if ($cmd) { [void]$found.Add($cmd.Source) }

    # одинаковые пути в разном регистре (Steam VDF отдаёт lower-case) — схлопываем,
    # оставляя вариант с нормальным регистром
    $unique = @{}
    foreach ($p in $found) {
        $key = $p.ToLowerInvariant()
        if (-not $unique.ContainsKey($key)) {
            $unique[$key] = $p
        } elseif ($unique[$key] -ceq $key -and $p -cne $key) {
            $unique[$key] = $p
        }
    }
    return ($unique.Values | Sort-Object)
}

function Get-CyclesLayout($exePath) {
    $root = Split-Path -Parent $exePath
    $versionDirs = Get-ChildItem -Path $root -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^\d+\.\d+$' }
    foreach ($dir in $versionDirs) {
        $cycles = Join-Path $dir.FullName 'scripts\addons_core\cycles'
        $lib = Join-Path $cycles 'lib'
        $src = Join-Path $cycles 'source\kernel\device\hip\kernel.cpp'
        if (Test-Path $lib) {
            return [pscustomobject]@{
                Root     = $root
                Version  = $dir.Name
                Cycles   = $cycles
                Lib      = $lib
                HasSrc   = (Test-Path $src)
                HasHip   = (Test-Path (Join-Path $lib 'kernel_gfx1030.fatbin.zst'))
            }
        }
    }
    return $null
}

function Get-BlenderVersion($exePath) {
    try { return (Get-Item $exePath).VersionInfo.FileVersion } catch { return '?' }
}

# --------------------------------------------------------------- права записи

function Test-Writable($dir) {
    try {
        $probe = Join-Path $dir ('.cyclesrx_probe_' + [guid]::NewGuid().ToString('N'))
        [System.IO.File]::WriteAllText($probe, 'x')
        Remove-Item $probe -Force
        return $true
    } catch { return $false }
}

function Invoke-Elevated {
    $argList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Elevated')
    if ($Blender) { $argList += @('-Blender', "`"$Blender`"") }
    if ($DryRun) { $argList += '-DryRun' }
    if ($NoVerify) { $argList += '-NoVerify' }
    if ($Revert) { $argList += '-Revert' }
    if ($PSBoundParameters.ContainsKey('VerifyAttempts')) { $argList += @('-VerifyAttempts', $VerifyAttempts) }
    if ($FilesDir) { $argList += @('-FilesDir', "`"$FilesDir`"") }
    if ($Force) { $argList += '-Force' }
    Write-Info 'нужны права администратора — запрашиваю повышение...'
    $proc = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -Verb RunAs -Wait -PassThru
    exit $proc.ExitCode
}

# -------------------------------------------------------------------- манифест

function Read-Manifest($root) {
    $path = Join-Path $root "$Marker\manifest.json"
    # манифест пишется UTF-8 без BOM — читаем так же, иначе кириллица в путях портится
    if (Test-Path $path) { return (Get-Content -Raw -Path $path -Encoding UTF8 | ConvertFrom-Json) }
    return $null
}

function Write-Manifest($root, $data) {
    $dir = Join-Path $root $Marker
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    $path = Join-Path $dir 'manifest.json'
    $json = $data | ConvertTo-Json -Depth 6
    # UTF-8 без BOM: манифест читают и PowerShell, и сторонние инструменты
    [System.IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-FileHashSafe($path) {
    if (Test-Path $path) { return (Get-FileHash -Path $path -Algorithm SHA256).Hash }
    return $null
}

# ---------------------------------------------------------------- статус хука
# Шим (hip_shim/shim.c) пишет статус установки хука в %TEMP%\cyclesrx-hook.status:
#   installed=1 offset=0x3A8D60 match=scan skipped=0
#   installed=0 offset=0x0 match=missing skipped=0
# Формат — одна строка key=value; файл перезаписывается при установке хука и
# при пропусках release().

function Get-HookStatusPath {
    return (Join-Path $env:TEMP 'cyclesrx-hook.status')
}

function Read-HookStatus {
    $path = Get-HookStatusPath
    if (-not (Test-Path $path)) { return $null }
    try { $text = Get-Content -Raw -Path $path -ErrorAction Stop } catch { return $null }
    if (-not $text) { return $null }

    $status = [pscustomobject]@{ installed = $null; offset = ''; match = ''; skipped = 0 }
    foreach ($m in [regex]::Matches($text, '([A-Za-z_]+)=(\S+)')) {
        $key = $m.Groups[1].Value
        $val = $m.Groups[2].Value
        switch ($key) {
            'installed' { $n = 0; if ([int]::TryParse($val, [ref]$n)) { $status.installed = $n } }
            'offset'    { $status.offset = $val }
            'match'     { $status.match = $val }
            'skipped'   { $n = 0; if ([int]::TryParse($val, [ref]$n)) { $status.skipped = $n } }
        }
    }
    # без installed строка бесполезна — считаем, что статуса нет
    if ($null -eq $status.installed) { return $null }
    return $status
}

function Set-ManifestHook($root, $hook) {
    $manifest = Read-Manifest $root
    if (-not $manifest) { return }
    if ($manifest.PSObject.Properties.Name -contains 'hook') { $manifest.hook = $hook }
    else { $manifest | Add-Member -NotePropertyName hook -NotePropertyValue $hook }
    Write-Manifest $root $manifest
}

function Get-DriverVersion {
    $dll = Join-Path $env:SystemRoot 'System32\amdhip64.dll'
    try { return (Get-Item -LiteralPath $dll -ErrorAction Stop).VersionInfo.FileVersion } catch { return '?' }
}

function Write-HookWarning($match) {
    if (-not $match) { $match = 'none' }
    $driverVer = Get-DriverVersion
    Write-Err2 ("ВНИМАНИЕ: драйвер AMD не поддерживается обходом падений (match={0})." -f $match)
    Write-Err2 'Рендер установлен, но может падать в ~50 % запусков.'
    Write-Err2 'Варианты: 1) откатить драйвер на 31.0.21925.1001 (amdhip64.dll 10.0.3584.0);'
    Write-Err2 '          2) прислать версию драйвера разработчику.'
    Write-Err2 ("ваша версия драйвера: {0}" -f $driverVer)
}

# ------------------------------------------------------------------ мета ядра
# build_kernel.py кладёт рядом с ядром <out>.meta.json, package.py поставляет
# его как files\kernel_gfx803.meta.json. Версия в нём — FileVersion blender.exe,
# то есть тот же источник, что у Get-BlenderVersion, поэтому строки совпадают.

function Get-VersionParts($text) {
    if (-not $text) { return $null }
    $m = [regex]::Match([string]$text, '(\d+)\.(\d+)(?:\.(\d+))?')
    if (-not $m.Success) { return $null }
    $patch = 0
    if ($m.Groups[3].Success) { $patch = [int]$m.Groups[3].Value }
    return [pscustomobject]@{
        Major = [int]$m.Groups[1].Value
        Minor = [int]$m.Groups[2].Value
        Patch = $patch
    }
}

# true — ставим, false — отказ (major/minor не совпали, а -Force не задан)
function Test-KernelMeta($filesDir, $blenderVer, $exePath) {
    $metaPath = Join-Path $filesDir 'kernel_gfx803.meta.json'
    if (-not (Test-Path $metaPath)) {
        Write-Warn2 'рядом с ядром нет kernel_gfx803.meta.json — версию Blender не проверяю, продолжаю.'
        return $true
    }

    $meta = $null
    try {
        $meta = Get-Content -Raw -Path $metaPath -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Write-Warn2 'не удалось разобрать kernel_gfx803.meta.json — версию Blender не проверяю, продолжаю.'
        return $true
    }

    $kernelVer = ''
    if ($meta -and ($meta.PSObject.Properties.Name -contains 'blender_version')) {
        $kernelVer = [string]$meta.blender_version
    }
    $kernelParts = Get-VersionParts $kernelVer
    $targetParts = Get-VersionParts $blenderVer
    if (-not $kernelParts -or -not $targetParts) {
        Write-Warn2 ("в метаданных ядра версия '{0}', у Blender '{1}' — сравнить не могу, продолжаю." -f $kernelVer, $blenderVer)
        return $true
    }

    if ($kernelParts.Major -ne $targetParts.Major -or $kernelParts.Minor -ne $targetParts.Minor) {
        Write-Err2 ("ядро собрано для {0}, у вас {1}. Комплект ядра привязан к версии Blender: либо дождитесь сборки под {1}, либо пересоберите сами — python tools/cyclesrx/build_kernel.py --blender `"{2}`" (нужен clang 17 + HIP SDK 5.7, ~8 мин, см. docs/06)." -f $kernelVer, $blenderVer, (Split-Path -Parent $exePath))
        if (-not $Force) {
            Write-Err2 'установка отменена; если ядро точно подходит — повторите с -Force.'
            return $false
        }
        Write-Warn2 'версии не совпали, но задан -Force — продолжаю (структуры KernelGlobals могут разойтись).'
        return $true
    }

    if ($kernelParts.Patch -ne $targetParts.Patch) {
        Write-Warn2 ("ядро собрано для {0}, у вас {1} — отличается только patch-уровень, продолжаю (проверит пробный рендер)." -f $kernelVer, $blenderVer)
        return $true
    }

    # Точная привязка: FileVersion у 5.3.0 и 5.3.1 одинаковая («5.3»), а Steam
    # подменяет blender.exe молча. Хеш ловит такую подмену.
    $metaHash = ''
    if ($meta.PSObject.Properties.Name -contains 'blender_exe_sha256') {
        $metaHash = [string]$meta.blender_exe_sha256
    }
    if ($metaHash) {
        try {
            $exeHash = (Get-FileHash -Path $exePath -Algorithm SHA256).Hash.ToLower()
        } catch {
            $exeHash = ''
        }
        if ($exeHash -and ($exeHash -ne $metaHash.ToLower())) {
            Write-Warn2 ("blender.exe изменён после сборки ядра (похоже, Steam обновил Blender): {0}… против {1}… — если рендер даст артефакты, пересоберите ядро." -f $exeHash.Substring(0, 8), $metaHash.Substring(0, 8))
            return $true
        }
    }

    Write-Info ("ядро собрано для этой версии Blender ({0})." -f $kernelVer)
    return $true
}

# ------------------------------------------------------------------ установка

function Resolve-FilesDir {
    if ($FilesDir -and (Test-Path $FilesDir)) { return (Resolve-Path $FilesDir).Path }
    foreach ($cand in @((Join-Path $ScriptDir 'files'), $ScriptDir)) {
        if ((Test-Path (Join-Path $cand $ShimName)) -and (Test-Path (Join-Path $cand $KernelName))) {
            return (Resolve-Path $cand).Path
        }
    }
    return $null
}

function Invoke-Install($exePath) {
    $layout = Get-CyclesLayout $exePath
    if (-not $layout) {
        Write-Err2 "не нашёл каталог циклов рядом с $exePath (ожидался <версия>\scripts\addons_core\cycles\lib)."
        return 2
    }

    $files = Resolve-FilesDir
    if (-not $files) {
        Write-Err2 "рядом с установщиком нет файлов $ShimName и $KernelName (ожидались в .\files\)."
        return 2
    }

    $blenderVer = Get-BlenderVersion $exePath
    Write-Info "Blender:      $exePath"
    Write-Info "версия:       $blenderVer (каталог $($layout.Version))"
    Write-Info "циклы:        $($layout.Cycles)"
    Write-Info "исходники:    $(if ($layout.HasSrc) { 'есть (нужны только для пересборки ядра)' } else { 'нет' })"

    # ядро привязано к версии Blender: чужая major/minor — отказ, patch — предупреждение
    if (-not (Test-KernelMeta $files $blenderVer $exePath)) { return 2 }

    if (-not $layout.HasHip) {
        Write-Warn2 'в lib нет ни одного kernel_gfx*.fatbin.zst — похоже, это не сборка Cycles с HIP; ставим всё равно.'
    }

    $shimDst = Join-Path $layout.Root $ShimName
    $kernelDst = Join-Path $layout.Lib $KernelName

    $plan = @(
        [pscustomobject]@{ Src = (Join-Path $files $ShimName); Dst = $shimDst },
        [pscustomobject]@{ Src = (Join-Path $files $KernelName); Dst = $kernelDst }
    )

    Write-Info 'план установки:'
    foreach ($item in $plan) {
        $state = if (Test-Path $item.Dst) { 'перезапись (старый файл в backup)' } else { 'новый файл' }
        Write-Info ("  {0} -> {1}  [{2}]" -f (Split-Path -Leaf $item.Src), $item.Dst, $state)
    }

    if ($DryRun) {
        Write-Info 'режим -DryRun: ничего не меняю.'
        return 0
    }

    if (-not (Test-Writable $layout.Root) -or -not (Test-Writable $layout.Lib)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'нет прав на запись в каталог Blender. Запустите установщик от имени администратора.'
        return 3
    }

    $manifest = Read-Manifest $layout.Root
    if (-not $manifest) {
        $manifest = [pscustomobject]@{
            created   = (Get-Date).ToString('s')
            installed = ''
            hook      = ''
            blender   = $exePath
            version   = $blenderVer
            backupDir = (Join-Path $Marker 'backup')
            files     = @()
        }
    }
    if (-not ($manifest.PSObject.Properties.Name -contains 'installed')) {
        $manifest | Add-Member -NotePropertyName installed -NotePropertyValue '' -Force
    }

    $backupDir = Join-Path $layout.Root (Join-Path $Marker 'backup')
    if (-not (Test-Path $backupDir)) { New-Item -ItemType Directory -Path $backupDir -Force | Out-Null }

    $entries = New-Object System.Collections.ArrayList
    foreach ($e in $manifest.files) { [void]$entries.Add($e) }

    foreach ($item in $plan) {
        $existed = Test-Path $item.Dst
        $oldHash = Get-FileHashSafe $item.Dst
        $backupPath = $null
        if ($existed) {
            $rel = Split-Path -Leaf $item.Dst
            $backupPath = Join-Path $backupDir ($rel + '.' + ([guid]::NewGuid().ToString('N').Substring(0, 8)) + '.bak')
            Copy-Item -Path $item.Dst -Destination $backupPath -Force
        }
        Copy-Item -Path $item.Src -Destination $item.Dst -Force
        # повторная установка не должна плодить записи об одном и том же файле
        $kept = @($entries | Where-Object { $_.path -ne $item.Dst })
        $entries.Clear()
        foreach ($e in $kept) { [void]$entries.Add($e) }
        [void]$entries.Add([pscustomobject]@{
            path     = $item.Dst
            existed  = $existed
            oldHash  = $oldHash
            newHash  = (Get-FileHashSafe $item.Dst)
            backup   = $backupPath
        })
        Write-Info ("установлено: {0}" -f $item.Dst)
    }

    $manifest.files = $entries.ToArray()
    $manifest.installed = (Get-Date).ToString('s')
    Write-Manifest $layout.Root $manifest

    Write-Info 'готово. Откат: тот же установщик с ключом -Revert.'

    if (-not $NoVerify) {
        return (Invoke-Verify $exePath)
    }
    return 0
}

function Invoke-Verify($exePath) {
    $selftest = Join-Path $ScriptDir 'selftest.py'
    if (-not (Test-Path $selftest)) {
        Write-Warn2 "нет selftest.py рядом с установщиком — пропускаю проверку."
        return 0
    }

    # статус хука от прошлых запусков не должен выдаваться за текущий
    $statusPath = Get-HookStatusPath
    if (Test-Path $statusPath) { Remove-Item -LiteralPath $statusPath -Force -ErrorAction SilentlyContinue }

    $tempOut = Join-Path $env:TEMP 'cyclesrx_verify.png'
    $log = Join-Path $env:TEMP 'cyclesrx_verify.log'
    $ok = 0
    $crash = 0
    $fail = 0
    $failLines = @()

    Write-Info "проверка: пробный рендер на GPU (до $VerifyAttempts попыток; падение драйвера возможно только если хук release() не встал)..."
    for ($i = 1; $i -le $VerifyAttempts; $i++) {
        if (Test-Path $tempOut) { Remove-Item $tempOut -Force }
        $env:CYCLESRX_SELFTEST_OUT = $tempOut
        $env:CYCLESRX_SELFTEST_SAMPLES = '16'
        $p = Start-Process -FilePath $exePath -ArgumentList @('-b', '--factory-startup', '--python', "`"$selftest`"") `
            -NoNewWindow -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
        $text = ''
        if (Test-Path $log) { $text += (Get-Content -Raw -Path $log) }
        if (Test-Path "$log.err") { $text += (Get-Content -Raw -Path "$log.err") }

        if ($text -match 'CYCLESRX_RESULT: OK') {
            $ok++
            $line = ($text -split "`n" | Where-Object { $_ -match 'CYCLESRX_RESULT: OK' } | Select-Object -First 1)
            Write-Info ("  попытка {0}: OK — {1}" -f $i, $line.Trim())
        } elseif ($text -match 'EXCEPTION_ACCESS_VIOLATION') {
            $crash++
            Write-Warn2 ("  попытка {0}: падение драйвера (amdhip64.dll) — известная гонка рантайма HIP 5.7" -f $i)
        } else {
            $fail++
            $failLines += ($text -split "`n" | Where-Object { $_ -match 'CYCLESRX_RESULT|ERROR|Error' } | Select-Object -First 3)
            Write-Warn2 ("  попытка {0}: не удалось" -f $i)
            if (Test-Path $log) { Get-Content -Path $log -Tail 8 | ForEach-Object { Write-Host "      $_" } }
        }
        if ($ok -gt 0) { break }
    }

    Write-Host ''

    # Хук — единственный обход падений драйвера; если он не встал, установка
    # остаётся (файлы валидны), но честно предупреждаем и пишем hook=off.
    $hookStatus = Read-HookStatus
    if ($hookStatus) {
        if ($hookStatus.installed -eq 1) { $hookState = 'on' } else { $hookState = 'off' }
        Set-ManifestHook (Split-Path -Parent $exePath) $hookState
        if ($hookStatus.installed -eq 0) { Write-HookWarning $hookStatus.match }
    }

    if ($ok -gt 0) {
        Write-Info "проверка пройдена: рендер на GPU отработал (успех с попытки $i из $VerifyAttempts)."
        if ($crash -gt 0) {
            Write-Warn2 ("замечено падений драйвера: {0}. Это ограничение драйверного HIP 5.7 на gfx803 — при рендере просто повторите запуск." -f $crash)
        }
        Write-Host ''
        Write-Info 'дальше в Blender: Preferences -> System -> Cycles Render Devices -> HIP,'
        Write-Info 'в Render Properties выставить Device = GPU Compute.'
        return 0
    }

    if ($fail -eq 0 -and $crash -gt 0) {
        Write-Warn2 ("все {0} попыток упали в драйвере HIP (известная гонка на gfx803)." -f $crash)
        Write-Warn2 'файлы при этом установлены — проверьте ещё раз: Install-CyclesRX.cmd -VerifyAttempts 8'
        return 0
    }

    Write-Err2 "проверка не прошла. Диагностика:"
    Write-Err2 "  1) лог шима: $env:TEMP\cyclesrx-hip.log"
    Write-Err2 "  2) лог Blender: $log"
    foreach ($l in $failLines) { Write-Err2 ("  " + $l.Trim()) }
    return 4
}

function Invoke-Revert($exePath) {
    $layout = Get-CyclesLayout $exePath
    if (-not $layout) { Write-Err2 'не нашёл каталог Cycles у этого Blender.'; return 2 }

    $manifest = Read-Manifest $layout.Root
    if (-not $manifest) {
        Write-Info 'манифест не найден — откатывать нечего.'
        return 0
    }

    if (-not (Test-Writable $layout.Root)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'нет прав на запись в каталог Blender.'
        return 3
    }

    foreach ($f in $manifest.files) {
        if (Test-Path $f.path) {
            Remove-Item -Path $f.path -Force
            Write-Info ("удалено: {0}" -f $f.path)
        }
        if ($f.existed -and $f.backup -and (Test-Path $f.backup)) {
            Copy-Item -Path $f.backup -Destination $f.path -Force
            $restored = Get-FileHashSafe $f.path
            if ($f.oldHash -and $restored -ne $f.oldHash) {
                Write-Warn2 ("  внимание: хэш восстановленного файла не совпал: {0}" -f $f.path)
            }
            Write-Info ("восстановлено: {0}" -f $f.path)
        }
    }

    $manifestPath = Join-Path $layout.Root "$Marker\manifest.json"
    $revertedPath = Join-Path $layout.Root "$Marker\manifest.reverted.json"
    Move-Item -Path $manifestPath -Destination $revertedPath -Force -ErrorAction SilentlyContinue

    # Если восстанавливать было нечего (все файлы были новыми) — убираем и следы установки.
    $backupDir = Join-Path $layout.Root (Join-Path $Marker 'backup')
    $hadBackups = (Test-Path $backupDir) -and ((Get-ChildItem -LiteralPath $backupDir -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)
    if (-not $hadBackups) {
        Remove-Item -LiteralPath (Join-Path $layout.Root $Marker) -Recurse -Force -ErrorAction SilentlyContinue
        Write-Info 'следов установки не осталось.'
    }
    Write-Info 'Blender возвращён в исходное состояние (шима и ядра gfx803 больше нет).'
    return 0
}

# ---------------------------------------------------------------------- вход

$candidates = @(Find-BlenderCandidates)
if ($candidates.Count -eq 0) {
    Write-Err2 'Blender не найден автоматически. Укажите путь: Install-CyclesRX.cmd -Blender "C:\Program Files\Blender Foundation\Blender 5.3"'
    exit 2
}

$exe = $candidates[0]
if ($candidates.Count -gt 1 -and -not $Blender) {
    Write-Info 'найдено несколько установок Blender:'
    for ($i = 0; $i -lt $candidates.Count; $i++) {
        Write-Info ("  [{0}] {1}  (версия {2})" -f ($i + 1), $candidates[$i], (Get-BlenderVersion $candidates[$i]))
    }
    $answer = Read-Host 'номер установки (Enter = первая)'
    if ($answer) {
        $idx = [int]$answer - 1
        if ($idx -ge 0 -and $idx -lt $candidates.Count) { $exe = $candidates[$idx] }
    }
}

if ($Revert) { exit (Invoke-Revert $exe) }
exit (Invoke-Install $exe)
