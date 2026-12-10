function Get-PCVRPayloadSha256 {
    param(
        [Parameter(Mandatory)][string]$Directory,
        [System.Diagnostics.Stopwatch]$DeadlineTimer,
        [int]$TimeoutMilliseconds = 0
    )
    $item = Get-Item -LiteralPath $Directory -ErrorAction Stop
    if (-not $item.PSIsContainer) { throw "PCVR payload path is not a directory: $Directory" }
    $root = [System.IO.Path]::GetFullPath($item.FullName).TrimEnd('\', '/')
    $manifestPath = Join-Path $root 'Scan2CAD_VR.build-manifest.json'
    $paths = [System.Collections.Generic.List[string]]::new()
    Get-ChildItem -LiteralPath $root -File -Recurse -Force -ErrorAction Stop | ForEach-Object {
        if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
            $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
            throw 'PCVR payload hash reached the shared build deadline.'
        }
        if ($_.FullName -ne $manifestPath) {
            $paths.Add($_.FullName)
        }
    }
    $paths.Sort([System.StringComparer]::Ordinal)
    $hash = [System.Security.Cryptography.IncrementalHash]::CreateHash(
        [System.Security.Cryptography.HashAlgorithmName]::SHA256
    )
    try {
        $hash.AppendData([System.Text.Encoding]::UTF8.GetBytes("scan2cad.pcvr.payload.v1`0"))
        $buffer = New-Object byte[] 65536
        foreach ($path in $paths) {
            if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
                $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
                throw 'PCVR payload hash reached the shared build deadline.'
            }
            $relativePath = $path.Substring($root.Length).TrimStart('\', '/').Replace('\', '/')
            $pathBytes = [System.Text.Encoding]::UTF8.GetBytes($relativePath)
            $hash.AppendData([System.BitConverter]::GetBytes([int]$pathBytes.Length))
            $hash.AppendData($pathBytes)
            $stream = [System.IO.File]::OpenRead($path)
            try {
                $hash.AppendData([System.BitConverter]::GetBytes([long]$stream.Length))
                while (($read = $stream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                    if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
                        $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
                        throw 'PCVR payload hash reached the shared build deadline.'
                    }
                    $hash.AppendData($buffer, 0, $read)
                }
            } finally {
                $stream.Dispose()
            }
        }
        if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
            $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
            throw 'PCVR payload hash reached the shared build deadline.'
        }
        return [pscustomobject]@{
            FileCount = $paths.Count
            Sha256 = [System.BitConverter]::ToString($hash.GetHashAndReset()).Replace('-', '').ToLowerInvariant()
        }
    } finally {
        $hash.Dispose()
    }
}

function Assert-PCVRBuildManifest {
    param(
        [Parameter(Mandatory)][string]$Directory,
        [string]$ExpectedSourceCommit
    )
    $manifestPath = Join-Path $Directory 'Scan2CAD_VR.build-manifest.json'
    $executablePath = Join-Path $Directory 'Scan2CAD_VR.exe'
    $runtimePath = Join-Path $Directory 'UnityPlayer.dll'
    $dataPath = Join-Path $Directory 'Scan2CAD_VR_Data'
    if (-not (Test-Path -LiteralPath $executablePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $runtimePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $dataPath -PathType Container) -or
        -not (Get-ChildItem -LiteralPath $dataPath -File -Recurse -Force | Select-Object -First 1)) {
        throw "PCVR Windows player is incomplete: $Directory"
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
    if ($ExpectedSourceCommit -and
        ($manifest.source_commit -ne $ExpectedSourceCommit -or
         $manifest.source_dirty -isnot [bool] -or $manifest.source_dirty)) {
        throw "PCVR build manifest does not match the current clean source revision: $manifestPath"
    }
    $executableHash = (Get-FileHash -LiteralPath $executablePath -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
    $payload = Get-PCVRPayloadSha256 -Directory $Directory
    if ($manifest.schema -ne 'scan2cad.pcvr.windows-build.v3' -or
        $manifest.executable -ne 'Scan2CAD_VR.exe' -or
        $manifest.executable_sha256 -ne $executableHash -or
        $manifest.payload_sha256 -ne $payload.Sha256 -or
        $manifest.payload_file_count -ne $payload.FileCount) {
        throw "PCVR build manifest does not match the complete Windows player: $manifestPath"
    }
    return $manifest
}

function Copy-PCVRPayload {
    param(
        [Parameter(Mandatory)][string]$SourceDirectory,
        [Parameter(Mandatory)][string]$StagingDirectory,
        [Parameter(Mandatory)][string]$ExpectedSourceCommit
    )
    if (-not (Test-Path -LiteralPath $StagingDirectory -PathType Container) -or
        (Get-ChildItem -LiteralPath $StagingDirectory -Force -ErrorAction Stop | Select-Object -First 1)) {
        throw "PCVR staging directory must be empty: $StagingDirectory"
    }
    $null = Assert-PCVRBuildManifest -Directory $SourceDirectory -ExpectedSourceCommit $ExpectedSourceCommit
    foreach ($entry in Get-ChildItem -LiteralPath $SourceDirectory -Force -ErrorAction Stop) {
        Copy-Item -LiteralPath $entry.FullName -Destination $StagingDirectory -Recurse -ErrorAction Stop
    }
    $null = Assert-PCVRBuildManifest -Directory $StagingDirectory -ExpectedSourceCommit $ExpectedSourceCommit
}
