#Requires -Version 5.1
<#
.SYNOPSIS
    CyclesRX: collect GPU hang and reset (TDR) diagnostics into a single ZIP.

.DESCRIPTION
    Collects the following into a directory and packs it into a ZIP:
      * System event log events from the last 48 hours (Display, amdkmdap,
        WHEA-Logger, Kernel-Power, BugCheck; ID 4101, 141, 117, 1001);
      * video adapter details (Win32_VideoController) and the dxdiag report;
      * the GraphicsDrivers registry key (TdrLevel, TdrDelay, TdrDdiDelay,
        TdrLimitCount, TdrLimitTime);
      * the C:\Windows\LiveKernelReports\* listing and details on C:\Windows\MEMORY.DMP;
      * CyclesRX shim logs from %TEMP% (cyclesrx-hip.log, cyclesrx-hook.status
        and leftover render logs), if they exist;
      * the .blend file, if passed via -Blend and smaller than 50 MB (otherwise only
        the path and size are recorded in info.txt);
      * info.txt with a summary: date, OS, video adapter, driver, Blender version, TDR.

    The script installs nothing and changes nothing on the system: it only reads
    logs, the registry and files. A missing source never aborts collection —
    the error is recorded in info.txt. Full access to the System log and crash
    dumps requires administrator rights (the script does not request them itself).

.PARAMETER OutDir
    Collection directory. Default: %TEMP%\cyclesrx-diag-<timestamp>.
    Resulting archive: <OutDir>.zip.

.PARAMETER Blend
    Path to the .blend scene file (optional). If the file exists and is smaller
    than 50 MB, it is attached to the archive in the scene\ subdirectory.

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

# Console in UTF-8: otherwise non-ASCII text is unreadable under cp866.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

# ------------------------------------------------------------------- helpers

function Add-Note {
    param([string]$Text)
    $script:Notes.Add($Text)
    Write-Host ('[diag] ' + $Text)
}

# Write text as UTF-8 with BOM: that is how Notepad, Excel and PowerShell 5.1 read it.
function Write-Utf8Text {
    param([string]$Path, [string[]]$Lines)
    $enc = New-Object System.Text.UTF8Encoding($true)
    [System.IO.File]::WriteAllLines($Path, $Lines, $enc)
}

