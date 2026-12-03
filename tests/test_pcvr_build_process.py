"""Bounded process lifecycle for the Windows PCVR build helper."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_pcvr_windows.ps1"
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell")


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
@pytest.mark.parametrize(
    ("mode", "expected", "killed"),
    [
        ("success", "RESULT=", "KILLED=0"),
        ("stale", "Unity method exited successfully without the expected marker", "KILLED=0"),
        ("wrong-output", "Unity method exited successfully without the expected marker", "KILLED=0"),
        ("failure", "Unity method failed (23)", "KILLED=0"),
        ("hang", "timed out", "KILLED=4242"),
    ],
)
def test_unity_method_waits_and_fails_closed(tmp_path, mode, expected, killed):
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Assert-UnityLogMarker {")
    end = source.index("\nfunction Set-WindowsExecutableMetadata", start)
    function_source = source[start:end]
    harness = r'''
class FakeProcess {
    [int]$Id = 4242
    [int]$ExitCode
    [string]$Mode
    [int]$WaitMilliseconds
    [int]$FirstWaitMilliseconds
    FakeProcess([string]$mode) {
        $this.Mode = $mode
        $this.ExitCode = if ($mode -eq 'failure') { 23 } else { 0 }
    }
    [bool]WaitForExit([int]$milliseconds) {
        $this.WaitMilliseconds = $milliseconds
        if ($this.FirstWaitMilliseconds -eq 0) { $this.FirstWaitMilliseconds = $milliseconds }
        return $this.Mode -ne 'hang'
    }
}
$logs = Join-Path $env:PCVR_FAKE_LOGS 'build logs with spaces'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = 'test'
$project = Join-Path $logs 'Unity Project with spaces'
$UnityEditorPath = 'fake-unity.exe'
$script:FakeMode = $env:PCVR_FAKE_MODE
$script:KilledPid = 0
function Start-Process {
    param($FilePath, $ArgumentList, [switch]$PassThru, [switch]$NoNewWindow, [switch]$Wait)
    if ($Wait) { throw 'unbounded Start-Process -Wait is forbidden in this harness' }
    $log = $ArgumentList[[Array]::IndexOf($ArgumentList, '-logFile') + 1]
    $script:FakeArguments = $ArgumentList
    $log = $log.Trim('"')
    Set-Content -LiteralPath $log -Encoding UTF8 -Value 'fake diagnostic'
    if ($script:FakeMode -eq 'success') {
        Add-Content -LiteralPath $log -Value "Scan2CAD PCVR build finished at $($env:PCVR_FAKE_PLAYER)."
    } elseif ($script:FakeMode -eq 'wrong-output') {
        Add-Content -LiteralPath $log -Value "Scan2CAD PCVR build finished at $($env:PCVR_FAKE_PLAYER).other."
    }
    $script:FakeProcess = [FakeProcess]::new($script:FakeMode)
    return $script:FakeProcess
}
function Stop-UnityProcessTree {
    param($Process)
    $script:KilledPid = $Process.Id
}
try {
    $UnityTimeoutMinutes = 1
    $result = Invoke-UnityMethod -Method 'Fake.Build' -Name 'test'
    Assert-UnityLogMarker -LogPath $result -Marker "Scan2CAD PCVR build finished at $($env:PCVR_FAKE_PLAYER)."
    "RESULT=$result"
} catch {
    "ERROR=$($_.Exception.Message)"
}
"KILLED=$script:KilledPid"
"WAIT=$($script:FakeProcess.FirstWaitMilliseconds)"
$projectArgument = $script:FakeArguments[[Array]::IndexOf($script:FakeArguments, '-projectPath') + 1]
$logArgument = $script:FakeArguments[[Array]::IndexOf($script:FakeArguments, '-logFile') + 1]
"PROJECT_QUOTED=$($projectArgument.StartsWith('"') -and $projectArgument.EndsWith('"'))"
"LOG_QUOTED=$($logArgument.StartsWith('"') -and $logArgument.EndsWith('"'))"
'''
    runner = tmp_path / "invoke.ps1"
    logs = tmp_path / "logs"
    distribution = tmp_path / "retained distribution"
    player = distribution / "Scan2CAD_VR.exe"
    retained = [
        player,
        distribution / "Scan2CAD_VR_Data" / "payload.dat",
        distribution / "Scan2CAD_VR.build-manifest.json",
    ]
    for path in retained:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(path.name, encoding="utf-8")
    runner.write_text(function_source + "\n" + harness, encoding="utf-8")
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=15,
        env={**os.environ, "PCVR_FAKE_MODE": mode, "PCVR_FAKE_LOGS": str(logs), "PCVR_FAKE_PLAYER": str(player)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert expected in output
    assert killed in output
    assert "WAIT=60000" in output
    assert "PROJECT_QUOTED=True" in output
    assert "LOG_QUOTED=True" in output
    assert [path.read_text(encoding="utf-8") for path in retained] == [path.name for path in retained]
    if mode == "hang":
        assert "Log:" in output


def test_windows_pcvr_build_kills_owned_tree_without_deleting_prior_outputs():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "taskkill" in source and "/T /F" in source and "/PID $Process.Id" in source
    assert "-Wait -PassThru" not in source
    assert "Remove-Item -LiteralPath $staleArtifact" not in source
    assert "[Guid]::NewGuid().ToString('N')" in source
    assert 'Scan2CAD PCVR build finished at $exe.' in source
    assert source.index("$buildLog = Invoke-UnityMethod") < source.index(
        "Assert-UnityLogMarker -LogPath $buildLog"
    )


@pytest.mark.skipif(os.name != "nt" or POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_unity_process_tree_helper_terminates_only_test_owned_processes(tmp_path):
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Stop-UnityProcessTree {")
    end = source.index("\nfunction Invoke-UnityMethod", start)
    function_source = source[start:end]
    harness = r'''
$source = @'
using System;
using System.Diagnostics;
using System.Reflection;
using System.Threading;
class FakeUnityTree {
    static void Main(string[] args) {
        if (args.Length > 0 && args[0] == "child") { Thread.Sleep(60000); return; }
        var child = Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, "child") {
            UseShellExecute = false, CreateNoWindow = true
        });
        Console.WriteLine(child.Id);
        Console.Out.Flush();
        Thread.Sleep(60000);
    }
}
'@
$compiler = New-Object Microsoft.CSharp.CSharpCodeProvider
$parameters = New-Object System.CodeDom.Compiler.CompilerParameters
$parameters.GenerateExecutable = $true
$parameters.OutputAssembly = Join-Path $env:PCVR_FAKE_LOGS 'owned process tree.exe'
$parameters.ReferencedAssemblies.Add('System.dll') | Out-Null
$compiled = $compiler.CompileAssemblyFromSource($parameters, $source)
if ($compiled.Errors.HasErrors) { throw ($compiled.Errors | Out-String) }
$process = New-Object System.Diagnostics.Process
$process.StartInfo.FileName = $parameters.OutputAssembly
$process.StartInfo.Arguments = 'parent'
$process.StartInfo.UseShellExecute = $false
$process.StartInfo.RedirectStandardOutput = $true
if (-not $process.Start()) { throw 'Fake parent did not start.' }
$childPid = [int]$process.StandardOutput.ReadLine()
try {
    Stop-UnityProcessTree -Process $process
    if (-not $process.WaitForExit(5000)) { throw 'Fake parent remained alive after taskkill.' }
    $childAlive = $false
    try {
        $child = [System.Diagnostics.Process]::GetProcessById($childPid)
        $child.Refresh()
        $childAlive = -not $child.HasExited
        $child.Dispose()
    } catch [System.ArgumentException] { }
    if ($childAlive) { throw "Fake child $childPid remained alive after taskkill." }
    'TREE_TERMINATED=True'
} finally {
    $process.Refresh()
    if (-not $process.HasExited) { Stop-UnityProcessTree -Process $process }
    $process.Dispose()
}
'''
    runner = tmp_path / "terminate fake tree.ps1"
    runner.write_text(function_source + "\n" + harness, encoding="utf-8")
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=20,
        env={**os.environ, "PCVR_FAKE_LOGS": str(tmp_path)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "TREE_TERMINATED=True" in output
