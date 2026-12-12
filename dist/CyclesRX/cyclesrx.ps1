#
#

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

try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Marker = '.cyclesrx'
$ShimName = 'amdhip64_6.dll'
$KernelName = 'kernel_gfx803.fatbin.zst'

function Write-Info($msg) { Write-Host "[CyclesRX] $msg" }
function Write-Warn2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Yellow }
function Write-Err2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Red }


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
        else { throw "No blender.exe at '$Blender'." }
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
    Write-Info 'administrator rights needed, asking for elevation...'
    $proc = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -Verb RunAs -Wait -PassThru
    exit $proc.ExitCode
}


function Read-Manifest($root) {
    $path = Join-Path $root "$Marker\manifest.json"
    if (Test-Path $path) { return (Get-Content -Raw -Path $path -Encoding UTF8 | ConvertFrom-Json) }
    return $null
}

function Write-Manifest($root, $data) {
    $dir = Join-Path $root $Marker
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    $path = Join-Path $dir 'manifest.json'
    $json = $data | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-FileHashSafe($path) {
    if (Test-Path $path) { return (Get-FileHash -Path $path -Algorithm SHA256).Hash }
    return $null
}

#   installed=1 offset=0x3A8D60 match=scan skipped=0
#   installed=0 offset=0x0 match=missing skipped=0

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
    Write-Err2 ("WARNING: the AMD driver is not covered by the crash workaround (match={0})." -f $match)
    Write-Err2 'The render is installed but may crash in about 50% of runs.'
    Write-Err2 'Options: 1) roll the driver back to 31.0.21925.1001 (amdhip64.dll 10.0.3584.0);'
    Write-Err2 '         2) send the driver version to the developer.'
    Write-Err2 ("your driver version: {0}" -f $driverVer)
}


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

