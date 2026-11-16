# Reproduce the three GitHub Actions jobs on a local Windows developer machine.
# The script always writes an attributable JSON summary even when tests fail.
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\run_local_ci.ps1
#        pwsh -File .\scripts\run_local_ci.ps1 -Quick
[CmdletBinding()]
param(
    [switch]$Quick,
    [switch]$SkipBrowserInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $repo
$reportDir = Join-Path $repo 'reports'
New-Item -ItemType Directory -Path $reportDir -Force | Out-Null
$steps = [ordered]@{}
$transcriptStarted = $false
$unexpectedFailure = $null

function Invoke-CiStep {
    param(
        [Parameter(Mandatory=$true)][string]$Label,
        [Parameter(Mandatory=$true)][string]$Executable,
        [Parameter(Mandatory=$true)][string[]]$Arguments
    )
    Write-Host ("[scan2cad-ci] " + $Label + ": " + $Executable + " " + ($Arguments -join ' '))
    $command = Get-Command $Executable -ErrorAction SilentlyContinue
    if ($null -eq $command) {
        $script:steps[$Label] = 'MISSING_EXECUTABLE'
        Write-Warning ("Missing prerequisite for " + $Label + ": " + $Executable)
        return $false
    }
    try {
        & $Executable @Arguments
        $exitCode = $LASTEXITCODE
        if ($exitCode -ne 0) {
            $script:steps[$Label] = "FAILED_EXIT_$exitCode"
            Write-Warning ("Step failed: " + $Label + " (" + $exitCode + ")")
            return $false
        }
        $script:steps[$Label] = 'PASSED'
        return $true
    }
    catch {
        $script:steps[$Label] = 'EXCEPTION'
        Write-Warning ("Step threw: " + $Label + " " + $_.Exception.Message)
        return $false
    }
}

$commit = 'UNKNOWN'
try {
    $gitCommand = Get-Command git -ErrorAction SilentlyContinue
    if ($null -ne $gitCommand) {
        $commitValue = (& git rev-parse HEAD 2>$null)
        if ($LASTEXITCODE -eq 0 -and $commitValue) {
            $commit = ($commitValue | Select-Object -First 1).Trim()
        }
    }
}
catch {
    $commit = 'UNKNOWN'
}
$workingTreeStatus = 'UNKNOWN'
if ($commit -notmatch '^[0-9a-fA-F]{40}$') {
    $steps['source-revision'] = 'MISSING_GIT_SHA'
}
else {
    try {
        # Generated files under reports/ are gitignored. A successful test of
        # modified source must never be attributed to the clean HEAD commit.
        $statusOutput = @(& git status --porcelain --untracked-files=normal 2>$null)
        if ($LASTEXITCODE -ne 0) {
            $steps['source-worktree'] = 'GIT_STATUS_FAILED'
        }
        elseif ($statusOutput.Count -gt 0) {
            $workingTreeStatus = 'DIRTY'
            $steps['source-worktree'] = 'DIRTY'
        }
        else {
            $workingTreeStatus = 'CLEAN'
        }
    }
    catch {
        $steps['source-worktree'] = 'GIT_STATUS_FAILED'
    }
}

try {
    try {
        Start-Transcript -Path (Join-Path $reportDir 'local-ci-transcript.txt') -Force | Out-Null
        $transcriptStarted = $true
    }
    catch {
        $steps['transcript'] = 'UNAVAILABLE'
        Write-Warning ("Transcript unavailable: " + $_.Exception.Message)
    }

    Write-Host ("[scan2cad-ci] Source SHA: " + $commit)
    Write-Host ("[scan2cad-ci] Machine: " + [Environment]::MachineName)
    Write-Host ("[scan2cad-ci] Quick smoke: " + [bool]$Quick)

    $env:SCAN2CAD_REQUIRE_BROWSER_E2E = if ($Quick) { '0' } else { '1' }
    $dependenciesOk = Invoke-CiStep 'uv-sync' 'uv' @('sync', '--locked', '--extra', 'test', '--extra', 'gpu')
    if ($dependenciesOk) {
        if (-not $Quick -and -not $SkipBrowserInstall) {
            [void](Invoke-CiStep 'playwright-chromium' 'uv' @('run', '--locked', 'playwright', 'install', 'chromium'))
        }
        if ($Quick) {
            $selected = @(
                'tests/test_photo_projection.py',
                'tests/test_photo_topology_roi.py',
                'tests/test_photo_pose_ui.py',
                'tests/test_performance_and_scheduling.py',
                'tests/regression/test_gpu_precision.py',
                'tests/test_gpu_knn.py'
            )
            $args = @('run', '--locked', 'pytest', '-q', '--no-testmon', '-m', 'not browser',
                      '--junitxml=reports/local-ci-junit.xml') + $selected
            [void](Invoke-CiStep 'python-selected-tests' 'uv' $args)
        }
        else {
            [void](Invoke-CiStep 'python-non-browser-suite' 'uv' @(
                'run', '--locked', 'pytest', '-q', '--no-testmon', '-m', 'not browser',
                '--junitxml=reports/local-ci-non-browser.xml'
            ))
            [void](Invoke-CiStep 'python-browser-suite' 'uv' @(
                'run', '--locked', 'pytest', '-q', '--no-testmon', '-m', 'browser',
                '--junitxml=reports/local-ci-browser.xml'
            ))
        }
    }
    else {
        $steps['python-suite'] = 'SKIPPED_DEPENDENCIES'
    }

    $scripts = @(Get-ChildItem -LiteralPath (Join-Path $repo 'web') -Filter '*.js' -File)
    if ($scripts.Count -eq 0) {
        $steps['frontend-js'] = 'MISSING_SCRIPTS'
    }
    foreach ($scriptFile in $scripts) {
        [void](Invoke-CiStep ("node-" + $scriptFile.Name) 'node' @('--check', $scriptFile.FullName))
    }

    [void](Invoke-CiStep 'rust-format' 'cargo' @(
        'fmt', '--manifest-path', 'src-tauri/Cargo.toml', '--all', '--', '--check'
    ))
    [void](Invoke-CiStep 'rust-check' 'cargo' @(
        'check', '--manifest-path', 'src-tauri/Cargo.toml'
    ))
}
catch {
    # Unexpected runner exceptions must not generate a green JSON receipt.
    $unexpectedFailure = $_.Exception.Message
    $steps['runner-exception'] = 'EXCEPTION'
    Write-Warning ("Unexpected local CI runner failure: " + $unexpectedFailure)
}
finally {
    # Inspect the worktree again AFTER running the suite: a test or build may
    # have changed tracked source, invalidating attribution to the entry SHA.
    if ($commit -match '^[0-9a-fA-F]{40}$') {
        try {
            $finalStatusOutput = @(& git status --porcelain --untracked-files=normal 2>$null)
            if ($LASTEXITCODE -ne 0) {
                $steps['source-worktree'] = 'GIT_STATUS_FAILED'
                $workingTreeStatus = 'UNKNOWN'
            }
            elseif ($finalStatusOutput.Count -gt 0) {
                $steps['source-worktree'] = 'DIRTY'
                $workingTreeStatus = 'DIRTY'
            }
        }
        catch {
            $steps['source-worktree'] = 'GIT_STATUS_FAILED'
            $workingTreeStatus = 'UNKNOWN'
        }
    }
    # Transcript finalization belongs to the evidence gate too. Write the
    # JSON receipt only after it has successfully closed, so a broken log
    # cannot accompany a reported PASS.
    if ($transcriptStarted) {
        try {
            Stop-Transcript | Out-Null
        }
        catch {
            $steps['transcript'] = 'STOP_FAILED'
        }
    }
    $failed = @($steps.GetEnumerator() | Where-Object { $_.Value -ne 'PASSED' })
    $summary = [ordered]@{
        schema_version = 1
        source_sha = $commit
        working_tree_status = $workingTreeStatus
        timestamp_utc = [DateTimeOffset]::UtcNow.ToString('o')
        host = [Environment]::MachineName
        platform = [Environment]::OSVersion.VersionString
        powershell_version = $PSVersionTable.PSVersion.ToString()
        quick_mode = [bool]$Quick
        browser_install_skipped = [bool]$SkipBrowserInstall
        steps = $steps
        status = if ($failed.Count -eq 0) { 'PASSED' } else { 'FAILED' }
        failed_steps = @($failed | ForEach-Object { $_.Key })
        unexpected_error = $unexpectedFailure
        junit_paths = if ($Quick) {
            @('reports/local-ci-junit.xml')
        }
        else {
            @('reports/local-ci-non-browser.xml', 'reports/local-ci-browser.xml')
        }
        log_path = 'reports/local-ci-transcript.txt'
    }
    $summaryFile = Join-Path $reportDir 'local-ci-summary.json'
    $summary | ConvertTo-Json -Depth 8 | Set-Content -Path $summaryFile -Encoding UTF8
    Write-Host ("[scan2cad-ci] Summary: " + $summaryFile)
    Write-Host ("[scan2cad-ci] Overall result: " + $summary.status)
}
if ($summary.status -ne 'PASSED') { exit 1 }
exit 0
