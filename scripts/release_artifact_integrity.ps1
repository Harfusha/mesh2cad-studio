function Get-InstallerArtifactSnapshot {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$BundleDir)

    $snapshot = @{}
    if (-not (Test-Path -LiteralPath $BundleDir -PathType Container)) {
        return $snapshot
    }

    foreach ($artifact in Get-ChildItem -LiteralPath $BundleDir -Filter "*.exe" -File) {
        $snapshot[$artifact.Name] = [pscustomobject]@{
            Length = $artifact.Length
            LastWriteTimeUtc = $artifact.LastWriteTimeUtc
        }
    }
    return $snapshot
}

function Get-FreshInstallerArtifact {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$BundleDir,
        [Parameter(Mandatory)][DateTime]$BuildStartedUtc,
        [Parameter(Mandatory)][hashtable]$Snapshot
    )

    if (-not (Test-Path -LiteralPath $BundleDir -PathType Container)) {
        throw "FRESH_INSTALLER_NOT_FOUND"
    }

    $candidates = @(
        foreach ($artifact in Get-ChildItem -LiteralPath $BundleDir -Filter "*.exe" -File) {
            if ($artifact.Length -le 0 -or $artifact.LastWriteTimeUtc -lt $BuildStartedUtc) { continue }
            $before = $Snapshot[$artifact.Name]
            if (-not $before -or $artifact.Length -ne $before.Length -or
                $artifact.LastWriteTimeUtc -ne $before.LastWriteTimeUtc) {
                $artifact
            }
        }
    )
    if ($candidates.Count -eq 0) {
        throw "FRESH_INSTALLER_NOT_FOUND"
    }

    $candidates | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1
}
