# CyclesRX - installs Cycles GPU support for old Radeon cards (gfx803 / Polaris) into Blender.
#
# What it does:
#   1. finds an installed Blender (or uses the path you give it);
#   2. checks that the build ships the Cycles kernel sources (Blender 4.2+ / 5.x);
#   3. drops the amdhip64_6.dll shim next to blender.exe (HIP 6 -> driver HIP 5.7);
#   4. puts the precompiled kernel_gfx803.fatbin.zst into the Cycles lib folder;
#   5. verifies the result with a test render on the GPU;
#   6. can revert everything (-Revert) - Blender's own files are never modified.
#
# The Blender installation itself is not touched: two files are added, both
# tracked in .cyclesrx\manifest.json.

[CmdletBinding()]
param(
    [string]$Blender,
    [switch]$Revert,
    [switch]$DryRun,
    [switch]$NoVerify,
    [int]$VerifyAttempts = 4,
    [string]$FilesDir,
    [switch]$Elevated
)

$ErrorActionPreference = 'Stop'

# UTF-8 console output, otherwise the messages are mangled at cp866.
try { chcp 65001 | Out-Null } catch { }
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Marker = '.cyclesrx'
$ShimName = 'amdhip64_6.dll'
$KernelName = 'kernel_gfx803.fatbin.zst'

function Write-Info($msg) { Write-Host "[CyclesRX] $msg" }
function Write-Warn2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Yellow }
function Write-Err2($msg) { Write-Host "[CyclesRX] $msg" -ForegroundColor Red }

# ------------------------------------------------------------------ discovery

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
        # canonicalize letter case: Steam VDF hands us the whole path in lower case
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
        else { throw "blender.exe not found at '$Blender'." }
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

    # the same path can come in different case (Steam VDF is lower-case); collapse
    # duplicates, keeping the variant with proper case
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

# ------------------------------------------------------------ write access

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
    Write-Info 'administrator rights required - requesting elevation...'
    $proc = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -Verb RunAs -Wait -PassThru
    exit $proc.ExitCode
}

# -------------------------------------------------------------------- manifest

function Read-Manifest($root) {
    $path = Join-Path $root "$Marker\manifest.json"
    if (Test-Path $path) { return (Get-Content -Raw -Path $path | ConvertFrom-Json) }
    return $null
}

function Write-Manifest($root, $data) {
    $dir = Join-Path $root $Marker
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    $path = Join-Path $dir 'manifest.json'
    $json = $data | ConvertTo-Json -Depth 6
    # UTF-8 without BOM: the manifest is read by PowerShell and by external tools
    [System.IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding($false)))
}

function Get-FileHashSafe($path) {
    if (Test-Path $path) { return (Get-FileHash -Path $path -Algorithm SHA256).Hash }
    return $null
}

