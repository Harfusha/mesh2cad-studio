$ErrorActionPreference = "Stop"
$modulePath = Join-Path $PSScriptRoot "..\scripts\release_artifact_integrity.ps1"
. $modulePath

$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("scan2cad-release-artifact-" + [guid]::NewGuid().ToString("N"))
$bundleDir = Join-Path $testRoot "nsis"
New-Item -ItemType Directory -Path $bundleDir -Force | Out-Null
try {
    $buildStartedUtc = [DateTime]::UtcNow
    $stalePath = Join-Path $bundleDir "Scan2CAD-old.exe"
    [System.IO.File]::WriteAllText($stalePath, "old installer")
    [System.IO.File]::SetLastWriteTimeUtc($stalePath, $buildStartedUtc.AddSeconds(5))
    $snapshot = Get-InstallerArtifactSnapshot -BundleDir $bundleDir

    $freshPath = Join-Path $bundleDir "Scan2CAD-current.exe"
    [System.IO.File]::WriteAllText($freshPath, "current installer")
    [System.IO.File]::SetLastWriteTimeUtc($freshPath, $buildStartedUtc.AddSeconds(2))

    $selected = Get-FreshInstallerArtifact -BundleDir $bundleDir -BuildStartedUtc $buildStartedUtc -Snapshot $snapshot
    if ($selected.FullName -ne $freshPath) {
        throw "Expected the installer created during this build; got '$($selected.Name)'."
    }

    $staleOnlyDir = Join-Path $testRoot "stale-only"
    New-Item -ItemType Directory -Path $staleOnlyDir -Force | Out-Null
    $onlyStalePath = Join-Path $staleOnlyDir "Scan2CAD-old.exe"
    [System.IO.File]::WriteAllText($onlyStalePath, "old installer")
    [System.IO.File]::SetLastWriteTimeUtc($onlyStalePath, $buildStartedUtc.AddSeconds(5))
    $staleSnapshot = Get-InstallerArtifactSnapshot -BundleDir $staleOnlyDir
    $refused = $false
    try {
        Get-FreshInstallerArtifact -BundleDir $staleOnlyDir -BuildStartedUtc $buildStartedUtc -Snapshot $staleSnapshot | Out-Null
    } catch {
        $refused = $_.Exception.Message -match "FRESH_INSTALLER_NOT_FOUND"
    }
    if (-not $refused) {
        throw "A stale installer must not be accepted as this build's output."
    }

    "Release artifact freshness: PASS"
} finally {
    $tempRootPath = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd([char[]]@([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar))
    $testRootPath = [System.IO.Path]::GetFullPath($testRoot)
    if (-not $testRootPath.StartsWith($tempRootPath + [System.IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove test data outside the temporary directory."
    }
    Remove-Item -LiteralPath $testRoot -Recurse -Force
}
