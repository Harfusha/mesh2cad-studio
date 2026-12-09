# Scan2CAD Studio — Tauri 1.x NSIS Release Build Script (§37)
param (
    [string]$PythonExe = "",
    [string]$OutputDir = "./dist/windows"
)

$ErrorActionPreference = "Continue"
. (Join-Path $PSScriptRoot 'pcvr_build_manifest.ps1')
Write-Host "=== Scan2CAD Studio v1.0 Windows Packaging Pipeline ===" -ForegroundColor Cyan

if (-not $env:RUSTUP_HOME -and $env:USERPROFILE) {
    $foundRustup = Get-ChildItem -Path $env:USERPROFILE -Filter ".rustup" -Directory -Recurse -Depth 5 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($foundRustup) { $env:RUSTUP_HOME = $foundRustup }
}
if (-not $env:CARGO_HOME -and $env:USERPROFILE) {
    $foundCargo = Get-ChildItem -Path $env:USERPROFILE -Filter ".cargo" -Directory -Recurse -Depth 5 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($foundCargo) { $env:CARGO_HOME = $foundCargo }
}
if ($env:CARGO_HOME -and (Test-Path (Join-Path $env:CARGO_HOME "bin"))) {
    $env:PATH = (Join-Path $env:CARGO_HOME "bin") + ";" + $env:PATH
}
if ($env:APPDATA -and (Test-Path (Join-Path $env:APPDATA "npm"))) {
    $env:PATH = (Join-Path $env:APPDATA "npm") + ";" + $env:PATH
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue) -and $env:LOCALAPPDATA) {
    $uvCandidate = Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Filter "uv.exe" -File -Recurse -Depth 3 -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty DirectoryName
    if ($uvCandidate) { $env:PATH = $uvCandidate + ";" + $env:PATH }
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$previousCargoTargetDir = $env:CARGO_TARGET_DIR
$rootBuildMetadataPath = Join-Path $repoRoot "scan2cad-build-metadata.json"
$createdRootBuildMetadata = $false
$env:CARGO_TARGET_DIR = if ($env:CARGO_TARGET_DIR) {
    if ([System.IO.Path]::IsPathRooted($env:CARGO_TARGET_DIR)) { [System.IO.Path]::GetFullPath($env:CARGO_TARGET_DIR) }
    else { [System.IO.Path]::GetFullPath((Join-Path $repoRoot $env:CARGO_TARGET_DIR)) }
} else {
    Join-Path $repoRoot "src-tauri/target"
}
$cargoTargetRoot = $env:CARGO_TARGET_DIR
. (Join-Path $PSScriptRoot "release_artifact_integrity.ps1")
$previousBuildMetadataPath = $env:SCAN2CAD_BUILD_METADATA_PATH
if (-not $PythonExe) {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $pyLauncher) { throw "Python 3.11 is required; pass -PythonExe or add the py launcher to PATH." }
    $PythonExe = & $pyLauncher.Source -3.11 -c "import sys; print(sys.executable)"
    if ($LASTEXITCODE -ne 0 -or -not $PythonExe) { throw "Could not locate the Python 3.11 interpreter." }
}
if (-not (Get-Command $PythonExe -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw "Python executable not found: $PythonExe"
}
$pythonVersion = & $PythonExe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -ne "3.11") {
    throw "The release lock targets Python 3.11; found '$pythonVersion'."
}
$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uvCommand) { throw "uv 0.11.30 is required to sync the locked Windows release environment." }
& $uvCommand.Source --version *> $null
if ($LASTEXITCODE -ne 0) { throw "Could not run uv; version 0.11.30 is required." }
$rootHasher = [System.Security.Cryptography.SHA256]::Create()
try {
    $rootHash = -join ($rootHasher.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($repoRoot.ToLowerInvariant())) | ForEach-Object { $_.ToString("x2") })
} finally {
    $rootHasher.Dispose()
}
$releaseEnvironment = Join-Path $env:TEMP ("scan2cad-release-" + $rootHash.Substring(0, 12) + "-py311")
$previousProjectEnvironment = $env:UV_PROJECT_ENVIRONMENT
$env:UV_PROJECT_ENVIRONMENT = $releaseEnvironment

