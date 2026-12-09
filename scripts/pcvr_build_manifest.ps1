function Get-PCVRDataSha256 {
    param(
        [Parameter(Mandatory)][string]$Directory,
        [System.Diagnostics.Stopwatch]$DeadlineTimer,
        [int]$TimeoutMilliseconds = 0
    )
    $item = Get-Item -LiteralPath $Directory -ErrorAction Stop
    if (-not $item.PSIsContainer) { throw "PCVR data path is not a directory: $Directory" }
    $root = [System.IO.Path]::GetFullPath($item.FullName).TrimEnd('\', '/')
    $paths = [System.Collections.Generic.List[string]]::new()
    Get-ChildItem -LiteralPath $root -File -Recurse -Force -ErrorAction Stop | ForEach-Object {
        if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
            $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
            throw 'PCVR data hash reached the shared build deadline.'
        }
        $paths.Add($_.FullName)
    }
    $paths.Sort([System.StringComparer]::Ordinal)
    $hash = [System.Security.Cryptography.IncrementalHash]::CreateHash(
        [System.Security.Cryptography.HashAlgorithmName]::SHA256
    )
    try {
        $hash.AppendData([System.Text.Encoding]::UTF8.GetBytes("scan2cad.pcvr.data.v1`0"))
        $buffer = New-Object byte[] 65536
        foreach ($path in $paths) {
            if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
                $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
                throw 'PCVR data hash reached the shared build deadline.'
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
                        throw 'PCVR data hash reached the shared build deadline.'
                    }
                    $hash.AppendData($buffer, 0, $read)
                }
            } finally {
                $stream.Dispose()
            }
        }
        if ($null -ne $DeadlineTimer -and $TimeoutMilliseconds -gt 0 -and
            $DeadlineTimer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
            throw 'PCVR data hash reached the shared build deadline.'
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
        [Parameter(Mandatory)][string]$ManifestPath,
        [Parameter(Mandatory)][string]$ExecutablePath,
        [Parameter(Mandatory)][string]$DataDirectory
    )
    $manifest = Get-Content -LiteralPath $ManifestPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
    $executableHash = (Get-FileHash -LiteralPath $ExecutablePath -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
    $data = Get-PCVRDataSha256 -Directory $DataDirectory
    if ($manifest.schema -ne 'scan2cad.pcvr.windows-build.v2' -or
        $manifest.executable -ne 'Scan2CAD_VR.exe' -or
        $manifest.executable_sha256 -ne $executableHash -or
        $manifest.data_sha256 -ne $data.Sha256 -or
        $data.FileCount -eq 0 -or
        $manifest.data_file_count -ne $data.FileCount) {
        throw "PCVR build manifest does not match the companion executable: $ManifestPath"
    }
    return $manifest
}
