# Install optional CPU stereo and AprilTag detector into the existing locked
# Scan2CAD Windows .venv, without rewriting uv.lock.
# Re-run after a future "uv sync --locked" because it can prune untracked packages.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    throw "Scan2CAD Windows .venv missing. First run: uv sync --locked"
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv is not installed or absent from PATH"
}

# opencv-python-headless 4.13 includes the cv2.aruco AprilTag detector.
# This is an explicit opt-in, not a project-wide dependency or uv.lock edit.
uv pip install --python $python "opencv-python-headless==4.13.0.92"
if ($LASTEXITCODE -ne 0) { throw "Optional PCVR OpenCV install failed" }

& $python -c "import cv2; assert hasattr(cv2, 'aruco'), 'cv2.aruco unavailable'; print('PCVR OpenCV:', cv2.__version__)"
if ($LASTEXITCODE -ne 0) { throw "Optional PCVR OpenCV validation failed" }

Write-Output "Start Scan2CAD with 'uv run --no-sync scan2cad-recovery ...' to retain optional OpenCV."
