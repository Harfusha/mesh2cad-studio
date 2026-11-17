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

function Copy-SidecarManifestFile {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$SourcePath,
        [Parameter(Mandatory)][string]$DestinationPath
    )

    if (-not (Test-Path -LiteralPath $SourcePath -PathType Leaf)) {
        throw "SIDECAR_MANIFEST_SOURCE_NOT_FOUND"
    }
    if (Test-Path -LiteralPath $DestinationPath -PathType Container) {
        $entries = @(Get-ChildItem -LiteralPath $DestinationPath -Force)
        if ($entries.Count -ne 1 -or $entries[0].Name -ne "sidecar-manifest.json" -or
            $entries[0].PSIsContainer -or ($entries[0].Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "SIDECAR_MANIFEST_DESTINATION_UNEXPECTED"
        }
        Remove-Item -LiteralPath (Join-Path $DestinationPath "sidecar-manifest.json") -Force
        Remove-Item -LiteralPath $DestinationPath -Force
    } elseif ((Test-Path -LiteralPath $DestinationPath) -and
        -not (Test-Path -LiteralPath $DestinationPath -PathType Leaf)) {
        throw "SIDECAR_MANIFEST_DESTINATION_UNEXPECTED"
    }

    Copy-Item -LiteralPath $SourcePath -Destination $DestinationPath -Force
    if (-not (Test-Path -LiteralPath $DestinationPath -PathType Leaf)) {
        throw "SIDECAR_MANIFEST_COPY_FAILED"
    }
}