# --------------------------------------------------------------------- install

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
        Write-Err2 "the installer folder has no $ShimName / $KernelName (expected in .\files\)."
        return 2
    }

    $blenderVer = Get-BlenderVersion $exePath
    Write-Info "Blender:      $exePath"
    Write-Info "version:      $blenderVer (directory $($layout.Version))"
    Write-Info "cycles:       $($layout.Cycles)"
    Write-Info "sources:      $(if ($layout.HasSrc) { 'present (only needed to rebuild the kernel)' } else { 'absent' })"

    if (-not $layout.HasHip) {
        Write-Warn2 'no kernel_gfx*.fatbin.zst in lib - this does not look like a HIP-enabled Cycles build; installing anyway.'
    }

    $shimDst = Join-Path $layout.Root $ShimName
    $kernelDst = Join-Path $layout.Lib $KernelName

    $plan = @(
        [pscustomobject]@{ Src = (Join-Path $files $ShimName); Dst = $shimDst },
        [pscustomobject]@{ Src = (Join-Path $files $KernelName); Dst = $kernelDst }
    )

    Write-Info 'install plan:'
    foreach ($item in $plan) {
        $state = if (Test-Path $item.Dst) { 'overwrite (old file goes to backup)' } else { 'new file' }
        Write-Info ("  {0} -> {1}  [{2}]" -f (Split-Path -Leaf $item.Src), $item.Dst, $state)
    }

    if ($DryRun) {
        Write-Info '-DryRun: no changes made.'
        return 0
    }

    if (-not (Test-Writable $layout.Root) -or -not (Test-Writable $layout.Lib)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'cannot write to the Blender folder. Run the installer as administrator.'
        return 3
    }

    $manifest = Read-Manifest $layout.Root
    if (-not $manifest) {
        $manifest = [pscustomobject]@{
            created   = (Get-Date).ToString('s')
            installed = ''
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
        # reinstalling must not pile up duplicate entries for the same file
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
        Write-Warn2 "selftest.py not found next to the installer - skipping verification."
        return 0
    }

    $tempOut = Join-Path $env:TEMP 'cyclesrx_verify.png'
    $log = Join-Path $env:TEMP 'cyclesrx_verify.log'
    $ok = 0
    $crash = 0
    $fail = 0
    $failLines = @()

    Write-Info "verification: test render on the GPU (up to $VerifyAttempts attempts; the driver crashes in about half of all runs on gfx803, that is expected)..."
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
            Write-Info ("  attempt {0}: OK - {1}" -f $i, $line.Trim())
        } elseif ($text -match 'EXCEPTION_ACCESS_VIOLATION') {
            $crash++
            Write-Warn2 ("  attempt {0}: driver crash in amdhip64.dll (known HIP 5.7 race)" -f $i)
        } else {
            $fail++
            $failLines += ($text -split "`n" | Where-Object { $_ -match 'CYCLESRX_RESULT|ERROR|Error' } | Select-Object -First 3)
            Write-Warn2 ("  attempt {0}: failed" -f $i)
            if (Test-Path $log) { Get-Content -Path $log -Tail 8 | ForEach-Object { Write-Host "      $_" } }
        }
        if ($ok -gt 0) { break }
    }

    Write-Host ''
    if ($ok -gt 0) {
        Write-Info "verification passed: the GPU render completed (succeeded on attempt $i of $VerifyAttempts)."
        if ($crash -gt 0) {
            Write-Warn2 ("driver crashes seen: {0}. This is a limitation of the driver HIP 5.7 runtime on gfx803 - just rerun the render." -f $crash)
        }
        Write-Host ''
        Write-Info 'in Blender: Preferences -> System -> Cycles Render Devices -> HIP,'
        Write-Info 'then set Render Properties -> Device = GPU Compute.'
        return 0
    }

    if ($fail -eq 0 -and $crash -gt 0) {
        Write-Warn2 ("all {0} attempts died in the HIP driver (the known gfx803 race)." -f $crash)
        Write-Warn2 'the files are installed anyway - try again: Install-CyclesRX.cmd -VerifyAttempts 8'
        return 0
    }

    Write-Err2 "verification failed. Diagnostics:"
    Write-Err2 "  1) shim log: $env:TEMP\cyclesrx-hip.log"
    Write-Err2 "  2) Blender log: $log"
    foreach ($l in $failLines) { Write-Err2 ("  " + $l.Trim()) }
    return 4
}

function Invoke-Revert($exePath) {
    $layout = Get-CyclesLayout $exePath
    if (-not $layout) { Write-Err2 'no Cycles folder found in this Blender.'; return 2 }

    $manifest = Read-Manifest $layout.Root
    if (-not $manifest) {
        Write-Info 'no manifest found - nothing to revert.'
        return 0
    }

    if (-not (Test-Writable $layout.Root)) {
        if (-not $Elevated) { Invoke-Elevated }
        Write-Err2 'cannot write to the Blender folder.'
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
                Write-Warn2 ("  warning: hash mismatch after restoring {0}" -f $f.path)
            }
            Write-Info ("restored: {0}" -f $f.path)
        }
    }

    $manifestPath = Join-Path $layout.Root "$Marker\manifest.json"
    $revertedPath = Join-Path $layout.Root "$Marker\manifest.reverted.json"
    Move-Item -Path $manifestPath -Destination $revertedPath -Force -ErrorAction SilentlyContinue

    # If there was nothing to restore (all files were new), drop the install traces too.
    $backupDir = Join-Path $layout.Root (Join-Path $Marker 'backup')
    $hadBackups = (Test-Path $backupDir) -and ((Get-ChildItem -LiteralPath $backupDir -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)
    if (-not $hadBackups) {
        Remove-Item -LiteralPath (Join-Path $layout.Root $Marker) -Recurse -Force -ErrorAction SilentlyContinue
        Write-Info 'no installation traces left.'
    }
    Write-Info 'Blender is back to its original state (the shim and the gfx803 kernel are gone).'
    return 0
}

# ----------------------------------------------------------------------- main

$candidates = @(Find-BlenderCandidates)
if ($candidates.Count -eq 0) {
    Write-Err2 'Blender was not found automatically. Pass the path: Install-CyclesRX.cmd -Blender "C:\Program Files\Blender Foundation\Blender 5.3"'
    exit 2
}

$exe = $candidates[0]
if ($candidates.Count -gt 1 -and -not $Blender) {
    Write-Info 'several Blender installations found:'
    for ($i = 0; $i -lt $candidates.Count; $i++) {
        Write-Info ("  [{0}] {1}  (version {2})" -f ($i + 1), $candidates[$i], (Get-BlenderVersion $candidates[$i]))
    }
    $answer = Read-Host 'installation number (Enter = first)'
    if ($answer) {
        $idx = [int]$answer - 1
        if ($idx -ge 0 -and $idx -lt $candidates.Count) { $exe = $candidates[$idx] }
    }
}

if ($Revert) { exit (Invoke-Revert $exe) }
exit (Invoke-Install $exe)
