"""Bounded subprocess for DA-001 geometry planning, never a CAD approval path."""

from __future__ import annotations
import argparse, json, math
from collections.abc import Sequence
import numpy as np
from pathlib import Path
from .design_around import design_plan, adapter_plan, DesignError
from .importers import load_scan, ScanError, sampling_provenance
from .frame_registration import transform_points, RegistrationError


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--kind", choices=["ply", "obj", "stl"], required=True)
    parser.add_argument("--scale", type=float, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if not math.isfinite(args.scale) or not 0 < args.scale <= 1_000_000:
            raise DesignError("INVALID_CALIBRATED_SCALE")
        data = json.loads(args.config.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise DesignError("INVALID_DESIGN_CONFIG")
        registration = data.get("registration")
        cloud = transform_points(
            load_scan(args.source, args.kind) * args.scale, registration
        )
        provenance = sampling_provenance(args.source, args.kind, len(cloud))
        if args.kind in ("obj", "stl"):
            # Sample-only AABBs could UNDERESTIMATE a mesh corner and falsely
            # claim a required envelope. Include exact mesh-vertex extrema.
            import trimesh

            mesh = trimesh.load(
                args.source, file_type=args.kind, force="mesh", process=False
            )
            raw_vertices = getattr(mesh, "vertices", None)
            if raw_vertices is None:
                raise DesignError("INVALID_MESH_REFERENCE_ENVELOPE")
            vertices = np.asarray(raw_vertices, dtype=np.float64)
            if (
                vertices.ndim != 2
                or vertices.shape[1] != 3
                or len(vertices) < 3
                or len(vertices) > 500_000
                or not np.isfinite(vertices).all()
            ):
                raise DesignError("INVALID_MESH_REFERENCE_ENVELOPE")
            # Rotating only the AABB corners could overestimate coverage.
            # Rotate all original vertices before deriving exact bounds.
            extrema = transform_points(vertices * args.scale, registration)
            cloud = np.vstack((cloud, extrema.min(axis=0), extrema.max(axis=0)))
            provenance["reference_aabb_source"] = "EXACT_ALL_MESH_VERTICES"
        else:
            provenance["reference_aabb_source"] = "ALL_RAW_PLY_POINTS"
        template = data.get("template", "NON_CONTACT_RECTANGULAR_GUARD_V1")
        if template == "MOUNTING_ADAPTER_PLATE_V1":
            result = adapter_plan(
                cloud,
                standoff_height_mm=data.get("standoff_height_mm", 10.0),
                plate_thickness_mm=data.get("plate_thickness_mm", 5.0),
                hole_diameter_mm=data.get("hole_diameter_mm", 3.0),
                margin_mm=data.get("margin_mm", 5.0),
                forbidden_volumes=data.get("forbidden_volumes", []),
            )
        else:
            result = design_plan(
                cloud,
                clearance_mm=data["clearance_mm"],
                wall_mm=data["wall_mm"],
                height_mm=data["guard_height_mm"],
                hole_diameter_mm=data["hole_diameter_mm"],
                assembly_travel_mm=data["assembly_travel_mm"],
                forbidden_volumes=data["forbidden_volumes"],
                assembly_vector=data.get("assembly_vector", (0.0, 0.0, -1.0)),
                contact_regions=data.get("contact_regions"),
            )
        result["source_sampling"] = provenance
        result["source_frame_id"] = "PART_LOCAL" if registration else "SCAN_CALIBRATED"
        args.output.write_text(
            json.dumps(result, allow_nan=False, sort_keys=True, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
    except (
        DesignError,
        ScanError,
        RegistrationError,
        ValueError,
        KeyError,
        TypeError,
        OSError,
    ) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}))
        return 2
    print(
        json.dumps(
            {
                "status": "REVIEW_REQUIRED",
                "collision_result": result["collision_result"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
