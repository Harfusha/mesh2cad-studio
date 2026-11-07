# Scan2CAD Studio — CUDA llama-server Windows Deployment & Verification (§32, §37.3)
param (
    [string]$TargetDir = "./bin/llama-cpp",
    [string]$ModelPath = "./models/qwen2.5-coder-7b-instruct-q4_k_m.gguf"
)

$ErrorActionPreference = "Stop"
Write-Host "=== Scan2CAD Studio CUDA llama-server Deployment & Audit ===" -ForegroundColor Cyan

# 1. Inspect NVIDIA CUDA GPU
Write-Host "[1/4] Probing NVIDIA CUDA GPU Hardware..."
$hasNvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($hasNvidiaSmi) {
    $gpuName = & nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
    Write-Host "GPU Detected: $gpuName" -ForegroundColor Green
} else {
    Write-Warning "nvidia-smi not detected in PATH. GPU acceleration unavailable."
}

# 2. Check for llama-server executable and required CUDA DLLs
Write-Host "[2/4] Verifying llama-server.exe and CUDA runtime dependencies..."
$llamaExe = Get-Command llama-server -ErrorAction SilentlyContinue
if (-not $llamaExe) {
    $localExe = Join-Path $TargetDir "llama-server.exe"
    if (Test-Path $localExe) {
        $llamaExe = $localExe
    }
}

if ($llamaExe) {
    Write-Host "llama-server found: $llamaExe" -ForegroundColor Green
    # Check CUDA DLLs
    $exeDir = Split-Path $llamaExe
    $requiredDlls = @("llama.dll", "ggml.dll", "ggml-cuda.dll")
    foreach ($dll in $requiredDlls) {
        $dllPath = Join-Path $exeDir $dll
        if (Test-Path $dllPath) {
            Write-Host "  [OK] $dll present" -ForegroundColor Green
        } else {
            Write-Host "  [WARNING] $dll not found in $exeDir (check system PATH or CUDA installation)" -ForegroundColor Yellow
        }
    }
} else {
    Write-Warning "llama-server.exe not detected in PATH or $TargetDir."
    Write-Host "To install official CUDA build:" -ForegroundColor Yellow
    Write-Host "  1. Download llama-bin-win-cuda-cu12.*-x64.zip from github.com/ggml-org/llama.cpp/releases"
    Write-Host "  2. Unpack into $TargetDir and ensure bin/ is in PATH."
    Write-Host "  3. Alternative active runtime: Ollama with GPU acceleration on port 11434 (currently active)."
}

# 3. Check Local AI Ollama Status as active CUDA runtime
Write-Host "[3/4] Probing Ollama CUDA service on 127.0.0.1:11434..."
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 3
    Write-Host "Ollama service online. Available models:" -ForegroundColor Green
    foreach ($m in $resp.models) {
        Write-Host "  - $($m.name) ($([math]::Round($m.size / 1GB, 2)) GB)" -ForegroundColor Cyan
    }
} catch {
    Write-Warning "Ollama is not responding on port 11434."
}

# 4. GGUF Model Check
Write-Host "[4/4] Checking offline GGUF model..."
if (Test-Path $ModelPath) {
    $hash = (Get-FileHash -Path $ModelPath -Algorithm SHA256).Hash
    Write-Host "Offline model present: $ModelPath (SHA-256: $hash)" -ForegroundColor Green
} else {
    Write-Host "GGUF model file not found at $ModelPath. Model manager will utilize registered Ollama model or rule fallback." -ForegroundColor Yellow
}

Write-Host "Verification complete." -ForegroundColor Green
