"""Paired NVML versus nvidia-smi VRAM query benchmark with identity checks."""

from __future__ import annotations

import json
import statistics
import subprocess
import time

from scan2cad_recovery.model_manager import VramBudget, _query_nvml_memory_mb


def _nvidia_smi() -> tuple[int, int, str]:
    result = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=memory.total,memory.used,name",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        timeout=2,
        check=True,
    )
    total, used, name = result.stdout.strip().splitlines()[0].split(",", 2)
    return int(total.strip()), int(used.strip()), name.strip()


def _stats(values: list[float]) -> dict[str, float]:
    return {
        "median_ms": round(statistics.median(values), 4),
        "p95_ms": round(sorted(values)[int(0.95 * (len(values) - 1))], 4),
    }


def main() -> None:
    samples = 31
    nvml_values = _query_nvml_memory_mb()
    if nvml_values is None:
        raise SystemExit("NVML unavailable; benchmark not run")

    baseline_times: list[float] = []
    fastpath_times: list[float] = []
    baseline_values: list[tuple[int, int, str]] = []
    fastpath_values: list[tuple[int, int, str]] = []
    for index in range(samples):
        queries = (
            (
                (_nvidia_smi, baseline_times, baseline_values),
                (VramBudget.query_hardware, fastpath_times, fastpath_values),
            )
            if index % 2 == 0
            else (
                (VramBudget.query_hardware, fastpath_times, fastpath_values),
                (_nvidia_smi, baseline_times, baseline_values),
            )
        )
        for query, durations, values in queries:
            start = time.perf_counter_ns()
            result = query()
            durations.append((time.perf_counter_ns() - start) / 1_000_000)
            if isinstance(result, VramBudget):
                values.append(
                    (result.total_vram_mb, result.current_used_mb, result.device_name)
                )
            else:
                values.append(result)

    baseline = baseline_values[0]
    fastpath = fastpath_values[0]
    if any(
        value[0] != baseline[0] or value[2] != baseline[2]
        for value in baseline_values + fastpath_values
    ):
        raise SystemExit("GPU identity changed during paired benchmark")
    print(
        json.dumps(
            {
                "samples_per_backend": samples,
                "gpu_name": baseline[2],
                "total_vram_mb": baseline[0],
                "nvidia_smi": _stats(baseline_times),
                "nvml_fastpath": _stats(fastpath_times),
                "median_speedup": round(
                    statistics.median(baseline_times)
                    / statistics.median(fastpath_times),
                    2,
                ),
                "used_vram_delta_nvml_minus_nvidia_smi_mb": [
                    min(a[1] - b[1] for a, b in zip(fastpath_values, baseline_values)),
                    statistics.median(
                        a[1] - b[1] for a, b in zip(fastpath_values, baseline_values)
                    ),
                    max(a[1] - b[1] for a, b in zip(fastpath_values, baseline_values)),
                ],
                "identity_parity": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
