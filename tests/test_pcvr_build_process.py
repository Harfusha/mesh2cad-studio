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


def _powershell_executable() -> str:
    if POWERSHELL is None:
        pytest.skip("Windows PowerShell is unavailable")
    return POWERSHELL


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_hash_cmdlet_is_loaded_when_module_autoload_is_disabled(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    import_line = next(line for line in source.splitlines() if line.startswith('Import-Module "$PSHOME\\Modules\\Microsoft.PowerShell.Utility'))
    runner = tmp_path / "load-utility-module.ps1"
    runner.write_text(
        "$PSModuleAutoLoadingPreference = 'None'\n"
        + import_line
        + "\nif (-not (Get-Command Get-FileHash -ErrorAction SilentlyContinue)) { throw 'Get-FileHash is unavailable' }\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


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
def test_unity_method_waits_and_fails_closed(
    tmp_path: Path, mode: str, expected: str, killed: str
) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Write-UnityLogTail {")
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
    [void]Dispose() { }
}
$logs = Join-Path $env:PCVR_FAKE_LOGS 'build logs with spaces'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = 'test'
$project = Join-Path $logs 'Unity Project with spaces'
$UnityEditorPath = 'fake-unity.exe'
$script:FakeMode = $env:PCVR_FAKE_MODE
$script:KilledPid = 0
function Start-UnityProcess {
    param($FilePath, $ArgumentList)
    $log = $ArgumentList[[Array]::IndexOf($ArgumentList, '-logFile') + 1]
    $script:FakeArguments = $ArgumentList
    $log = $log.Trim('"')
    Set-Content -LiteralPath $log -Encoding UTF8 -Value 'LOG_HEAD_SENTINEL'
    2..45 | ForEach-Object { Add-Content -LiteralPath $log -Value "fake diagnostic line $_" }
    if ($script:FakeMode -eq 'success') {
        Add-Content -LiteralPath $log -Value "Scan2CAD PCVR build finished at $($env:PCVR_FAKE_PLAYER)."
    } elseif ($script:FakeMode -eq 'wrong-output') {
        Add-Content -LiteralPath $log -Value "Scan2CAD PCVR build finished at $($env:PCVR_FAKE_PLAYER).other."
    }
    $script:FakeProcess = [FakeProcess]::new($script:FakeMode)
    return $script:FakeProcess
}
function Stop-ProcessTree {
    param($Process)
    $script:KilledPid = $Process.Id
}
try {
    $UnityTimeoutMinutes = 1
    $script:UnityDeadlineTimer = [System.Diagnostics.Stopwatch]::StartNew()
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
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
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
    wait = int(next(line.removeprefix("WAIT=") for line in output.splitlines() if line.startswith("WAIT=")))
    assert 0 < wait <= 60000, output
    assert "PROJECT_QUOTED=True" in output
    assert "LOG_QUOTED=True" in output
    assert [path.read_text(encoding="utf-8") for path in retained] == [path.name for path in retained]
    if mode == "hang":
        assert "Log:" in output
    if mode in {"stale", "wrong-output", "hang"}:
        assert "Unity log tail (last 40 lines):" in output
        assert "fake diagnostic line 45" in output
        assert "LOG_HEAD_SENTINEL" not in output


@pytest.mark.skipif(os.name != "nt" or POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_process_start_retains_native_exit_codes_in_windows_powershell_51(
    tmp_path: Path,
) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Start-UnityProcess {")
    end = source.index("\nfunction Invoke-UnityMethod", start)
    function_source = source[start:end]
    harness = r'''
if ($PSVersionTable.PSVersion.Major -ne 5) { throw "Expected Windows PowerShell 5.1, got $($PSVersionTable.PSVersion)." }
$source = @'
using System;
class ExitChild {
    static int Main(string[] args) { return Int32.Parse(args[0]); }
}
'@
$compiler = New-Object Microsoft.CSharp.CSharpCodeProvider
$parameters = New-Object System.CodeDom.Compiler.CompilerParameters
$parameters.GenerateExecutable = $true
$parameters.OutputAssembly = Join-Path $env:PCVR_EXIT_TEST_ROOT 'native exit child.exe'
$parameters.ReferencedAssemblies.Add('System.dll') | Out-Null
$compiled = $compiler.CompileAssemblyFromSource($parameters, $source)
if ($compiled.Errors.HasErrors) { throw ($compiled.Errors | Out-String) }
foreach ($expected in @(0, 23)) {
    $process = Start-UnityProcess -FilePath $parameters.OutputAssembly -ArgumentList @([string]$expected)
    try {
        if (-not $process.WaitForExit(30000)) { throw "Native child $expected timed out." }
        if ($process.ExitCode -ne $expected) { throw "Expected exit code $expected, got $($process.ExitCode)." }
    } finally { $process.Dispose() }
}
'NATIVE_EXIT_CODES=0,23'
'''
    runner = tmp_path / "native exit codes.ps1"
    runner.write_text("$ErrorActionPreference = 'Stop'\n" + function_source + "\n" + harness, encoding="utf-8")
    result = subprocess.run(
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=45,
        env={**os.environ, "PCVR_EXIT_TEST_ROOT": str(tmp_path)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "NATIVE_EXIT_CODES=0,23" in output


def test_windows_pcvr_build_kills_owned_tree_without_deleting_prior_outputs() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert "taskkill.exe" in source and "/T /F" in source and '/PID $($Process.Id)' in source
    assert "-Wait -PassThru" not in source
    assert "Remove-Item -LiteralPath $staleArtifact" not in source
    assert "[Guid]::NewGuid().ToString('N')" in source
    assert 'Scan2CAD PCVR build finished at $exe.' in source
    assert source.index("$buildLog = Invoke-UnityMethod") < source.index(
        "Assert-UnityLogMarker -LogPath $buildLog"
    )


def test_unity_methods_share_one_total_deadline() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    deadline = "$script:UnityDeadlineTimer = [System.Diagnostics.Stopwatch]::StartNew()"
    assert source.count(deadline) == 1
    assert source.index(deadline) < source.index("$buildLog = Invoke-UnityMethod")
    assert "QuestPcvrSceneBuilder.Generate" not in source
    assert "$script:UnityDeadlineTimer.Elapsed.TotalMilliseconds" in source
    assert "[DateTime]::UtcNow -ge $script:UnityDeadlineUtc" not in source


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_unity_method_does_not_start_after_shared_deadline(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Write-UnityLogTail {")
    end = source.index("\nfunction Set-WindowsExecutableMetadata", start)
    harness = r'''
class FakeTimer {
    [TimeSpan]$Elapsed
    FakeTimer([int]$milliseconds) { $this.Elapsed = [TimeSpan]::FromMilliseconds($milliseconds) }
}
$logs = Join-Path $env:PCVR_HARNESS_ROOT 'logs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = 'expired-deadline'
$script:UnityDeadlineTimer = [FakeTimer]::new(60000)
$UnityTimeoutMinutes = 1
$script:StartCalls = 0
function Start-UnityProcess { $script:StartCalls++; throw 'Unity must not start after the deadline.' }
try { Invoke-UnityMethod -Method 'Fake.Build' -Name 'expired' }
catch { "ERROR=$($_.Exception.Message)" }
"START_CALLS=$script:StartCalls"
'''
    output = _run_pcvr_harness(tmp_path, source[start:end] + "\n" + harness)
    assert "timed out" in output
    assert "START_CALLS=0" in output


def test_unity_wait_uses_remaining_shared_deadline(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Write-UnityLogTail {")
    end = source.index("\nfunction Set-WindowsExecutableMetadata", start)
    harness = r'''
class FakeProcess {
    [int]$Id = 4242
    [int]$ExitCode = 0
    [int]$WaitMilliseconds
    [bool]WaitForExit([int]$milliseconds) { $this.WaitMilliseconds = $milliseconds; return $false }
    [void]Dispose() { }
}
class FakeTimer {
    [TimeSpan]$Elapsed
    FakeTimer([int]$milliseconds) { $this.Elapsed = [TimeSpan]::FromMilliseconds($milliseconds) }
}
$logs = Join-Path $env:PCVR_DEADLINE_LOGS 'logs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$stamp = 'deadline'
$project = Join-Path $logs 'project'
$UnityEditorPath = 'fake-unity.exe'
$script:UnityDeadlineTimer = [FakeTimer]::new(55000)
$UnityTimeoutMinutes = 1
function Start-UnityProcess { $script:FakeProcess = [FakeProcess]::new(); return $script:FakeProcess }
function Stop-ProcessTree { param($Process); $script:KilledPid = $Process.Id }
try { Invoke-UnityMethod -Method 'Fake.Build' -Name 'deadline' } catch { "ERROR=$($_.Exception.Message)" }
"WAIT=$($script:FakeProcess.WaitMilliseconds)"
'''
    runner = tmp_path / "deadline.ps1"
    runner.write_text(source[start:end] + "\n" + harness, encoding="utf-8")
    result = subprocess.run(
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=15,
        env={**os.environ, "PCVR_DEADLINE_LOGS": str(tmp_path)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "timed out" in output
    wait = int(next(line.removeprefix("WAIT=") for line in output.splitlines() if line.startswith("WAIT=")))
    assert 0 < wait <= 5000, output


def test_unity_tree_termination_bounds_taskkill_and_verifies_exit() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Stop-ProcessTree {")
    end = source.index("\nfunction Write-UnityLogTail", start)
    function_source = source[start:end]
    assert "WaitForExit(5000)" in function_source
    assert ".Kill()" in function_source
    assert "WaitForExit(1000)" in function_source
    assert "Process tree" in function_source
    assert "taskkill failed" in function_source


def test_unity_tree_termination_checks_live_process_identity_before_taskkill() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Stop-ProcessTree {")
    end = source.index("\nfunction Write-UnityLogTail", start)
    function_source = source[start:end]
    guard = function_source.index("[System.Diagnostics.Process]::GetProcessById($Process.Id)")
    taskkill = function_source.index("[System.Diagnostics.Process]::Start($startInfo)")
    assert guard < taskkill
    assert "$Process.HasExited" in function_source[:taskkill]
    assert "$currentProcess.StartTime -ne $expectedStartTime" in function_source[:taskkill]
    assert "refusing taskkill" in function_source[:taskkill]
    assert "descendant state cannot be confirmed stopped" in function_source[:taskkill]


def _pcvr_artifacts(directory: Path, value: bytes | None = None) -> list[bytes]:
    paths = [
        directory / "Scan2CAD_VR.exe",
        directory / "Scan2CAD_VR_Data" / "payload.dat",
        directory / "Scan2CAD_VR.build-manifest.json",
    ]
    if value is not None:
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
    return [path.read_bytes() for path in paths]


def _run_pcvr_harness(tmp_path: Path, script: str) -> str:
    runner = tmp_path / "pcvr harness.ps1"
    runner.write_text("$ErrorActionPreference = 'Stop'\n" + script, encoding="utf-8")
    result = subprocess.run(
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "PCVR_HARNESS_ROOT": str(tmp_path)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    return output


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
@pytest.mark.skipif(shutil.which("git") is None, reason="Git is unavailable")
def test_source_provenance_tracks_commit_and_dirty_tree(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    marker = "function Get-SourceProvenance {"
    assert marker in source, "PCVR build manifest must bind the output to its source revision"
    assert "source_commit = $sourceProvenance.source_commit" in source
    assert "source_dirty = $sourceDirty" in source
    assert "schema = 'scan2cad.pcvr.windows-build.v3'" in source
    assert "payload_file_count = $payload.FileCount" in source
    assert "payload_sha256 = $payload.Sha256" in source
    assert "[switch]$RequireCleanSource" in source
    assert source.index("$sourceProvenance = Get-SourceProvenance") < source.index(
        "$buildLog = Invoke-UnityMethod"
    )
    assert source.index("$payload = Get-PCVRPayloadSha256") < source.index(
        "$publishProvenance = Get-SourceProvenance"
    ) < source.index("$manifest = [ordered]@{")
    assert "$sourceDirty = $sourceProvenance.source_dirty -or $publishProvenance.source_dirty" in source
    assert source.index("$publishProvenance = Get-SourceProvenance") < source.index(
        "Publish-PCVRBuild -StageDir"
    )
    publication_start = source.index("function Publish-PCVRBuild {")
    publication_end = source.index("\nfunction Invoke-BackendSmoke", publication_start)
    publication = source[publication_start:publication_end]
    first_source_guard = publication.index("Get-SourceProvenance -RepositoryRoot $RepositoryRoot")
    second_source_guard = publication.rindex("Get-SourceProvenance -RepositoryRoot $RepositoryRoot")
    previous_move = publication.index("[System.IO.Directory]::Move($distFull, $previousFull)")
    stage_move = publication.index("[System.IO.Directory]::Move($stageFull, $distFull)")
    manifest_publish = publication.index("[System.IO.File]::Move($PendingManifest, $ManifestFile)")
    assert first_source_guard < previous_move
    assert stage_move < second_source_guard < manifest_publish
    start = source.index(marker)
    end = source.index("\n$project = Join-Path $root 'pcvr'", start)
    repository = tmp_path / "source repository"
    repository.mkdir()
    subprocess.run(["git", "init", str(repository)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(repository), "config", "user.name", "PCVR test"], check=True)
    subprocess.run(["git", "-C", str(repository), "config", "user.email", "pcvr-test@example.invalid"], check=True)
    tracked_file = repository / "source.txt"
    tracked_file.write_text("committed source\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
    subprocess.run(["git", "-C", str(repository), "commit", "-m", "test source"], check=True, capture_output=True, text=True)
    expected_commit = subprocess.run(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    output = _run_pcvr_harness(tmp_path, source[start:end] + r'''
$repo = Join-Path $env:PCVR_HARNESS_ROOT 'source repository'
$clean = Get-SourceProvenance -RepositoryRoot $repo -RequireCleanSource
"CLEAN=$($clean.source_commit)|$($clean.source_dirty)"
Set-Content -LiteralPath (Join-Path $repo 'source.txt') -Value 'modified source'
Set-Content -LiteralPath (Join-Path $repo 'untracked.txt') -Value 'untracked'
$dirty = Get-SourceProvenance -RepositoryRoot $repo
"DIRTY=$($dirty.source_commit)|$($dirty.source_dirty)"
try { Get-SourceProvenance -RepositoryRoot $repo -RequireCleanSource }
catch { "REJECT_DIRTY=$($_.Exception.Message)" }
try { Get-SourceProvenance -RepositoryRoot $repo -ExpectedCommit $clean.source_commit -RequireCleanSource }
catch { "REJECT_DIRTY_PUBLICATION=$($_.Exception.Message)" }
Remove-Item -LiteralPath (Join-Path $repo 'untracked.txt')
& git -C $repo add source.txt
& git -C $repo commit -m 'move candidate' | Out-Null
try { Get-SourceProvenance -RepositoryRoot $repo -ExpectedCommit $clean.source_commit -RequireCleanSource }
catch { "REJECT_MOVED=$($_.Exception.Message)" }
''')
    assert f"CLEAN={expected_commit}|False" in output
    assert f"DIRTY={expected_commit}|True" in output
    assert "REJECT_DIRTY=PCVR source tree is dirty before Unity launch:" in output
    assert "REJECT_DIRTY_PUBLICATION=PCVR source tree is dirty before publication:" in output
    assert "REJECT_MOVED=PCVR source commit changed during the build:" in output


def test_clean_source_build_uses_committed_scene_without_project_configuration_writes() -> None:
    script = SCRIPT.read_text(encoding="utf-8")
    scene_gate = script.index("$committedScene = 'pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity'")
    assert scene_gate < script.index("$settings = Join-Path $project")
    assert "git -C $root ls-files --error-unmatch -- $committedScene" in script

    dispatch_start = script.index("$scene = Join-Path $project 'Assets/Scenes/Scan2CADQuestPCVR.unity'")
    dispatch_end = script.index("$previousPackageVersion = $env:SCAN2CAD_PCVR_VERSION", dispatch_start)
    dispatch = script[dispatch_start:dispatch_end]
    strict_start = dispatch.index("$buildMethod = if ($RequireCleanSource)")
    default_start = dispatch.index("} else {", strict_start)
    assert "BuildWindowsFromSource" in dispatch[strict_start:default_start]
    assert "QuestPcvrSceneBuilder.Generate" not in dispatch
    assert "Scan2CAD.EditorTools.QuestPcvrBuild.BuildWindows'" in dispatch[default_start:]
    assert "Assert-UnityLogMarker -LogPath $buildLog -Marker 'Scan2CAD PCVR source/scene preflight passed.'" in script

    builder = (ROOT / "pcvr" / "Assets" / "Scan2CAD" / "Editor" / "QuestPcvrBuild.cs").read_text(
        encoding="utf-8"
    )
    strict_start = builder.index("public static void BuildWindowsFromSource()")
    core_start = builder.index("private static void BuildWindowsCore", strict_start)
    strict_entry = builder[strict_start:core_start]
    settings_start = builder.index("private static void ValidateCurrentProjectSettings", core_start)
    build_core = builder[core_start:settings_start]
    settings_check = builder[settings_start:]
    assert "BuildWindowsCore(configureProject: false)" in strict_entry
    assert "if (configureProject)" in build_core
    assert "EnsureWindowsOpenXR();" in build_core
    assert "Validate();" in build_core
    assert "ValidateCurrentProjectSettings(version);" in build_core
    assert "PlayerSettings.companyName != CompanyName" in settings_check
    assert "PlayerSettings.productName != ProductName" in settings_check
    assert "PlayerSettings.bundleVersion != version" in settings_check


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
@pytest.mark.skipif(shutil.which("git") is None, reason="Git is unavailable")
@pytest.mark.parametrize("dirty_at_hash", [False, True])
def test_clean_player_publication_verifies_source_after_full_hash(
    tmp_path: Path, dirty_at_hash: bool
) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    repository = tmp_path / "source repository"
    scene = repository / "pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity"
    scene.parent.mkdir(parents=True)
    scene.write_text("committed scene\n", encoding="utf-8")
    (repository / ".gitignore").write_text("dist/\npcvr/BuildLogs/\n", encoding="utf-8")
    git = ["git", "-C", str(repository)]
    subprocess.run([*git, "init"], check=True, capture_output=True)
    subprocess.run(
        [*git, "add", ".gitignore", "pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity"], check=True
    )
    subprocess.run(
        [*git, "-c", "user.name=PCVR test", "-c", "user.email=pcvr-test@example.invalid",
         "commit", "-m", "committed scene"], check=True, capture_output=True,
    )
    expected_commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    published = repository / "dist/pcvr"
    retained = _pcvr_artifacts(published, b"prior player")

    def section(start: str, end: str) -> str:
        begin = source.index(start)
        return source[begin : source.index(end, begin + 1)]

    script = (
        section("Import-Module ", "\n$root =")
        + "\n"
        + section("function Get-SourceProvenance {", "\n$settings =")
        + "\n"
        + section("function Assert-UnityLogMarker {", "\nfunction Invoke-UnityMethod")
        + "\n"
        + section("function Publish-PCVRBuild {", "\nfunction Invoke-BackendSmoke")
        + "\n"
        + source[source.index("function Set-WindowsExecutableMetadata {") :]
    )
    (tmp_path / "wrapper body.ps1").write_text(script, encoding="utf-8")
    helper = ROOT / "scripts/pcvr_build_manifest.ps1"
    output = _run_pcvr_harness(
        tmp_path,
        f". '{str(helper).replace(chr(39), chr(39) * 2)}'\n"
        f"$dirtyAtHash = {'$true' if dirty_at_hash else '$false'}\n"
        + r'''
$root = Join-Path $env:PCVR_HARNESS_ROOT 'source repository'
$logs = Join-Path $root 'pcvr/BuildLogs'
$null = New-Item -ItemType Directory -Path $logs
$stamp = 'provenance-test'
$version = '6000.5.4f1'
$editorVersion = $version
$packageVersion = '0.6.0'
$UnityTimeoutMinutes = 120
$RequireCleanSource = $true
$SkipBackendSmoke = $true
function Invoke-UnityMethod {
    param([string]$Method, [string]$Name)
    if ($Method -ne 'Scan2CAD.EditorTools.QuestPcvrBuild.BuildWindowsFromSource' -or $Name -ne 'build') {
        throw "Unexpected Unity operation: $Method $Name"
    }
    $stage = Join-Path $root "dist/.pcvr-build-$($env:SCAN2CAD_PCVR_BUILD_ID)"
    $data = Join-Path $stage 'Scan2CAD_VR_Data'
    $null = New-Item -ItemType Directory -Path $data -Force
    $player = Join-Path $stage 'Scan2CAD_VR.exe'
    Copy-Item -LiteralPath (Join-Path $env:WINDIR 'System32/where.exe') -Destination $player
    Set-Content -LiteralPath (Join-Path $stage 'UnityPlayer.dll') -Value 'test runtime'
    Set-Content -LiteralPath (Join-Path $data 'data.bin') -Value 'test player data'
    $log = Join-Path $logs 'unity-build.log'
    @('Scan2CAD PCVR source/scene preflight passed.',
      "Scan2CAD PCVR build finished at $player.") | Set-Content -LiteralPath $log
    return $log
}
$digestFunction = (Get-Command Get-PCVRPayloadSha256).ScriptBlock
function Get-PCVRPayloadSha256 {
    param($Directory, $DeadlineTimer, $TimeoutMilliseconds)
    $payload = & $digestFunction -Directory $Directory -DeadlineTimer $DeadlineTimer -TimeoutMilliseconds $TimeoutMilliseconds
    if ($dirtyAtHash) {
        Add-Content -LiteralPath (Join-Path $root 'pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity') -Value 'changed during hash'
    }
    return $payload
}
try {
    & (Join-Path $env:PCVR_HARNESS_ROOT 'wrapper body.ps1')
    if ($dirtyAtHash) { throw 'Dirty player unexpectedly published' }
    $commit = & git -C $root rev-parse HEAD
    $manifest = Assert-PCVRBuildManifest -Directory (Join-Path $root 'dist/pcvr') -ExpectedSourceCommit $commit
    "VERIFIED=$($manifest.schema)|$($manifest.source_commit)|$($manifest.source_dirty)|$($manifest.payload_file_count)"
} catch {
    if (-not $dirtyAtHash -or $_.Exception.Message -notlike 'PCVR source tree is dirty before publication:*') { throw }
    'DIRTY_REJECTED'
}
''',
    )
    if dirty_at_hash:
        assert "DIRTY_REJECTED" in output
        assert _pcvr_artifacts(published) == retained
        assert not list((repository / "pcvr/BuildLogs").glob("*-manifest.json*"))
    else:
        assert f"VERIFIED=scan2cad.pcvr.windows-build.v3|{expected_commit}|False|3" in output
        assert (published / "Scan2CAD_VR.build-manifest.json").read_bytes() == (
            repository / "pcvr/BuildLogs/provenance-test-build-manifest.json"
        ).read_bytes()


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_pcvr_payload_hash_is_stable_and_covers_paths_and_contents(tmp_path):
    manifest_script = ROOT / "scripts" / "pcvr_build_manifest.ps1"
    source = manifest_script.read_text(encoding="utf-8")
    marker = "function Get-PCVRPayloadSha256 {"
    assert marker in source
    helper = source[source.index(marker) :]

    files = {
        "textures/albedo.bin": b"albedo-data",
        "Scan2CAD_VR_Data.dll": b"runtime-data",
    }
    directories = [tmp_path / name for name in ("first", "different-content", "different-path", "reverse-order")]
    for directory in directories:
        directory.mkdir()
    for relative_path, contents in files.items():
        (directories[0] / relative_path).parent.mkdir(parents=True, exist_ok=True)
        (directories[0] / relative_path).write_bytes(contents)
    for relative_path, contents in files.items():
        (directories[1] / relative_path).parent.mkdir(parents=True, exist_ok=True)
        (directories[1] / relative_path).write_bytes(
            contents + b"changed" if relative_path == "textures/albedo.bin" else contents
        )
    for relative_path, contents in files.items():
        renamed_path = relative_path.replace("albedo.bin", "basecolor.bin")
        (directories[2] / renamed_path).parent.mkdir(parents=True, exist_ok=True)
        (directories[2] / renamed_path).write_bytes(contents)
    for relative_path, contents in reversed(list(files.items())):
        (directories[3] / relative_path).parent.mkdir(parents=True, exist_ok=True)
        (directories[3] / relative_path).write_bytes(contents)

    output = _run_pcvr_harness(
        tmp_path,
        helper
        + r'''
$root = $env:PCVR_HARNESS_ROOT
$original = Get-PCVRPayloadSha256 -Directory (Join-Path $root 'first')
$content = Get-PCVRPayloadSha256 -Directory (Join-Path $root 'different-content')
$path = Get-PCVRPayloadSha256 -Directory (Join-Path $root 'different-path')
$order = Get-PCVRPayloadSha256 -Directory (Join-Path $root 'reverse-order')
$timer = [System.Diagnostics.Stopwatch]::StartNew()
Start-Sleep -Milliseconds 5
try {
    Get-PCVRPayloadSha256 -Directory (Join-Path $root 'first') -DeadlineTimer $timer -TimeoutMilliseconds 1 | Out-Null
    "DEADLINE_ABORTED=False"
} catch {
    "DEADLINE_ABORTED=$($_.Exception.Message.Contains('shared build deadline'))"
}
"HASH_ORIGINAL=$($original.Sha256)"
"HASH_CONTENT=$($content.Sha256)"
"HASH_PATH=$($path.Sha256)"
"HASH_ORDER=$($order.Sha256)"
"FILE_COUNT=$($original.FileCount)"
''',
    )
    hashes = {
        line.split("=", 1)[0]: line.split("=", 1)[1]
        for line in output.splitlines()
        if line.startswith("HASH_")
    }
    assert set(hashes) == {"HASH_ORIGINAL", "HASH_CONTENT", "HASH_PATH", "HASH_ORDER"}
    assert all(len(value) == 64 and value == value.lower() for value in hashes.values())
    assert hashes["HASH_ORIGINAL"] == hashes["HASH_ORDER"]
    assert hashes["HASH_ORIGINAL"] != hashes["HASH_CONTENT"]
    assert hashes["HASH_ORIGINAL"] != hashes["HASH_PATH"]
    assert "FILE_COUNT=2" in output.splitlines()
    assert "DEADLINE_ABORTED=True" in output.splitlines()


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
@pytest.mark.skipif(shutil.which("git") is None, reason="Git is unavailable")
def test_failed_unity_build_is_confined_to_stage(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    subprocess.run(["git", "init", str(tmp_path)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "PCVR test"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "pcvr-test@example.invalid"], check=True)
    (tmp_path / "source.txt").write_text("committed source\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "source.txt"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "test source"], check=True, capture_output=True, text=True)
    start = source.index("function Assert-UnityLogMarker {")
    end = source.index("\nfunction Invoke-UnityMethod", start)
    wrapper = tmp_path / "wrapper body.ps1"
    provenance_start = source.index("function Get-SourceProvenance {")
    provenance_end = source.index("\n$project = Join-Path $root 'pcvr'", provenance_start)
    wrapper.write_text(
        source[provenance_start:provenance_end] + "\n" + source[source.index("\n$distRoot =") + 1 :],
        encoding="utf-8",
    )
    published = tmp_path / "dist" / "pcvr"
    retained = _pcvr_artifacts(published, b"published")

    output = _run_pcvr_harness(tmp_path, source[start:end] + r'''
$root = $env:PCVR_HARNESS_ROOT
$project = Join-Path $root 'pcvr'
$logs = Join-Path $project 'BuildLogs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$sceneAsset = 'Assets/Scenes/Scan2CADQuestPCVR.unity'
$fakeScene = Join-Path $project $sceneAsset
New-Item -ItemType Directory -Path (Split-Path -Parent $fakeScene) -Force | Out-Null
Set-Content -LiteralPath $fakeScene -Value 'test scene'
$stamp = 'test'
$buildId = '1234567890abcdef1234567890abcdef'
$packageVersion = '0.6.0'
$env:SCAN2CAD_PCVR_VERSION = 'retained-version'
$env:SCAN2CAD_PCVR_BUILD_ID = 'retained-id'
function Invoke-UnityMethod {
    param($Method, $Name)
    if ($Name -ne 'build') { throw "Unexpected Unity operation: $Name" }
    $outputDir = Join-Path $root "dist/.pcvr-build-$($env:SCAN2CAD_PCVR_BUILD_ID)"
    [void][IO.Directory]::CreateDirectory($outputDir)
    [IO.File]::WriteAllBytes((Join-Path $outputDir 'Scan2CAD_VR.exe'), [byte[]]@(1, 2, 3))
    throw 'partial fake build failed'
}
try { & (Join-Path $root 'wrapper body.ps1') }
catch {
    if ($_.Exception.Message -notlike '*partial fake build failed*') { throw }
    'FAILED_WITH_PARTIAL_STAGE'
}
"RESTORED=$($env:SCAN2CAD_PCVR_VERSION),$($env:SCAN2CAD_PCVR_BUILD_ID)"
''')
    assert "FAILED_WITH_PARTIAL_STAGE" in output
    assert "RESTORED=retained-version,retained-id" in output
    assert _pcvr_artifacts(published) == retained
    stage_exe, = (tmp_path / "dist").glob(".pcvr-build-*/Scan2CAD_VR.exe")
    assert stage_exe.read_bytes() == bytes([1, 2, 3])


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
@pytest.mark.parametrize("archive_conflict", [False, True])
def test_pcvr_publication_keeps_complete_output_on_success_or_rollback(
    tmp_path: Path, archive_conflict: bool
) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Publish-PCVRBuild {")
    end = source.index("\nfunction Set-WindowsExecutableMetadata", start)
    dist = tmp_path / "dist"
    published = dist / "pcvr"
    build_id = "1234567890abcdef1234567890abcdef"
    stage = dist / f".pcvr-build-{build_id}"
    previous = dist / f".pcvr-previous-{build_id}"
    old_artifacts = _pcvr_artifacts(published, b"old publication")
    new_artifacts = _pcvr_artifacts(stage, b"new publication")
    final_receipt = tmp_path / "build-manifest.json"
    pending_receipt = tmp_path / "build-manifest.json.pending"
    pending_receipt.write_bytes(b"new archive receipt")
    if archive_conflict:
        final_receipt.mkdir()
        (final_receipt / "existing.txt").write_bytes(b"existing receipt")

    output = _run_pcvr_harness(tmp_path, source[start:end] + r'''
$root = $env:PCVR_HARNESS_ROOT
$distRoot = Join-Path $root 'dist'
$id = '1234567890abcdef1234567890abcdef'
try {
    Publish-PCVRBuild -StageDir (Join-Path $distRoot ".pcvr-build-$id") `
        -DistDir (Join-Path $distRoot 'pcvr') -PreviousDir (Join-Path $distRoot ".pcvr-previous-$id") `
        -PendingManifest (Join-Path $root 'build-manifest.json.pending') `
        -ManifestFile (Join-Path $root 'build-manifest.json')
    'PUBLISH_SUCCEEDED'
} catch { "PUBLISH_FAILED=$($_.Exception.Message)" }
''')
    assert not previous.exists(), output
    if archive_conflict:
        assert "PUBLISH_FAILED=" in output and "Previous distribution restored." in output
        assert _pcvr_artifacts(published) == old_artifacts
        assert _pcvr_artifacts(stage) == new_artifacts
        assert (final_receipt / "existing.txt").read_bytes() == b"existing receipt"
        assert pending_receipt.read_bytes() == b"new archive receipt"
    else:
        assert "PUBLISH_SUCCEEDED" in output
        assert _pcvr_artifacts(published) == new_artifacts
        assert final_receipt.read_bytes() == b"new archive receipt"
        assert not stage.exists() and not pending_receipt.exists()


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_pcvr_publication_can_preserve_previous_distribution(tmp_path: Path) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Publish-PCVRBuild {")
    end = source.index("\nfunction Set-WindowsExecutableMetadata", start)
    dist = tmp_path / "dist"
    published = dist / "pcvr"
    build_id = "1234567890abcdef1234567890abcdef"
    stage = dist / f".pcvr-build-{build_id}"
    previous = dist / f".pcvr-previous-{build_id}"
    old_artifacts = _pcvr_artifacts(published, b"old publication")
    new_artifacts = _pcvr_artifacts(stage, b"new publication")
    final_receipt = tmp_path / "build-manifest.json"
    pending_receipt = tmp_path / "build-manifest.json.pending"
    pending_receipt.write_bytes(b"new archive receipt")

    output = _run_pcvr_harness(tmp_path, source[start:end] + r'''
$root = $env:PCVR_HARNESS_ROOT
$distRoot = Join-Path $root 'dist'
$id = '1234567890abcdef1234567890abcdef'
Publish-PCVRBuild -StageDir (Join-Path $distRoot ".pcvr-build-$id") `
    -DistDir (Join-Path $distRoot 'pcvr') -PreviousDir (Join-Path $distRoot ".pcvr-previous-$id") `
    -PendingManifest (Join-Path $root 'build-manifest.json.pending') `
    -ManifestFile (Join-Path $root 'build-manifest.json') -PreservePrevious
''')
    assert previous.exists(), output
    assert _pcvr_artifacts(previous) == old_artifacts
    assert _pcvr_artifacts(published) == new_artifacts
    assert final_receipt.read_bytes() == b"new archive receipt"
    assert not stage.exists() and not pending_receipt.exists()


@pytest.mark.skipif(os.name != "nt" or POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_unity_process_tree_helper_terminates_only_test_owned_processes(
    tmp_path: Path,
) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("function Stop-ProcessTree {")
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
    Stop-ProcessTree -Process $process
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
    if (-not $process.HasExited) { Stop-ProcessTree -Process $process }
    $process.Dispose()
}
'''
    runner = tmp_path / "terminate fake tree.ps1"
    runner.write_text(function_source + "\n" + harness, encoding="utf-8")
    result = subprocess.run(
        [_powershell_executable(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner)],
        capture_output=True,
        text=True,
        timeout=20,
        env={**os.environ, "PCVR_FAKE_LOGS": str(tmp_path)},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "TREE_TERMINATED=True" in output


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_backend_smoke_uses_remaining_shared_deadline_and_kills_timeout(tmp_path):
    source = SCRIPT.read_text(encoding="utf-8")
    marker = "function Invoke-BackendSmoke {"
    assert marker in source, "PCVR backend smoke must use a bounded process helper"
    start = source.index(marker)
    end = source.index("\nfunction ", start + len(marker))
    function_source = source[start:end]
    harness = r'''
class FakeTimer {
    [TimeSpan]$Elapsed
    FakeTimer([int]$milliseconds) { $this.Elapsed = [TimeSpan]::FromMilliseconds($milliseconds) }
}
class FakeProcess {
    [int]$Id = 4242
    [int]$WaitMilliseconds
    [bool]WaitForExit([int]$milliseconds) { $this.WaitMilliseconds = $milliseconds; return $false }
    [void]Dispose() { }
}
$script:UnityDeadlineTimer = [FakeTimer]::new(58500)
$UnityTimeoutMinutes = 1
$script:FakeProcess = [FakeProcess]::new()
$script:KilledPid = 0
function Start-UnityProcess { param($FilePath, $ArgumentList); return $script:FakeProcess }
function Stop-ProcessTree { param($Process); $script:KilledPid = $Process.Id }
try { Invoke-BackendSmoke -PythonPath 'fake-python.exe' -ScriptPath 'fake-smoke.py' }
catch { "ERROR=$($_.Exception.Message)" }
"WAIT_MS=$($script:FakeProcess.WaitMilliseconds)|KILLED=$script:KilledPid"
'''
    output = _run_pcvr_harness(tmp_path, function_source + harness)
    assert "ERROR=Backend API smoke timed out" in output
    assert "WAIT_MS=1500|KILLED=4242" in output
    assert "& python (Join-Path $root 'scripts\\verify_pcvr_backend.py')" not in source
    assert "Invoke-BackendSmoke -PythonPath" in source


@pytest.mark.skipif(POWERSHELL is None, reason="Windows PowerShell is unavailable")
def test_backend_smoke_does_not_start_after_shared_deadline(tmp_path):
    source = SCRIPT.read_text(encoding="utf-8")
    marker = "function Invoke-BackendSmoke {"
    assert marker in source, "PCVR backend smoke must use a bounded process helper"
    start = source.index(marker)
    end = source.index("\nfunction ", start + len(marker))
    function_source = source[start:end]
    harness = r'''
class FakeTimer {
    [TimeSpan]$Elapsed
    FakeTimer([int]$milliseconds) { $this.Elapsed = [TimeSpan]::FromMilliseconds($milliseconds) }
}
$script:UnityDeadlineTimer = [FakeTimer]::new(60000)
$UnityTimeoutMinutes = 1
$script:StartCalls = 0
function Start-UnityProcess { $script:StartCalls++; throw 'Backend smoke must not start after the deadline.' }
try { Invoke-BackendSmoke -PythonPath 'fake-python.exe' -ScriptPath 'fake-smoke.py' }
catch { "ERROR=$($_.Exception.Message)" }
"STARTS=$script:StartCalls"
'''
    output = _run_pcvr_harness(tmp_path, function_source + harness)
    assert "ERROR=Backend API smoke timed out before it could start" in output
    assert "STARTS=0" in output
