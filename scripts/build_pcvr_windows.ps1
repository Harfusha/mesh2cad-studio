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
    [switch]$SkipBackendSmoke
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$project = Join-Path $root 'pcvr'
$settings = Join-Path $project 'ProjectSettings\ProjectVersion.txt'
if (-not (Test-Path -LiteralPath $settings -PathType Leaf)) {
    throw "Missing Unity project: $settings"
}
$version = (Select-String -Path $settings -Pattern '^m_EditorVersion: (.+)$').Matches.Groups[1].Value.Trim()
if (-not $version) { throw 'Unity version missing from ProjectVersion.txt' }
if (-not $UnityEditorPath) {
    $candidates = @(
        $env:SCAN2CAD_UNITY_EDITOR,
        (Join-Path $env:ProgramFiles "Unity\Hub\Editor\$version\Editor\Unity.exe")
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
$logs = Join-Path $project 'BuildLogs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')

function Invoke-UnityMethod {
    param([string]$Method, [string]$Name)
    $log = Join-Path $logs "$stamp-$Name.log"
    Write-Host "Unity $Method"
    & $UnityEditorPath -batchmode -nographics -quit -projectPath $project -buildTarget Win64 -executeMethod $Method -logFile $log
    if ($LASTEXITCODE -ne 0) {
        if (Test-Path -LiteralPath $log) {
            Get-Content -Path $log -Tail 100 | Write-Host
        }
        throw "Unity method failed ($LASTEXITCODE): $Method. Log: $log"
    }
    if (-not (Test-Path -LiteralPath $log)) {
        throw "Unity method produced no diagnostic log: $Method"
    }
    return $log
}

$sceneLog = Invoke-UnityMethod 'Scan2CAD.EditorTools.QuestPcvrSceneBuilder.Generate' 'scene'
$scene = Join-Path $project 'Assets\Scenes\Scan2CADQuestPCVR.unity'
if (-not (Test-Path -LiteralPath $scene -PathType Leaf)) {
    throw 'Scene generator succeeded without creating the PCVR scene.'
}
$buildLog = Invoke-UnityMethod 'Scan2CAD.EditorTools.QuestPcvrBuild.BuildWindows' 'build'
$exe = Join-Path $project 'Builds\Scan2CAD-PCVR.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw 'Unity builder returned success but no PCVR executable exists.'
}
$hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
$manifest = [ordered]@{
    schema = 'scan2cad.pcvr.windows-build.v1'
    unity_version = $version
    timestamp_utc = (Get-Date).ToUniversalTime().ToString('o')
    executable = $exe
    executable_sha256 = $hash
    scene_log = $sceneLog
    build_log = $buildLog
    actual_quest_device_tested = $false
    camera_calibration_verified = $false
    geometric_accuracy_certified = $false
}
$manifestFile = Join-Path $logs "$stamp-build-manifest.json"
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifestFile -Encoding UTF8
Write-Host "Windows PCVR executable: $exe"
Write-Host "SHA256: $hash"
Write-Host "Build manifest: $manifestFile"

if (-not $SkipBackendSmoke -and $env:SCAN2CAD_SESSION_TOKEN) {
    & python (Join-Path $root 'scripts\verify_pcvr_backend.py')
    if ($LASTEXITCODE -ne 0) {
        throw 'Backend API smoke failed (build exists but acceptance is incomplete).'
    }
} elseif (-not $SkipBackendSmoke) {
    Write-Warning 'Backend token unset; optional local API smoke skipped.'
}
Write-Host 'Next: Quest 3 physical camera/marker calibration and metrology acceptance.'