# 1. Use the single selected release strategy: Tauri 1.x plus a bundled Python sidecar.
Write-Host "[1/3] Checking Tauri 1.x build availability..."
$hasCargo = Get-Command cargo -ErrorAction SilentlyContinue
if (-not $hasCargo) { throw "Cargo with the Tauri CLI is required for the selected desktop release strategy." }
$rustc = Get-Command rustc -ErrorAction SilentlyContinue
if (-not $rustc) { throw "rustc is required to determine the bundled sidecar target triple." }
& cargo tauri --version *> $null
if ($LASTEXITCODE -ne 0) { throw "Tauri CLI is required; standalone bootstrap is not a release fallback." }
$rustInfo = & $rustc.Source -vV
if ($LASTEXITCODE -ne 0) { throw "Could not determine Rust host target triple." }
$hostLine = $rustInfo | Where-Object { $_ -like "host:*" } | Select-Object -First 1
$targetTriple = if ($hostLine) { $hostLine.Split(":", 2)[1].Trim() } else { "" }
if ($targetTriple -ne "x86_64-pc-windows-msvc") { throw "Expected Windows x64 MSVC target, found '$targetTriple'." }

# Build the exact native geometry source that the wheel and sidecar package.
$geometryManifest = Join-Path $repoRoot "crates/scan2cad-geometry-core/Cargo.toml"
$geometryTargetRoot = $env:CARGO_TARGET_DIR
$geometryDll = Join-Path $geometryTargetRoot "release/scan2cad_geometry_core.dll"
$geometryRuntime = Join-Path $repoRoot "scan2cad_recovery/scan2cad_geometry_core.dll"
Write-Host "Building native geometry kernel from source..."
& cargo build --locked --release --manifest-path $geometryManifest
if ($LASTEXITCODE -ne 0) { throw "Rust geometry kernel build failed." }
if (-not (Test-Path -LiteralPath $geometryDll -PathType Leaf)) { throw "Rust geometry kernel output is missing: $geometryDll" }