function Test-KernelMeta($filesDir, $blenderVer, $exePath) {
    $metaPath = Join-Path $filesDir 'kernel_gfx803.meta.json'
    if (-not (Test-Path $metaPath)) {
        Write-Warn2 'no kernel_gfx803.meta.json next to the kernel, skipping the Blender version check'
        return $true
    }

    $meta = $null
    try {
        $meta = Get-Content -Raw -Path $metaPath -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Write-Warn2 'cannot parse kernel_gfx803.meta.json, skipping the Blender version check'
        return $true
    }

    $kernelVer = ''
    if ($meta -and ($meta.PSObject.Properties.Name -contains 'blender_version')) {
        $kernelVer = [string]$meta.blender_version
    }
    $kernelParts = Get-VersionParts $kernelVer
    $targetParts = Get-VersionParts $blenderVer
    if (-not $kernelParts -or -not $targetParts) {
        Write-Warn2 ("kernel metadata says '{0}', Blender reports '{1}', cannot compare, continuing." -f $kernelVer, $blenderVer)
        return $true
    }

    if ($kernelParts.Major -ne $targetParts.Major -or $kernelParts.Minor -ne $targetParts.Minor) {
        Write-Err2 ("kernel built for {0}, this is {1}. The kernel belongs to one Blender version: wait for a build for {1}, or rebuild it with python tools/cyclesrx/build_kernel.py --blender `"{2}`" (needs clang 17 + HIP SDK 5.7, about 8 minutes, see docs/06)." -f $kernelVer, $blenderVer, (Split-Path -Parent $exePath))
        if (-not $Force) {
            Write-Err2 'install cancelled; if the kernel does fit, repeat with -Force.'
            return $false
        }
        Write-Warn2 'versions differ but -Force is set, continuing (KernelGlobals may not match).'
        return $true
    }

    if ($kernelParts.Patch -ne $targetParts.Patch) {
        Write-Warn2 ("kernel built for {0}, this is {1}, only the patch level differs, continuing (the test render will tell)." -f $kernelVer, $blenderVer)
        return $true
    }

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
            Write-Warn2 ("blender.exe changed after the kernel was built (Steam updated Blender?): {0}... against {1}... if the render shows artefacts, rebuild the kernel." -f $exeHash.Substring(0, 8), $metaHash.Substring(0, 8))
            return $true
        }
    }

    Write-Info ("kernel built for this Blender version ({0})." -f $kernelVer)
    return $true
}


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
        Write-Err2 "no Cycles folder next to $exePath (expected <version>\scripts\addons_core\cycles\lib)."
        return 2
    }

    $files = Resolve-FilesDir
    if (-not $files) {
        Write-Err2 "no $ShimName and $KernelName next to the installer (expected in .\files\)."
        return 2
    }

    $blenderVer = Get-BlenderVersion $exePath
    Write-Info "Blender:      $exePath"
    Write-Info "version:      $blenderVer (folder $($layout.Version))"
    Write-Info "cycles:       $($layout.Cycles)"
    Write-Info "sources:      $(if ($layout.HasSrc) { 'present (only needed to rebuild the kernel)' } else { 'missing' })"

    if (-not (Test-KernelMeta $files $blenderVer $exePath)) { return 2 }

    if (-not $layout.HasHip) {
        Write-Warn2 'no kernel_gfx*.fatbin.zst in lib, this may not be a Cycles build with HIP, installing anyway.'
    }

    $shimDst = Join-Path $layout.Root $ShimName
    $kernelDst = Join-Path $layout.Lib $KernelName

    $plan = @(
        [pscustomobject]@{ Src = (Join-Path $files $ShimName); Dst = $shimDst },
        [pscustomobject]@{ Src = (Join-Path $files $KernelName); Dst = $kernelDst }
    )

    Write-Info 'install plan:'
    foreach ($item in $plan) {
        $state = if (Test-Path $item.Dst) { 'overwrite (old file to backup)' } else { 'new file' }
        Write-Info ("  {0} -> {1}  [{2}]" -f (Split-Path -Leaf $item.Src), $item.Dst, $state)
    }

    if ($DryRun) {
        Write-Info '-DryRun: nothing is changed.'
        return 0
    }

    if (-not (Test-Writable $layout.Root) -or -not (Test-Writable $layout.Lib)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'no write access to the Blender folder. Run the installer as administrator.'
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
        Write-Info ("installed: {0}" -f $item.Dst)
    }

    $manifest.files = $entries.ToArray()
    $manifest.installed = (Get-Date).ToString('s')
    Write-Manifest $layout.Root $manifest

    Write-Info 'done. To roll back, run the same installer with -Revert.'

    if (-not $NoVerify) {
        return (Invoke-Verify $exePath)
    }
    return 0
}

function Invoke-Verify($exePath) {
    $selftest = Join-Path $ScriptDir 'selftest.py'
    if (-not (Test-Path $selftest)) {
        Write-Warn2 "no selftest.py next to the installer, skipping the check."
        return 0
    }

    $statusPath = Get-HookStatusPath
    if (Test-Path $statusPath) { Remove-Item -LiteralPath $statusPath -Force -ErrorAction SilentlyContinue }

    $tempOut = Join-Path $env:TEMP 'cyclesrx_verify.png'
    $log = Join-Path $env:TEMP 'cyclesrx_verify.log'
    $ok = 0
    $crash = 0
    $fail = 0
    $failLines = @()

    Write-Info "check: test render on the GPU (up to $VerifyAttempts attempts; a driver crash is possible only when the release() hook did not install)..."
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
            Write-Info ("  attempt {0}: OK, {1}" -f $i, $line.Trim())
        } elseif ($text -match 'EXCEPTION_ACCESS_VIOLATION') {
            $crash++
            Write-Warn2 ("  attempt {0}: driver crash (amdhip64.dll), the known HIP 5.7 runtime race" -f $i)
        } else {
            $fail++
            $failLines += ($text -split "`n" | Where-Object { $_ -match 'CYCLESRX_RESULT|ERROR|Error' } | Select-Object -First 3)
            Write-Warn2 ("  attempt {0}: failed" -f $i)
            if (Test-Path $log) { Get-Content -Path $log -Tail 8 | ForEach-Object { Write-Host "      $_" } }
        }
        if ($ok -gt 0) { break }
    }

    Write-Host ''

    $hookStatus = Read-HookStatus
    if ($hookStatus) {
        if ($hookStatus.installed -eq 1) { $hookState = 'on' } else { $hookState = 'off' }
        Set-ManifestHook (Split-Path -Parent $exePath) $hookState
        if ($hookStatus.installed -eq 0) { Write-HookWarning $hookStatus.match }
    }

    if ($ok -gt 0) {
        Write-Info "check passed: the GPU render worked (succeeded on attempt $i of $VerifyAttempts)."
        if ($crash -gt 0) {
            Write-Warn2 ("driver crashes seen: {0}. That is a limit of driver HIP 5.7 on gfx803; when a render crashes, run it again." -f $crash)
        }
        Write-Host ''
        Write-Info 'next in Blender: Preferences -> System -> Cycles Render Devices -> HIP,'
        Write-Info 'then set Render Properties, Device = GPU Compute.'
        return 0
    }

    if ($fail -eq 0 -and $crash -gt 0) {
        Write-Warn2 ("all {0} attempts crashed in the HIP driver (the known gfx803 race)." -f $crash)
        Write-Warn2 'the files are installed anyway; check again with Install-CyclesRX.cmd -VerifyAttempts 8'
        return 0
    }

    Write-Err2 "the check failed. Diagnostics:"
    Write-Err2 "  1) shim log: $env:TEMP\cyclesrx-hip.log"
    Write-Err2 "  2) Blender log: $log"
    foreach ($l in $failLines) { Write-Err2 ("  " + $l.Trim()) }
    return 4
}

