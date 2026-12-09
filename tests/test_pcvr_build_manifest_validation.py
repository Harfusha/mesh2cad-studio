"""Exercise the production PCVR build-manifest validator with temporary files."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is unavailable")
def test_pcvr_build_manifest_validator_accepts_only_matching_schema_and_hashes(tmp_path):
    script_path = ROOT / "scripts" / "pcvr_build_manifest.ps1"
    builder_source = (ROOT / "scripts" / "build_pcvr_windows.ps1").read_text(
        encoding="utf-8"
    )
    assert re.search(r"executable\s*=\s*'Scan2CAD_VR\.exe'", builder_source)
    executable = tmp_path / "Scan2CAD_VR.exe"
    data = tmp_path / "Scan2CAD_VR_Data"
    manifest_path = tmp_path / "Scan2CAD_VR.build-manifest.json"
    runner = tmp_path / "validate-manifest.ps1"
    executable.write_bytes(b"synthetic executable")
    data.mkdir()
    (data / "payload.bin").write_bytes(b"synthetic data")

    script = f"""
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path (Join-Path (Join-Path $PSHOME 'Modules') 'Microsoft.PowerShell.Utility') 'Microsoft.PowerShell.Utility.psd1') -ErrorAction Stop
. '{str(script_path).replace("'", "''")}'
$executable = '{str(executable).replace("'", "''")}'
$data = '{str(data).replace("'", "''")}'
$manifestPath = '{str(manifest_path).replace("'", "''")}'
$executableHash = (Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash.ToLowerInvariant()
$dataManifest = Get-PCVRDataSha256 -Directory $data
$manifest = [ordered]@{{
    schema = 'scan2cad.pcvr.windows-build.v2'
    executable = 'Scan2CAD_VR.exe'
    executable_sha256 = $executableHash
    data_sha256 = $dataManifest.Sha256
    data_file_count = $dataManifest.FileCount
}}
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath
function Check-Manifest($label) {{
    try {{
        Assert-PCVRBuildManifest -ManifestPath $manifestPath -ExecutablePath $executable -DataDirectory $data | Out-Null
        "$label=accepted"
    }} catch {{ "$label=rejected" }}
}}
Check-Manifest 'VALID'
$unexpectedFile = Join-Path $data 'added-after-manifest.bin'
[System.IO.File]::WriteAllBytes($unexpectedFile, [System.Text.Encoding]::UTF8.GetBytes('unexpected payload'))
Check-Manifest 'UNEXPECTED_DATA_FILE'
Remove-Item -LiteralPath $unexpectedFile
Set-Content -LiteralPath (Join-Path $data 'payload.bin') -Value 'changed data'
Check-Manifest 'CHANGED_DATA'
[System.IO.File]::WriteAllBytes((Join-Path $data 'payload.bin'), [System.Text.Encoding]::UTF8.GetBytes('synthetic data'))
Set-Content -LiteralPath $executable -Value 'changed executable'
Check-Manifest 'CHANGED_EXECUTABLE'
[System.IO.File]::WriteAllBytes($executable, [System.Text.Encoding]::UTF8.GetBytes('synthetic executable'))
$manifest.schema = 'scan2cad.pcvr.windows-build.v1'
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath
Check-Manifest 'WRONG_SCHEMA'
[System.IO.File]::WriteAllText($manifestPath, '{{invalid json')
Check-Manifest 'MALFORMED_JSON'
"""
    runner.write_text(script, encoding="utf-8")
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={**os.environ, "POWERSHELL_TELEMETRY_OPTOUT": "1"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "VALID=accepted" in result.stdout
    assert "CHANGED_DATA=rejected" in result.stdout
    assert "CHANGED_EXECUTABLE=rejected" in result.stdout
    assert "WRONG_SCHEMA=rejected" in result.stdout
    assert "UNEXPECTED_DATA_FILE=rejected" in result.stdout
    assert "MALFORMED_JSON=rejected" in result.stdout
