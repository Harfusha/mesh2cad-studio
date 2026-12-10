#requires -Version 5.1
<#
.SYNOPSIS
    Deterministic Unity 6 Windows PCVR build and local smoke test.
.DESCRIPTION
    Requires Meta XR SDK and Unity on Windows. Produces build log, EXE and SHA256.
    Does not certify actual Quest 3 camera accuracy or save any bearer token.
#>
[CmdletBinding()]
param(
    [string]$UnityEditorPath = '',
    [switch]$SkipBackendSmoke,
    [switch]$RequireCleanSource,
    [switch]$PreservePrevious,
    [ValidateRange(1, 1440)][int]$UnityTimeoutMinutes = 120
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. (Join-Path $PSScriptRoot 'pcvr_build_manifest.ps1')

function Get-SourceProvenance {
    param(
        [Parameter(Mandatory)][string]$RepositoryRoot,
        [string]$ExpectedCommit = '',
        [switch]$RequireCleanSource
    )
    $revision = [string](& git -C $RepositoryRoot rev-parse --verify HEAD 2>$null)
    if ($LASTEXITCODE -ne 0 -or $revision -notmatch '^(?:[0-9a-f]{40}|[0-9a-f]{64})$') {
        throw "Could not identify the PCVR source commit: $RepositoryRoot"
    }
    $status = @(& git -C $RepositoryRoot status --porcelain --untracked-files=normal 2>$null)
    if ($LASTEXITCODE -ne 0) {
        throw "Could not determine whether the PCVR source tree is dirty: $RepositoryRoot"
    }
    if ($ExpectedCommit -and $revision -ne $ExpectedCommit) {
        throw "PCVR source commit changed during the build: expected $ExpectedCommit, found $revision."
    }
    if ($RequireCleanSource -and $status.Count -gt 0) {
        $phase = if ($ExpectedCommit) { 'before publication' } else { 'before Unity launch' }
        throw "PCVR source tree is dirty ${phase}: $RepositoryRoot"
    }
    [pscustomobject]@{
        source_commit = $revision
        source_dirty = ($status.Count -gt 0)
    }
}

$project = Join-Path $root 'pcvr'
$sourceProvenance = Get-SourceProvenance -RepositoryRoot $root `
    -RequireCleanSource:$RequireCleanSource
if ($RequireCleanSource) {
    $committedScene = 'pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity'
    $null = & git -C $root ls-files --error-unmatch -- $committedScene 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "Clean-source PCVR build requires the committed scene to be tracked: $committedScene"
    }
}
$settings = Join-Path $project 'ProjectSettings\ProjectVersion.txt'
if (-not (Test-Path -LiteralPath $settings -PathType Leaf)) {
    throw "Missing Unity project: $settings"
}
$version = (Select-String -Path $settings -Pattern '^m_EditorVersion: (.+)$').Matches.Groups[1].Value.Trim()
if (-not $version) { throw 'Unity version missing from ProjectVersion.txt' }
$packageVersionMatch = Select-String -Path (Join-Path $root 'pyproject.toml') -Pattern '^version\s*=\s*"([^"]+)"' | Select-Object -First 1
if (-not $packageVersionMatch) { throw 'Package version missing from pyproject.toml' }
$packageVersion = $packageVersionMatch.Matches.Groups[1].Value.Trim()
if (-not $UnityEditorPath) {
    $localUnityEditor = $null
    if ($env:LOCALAPPDATA) {
        $localUnityEditor = Join-Path $env:LOCALAPPDATA "Unity\Editors\$version\Editor\Unity.exe"
    }
    $candidates = @(
        $env:SCAN2CAD_UNITY_EDITOR,
        $localUnityEditor,
        (Join-Path $env:ProgramFiles "Unity\Hub\Editor\$version\Editor\Unity.exe"),
        (Join-Path $env:ProgramFiles "Unity\Editor\Unity.exe"),
        (Join-Path $env:ProgramFiles "Unity$version\Editor\Unity.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            $UnityEditorPath = $candidate
            break
        }
    }
}
if (-not $UnityEditorPath -or -not (Test-Path -LiteralPath $UnityEditorPath -PathType Leaf)) {
    throw "Unity $version editor missing. Use -UnityEditorPath or SCAN2CAD_UNITY_EDITOR."
}
$editorProductVersion = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($UnityEditorPath).ProductVersion
if ($editorProductVersion -notmatch '^(?<unityVersion>\d{4}\.\d+\.\d+f\d+)') {
    throw "Unity Editor metadata contains an unrecognized version: $editorProductVersion"
}
$editorVersion = $Matches.unityVersion
if ($editorVersion -ne $version) {
    throw "Unity project requires $version. Selected Editor is $editorVersion."
}

$logs = Join-Path $project 'BuildLogs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ') + '-' + [Guid]::NewGuid().ToString('N')

function Stop-ProcessTree {
    param([System.Diagnostics.Process]$Process)
    $Process.Refresh()
    if ($Process.HasExited) {
        throw "Process $($Process.Id) exited before tree termination; descendant state cannot be confirmed stopped."
    }
    $expectedStartTime = $Process.StartTime
    $currentProcess = $null
    try {
        $currentProcess = [System.Diagnostics.Process]::GetProcessById($Process.Id)
        $currentProcess.Refresh()
        if ($currentProcess.HasExited -or $currentProcess.StartTime -ne $expectedStartTime) {
            throw "Process identity changed; refusing taskkill for PID $($Process.Id)."
        }
    } catch [ArgumentException] {
        throw "Process $($Process.Id) exited before tree termination; descendant state cannot be confirmed stopped."
    } finally {
        if ($null -ne $currentProcess) { $currentProcess.Dispose() }
    }
    $Process.Refresh()
    if ($Process.HasExited -or $Process.StartTime -ne $expectedStartTime) {
        throw "Process identity changed; refusing taskkill for PID $($Process.Id)."
    }
    $taskkill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $taskkill
    $startInfo.Arguments = "/PID $($Process.Id) /T /F"
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $killProcess = [System.Diagnostics.Process]::Start($startInfo)
    try {
        if (-not $killProcess.WaitForExit(5000)) {
            try { $killProcess.Kill() } catch { }
            if (-not $killProcess.WaitForExit(1000)) {
                throw "taskkill process did not exit after its bounded termination attempt for Unity process $($Process.Id)."
            }
            throw "taskkill timed out while terminating Unity process $($Process.Id)."
        }
        if ($killProcess.ExitCode -ne 0) {
            throw "taskkill failed with exit code $($killProcess.ExitCode) for Unity process $($Process.Id)."
        }
    } finally {
        $killProcess.Dispose()
    }
    if (-not $Process.WaitForExit(5000)) {
        throw "Process tree could not be confirmed stopped for process $($Process.Id)."
    }
    $Process.Refresh()
    if (-not $Process.HasExited) {
        throw "Process tree could not be confirmed stopped for process $($Process.Id)."
    }
}

function Write-UnityLogTail {
    param([Parameter(Mandatory)][string]$LogPath)
    if (-not (Test-Path -LiteralPath $LogPath -PathType Leaf)) { return }
    Write-Host "Unity log tail (last 40 lines): $LogPath"
    try {
        Get-Content -LiteralPath $LogPath -Tail 40 -ErrorAction Stop | Write-Host
    } catch {
        Write-Warning "Could not read Unity log tail: $($_.Exception.Message)"
    }
}

function Assert-UnityLogMarker {
    param(
        [Parameter(Mandatory)][string]$LogPath,
        [Parameter(Mandatory)][string]$Marker
    )
    $pattern = [regex]::Escape($Marker) + '(\s|$)'
    if (-not (Select-String -LiteralPath $LogPath -Pattern $pattern -Encoding UTF8 -Quiet)) {
        Write-UnityLogTail -LogPath $LogPath
        throw "Unity method exited successfully without the expected marker '$Marker'. Log: $LogPath"
    }
}

function Start-UnityProcess {
    param([string]$FilePath, [string[]]$ArgumentList)
    # Windows PowerShell 5.1 can lose ExitCode with Start-Process -NoNewWindow.
    $startInfo = New-Object System.Diagnostics.ProcessStartInfo
    $startInfo.FileName = $FilePath
    $startInfo.Arguments = $ArgumentList -join ' '
    $startInfo.WorkingDirectory = (Get-Location).ProviderPath
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    return [System.Diagnostics.Process]::Start($startInfo)
}

function Invoke-UnityMethod {
    param([string]$Method, [string]$Name)
    $log = Join-Path $logs "$stamp-$Name.log"
    Write-Host "Unity $Method"
    $timeoutMilliseconds = $UnityTimeoutMinutes * 60000
    if ($script:UnityDeadlineTimer.Elapsed.TotalMilliseconds -ge $timeoutMilliseconds) {
        Write-UnityLogTail -LogPath $log
        throw "Unity method timed out after $UnityTimeoutMinutes minutes at the shared build deadline: $Method. Log: $log"
    }
    try {
        $process = Start-UnityProcess -FilePath $UnityEditorPath -ArgumentList @(
            '-batchmode', '-nographics', '-quit', '-projectPath', "`"$project`"",
            '-buildTarget', 'Win64', '-executeMethod', $Method, '-logFile', "`"$log`""
        )
    } catch {
        throw "Unity method could not start: $Method. Log: $log. $($_.Exception.Message)"
    }
    try {
        $remainingMilliseconds = [int][Math]::Floor($timeoutMilliseconds - $script:UnityDeadlineTimer.Elapsed.TotalMilliseconds)
        $exited = $remainingMilliseconds -gt 0 -and $process.WaitForExit($remainingMilliseconds)
        if (-not $exited) {
            $terminationError = $null
            try {
                Stop-ProcessTree -Process $process
            } catch {
                $terminationError = $_.Exception.Message
            }
            $detail = if ($terminationError) { " $terminationError" } else { '' }
            Write-UnityLogTail -LogPath $log
            throw "Unity method timed out after $UnityTimeoutMinutes minutes at the shared build deadline: $Method.$detail Log: $log"
        }
        try {
            $exitCode = $process.ExitCode
        } catch {
            throw "Unity method exit code unavailable: $Method. Log: $log. $($_.Exception.Message)"
        }
        if ($exitCode -isnot [int]) {
            throw "Unity method exit code unavailable: $Method. Log: $log"
        }
        if ($exitCode -ne 0) {
            if (Test-Path -LiteralPath $log) {
                Get-Content -LiteralPath $log -Tail 100 | Write-Host
            }
            throw "Unity method failed ($exitCode): $Method. Log: $log"
        }
        if (-not (Test-Path -LiteralPath $log)) {
            throw "Unity method produced no diagnostic log: $Method. Log: $log"
        }
        return $log
    } finally {
        $process.Dispose()
    }
}

function Publish-PCVRBuild {
    param(
        [Parameter(Mandatory)][string]$StageDir,
        [Parameter(Mandatory)][string]$DistDir,
        [Parameter(Mandatory)][string]$PreviousDir,
        [Parameter(Mandatory)][string]$PendingManifest,
        [Parameter(Mandatory)][string]$ManifestFile,
        [string]$RepositoryRoot = '',
        [string]$ExpectedCommit = '',
        [switch]$RequireCleanSource,
        [switch]$PreservePrevious
    )
    $distFull = [System.IO.Path]::GetFullPath($DistDir)
    $stageFull = [System.IO.Path]::GetFullPath($StageDir)
    $previousFull = [System.IO.Path]::GetFullPath($PreviousDir)
    $distParent = [System.IO.Path]::GetDirectoryName($distFull)
    $stageLeaf = [System.IO.Path]::GetFileName($stageFull)
    if ([System.IO.Path]::GetFileName($distFull) -cne 'pcvr' -or
        $stageLeaf -notmatch '^\.pcvr-build-(?<buildId>[0-9a-f]{32})$') {
        throw "PCVR publication paths are not canonical owned siblings: stage='$stageFull', final='$distFull'."
    }
    $buildId = $Matches.buildId
    $expectedPrevious = Join-Path $distParent ".pcvr-previous-$buildId"
    if (-not [System.String]::Equals($stageFull, (Join-Path $distParent $stageLeaf), [System.StringComparison]::OrdinalIgnoreCase) -or
        -not [System.String]::Equals($previousFull, [System.IO.Path]::GetFullPath($expectedPrevious), [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "PCVR publication paths are not same-parent owned siblings: stage='$stageFull', previous='$previousFull'."
    }
    if (-not [System.IO.Directory]::Exists($stageFull)) {
        throw "PCVR staging directory is missing: $stageFull"
    }
    if ([System.IO.Directory]::Exists($previousFull)) {
        throw "PCVR previous-output path already exists: $previousFull"
    }
    if (-not [System.IO.File]::Exists($PendingManifest) -or [System.IO.File]::Exists($ManifestFile)) {
        throw "PCVR pending/final manifest state is invalid: pending='$PendingManifest', final='$ManifestFile'."
    }
    if ($RequireCleanSource) {
        if (-not $RepositoryRoot -or -not $ExpectedCommit) {
            throw 'Clean PCVR publication requires the expected source repository and commit.'
        }
        $null = Get-SourceProvenance -RepositoryRoot $RepositoryRoot `
            -ExpectedCommit $ExpectedCommit -RequireCleanSource
    }

    $previousMoved = $false
    $stageMoved = $false
    try {
        if ([System.IO.Directory]::Exists($distFull)) {
            [System.IO.Directory]::Move($distFull, $previousFull)
            $previousMoved = $true
        }
        [System.IO.Directory]::Move($stageFull, $distFull)
        $stageMoved = $true
        if ($RequireCleanSource) {
            $null = Get-SourceProvenance -RepositoryRoot $RepositoryRoot `
                -ExpectedCommit $ExpectedCommit -RequireCleanSource
        }
        [System.IO.File]::Move($PendingManifest, $ManifestFile)
    } catch {
        $publicationError = $_.Exception.Message
        $rollbackErrors = @()
        if ($stageMoved) {
            try {
                [System.IO.Directory]::Move($distFull, $stageFull)
            } catch {
                $rollbackErrors += "staged distribution rollback failed: $($_.Exception.Message)"
            }
        }
        if ($previousMoved) {
            try {
                [System.IO.Directory]::Move($previousFull, $distFull)
            } catch {
                $rollbackErrors += "previous distribution restore failed: $($_.Exception.Message)"
            }
        }
        $rollbackDetail = if ($rollbackErrors.Count) {
            "Rollback incomplete: $($rollbackErrors -join ' ')"
        } else {
            'Previous distribution restored.'
        }
        throw "PCVR publication failed: $publicationError. $rollbackDetail Stage: $stageFull. Previous: $previousFull. Pending manifest: $PendingManifest. Final manifest: $ManifestFile"
    }

    if ($previousMoved -and -not $PreservePrevious) {
        $previousLeaf = [System.IO.Path]::GetFileName($previousFull)
        $expectedPreviousFull = [System.IO.Path]::GetFullPath((Join-Path $distParent ".pcvr-previous-$buildId"))
        if ([System.String]::Equals($previousFull, $expectedPreviousFull, [System.StringComparison]::OrdinalIgnoreCase) -and
            $previousLeaf -ceq ".pcvr-previous-$buildId") {
            try {
                $previousItem = Get-Item -LiteralPath $previousFull -Force
                if (($previousItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                    Write-Warning "PCVR build published; previous distribution retained because its backup root is a reparse point: $previousFull"
                } else {
                    [System.IO.Directory]::Delete($previousFull, $true)
                }
            } catch {
                Write-Warning "PCVR build published; previous distribution retained at '$previousFull' because cleanup failed: $($_.Exception.Message)"
            }
        } else {
            Write-Warning "PCVR build published; previous distribution retained because cleanup path was not the expected owned sibling: $previousFull"
        }
    }
}

function Invoke-BackendSmoke {
    param([string]$PythonPath, [string]$ScriptPath)
    $timeoutMilliseconds = $UnityTimeoutMinutes * 60000
    $remainingMilliseconds = [int][Math]::Floor(
        $timeoutMilliseconds - $script:UnityDeadlineTimer.Elapsed.TotalMilliseconds
    )
    if ($remainingMilliseconds -le 0) {
        throw 'Backend API smoke timed out before it could start (build exists but acceptance is incomplete).'
    }
    $process = Start-UnityProcess -FilePath $PythonPath -ArgumentList @("`"$ScriptPath`"")
    try {
        if (-not $process.WaitForExit($remainingMilliseconds)) {
            $terminationError = $null
            try {
                Stop-ProcessTree -Process $process
            } catch {
                $terminationError = $_.Exception.Message
            }
            if ($terminationError) {
                throw "Backend API smoke timed out and process tree could not be confirmed stopped: $terminationError"
            }
            throw 'Backend API smoke timed out (build exists but acceptance is incomplete).'
        }
        if ($process.ExitCode -ne 0) {
            throw 'Backend API smoke failed (build exists but acceptance is incomplete).'
        }
    } finally {
        $process.Dispose()
    }
}

function Set-WindowsExecutableMetadata {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Version
    )
    if (-not ('Scan2Cad.PeVersionResource' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

public static class Scan2CadPeVersionResource {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr BeginUpdateResource(string fileName, bool deleteExistingResources);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool UpdateResource(IntPtr update, IntPtr type, IntPtr name, ushort language, byte[] data, uint size);
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool EndUpdateResource(IntPtr update, bool discard);

    private static byte[] Block(string key, ushort valueLength, ushort type, byte[] value, params byte[][] children) {
        using (var stream = new MemoryStream())
        using (var writer = new BinaryWriter(stream, Encoding.Unicode, true)) {
            writer.Write((ushort)0); writer.Write(valueLength); writer.Write(type);
            writer.Write(Encoding.Unicode.GetBytes(key + "\0"));
            Align(stream, writer);
            if (value != null) writer.Write(value);
            Align(stream, writer);
            foreach (var child in children) { writer.Write(child); Align(stream, writer); }
            var length = checked((ushort)stream.Length);
            stream.Position = 0; writer.Write(length);
            return stream.ToArray();
        }
    }
    private static void Align(Stream stream, BinaryWriter writer) {
        while ((stream.Position & 3) != 0) writer.Write((byte)0);
    }
    private static byte[] StringValue(string key, string value) {
        var data = Encoding.Unicode.GetBytes(value + "\0");
        return Block(key, checked((ushort)(data.Length / 2)), 1, data);
    }
    private static byte[] FixedInfo(string version) {
        var parts = version.Split('.');
        var v = new ushort[4];
        for (int i = 0; i < Math.Min(parts.Length, 4); i++) {
            if (!ushort.TryParse(parts[i], out v[i])) throw new ArgumentException("Invalid numeric product version.");
        }
        using (var stream = new MemoryStream())
        using (var writer = new BinaryWriter(stream)) {
            writer.Write(0xFEEF04BDu); writer.Write(0x00010000u);
            writer.Write(((uint)v[0] << 16) | v[1]); writer.Write(((uint)v[2] << 16) | v[3]);
            writer.Write(((uint)v[0] << 16) | v[1]); writer.Write(((uint)v[2] << 16) | v[3]);
            writer.Write(0x3Fu); writer.Write(0u); writer.Write(0x00040004u);
            writer.Write(1u); writer.Write(0u); writer.Write(0u); writer.Write(0u);
            return stream.ToArray();
        }
    }
    private static byte[] Resource(string version) {
        var strings = new List<byte[]> {
            StringValue("CompanyName", "Scan2CAD Studio"),
            StringValue("FileDescription", "Scan2CAD VR"),
            StringValue("FileVersion", version),
            StringValue("InternalName", "Scan2CAD_VR"),
            StringValue("OriginalFilename", "Scan2CAD_VR.exe"),
            StringValue("ProductName", "Scan2CAD VR"),
            StringValue("ProductVersion", version)
        };
        var table = Block("040904B0", 0, 1, null, strings.ToArray());
        var stringFileInfo = Block("StringFileInfo", 0, 1, null, table);
        var translation = new byte[] { 0x09, 0x04, 0xB0, 0x04 };
        var varItem = Block("Translation", 4, 0, translation);
        var varFileInfo = Block("VarFileInfo", 0, 1, null, varItem);
        return Block("VS_VERSION_INFO", 52, 0, FixedInfo(version), stringFileInfo, varFileInfo);
    }
    public static void Update(string path, string version) {
        var handle = BeginUpdateResource(path, false);
        if (handle == IntPtr.Zero) throw new InvalidOperationException("BeginUpdateResource failed: " + Marshal.GetLastWin32Error());
        bool committed = false;
        try {
            var data = Resource(version);
            if (!UpdateResource(handle, new IntPtr(16), new IntPtr(1), 0x0409, data, (uint)data.Length))
                throw new InvalidOperationException("UpdateResource failed: " + Marshal.GetLastWin32Error());
            if (!EndUpdateResource(handle, false)) throw new InvalidOperationException("EndUpdateResource failed: " + Marshal.GetLastWin32Error());
            committed = true;
        } finally {
            if (!committed) EndUpdateResource(handle, true);
        }
    }
}
'@
    }
    [Scan2CadPeVersionResource]::Update($Path, $Version)
}

$distRoot = Join-Path $root 'dist'
$distDir = Join-Path $distRoot 'pcvr'
$buildId = [Guid]::NewGuid().ToString('N')
$stageDir = Join-Path $distRoot ".pcvr-build-$buildId"
$previousDir = Join-Path $distRoot ".pcvr-previous-$buildId"
$exe = Join-Path $stageDir 'Scan2CAD_VR.exe'
$canonicalExe = Join-Path $distDir 'Scan2CAD_VR.exe'
$data = Join-Path $stageDir 'Scan2CAD_VR_Data'
$runtime = Join-Path $stageDir 'UnityPlayer.dll'
$distributionManifest = Join-Path $stageDir 'Scan2CAD_VR.build-manifest.json'
$manifestFile = Join-Path $logs "$stamp-build-manifest.json"
$pendingManifest = "$manifestFile.pending"
$script:UnityDeadlineTimer = [System.Diagnostics.Stopwatch]::StartNew()

try {
    if ((Test-Path -LiteralPath $stageDir) -or (Test-Path -LiteralPath $previousDir)) {
        throw "Generated PCVR staging path already exists: $stageDir or $previousDir"
    }
    $scene = Join-Path $project 'Assets/Scenes/Scan2CADQuestPCVR.unity'
    if (-not (Test-Path -LiteralPath $scene -PathType Leaf)) {
        throw "The PCVR scene required for the Windows player is missing: $scene"
    }
    $buildMethod = if ($RequireCleanSource) {
        'Scan2CAD.EditorTools.QuestPcvrBuild.BuildWindowsFromSource'
    } else {
        'Scan2CAD.EditorTools.QuestPcvrBuild.BuildWindows'
    }
    $previousPackageVersion = $env:SCAN2CAD_PCVR_VERSION
    $previousBuildId = $env:SCAN2CAD_PCVR_BUILD_ID
    try {
        $env:SCAN2CAD_PCVR_VERSION = $packageVersion
        $env:SCAN2CAD_PCVR_BUILD_ID = $buildId
        $buildLog = Invoke-UnityMethod $buildMethod 'build'
    } finally {
        if ($null -eq $previousPackageVersion) {
            Remove-Item Env:\SCAN2CAD_PCVR_VERSION -ErrorAction SilentlyContinue
        } else {
            $env:SCAN2CAD_PCVR_VERSION = $previousPackageVersion
        }
        if ($null -eq $previousBuildId) {
            Remove-Item Env:\SCAN2CAD_PCVR_BUILD_ID -ErrorAction SilentlyContinue
        } else {
            $env:SCAN2CAD_PCVR_BUILD_ID = $previousBuildId
        }
    }
    Assert-UnityLogMarker -LogPath $buildLog -Marker "Scan2CAD PCVR build finished at $exe."
    if ($RequireCleanSource) {
        Assert-UnityLogMarker -LogPath $buildLog -Marker 'Scan2CAD PCVR source/scene preflight passed.'
    }
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw 'Unity builder returned success but no PCVR executable exists.'
    }
    if (-not (Test-Path -LiteralPath $data -PathType Container)) {
        throw "Unity builder returned success but the companion data directory is missing: $data"
    }
    if (-not (Test-Path -LiteralPath $runtime -PathType Leaf)) {
        throw 'Unity builder returned success but UnityPlayer.dll is missing.'
    }
    $versionParts = @($packageVersion -split '\.')
    while ($versionParts.Count -lt 4) { $versionParts += '0' }
    $versionResource = $versionParts -join '.'
    Set-WindowsExecutableMetadata -Path $exe -Version $versionResource
    $versionInfo = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($exe)
    if ($versionInfo.CompanyName -ne 'Scan2CAD Studio' -or
        $versionInfo.ProductName -ne 'Scan2CAD VR' -or
        [string]::IsNullOrWhiteSpace($versionInfo.ProductVersion) -or
        $versionInfo.ProductVersion -ne $versionResource -or
        $versionInfo.FileDescription -ne 'Scan2CAD VR' -or
        $versionInfo.OriginalFilename -ne 'Scan2CAD_VR.exe') {
        throw "Executable metadata mismatch: company='$($versionInfo.CompanyName)', product='$($versionInfo.ProductName)', version='$($versionInfo.ProductVersion)'"
    }
    $hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
    $payload = Get-PCVRPayloadSha256 -Directory $stageDir -DeadlineTimer $script:UnityDeadlineTimer `
        -TimeoutMilliseconds ($UnityTimeoutMinutes * 60000)
    $publishProvenance = Get-SourceProvenance -RepositoryRoot $root `
        -ExpectedCommit $sourceProvenance.source_commit `
        -RequireCleanSource:$RequireCleanSource
    $sourceDirty = $sourceProvenance.source_dirty -or $publishProvenance.source_dirty
    $manifest = [ordered]@{
        schema = 'scan2cad.pcvr.windows-build.v3'
        unity_project_version = $version
        unity_editor_version = $editorVersion
        company_name = $versionInfo.CompanyName
        product_name = $versionInfo.ProductName
        product_version = $versionInfo.ProductVersion
        source_commit = $sourceProvenance.source_commit
        source_dirty = $sourceDirty
        payload_file_count = $payload.FileCount
        payload_sha256 = $payload.Sha256
        timestamp_utc = (Get-Date).ToUniversalTime().ToString('o')
        executable = 'Scan2CAD_VR.exe'
        executable_sha256 = $hash
        build_log = $buildLog
        actual_quest_device_tested = $false
        camera_calibration_verified = $false
        geometric_accuracy_certified = $false
    }
    if ((Test-Path -LiteralPath $manifestFile) -or (Test-Path -LiteralPath $pendingManifest)) {
        throw "Generated PCVR manifest path already exists: $manifestFile"
    }
    $manifestJson = $manifest | ConvertTo-Json -Depth 4
    $manifestJson | Set-Content -LiteralPath $distributionManifest -Encoding UTF8
    $manifestJson | Set-Content -LiteralPath $pendingManifest -Encoding UTF8
    Publish-PCVRBuild -StageDir $stageDir -DistDir $distDir -PreviousDir $previousDir `
        -PendingManifest $pendingManifest -ManifestFile $manifestFile `
        -RepositoryRoot $root -ExpectedCommit $sourceProvenance.source_commit `
        -RequireCleanSource:$RequireCleanSource -PreservePrevious:$PreservePrevious
} catch {
    Write-Warning "PCVR build was not published. Staging path retained (if created): $stageDir"
    if (Test-Path -LiteralPath $pendingManifest -PathType Leaf) {
        Write-Warning "Pending build manifest retained: $pendingManifest"
    }
    throw
}
Write-Host "Windows PCVR executable: $canonicalExe"
Write-Host "SHA256: $hash"
Write-Host "Player payload SHA256: $($payload.Sha256)"
Write-Host "Build manifest: $manifestFile"

if (-not $SkipBackendSmoke -and $env:SCAN2CAD_SESSION_TOKEN) {
    $pythonPath = (Get-Command python -ErrorAction Stop).Source
    Invoke-BackendSmoke -PythonPath $pythonPath -ScriptPath (Join-Path $root 'scripts\verify_pcvr_backend.py')
} elseif (-not $SkipBackendSmoke) {
    Write-Warning 'Backend token unset; optional local API smoke skipped.'
}
Write-Host 'Next: Quest 3 physical camera/marker calibration and metrology acceptance.'
