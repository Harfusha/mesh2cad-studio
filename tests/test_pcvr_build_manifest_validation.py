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
def test_pcvr_build_manifest_validator_accepts_only_matching_schema_and_hashes(tmp_path: Path) -> None:
    script_path = ROOT / "scripts" / "pcvr_build_manifest.ps1"
    builder_source = (ROOT / "scripts" / "build_pcvr_windows.ps1").read_text(
        encoding="utf-8"
    )
    assert re.search(r"executable\s*=\s*'Scan2CAD_VR\.exe'", builder_source)
    distribution = tmp_path / "distribution"
    executable = distribution / "Scan2CAD_VR.exe"
    data = distribution / "Scan2CAD_VR_Data"
    manifest_path = distribution / "Scan2CAD_VR.build-manifest.json"
    runner = tmp_path / "validate-manifest.ps1"
    distribution.mkdir()
    executable.write_bytes(b"synthetic executable")
    (distribution / "UnityPlayer.dll").write_bytes(b"synthetic Unity runtime")
    managed = distribution / "MonoBleedingEdge" / "EmbedRuntime"
    managed.mkdir(parents=True)
    (managed / "mono-2.0-bdwgc.dll").write_bytes(b"synthetic Mono runtime")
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
$distribution = Split-Path -Parent $executable
$staging = Join-Path (Split-Path -Parent $distribution) 'staged'
$revision = 'a' * 40
$payload = Get-PCVRPayloadSha256 -Directory $distribution
$manifest = [ordered]@{{
    schema = 'scan2cad.pcvr.windows-build.v3'
    executable = 'Scan2CAD_VR.exe'
    executable_sha256 = $executableHash
    payload_sha256 = $payload.Sha256
    payload_file_count = $payload.FileCount
    source_commit = $revision
    source_dirty = $false
}}
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath
function Check-Manifest($label) {{
    try {{
        Assert-PCVRBuildManifest -Directory $distribution -ExpectedSourceCommit $revision | Out-Null
        "$label=accepted"
    }} catch {{ "$label=rejected" }}
}}
Check-Manifest 'VALID'
$null = New-Item -ItemType Directory -Path $staging
Copy-PCVRPayload -SourceDirectory $distribution -StagingDirectory $staging -ExpectedSourceCommit $revision
$verifiedStage = Assert-PCVRBuildManifest -Directory $staging -ExpectedSourceCommit $revision
"STAGED=$($verifiedStage.payload_sha256 -eq $payload.Sha256)"
"NESTED_RUNTIME=$(Test-Path -LiteralPath (Join-Path $staging 'MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll') -PathType Leaf)"
$runtime = Join-Path (Split-Path -Parent $executable) 'UnityPlayer.dll'
Set-Content -LiteralPath $runtime -Value 'changed runtime'
Check-Manifest 'CHANGED_RUNTIME'
Remove-Item -LiteralPath $runtime
Check-Manifest 'MISSING_RUNTIME'
[System.IO.File]::WriteAllBytes($runtime, [System.Text.Encoding]::UTF8.GetBytes('synthetic Unity runtime'))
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
$manifest.source_dirty = $true
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath
Check-Manifest 'DIRTY_SOURCE'
$manifest.source_dirty = $false
$manifest.schema = 'scan2cad.pcvr.windows-build.v2'
$manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath
Check-Manifest 'WRONG_SCHEMA'
[System.IO.File]::WriteAllText($manifestPath, '{{invalid json')
Check-Manifest 'MALFORMED_JSON'
"""
    runner.write_text(script, encoding="utf-8")
    assert POWERSHELL is not None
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
    assert "STAGED=True" in result.stdout
    assert "NESTED_RUNTIME=True" in result.stdout
    assert "CHANGED_RUNTIME=rejected" in result.stdout
    assert "MISSING_RUNTIME=rejected" in result.stdout
    assert "DIRTY_SOURCE=rejected" in result.stdout
    assert "CHANGED_DATA=rejected" in result.stdout
    assert "CHANGED_EXECUTABLE=rejected" in result.stdout
    assert "WRONG_SCHEMA=rejected" in result.stdout
    assert "UNEXPECTED_DATA_FILE=rejected" in result.stdout
    assert "MALFORMED_JSON=rejected" in result.stdout