# Copy with retries: the shim log may be held open by the process writing it.
function Copy-IfExists {
    param([string]$Path, [string]$DestDir)
    $leaf = Split-Path -Leaf $Path
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        $script:copyStatus[$leaf] = 'missing'
        return
    }
    $lastErr = $null
    for ($i = 1; $i -le 3; $i++) {
        try {
            Copy-Item -LiteralPath $Path -Destination (Join-Path $DestDir $leaf) -Force -ErrorAction Stop
            $fi = Get-Item -LiteralPath $Path -ErrorAction Stop
            $script:copyStatus[$leaf] = ('copied ({0:N0} bytes, modified {1})' -f `
                $fi.Length, $fi.LastWriteTime.ToString('yyyy-MM-dd HH:mm'))
            return
        } catch {
            $lastErr = $_
            Start-Sleep -Milliseconds 300
        }
    }
    $script:copyStatus[$leaf] = 'copy error: ' + $lastErr.Exception.Message
    Add-Note ('copying {0}: {1}' -f $leaf, $lastErr.Exception.Message)
}

# Look for blender.exe where the installer, Steam or Blender itself usually puts it.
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
    # Installations registered by Blender itself in the registry.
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
    # Blender available through PATH.
    try {
        $cmd = Get-Command blender.exe -ErrorAction SilentlyContinue
        if ($cmd) { [void]$found.Add($cmd.Source) }
    } catch { }
    # Collapse duplicate paths that differ only in case (Steam returns lower-case).
    $seen = @{}
    foreach ($p in $found) {
        $key = $p.ToLowerInvariant()
        if (-not $seen.ContainsKey($key)) { $seen[$key] = $p }
    }
    foreach ($p in $seen.Values) { return $p }
    return $null
}

# ------------------------------------------------------- directory and options

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$tempRoot = $env:TEMP
if (-not $tempRoot) { $tempRoot = [System.IO.Path]::GetTempPath() }
if (-not $OutDir) {
    $OutDir = Join-Path $tempRoot ('cyclesrx-diag-' + $stamp)
}
try {
    $OutDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
} catch {
    Write-Host ('[diag] invalid OutDir path: ' + $_.Exception.Message)
    exit 2
}
$OutDir = $OutDir.TrimEnd([char[]]@('\', '/'))
$zipPath = $OutDir + '.zip'

try {
    if (-not (Test-Path -LiteralPath $OutDir)) {
        New-Item -ItemType Directory -Path $OutDir -Force -ErrorAction Stop | Out-Null
    }
} catch {
    Write-Host ('[diag] failed to create directory {0}: {1}' -f $OutDir, $_.Exception.Message)
    exit 2
}
Write-Host ('[diag] collection directory: ' + $OutDir)

$script:Notes = New-Object System.Collections.Generic.List[string]
$script:copyStatus = [ordered]@{}
$since = (Get-Date).AddHours(-48)

# ---------------------------------------------------- OS, GPU, Blender, rights

$os = $null
$osText = 'could not be retrieved'
try {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    $osText = ('{0} {1} (build {2}, {3})' -f $os.Caption, $os.Version, $os.BuildNumber, $os.OSArchitecture)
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
$blenderVer = 'not found'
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
        if (-not $blenderVer) { $blenderVer = 'version unknown' }
    }
} catch {
    Add-Note ('Blender search: ' + $_.Exception.Message)
}

# ------------------------------------------------------------------ dxdiag

$dxPath = Join-Path $OutDir 'dxdiag.txt'
try {
    $dxExe = Join-Path $env:WINDIR 'System32\dxdiag.exe'
    if (-not (Test-Path -LiteralPath $dxExe -PathType Leaf)) { throw ('not found: ' + $dxExe) }
    if (Test-Path -LiteralPath $dxPath) { Remove-Item -LiteralPath $dxPath -Force -ErrorAction SilentlyContinue }
    $dxArgs = '/t "' + $dxPath + '"'
    $dxProc = Start-Process -FilePath $dxExe -ArgumentList $dxArgs -PassThru -WindowStyle Hidden
    # dxdiag sometimes hangs (for example, if another instance is already running).
    if (-not $dxProc.WaitForExit(90000)) {
        try { $dxProc.Kill() } catch { }
        Add-Note 'dxdiag: 90 s timeout exceeded, process stopped'
    } else {
        Start-Sleep -Milliseconds 500
        if (-not (Test-Path -LiteralPath $dxPath)) {
            Add-Note 'dxdiag: report file was not created'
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
    Add-Note ('TDR registry: ' + $tdrError)
}
try {
    $tdrLines = New-Object System.Collections.Generic.List[string]
    $tdrLines.Add('Registry key: ' + $tdrKey)
    $tdrLines.Add('')
    foreach ($n in $tdrNames) {
        if ($null -ne $tdrValues[$n]) {
            $tdrLines.Add(('{0,-14} = {1}' -f $n, $tdrValues[$n]))
        } else {
            $tdrLines.Add(('{0,-14} = (not set — the Windows/driver default applies)' -f $n))
        }
    }
    $tdrLines.Add('')
    $tdrLines.Add('The values above were read only; the script does not change them.')
    if ($tdrError) { $tdrLines.Add('ERROR reading the key: ' + $tdrError) }
    Write-Utf8Text (Join-Path $OutDir 'tdr.txt') $tdrLines.ToArray()
} catch {
    Add-Note ('writing tdr.txt: ' + $_.Exception.Message)
}

# ---------------------------------------------------- LiveKernelReports dumps

$lkCount = 0
$memText = 'none'
try {
    $dumpLines = New-Object System.Collections.Generic.List[string]
    $lkRoot = Join-Path $env:WINDIR 'LiveKernelReports'
    $dumpLines.Add('C:\Windows\LiveKernelReports\* listing (recursive):')
    $dumpLines.Add('')
    if (Test-Path -LiteralPath $lkRoot) {
        try {
            $lkFiles = @(Get-ChildItem -LiteralPath $lkRoot -Recurse -File -Force -ErrorAction Stop |
                Sort-Object LastWriteTime -Descending)
            $lkCount = $lkFiles.Count
            $lkBytes = 0
            foreach ($f in $lkFiles) { $lkBytes += $f.Length }
            $dumpLines.Add(('Files: {0}, {1:N1} MiB total' -f $lkCount, ($lkBytes / 1MB)))
            $dumpLines.Add('')
            foreach ($f in $lkFiles) {
                $dumpLines.Add(('{0}  {1,10:N1} MiB  {2}' -f `
                    $f.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'), ($f.Length / 1MB), $f.FullName))
            }
        } catch {
            $dumpLines.Add('failed to read directory: ' + $_.Exception.Message)
            Add-Note ('LiveKernelReports: ' + $_.Exception.Message)
        }
    } else {
        $dumpLines.Add('directory does not exist: ' + $lkRoot)
    }
    $dumpLines.Add('')
    $dumpLines.Add('MEMORY.DMP:')
    $memPath = Join-Path $env:WINDIR 'MEMORY.DMP'
    try {
        if (Test-Path -LiteralPath $memPath) {
            $memItem = Get-Item -LiteralPath $memPath -Force -ErrorAction Stop
            $memText = ('{0:N1} MiB, modified {1}' -f ($memItem.Length / 1MB), $memItem.LastWriteTime.ToString('yyyy-MM-dd HH:mm'))
            $dumpLines.Add(('  {0}  {1:N1} MiB  {2}' -f $memItem.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'), ($memItem.Length / 1MB), $memItem.FullName))
        } else {
            $dumpLines.Add('  missing: ' + $memPath)
        }
    } catch {
        $memText = 'error: ' + $_.Exception.Message
        $dumpLines.Add('  read error: ' + $_.Exception.Message)
        Add-Note ('MEMORY.DMP: ' + $_.Exception.Message)
    }
    $dumpLines.Add('')
    $dumpLines.Add('The dumps themselves are not copied into the archive: they can take gigabytes.')
    Write-Utf8Text (Join-Path $OutDir 'dumps.txt') $dumpLines.ToArray()
} catch {
    Add-Note ('dump listing: ' + $_.Exception.Message)
}

# -------------------------------------------------- System events, last 48 h

$events = @()
$eventsError = $null
try {
    try {
        $allEvents = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $since } -ErrorAction Stop)
    } catch {
        # An empty log is not an error: Get-WinEvent throws NoMatchingEventsFound.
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
    Add-Note ('System log: ' + $eventsError)
    try {
        Write-Utf8Text (Join-Path $OutDir 'system_events.csv') `
            @('TimeCreated,Id,ProviderName,Level,RecordId,Data,Message')
    } catch { }
}

# ------------------------------------------------------ CyclesRX shim logs

$tempDir = $tempRoot
$logCandidates = @(
    (Join-Path $tempDir 'cyclesrx-hip.log'),
    (Join-Path $tempDir 'cyclesrx-hook.status'),
    (Join-Path $tempDir 'cyclesrx_render.log'),
    (Join-Path $tempDir 'cyclesrx_render.log.err'),
    (Join-Path $tempDir 'blender.crash.txt')
)
foreach ($p in $logCandidates) {
    try { Copy-IfExists -Path $p -DestDir $OutDir } catch { Add-Note ('copying ' + $p + ': ' + $_.Exception.Message) }
}

$hookStatusText = ''
try {
    $hsPath = Join-Path $tempDir 'cyclesrx-hook.status'
    if (Test-Path -LiteralPath $hsPath -PathType Leaf) {
        $hookStatusText = [string](Get-Content -LiteralPath $hsPath -TotalCount 1 -ErrorAction Stop)
    }
} catch { }

# -------------------------------------------------------------- scene file

$blendInfo = 'not specified (-Blend parameter not passed)'
if ($Blend) {
    try {
        $blendPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Blend)
        if (-not (Test-Path -LiteralPath $blendPath -PathType Leaf)) {
            $blendInfo = 'not found: ' + $blendPath
            Add-Note ('scene file not found: ' + $blendPath)
        } else {
            $bfi = Get-Item -LiteralPath $blendPath -Force -ErrorAction Stop
            $sizeMb = $bfi.Length / 1MB
            if ($bfi.Length -lt 50MB) {
                $sceneDir = Join-Path $OutDir 'scene'
                if (-not (Test-Path -LiteralPath $sceneDir)) {
                    New-Item -ItemType Directory -Path $sceneDir -Force -ErrorAction Stop | Out-Null
                }
                Copy-Item -LiteralPath $blendPath -Destination (Join-Path $sceneDir $bfi.Name) -Force -ErrorAction Stop
                $blendInfo = ('attached: scene\{0} ({1:N1} MiB); source path: {2}' -f $bfi.Name, $sizeMb, $blendPath)
            } else {
                $blendInfo = ('not attached: {0:N1} MiB >= 50 MB; path: {1}' -f $sizeMb, $blendPath)
            }
        }
    } catch {
        $blendInfo = 'processing error: ' + $_.Exception.Message
        Add-Note ('scene file: ' + $_.Exception.Message)
    }
}

# ---------------------------------------------------------------- info.txt

try {
    $now = Get-Date
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add('CyclesRX — GPU hang diagnostics (TDR)')
    $lines.Add(('=' * 64))
    $lines.Add(('Collected        : ' + $now.ToString('yyyy-MM-dd HH:mm:ss zzz')))
    $lines.Add(('Computer         : {0} (user {1})' -f $env:COMPUTERNAME, $env:USERNAME))
    $lines.Add(('PowerShell       : ' + $PSVersionTable.PSVersion.ToString()))
    $lines.Add(('Rights           : ' + $(if ($isAdmin) { 'administrator' } else { 'regular user (some sources may be unavailable)' })))
    $lines.Add(('OS               : ' + $osText))
    $lines.Add('')
    $lines.Add('Video adapter:')
    if ($primary) {
        $lines.Add(('  Name           : ' + $primary.Name))
        $lines.Add(('  Driver         : ' + [string]$primary.DriverVersion))
        $driverDate = ''
        try {
            if ($primary.DriverDate) {
                if ($primary.DriverDate -is [datetime]) { $driverDate = $primary.DriverDate.ToString('yyyy-MM-dd') }
                else { $driverDate = ([datetime]$primary.DriverDate).ToString('yyyy-MM-dd') }
            }
        } catch { $driverDate = [string]$primary.DriverDate }
        $lines.Add(('  Driver date    : ' + $driverDate))
        $ram = $primary.AdapterRAM
        if ($ram) {
            $lines.Add(('  AdapterRAM     : {0:N0} bytes ({1:N2} GiB; the WMI field may cap at 4 GiB)' -f `
                [double]$ram, ([double]$ram / 1GB)))
        } else {
            $lines.Add('  AdapterRAM     : not reported')
        }
        if ($gpus.Count -gt 1) { $lines.Add(('  Total adapters : ' + $gpus.Count + ' (all in video_controllers.csv)')) }
    } else {
        $lines.Add('  failed to retrieve the adapter list')
    }
    $lines.Add('')
    if ($blenderExe) {
        $lines.Add(('Blender          : {0} — {1}' -f $blenderVer, $blenderExe))
    } else {
        $lines.Add('Blender          : not found (searched Program Files, LocalAppData, Steam, the registry, PATH)')
    }
    $lines.Add(('Scene file       : ' + $blendInfo))
    $lines.Add('')
    $lines.Add('TDR (registry):')
    foreach ($n in $tdrNames) {
        $valText = '(not set)'
        if ($null -ne $tdrValues[$n]) { $valText = $tdrValues[$n] }
        $lines.Add(('  {0,-14} = {1}' -f $n, $valText))
    }
    if ($tdrError) { $lines.Add('  key read error: ' + $tdrError) }
    $lines.Add('')
    if ($eventsError) {
        $lines.Add('System events    : log read error — ' + $eventsError)
    } else {
        $ev4101 = @($events | Where-Object { [int]$_.Id -eq 4101 }).Count
        $ev141 = @($events | Where-Object { [int]$_.Id -eq 141 }).Count
        $ev117 = @($events | Where-Object { [int]$_.Id -eq 117 }).Count
        $ev1001 = @($events | Where-Object { [int]$_.Id -eq 1001 }).Count
        $evOther = $events.Count - ($ev4101 + $ev141 + $ev117 + $ev1001)
        $lines.Add(('System events    : {0} in 48 h (by ID: 4101={1}, 141={2}, 117={3}, 1001={4}; other events from the selected providers: {5})' -f `
            $events.Count, $ev4101, $ev141, $ev117, $ev1001, $evOther))
    }
    $lines.Add(('LiveKernelReports: files ' + $lkCount))
    $lines.Add(('MEMORY.DMP       : ' + $memText))
    $lines.Add('')
    $lines.Add('CyclesRX logs in %TEMP%:')
    foreach ($k in $script:copyStatus.Keys) {
        $lines.Add(('  {0}: {1}' -f $k, $script:copyStatus[$k]))
    }
    if ($hookStatusText) { $lines.Add(('  hook.status: ' + $hookStatusText)) }
    $lines.Add('')
    if ($script:Notes.Count -gt 0) {
        $lines.Add('Problems and warnings during collection:')
        foreach ($n in $script:Notes) { $lines.Add('  - ' + $n) }
    } else {
        $lines.Add('All sources were read without errors.')
    }
    $lines.Add('')
    $lines.Add('Collection directory contents:')
    try {
        $collected = @(Get-ChildItem -LiteralPath $OutDir -Recurse -File -Force -ErrorAction Stop | Sort-Object FullName)
        foreach ($f in $collected) {
            $rel = $f.FullName
            if ($rel.StartsWith($OutDir, [System.StringComparison]::OrdinalIgnoreCase)) {
                $rel = $rel.Substring($OutDir.Length).TrimStart([char[]]@('\', '/'))
            }
            $lines.Add(('  {0}  ({1:N0} bytes)' -f $rel, $f.Length))
        }
    } catch { }
    Write-Utf8Text (Join-Path $OutDir 'info.txt') $lines.ToArray()
} catch {
    Add-Note ('info.txt: ' + $_.Exception.Message)
    try {
        Write-Utf8Text (Join-Path $OutDir 'info.txt') @('Failed to build the summary: ' + $_.Exception.Message)
    } catch { }
}

# -------------------------------------------------------------------- ZIP

$zipOk = $false
try {
    Compress-Archive -Path (Join-Path $OutDir '*') -DestinationPath $zipPath `
        -CompressionLevel Optimal -Force -ErrorAction Stop
    $zipOk = Test-Path -LiteralPath $zipPath -PathType Leaf
} catch {
    Add-Note ('ZIP packaging: ' + $_.Exception.Message)
    try {
        Add-Content -LiteralPath (Join-Path $OutDir 'info.txt') -Encoding UTF8 `
            -Value ('ZIP packaging ERROR: ' + $_.Exception.Message)
    } catch { }
}

Write-Host ''
if ($zipOk) {
    Write-Host ('[diag] done. Archive: ' + $zipPath)
    Write-Host ('[diag] collection directory: ' + $OutDir)
    exit 0
} else {
    Write-Host ('[diag] ZIP was not created. Data remains in the directory: ' + $OutDir)
    exit 1
}
