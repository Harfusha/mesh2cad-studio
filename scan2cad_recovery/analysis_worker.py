"""[D] Bounded untrusted geometry analysis subprocess.

Reads a verified, calibrated scan and optional *confirmed* immutable frame.
Never builds CAD or changes project state. Proposed dimensions remain REVIEW_REQUIRED.
"""

from __future__ import annotations
import argparse
import json
import math
import os
from pathlib import Path
import tempfile
from .geometry import plate_proposal, GeometryError
from .sleeve_geometry import sleeve_proposal
from .bracket_geometry import bracket_proposal
from .importers import load_scan, ScanError, sampling_provenance
from .frame_registration import transform_points, verify_document, RegistrationError
from .upload_guard import validate_scan_signature
from .path_policy import open_confined, resolve_approved_path, verify_open_handle
from .importers import MAX_BYTES


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--kind", choices=["ply", "obj", "stl"], required=True)
    p.add_argument("--scale", type=float, required=True)
    p.add_argument("--registration", type=Path)
    p.add_argument(
        "--family",
        choices=[
            "AUTO",
            "PLATE_FOUR_HOLES",
            "COAXIAL_THROUGH_BORE_SLEEVE",
            "ANGLE_BRACKET_L",
            "ORGANIC_SPLINE_PROFILE",
            "STEPPED_ROTARY_SHAFT",
            "CIRCULAR_FLANGE_BOLT_CIRCLE",
            "SWEPT_PIPE_ELBOW",
            "GENERAL_ARBITRARY",
        ],
        required=True,
    )
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workspace-root", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        workspace = args.workspace_root.resolve(strict=True)
        if (
            not workspace.is_dir()
            or resolve_approved_path(workspace, [workspace], must_exist=True) is None
        ):
            raise ValueError("UNAPPROVED_WORKER_WORKSPACE")
        if resolve_approved_path(args.source, [workspace], must_exist=True) is None:
            raise ValueError("UNAPPROVED_WORKER_SOURCE")
        if (
            args.registration
            and resolve_approved_path(args.registration, [workspace], must_exist=True)
            is None
        ):
            raise ValueError("UNAPPROVED_WORKER_REGISTRATION")
        if resolve_approved_path(args.output, [workspace], must_exist=False) is None:
            raise ValueError("UNAPPROVED_WORKER_OUTPUT")
        if not math.isfinite(args.scale) or not 0 < args.scale <= 1_000_000:
            raise GeometryError("INVALID_CALIBRATED_SCALE")
        if args.registration:
            fd = open_confined(args.registration, workspace, os.O_RDONLY)
            with os.fdopen(fd, "rb") as registration_file:
                if os.fstat(registration_file.fileno()).st_size > 1_000_000:
                    raise ValueError("REGISTRATION_SIZE_LIMIT")
                registration_bytes = registration_file.read(1_000_001)
            reg = json.loads(registration_bytes.decode("utf-8"))
        else:
            reg = None
        if reg is not None:
            verify_document(reg, scale=args.scale)
        source_fd = open_confined(args.source, workspace, os.O_RDONLY)
        staged_source = None
        try:
            with os.fdopen(source_fd, "rb") as source_stream:
                if os.fstat(source_stream.fileno()).st_size > MAX_BYTES:
                    raise ScanError("FILE_SIZE_LIMIT")
                staged_fd, staged_name = tempfile.mkstemp(
                    prefix=".worker-scan-", suffix="." + args.kind, dir=workspace
                )
                staged_source = Path(staged_name)
                try:
                    verify_open_handle(staged_fd, workspace)
                    with os.fdopen(staged_fd, "wb") as staged_stream:
                        copied = 0
                        while True:
                            chunk = source_stream.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > MAX_BYTES:
                                raise ScanError("FILE_SIZE_LIMIT")
                            staged_stream.write(chunk)
                except Exception:
                    try:
                        os.close(staged_fd)
                    except OSError:
                        pass
                    raise
            validate_scan_signature(staged_source, args.kind)
            cloud = load_scan(staged_source, args.kind) * args.scale
            sample = sampling_provenance(staged_source, args.kind, len(cloud))
        finally:
            if staged_source is not None:
                staged_source.unlink(missing_ok=True)
        values = transform_points(cloud, reg)
        target_family = args.family
        if target_family == "AUTO":
            from .auto_family_classifier import classify_scan_geometry

            pred = classify_scan_geometry(values)
            target_family = pred["predicted_family"]

        if target_family == "COAXIAL_THROUGH_BORE_SLEEVE":
            if reg is None:
                raise GeometryError("SLEEVE_REQUIRES_CONFIRMED_PART_FRAME")
            proposal = sleeve_proposal(values)
        elif target_family == "ANGLE_BRACKET_L":
            proposal = bracket_proposal(values)
        elif target_family == "ORGANIC_SPLINE_PROFILE":
            from .spline_fitting import fit_spline_profile

            proposal = fit_spline_profile(values)
        elif target_family == "STEPPED_ROTARY_SHAFT":
            from .shaft_geometry import shaft_proposal

            proposal = shaft_proposal(values)
        elif target_family == "CIRCULAR_FLANGE_BOLT_CIRCLE":
            from .flange_geometry import flange_proposal

            proposal = flange_proposal(values)
        elif target_family == "SWEPT_PIPE_ELBOW":
            from .pipe_geometry import pipe_elbow_proposal

            proposal = pipe_elbow_proposal(values)
        elif target_family == "GENERAL_ARBITRARY":
            import numpy as np

            b_min = np.min(values, axis=0)
            b_max = np.max(values, axis=0)
            proposal = {
                "status": "REVIEW_REQUIRED",
                "family": "GENERAL_ARBITRARY",
                "parameters": {
                    "bbox_x": float(round(float(b_max[0] - b_min[0]), 3)),
                    "bbox_y": float(round(float(b_max[1] - b_min[1]), 3)),
                    "bbox_z": float(round(float(b_max[2] - b_min[2]), 3)),
                    "point_count": int(len(values)),
                },
                "bounds": {"min": b_min.tolist(), "max": b_max.tolist()},
            }
        else:
            proposal = dict(plate_proposal(values))
        proposal["sampling_provenance"] = sample
        proposal["source_frame_id"] = "PART_LOCAL" if reg else "SCAN_CALIBRATED"
        # Input geometry is NEVER automatically accepted as an approved CAD.
        if proposal["status"] != "REVIEW_REQUIRED":
            raise GeometryError("UNSAFE_PROPOSAL_STATUS")
        output_fd = open_confined(
            args.output, workspace, os.O_WRONLY | os.O_CREAT | os.O_EXCL
        )
        with os.fdopen(output_fd, "w", encoding="utf-8", newline="\n") as output_stream:
            output_stream.write(
                json.dumps(proposal, allow_nan=False, sort_keys=True) + "\n"
            )
    except (
        GeometryError,
        ScanError,
        RegistrationError,
        ValueError,
        TypeError,
        OSError,
    ) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}))
        return 2
    print(json.dumps({"status": "REVIEW_REQUIRED", "family": args.family}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