# 2. Build the Python package and self-contained backend sidecar
Write-Host "[2/3] Building Python wheel and Tauri backend sidecar..."
Push-Location $repoRoot
try {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js 22/npm is required to typecheck and build the frontend." }
    & npm run typecheck
    if ($LASTEXITCODE -ne 0) { throw "Strict TypeScript checks failed." }
    & npm run test:typescript
    if ($LASTEXITCODE -ne 0) { throw "TypeScript frontend tests or asset build failed." }
    $outputPath = [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($repoRoot, $OutputDir))
    New-Item -ItemType Directory -Path $outputPath -Force | Out-Null
    & $uvCommand.Source sync --locked --python $PythonExe --no-dev --extra release --extra gpu --no-install-project
    if ($LASTEXITCODE -ne 0) { throw "Could not sync the hash-locked Windows release dependencies." }
    $buildPython = Join-Path $releaseEnvironment "Scripts/python.exe"
    if (-not (Test-Path -LiteralPath $buildPython -PathType Leaf)) { throw "Locked Python 3.11 build environment is missing: $buildPython" }
    & $buildPython -c "import build, PyInstaller, setuptools"
    if ($LASTEXITCODE -ne 0) { throw "Locked Python build tools are missing." }
    $torchCudaVersion = & $buildPython -c "import torch; print(torch.version.cuda or '')"
    if ($LASTEXITCODE -ne 0 -or $torchCudaVersion -ne "13.0") { throw "The release environment must contain the CUDA 13.0 PyTorch wheel; found CUDA runtime: '$torchCudaVersion'." }
    $buildMetadataPath = Join-Path $outputPath "scan2cad-build-metadata.json"
    $metadataGenerator = Join-Path $repoRoot "scripts/generate_build_metadata.py"
    & $buildPython $metadataGenerator --root $repoRoot --output $buildMetadataPath --geometry-runtime $geometryDll
    if ($LASTEXITCODE -ne 0) { throw "Could not generate build metadata." }
    $geometrySourceHash = (Get-FileHash -LiteralPath $geometryDll -Algorithm SHA256).Hash.ToLowerInvariant()
    $buildMetadata = Get-Content -LiteralPath $buildMetadataPath -Raw | ConvertFrom-Json
    if ($buildMetadata.geometry_core_sha256 -ne $geometrySourceHash) {
        throw "Build metadata does not bind the freshly built geometry DLL."
    }
    if (Test-Path -LiteralPath $rootBuildMetadataPath) { throw "Refusing to overwrite existing build metadata: $rootBuildMetadataPath" }
    Copy-Item -LiteralPath $geometryDll -Destination $geometryRuntime -Force -ErrorAction Stop
    $geometryRuntimeItem = Get-Item -LiteralPath $geometryRuntime
    $geometryRuntimeHash = (Get-FileHash -LiteralPath $geometryRuntime -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($geometryRuntimeItem.Length -le 0 -or $geometryRuntimeHash -ne $geometrySourceHash) {
        throw "Packaged geometry DLL does not match the build metadata."
    }
    Copy-Item -LiteralPath $buildMetadataPath -Destination $rootBuildMetadataPath
    $createdRootBuildMetadata = $true
    $env:SCAN2CAD_BUILD_METADATA_PATH = $buildMetadataPath
    & $buildPython -m build --no-isolation --wheel --outdir $outputPath
    if ($LASTEXITCODE -ne 0) { throw "Python wheel build failed." }
    $specPath = Join-Path $repoRoot "packaging/scan2cad-server.spec"
    if (-not (Test-Path -LiteralPath $specPath -PathType Leaf)) { throw "Versioned PyInstaller recipe is missing: $specPath" }
    & $buildPython -m PyInstaller --noconfirm --distpath $outputPath $specPath
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
    $sidecarDir = Join-Path $repoRoot "src-tauri/binaries"
    New-Item -ItemType Directory -Path $sidecarDir -Force | Out-Null
    $sidecarSource = Join-Path $outputPath "scan2cad-server.exe"
    $sidecarTarget = Join-Path $sidecarDir "scan2cad-server-$targetTriple.exe"
    if (-not (Test-Path -LiteralPath $sidecarSource -PathType Leaf)) { throw "Frozen backend sidecar is missing: $sidecarSource" }
    Copy-Item -LiteralPath $sidecarSource -Destination $sidecarTarget -Force -ErrorAction Stop
    $sidecarItem = Get-Item -LiteralPath $sidecarTarget
    if ($sidecarItem.Length -le 0) { throw "Frozen backend sidecar is empty: $sidecarTarget" }
    $sourceSidecarHash = (Get-FileHash -LiteralPath $sidecarSource -Algorithm SHA256).Hash.ToLowerInvariant()
    $sidecarHash = (Get-FileHash -LiteralPath $sidecarTarget -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($sidecarItem.Length -ne (Get-Item -LiteralPath $sidecarSource).Length -or $sidecarHash -ne $sourceSidecarHash) {
        throw "Copied sidecar does not match the freshly built artifact: $sidecarTarget"
    }
    $manifestPath = Join-Path $repoRoot "src-tauri/resources/sidecar-manifest.json"
    $sidecarManifest = [ordered]@{
        schema_version = 1
        sidecar = [ordered]@{
            file = "scan2cad-server.exe"
            size_bytes = $sidecarItem.Length
            sha256 = $sidecarHash
        }
    }
    $manifestJson = $sidecarManifest | ConvertTo-Json -Depth 4 -Compress
    New-Item -ItemType Directory -Path (Split-Path -Parent $manifestPath) -Force | Out-Null
    [System.IO.File]::WriteAllText($manifestPath, $manifestJson, [System.Text.UTF8Encoding]::new($false))
    $manifestCheck = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if ($manifestCheck.sidecar.sha256 -ne $sidecarHash -or $manifestCheck.sidecar.size_bytes -ne $sidecarItem.Length) {
        throw "Sidecar payload manifest did not round-trip: $manifestPath"
    }
    $targetReleaseManifest = Join-Path $cargoTargetRoot "release/sidecar-manifest.json"
    New-Item -ItemType Directory -Path (Split-Path -Parent $targetReleaseManifest) -Force | Out-Null
    Copy-SidecarManifestFile -SourcePath $manifestPath -DestinationPath $targetReleaseManifest
    $dependencySbomPath = Join-Path $outputPath "scan2cad-dependencies.cdx.json"
    & $uvCommand.Source export --locked --no-dev --extra release --extra gpu --python $PythonExe --format cyclonedx1.5 --preview-features sbom-export --output-file $dependencySbomPath *> $null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $dependencySbomPath -PathType Leaf)) {
        throw "Could not export the locked release dependency SBOM."
    }
} finally {
    if ($createdRootBuildMetadata) { Remove-Item -LiteralPath $rootBuildMetadataPath -ErrorAction SilentlyContinue }
    if ($null -eq $previousCargoTargetDir) { Remove-Item Env:CARGO_TARGET_DIR -ErrorAction SilentlyContinue }
    else { $env:CARGO_TARGET_DIR = $previousCargoTargetDir }
    if ($null -eq $previousBuildMetadataPath) { Remove-Item Env:SCAN2CAD_BUILD_METADATA_PATH -ErrorAction SilentlyContinue }
    else { $env:SCAN2CAD_BUILD_METADATA_PATH = $previousBuildMetadataPath }
    Pop-Location
    if ($null -eq $previousProjectEnvironment) {
        Remove-Item Env:UV_PROJECT_ENVIRONMENT -ErrorAction SilentlyContinue
    } else {
        $env:UV_PROJECT_ENVIRONMENT = $previousProjectEnvironment
    }
}
Write-Host "Backend sidecar generated for Tauri: $sidecarTarget" -ForegroundColor Green

