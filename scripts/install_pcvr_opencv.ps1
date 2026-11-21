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

# Contrib includes the AprilTag dictionaries and ArUco marker detector.
# Do NOT let this optional install replace NumPy/CadQuery dependencies from
# the locked environment (OpenCV 4.12+ often requires NumPy 2.x).
# This is an explicit opt-in; package must be verified in the active Python.
uv pip install --python $python --no-deps "opencv-contrib-python-headless==4.11.0.86"
if ($LASTEXITCODE -ne 0) { throw "Optional PCVR OpenCV install failed" }

& $python -c "import cv2; assert hasattr(cv2, 'aruco') and hasattr(cv2.aruco, 'ArucoDetector') and hasattr(cv2.aruco, 'DICT_APRILTAG_36h11'), 'cv2.aruco/AprilTag unavailable'; print('PCVR OpenCV:', cv2.__version__)"
if ($LASTEXITCODE -ne 0) { throw "Optional PCVR OpenCV validation failed" }

Write-Output "Start Scan2CAD with 'uv run --no-sync scan2cad-recovery ...' to retain optional OpenCV."
