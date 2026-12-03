# SMART OpenCASCADE isolation: local evidence

Source under test: changes based on `0c0cc5f987d184d45fc0b31c42d869260aa97a82` in the `scan2cad-ocp-isolation` worktree. Windows x64, Python 3.11.9, CPU forced, OMP and OpenBLAS limited to two threads. These results concern synthetic software tests, not physical measurements.

A synthetic closed torus with 500,000 vertices and 1,000,000 triangles (SHA-256 `ce1e3edf2761606fd956df4ee3fbd5384df452cfe95faf9e2801349d5f286a89`) previously produced independent `/health`, job status, and event timeouts on `0c0cc5f` while the SMART thread was in `sewing.Perform()`. The diagnostic receipt is `D:\CodexScratch\scan2cad-torus-independent-health-20261203-163435\receipt.json`.

An isolated experimental source run reached `solid_exported`; health and status remained responsive for roughly 25 seconds, after which connections were refused. The cause of the lost listener was not captured, and the original cleanup used `os.kill(pid, 0)`, which is not a valid Windows liveness probe. Receipt: `D:\CodexScratch\scan2cad-ocp-isolation-99960397ecee\receipt.json`.

A second run with process-exit monitoring continued for 35 seconds after the same stage began, with no request timeout. It recorded 73 successful `/health` calls (maximum 62 ms) and 55 successful status calls (maximum 31 ms). Repeated diagnostic stacks showed `sewing.Perform()` in the child process and the parent waiting for it. The run deliberately stopped while reconstruction was still running; it did not validate the final STEP output or a complete large-scan lifecycle. Receipt: `D:\CodexScratch\scan2cad-ocp-process-monitor-0c8fd71e6e02\receipt.json`. All owned processes were absent after cleanup; one cleanup attempt reported Windows access denied while the process was already exiting.

The focused suite `python -m pytest -q --no-testmon tests/test_run_cli_smart_worker.py tests/test_smart_solid_worker.py tests/test_smart_gpu_engine.py` passed 34 tests before the subsequent rollback-hardening change. After that change, `python -m pytest -q --no-testmon tests/test_run_cli_smart_worker.py tests/test_smart_solid_worker.py tests/test_smart_solid_publish_rollback.py` passed eight tests. The selected changed Python files also passed `python -m ruff check --select F821`. These do not replace a full local suite or a built desktop-sidecar test. Internal CLI dispatch is covered in Python; a real frozen PyInstaller sidecar remains unverified. Pause and cancel retain their stage-boundary semantics and do not interrupt an in-progress OpenCASCADE call.

The focused lifecycle and geometry run `python -m pytest -q --no-testmon tests/test_reconstruction_jobs.py tests/test_open_surface_draft.py tests/test_multi_closed_solids.py tests/test_nonmanifold_diagnostics.py` passed 56 tests after rollback hardening, with one Starlette/httpx deprecation warning. The whole-checkout `python -m ruff check . --output-format concise` also passed.

STEP roundtrip validation still executes in the serving process; its responsiveness on a large exported file has not been measured.

Headset use, physical measurements, and independent metrology acceptance remain outside these software checks.
