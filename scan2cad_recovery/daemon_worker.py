"""Persistent Warm Daemon Worker for Zero Cold-Start CAD & Analysis.

Maintains warm in-memory CadQuery, OpenCASCADE, and PyTorch runtime
to process incoming jobs without 2-4 second process launch penalty.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import cadquery as cq
import numpy as np

from .auto_family_classifier import classify_scan_geometry
from .fast_cad_engine import build_compound_features_fast, make_box_primitive
from .feature_standardizer import standardize_cad_parameters


class WarmDaemonWorker:
    """Persistent warm worker executing analysis and CAD tasks."""

    def __init__(self, worker_id: str = "worker-01") -> None:
        self.worker_id = worker_id
        self.created_at = time.time()
        self.jobs_processed = 0
        # Warmup OpenCASCADE B-Rep kernel and numpy
        self._warmup()

    def _warmup(self) -> None:
        """Executes minimal B-Rep operation to initialize OCC dynamic libraries."""
        box = make_box_primitive(10.0, 10.0, 10.0)
        _ = box.Volume()

    def handle_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Dispatches job payload to matching handler with timing telemetry."""
        job_type = job.get("type", "UNKNOWN")
        t0 = time.perf_counter()

        try:
            if job_type == "CLASSIFY":
                points = np.asarray(job["points"], dtype=np.float64)
                res = classify_scan_geometry(points)
            elif job_type == "STANDARDIZE":
                family = job.get("family", "PLATE_FOUR_HOLES")
                params = job.get("parameters", {})
                res = standardize_cad_parameters(family, params)
            elif job_type == "FAST_CAD_CUT":
                base_len = float(job.get("base_length", 100.0))
                base_w = float(job.get("base_width", 80.0))
                base_th = float(job.get("base_thickness", 20.0))
                base = make_box_primitive(base_len, base_w, base_th)
                cut_tools = job.get("cut_tools", [])
                cad_res = build_compound_features_fast(base, cut_tools)
                res = {
                    "valid": cad_res["valid"],
                    "volume_mm3": cad_res["final_volume_mm3"],
                    "applied_count": cad_res["applied_count"],
                    "pruned_count": cad_res["pruned_count"],
                    "failed_count": cad_res["failed_count"],
                    "feature_results": cad_res["feature_results"],
                }
                if not cad_res["valid"]:
                    return {
                        "status": "ERROR", "error": "CAD_FEATURE_APPLICATION_FAILED",
                        "result": res, "worker_id": self.worker_id, "job_type": job_type,
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                    }
            else:
                return {
                    "status": "ERROR",
                    "error": f"UNKNOWN_JOB_TYPE: {job_type}",
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                }

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            self.jobs_processed += 1

            return {
                "status": "SUCCESS",
                "worker_id": self.worker_id,
                "job_type": job_type,
                "result": res,
                "elapsed_ms": elapsed_ms,
                "jobs_processed": self.jobs_processed,
            }

        except Exception as e:
            return {
                "status": "ERROR",
                "error": str(e),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