function Invoke-Revert($exePath) {
    $layout = Get-CyclesLayout $exePath
    if (-not $layout) { Write-Err2 'no Cycles folder in this Blender.'; return 2 }

    $manifest = Read-Manifest $layout.Root
    if (-not $manifest) {
        Write-Info 'no manifest, nothing to roll back.'
        return 0
    }

    if (-not (Test-Writable $layout.Root)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'no write access to the Blender folder.'
        return 3
    }

    foreach ($f in $manifest.files) {
        if (Test-Path $f.path) {
            Remove-Item -Path $f.path -Force
            Write-Info ("removed: {0}" -f $f.path)
        }
        if ($f.existed -and $f.backup -and (Test-Path $f.backup)) {
            Copy-Item -Path $f.backup -Destination $f.path -Force
            $restored = Get-FileHashSafe $f.path
            if ($f.oldHash -and $restored -ne $f.oldHash) {
                Write-Warn2 ("  warning: the restored file hash does not match: {0}" -f $f.path)
            }
            Write-Info ("restored: {0}" -f $f.path)
        }
    }

    $manifestPath = Join-Path $layout.Root "$Marker\manifest.json"
    $revertedPath = Join-Path $layout.Root "$Marker\manifest.reverted.json"
    Move-Item -Path $manifestPath -Destination $revertedPath -Force -ErrorAction SilentlyContinue

    $backupDir = Join-Path $layout.Root (Join-Path $Marker 'backup')
    $hadBackups = (Test-Path $backupDir) -and ((Get-ChildItem -LiteralPath $backupDir -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)
    if (-not $hadBackups) {
        Remove-Item -LiteralPath (Join-Path $layout.Root $Marker) -Recurse -Force -ErrorAction SilentlyContinue
        Write-Info 'no traces of the install left.'
    }
    Write-Info 'Blender is back to its original state (no shim, no gfx803 kernel).'
    return 0
}


$candidates = @(Find-BlenderCandidates)
if ($candidates.Count -eq 0) {
    Write-Err2 'Blender was not found automatically. Pass the folder: Install-CyclesRX.cmd -Blender "C:\Program Files\Blender Foundation\Blender 5.3"'
    exit 2
}

$exe = $candidates[0]
if ($candidates.Count -gt 1 -and -not $Blender) {
    Write-Info 'several Blender installs found:'
    for ($i = 0; $i -lt $candidates.Count; $i++) {
        Write-Info ("  [{0}] {1}  (version {2})" -f ($i + 1), $candidates[$i], (Get-BlenderVersion $candidates[$i]))
    }
    $answer = Read-Host 'install number (Enter for the first)'
    if ($answer) {
        $idx = [int]$answer - 1
        if ($idx -ge 0 -and $idx -lt $candidates.Count) { $exe = $candidates[$idx] }
    }
}

if ($Revert) { exit (Invoke-Revert $exe) }
exit (Invoke-Install $exe)
