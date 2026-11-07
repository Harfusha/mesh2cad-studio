# Scan2CAD Studio — Windows Standalone & NSIS Build Script (§37)
param (
    [string]$PythonExe = "C:\Users\Adam\.local-ai-hub\.venv\Scripts\python.exe",
    [string]$OutputDir = "./dist/windows"
)

$ErrorActionPreference = "Stop"
Write-Host "=== Scan2CAD Studio v1.0 Windows Packaging Pipeline ===" -ForegroundColor Cyan

# 1. Verify Node and npm
Write-Host "[1/4] Checking Node.js runtime..."
$nodeVer = & node --version
$npmVer = & npm --version
Write-Host "Node: $nodeVer, npm: $npmVer" -ForegroundColor Green

# 2. Check Rust/Cargo
Write-Host "[2/4] Checking Rust/Cargo toolchain..."
$hasCargo = Get-Command cargo -ErrorAction SilentlyContinue
if (-not $hasCargo) {
    Write-Warning "Cargo is not detected in PATH. To build NSIS installer: install rustup via winget install Rustlang.Rustup"
} else {
    Write-Host "Cargo found: $(cargo --version)" -ForegroundColor Green
}

# 3. Build standalone Python package wheel and frozen executable
Write-Host "[3/4] Building Python backend wheel and standalone executable..."
& $PythonExe -m pip install --upgrade build wheel pyinstaller
& $PythonExe -m build --wheel --outdir $OutputDir
& $PythonExe -m PyInstaller --noconfirm --onedir --paths . --name Scan2CAD_Studio scripts/run_cli.py --distpath $OutputDir
Write-Host "Standalone executable generated in $OutputDir/Scan2CAD_Studio/Scan2CAD_Studio.exe" -ForegroundColor Green

# 4. Packaging Tauri NSIS & Windows Installer
if ($hasCargo) {
    Write-Host "[4/4] Compiling Tauri native Windows desktop shell..."
    Set-Location src-tauri
    cargo tauri build
    Set-Location ..
    Write-Host "Build Complete! Installer generated in src-tauri/target/release/bundle/nsis/" -ForegroundColor Green
} else {
    Write-Host "[4/4] Cargo not in PATH; compiling standalone Windows installer Setup executable..."
    & $PythonExe scripts/package_windows.py
    Write-Host "Build Complete! Installer generated in src-tauri/target/release/bundle/nsis/Scan2CAD_Studio_Setup.exe" -ForegroundColor Green
}