# 3. Build the selected Tauri NSIS installer; never report standalone bootstrap as desktop release.
Write-Host "[3/3] Compiling Tauri 1.x desktop shell and backend sidecar..."
$pcvrSource = Join-Path $repoRoot "dist/pcvr"
$pcvrResource = Join-Path $repoRoot "src-tauri/resources/pcvr"
$pcvrExecutable = Join-Path $pcvrSource "Scan2CAD_VR.exe"
$pcvrManifestPath = Join-Path $pcvrSource "Scan2CAD_VR.build-manifest.json"
$pcvrData = Join-Path $pcvrSource "Scan2CAD_VR_Data"
$bundledPcvrExecutable = Join-Path $pcvrResource "Scan2CAD_VR.exe"
$bundledPcvrData = Join-Path $pcvrResource "Scan2CAD_VR_Data"
if (Test-Path -LiteralPath $pcvrExecutable -PathType Leaf) {
    if (-not (Test-Path -LiteralPath $pcvrData -PathType Container) -or
        -not (Test-Path -LiteralPath $pcvrManifestPath -PathType Leaf)) {
        throw "PCVR distribution is incomplete: $pcvrSource"
    }
    $pcvrManifest = Assert-PCVRBuildManifest -ManifestPath $pcvrManifestPath `
        -ExecutablePath $pcvrExecutable -DataDirectory $pcvrData
    $pcvrSourceCommit = [string](& git -C $repoRoot rev-parse --verify HEAD 2>$null)
    if ($LASTEXITCODE -ne 0 -or $pcvrSourceCommit -notmatch '^(?:[0-9a-f]{40}|[0-9a-f]{64})$' -or
        $pcvrManifest.source_commit -ne $pcvrSourceCommit -or $pcvrManifest.source_dirty -ne $false) {
        throw "PCVR build manifest does not match the current clean source revision: $pcvrManifestPath"
    }
    Copy-Item -LiteralPath $pcvrExecutable -Destination $bundledPcvrExecutable -Force
    Copy-Item -LiteralPath $pcvrData -Destination $pcvrResource -Recurse -Force
    Copy-Item -LiteralPath $pcvrManifestPath -Destination (Join-Path $pcvrResource "Scan2CAD_VR.build-manifest.json") -Force
    $stagedPcvrManifest = Assert-PCVRBuildManifest `
        -ManifestPath (Join-Path $pcvrResource "Scan2CAD_VR.build-manifest.json") `
        -ExecutablePath $bundledPcvrExecutable `
        -DataDirectory $bundledPcvrData
    if ($stagedPcvrManifest.source_commit -ne $pcvrSourceCommit -or
        $stagedPcvrManifest.source_dirty -ne $false) {
        throw "Staged PCVR build manifest does not match the current clean source revision: $pcvrResource"
    }
    Write-Host "Verified PCVR companion staged for Tauri: $bundledPcvrExecutable"
} elseif (Test-Path -LiteralPath $bundledPcvrExecutable -PathType Leaf) {
    throw "A stale PCVR companion is staged without its current dist/pcvr source. Remove it or rebuild PCVR before packaging: $bundledPcvrExecutable"
} else {
    Write-Host "PCVR distribution absent; desktop installer will omit the optional companion."
}
$env:CARGO_TARGET_DIR = $cargoTargetRoot
Push-Location (Join-Path $repoRoot "src-tauri")
try {
    $tauriTargetRoot = $cargoTargetRoot
    $bundleDir = Join-Path $tauriTargetRoot "release/bundle/nsis"
    $installerSnapshot = Get-InstallerArtifactSnapshot -BundleDir $bundleDir
    $buildStartedUtc = [DateTime]::UtcNow
    & cargo tauri build
    if ($LASTEXITCODE -ne 0) { throw "Tauri NSIS build failed." }
    try {
        $installer = Get-FreshInstallerArtifact -BundleDir $bundleDir -BuildStartedUtc $buildStartedUtc -Snapshot $installerSnapshot
    } catch {
        throw "Tauri build did not produce a fresh NSIS installer: $bundleDir ($($_.Exception.Message))"
    }
    $installerHash = (Get-FileHash -LiteralPath $installer.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    $releaseManifestPath = Join-Path $bundleDir "installer-release-manifest.json"
    $releaseSbomPath = Join-Path $bundleDir "scan2cad-release.cdx.json"
    & $buildPython (Join-Path $repoRoot "scripts/enrich_release_sbom.py") --input $dependencySbomPath --sidecar $sidecarTarget --sidecar-name "scan2cad-server.exe" --installer $installer.FullName --lock (Join-Path $repoRoot "uv.lock") --output $releaseSbomPath
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $releaseSbomPath -PathType Leaf)) { throw "Could not bind the SBOM to the release artifacts." }
    $releaseSbom = Get-Item -LiteralPath $releaseSbomPath
    $releaseSbomHash = (Get-FileHash -LiteralPath $releaseSbomPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $uvLockPath = Join-Path $repoRoot "uv.lock"
    $uvLockHash = (Get-FileHash -LiteralPath $uvLockPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $releaseManifest = [ordered]@{
        schema_version = 1
        installer = [ordered]@{ file = $installer.Name; size_bytes = $installer.Length; sha256 = $installerHash }
        sidecar = [ordered]@{ file = "scan2cad-server.exe"; size_bytes = $sidecarItem.Length; sha256 = $sidecarHash }
        uv_lock_sha256 = $uvLockHash
        sbom = [ordered]@{ file = $releaseSbom.Name; size_bytes = $releaseSbom.Length; sha256 = $releaseSbomHash }
    }
    $releaseManifestJson = $releaseManifest | ConvertTo-Json -Depth 4 -Compress
    [System.IO.File]::WriteAllText($releaseManifestPath, $releaseManifestJson, [System.Text.UTF8Encoding]::new($false))
    $releaseManifestCheck = Get-Content -LiteralPath $releaseManifestPath -Raw | ConvertFrom-Json
    if ($releaseManifestCheck.installer.sha256 -ne $installerHash -or
        $releaseManifestCheck.sidecar.sha256 -ne $sidecarHash -or
        $releaseManifestCheck.uv_lock_sha256 -ne $uvLockHash -or
        $releaseManifestCheck.sbom.sha256 -ne $releaseSbomHash) {
        throw "Release manifest did not round-trip with the current installer, sidecar, lock, and SBOM."
    }
    Write-Host "Verified installer artifact: $($installer.Name), SHA-256 $installerHash" -ForegroundColor Green
} finally {
    Pop-Location
    if ($null -eq $previousCargoTargetDir) { Remove-Item Env:CARGO_TARGET_DIR -ErrorAction SilentlyContinue }
    else { $env:CARGO_TARGET_DIR = $previousCargoTargetDir }
}
Write-Host "Build Complete! Installer generated in $bundleDir" -ForegroundColor Green
