"""Isolated OpenCASCADE solid construction and export for the SMART pipeline."""

from __future__ import annotations

import argparse
from contextlib import chdir
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np


def _closed_solid_compound(
    cq: Any, sewed_shape: Any, expected_count: int
) -> tuple[Any, int] | None:
    from OCP.BRep import BRep_Builder  # type: ignore[import-untyped]
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid  # type: ignore[import-untyped]
    from OCP.TopAbs import TopAbs_SHELL  # type: ignore[import-untyped]
    from OCP.TopExp import TopExp_Explorer  # type: ignore[import-untyped]
    from OCP.TopoDS import TopoDS, TopoDS_Compound  # type: ignore[import-untyped]

    explorer = TopExp_Explorer(sewed_shape, TopAbs_SHELL)
    solids = []
    while explorer.More():
        maker = BRepBuilderAPI_MakeSolid(TopoDS.Shell_s(explorer.Current()))
        if not maker.IsDone():
            return None
        candidate = maker.Solid()
        checked = cq.Shape(candidate)
        if not checked.isValid() or len(checked.Solids()) != 1:
            return None
        solids.append(candidate)
        explorer.Next()
    if len(solids) != expected_count:
        return None
    if len(solids) == 1:
        return cq.Shape(solids[0]), 1
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    for solid in solids:
        builder.Add(compound, solid)
    shape = cq.Shape(compound)
    if not shape.isValid() or len(shape.Solids()) != expected_count:
        return None
    return shape, expected_count


def build_and_export(
    input_path: Path, request_path: Path, output_dir: Path
) -> dict[str, Any]:
    import cadquery as cq
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_Sewing,
    )
    from OCP.BRepGProp import BRepGProp  # type: ignore[import-untyped]
    from OCP.GProp import GProp_GProps  # type: ignore[import-untyped]
    from OCP.gp import gp_Pnt  # type: ignore[import-untyped]

    with np.load(input_path, allow_pickle=False) as arrays:
        vertices = np.asarray(arrays["vertices"], dtype=np.float64)
        faces = np.asarray(arrays["faces"], dtype=np.int64)
    if (
        vertices.ndim != 2
        or vertices.shape[1] != 3
        or faces.ndim != 2
        or faces.shape[1] != 3
        or not len(vertices)
        or not len(faces)
        or not np.isfinite(vertices).all()
        or faces.min() < 0
        or faces.max() >= len(vertices)
    ):
        raise ValueError("SMART_SOLID_WORKER_INPUT_INVALID")
    request = json.loads(request_path.read_text(encoding="utf-8"))
    topology = request.get("topology")
    if not isinstance(topology, dict) or type(topology.get("all_components_watertight")) is not bool:
        raise ValueError("SMART_SOLID_WORKER_TOPOLOGY_INVALID")

    sewing = BRepBuilderAPI_Sewing(1e-2)
    for tri in faces:
        p1, p2, p3 = (gp_Pnt(*map(float, vertices[index])) for index in tri)
        polygon = BRepBuilderAPI_MakePolygon(p1, p2, p3, True)
        if polygon.IsDone():
            face = BRepBuilderAPI_MakeFace(polygon.Wire())
            if face.IsDone():
                sewing.Add(face.Face())
    sewing.Perform()
    sewed_shape = sewing.SewedShape()

    solid_count = 0
    solid_result = None
    if topology["all_components_watertight"]:
        solid_result = _closed_solid_compound(
            cq, sewed_shape, int(topology["closed_component_count"])
        )
    if solid_result is not None:
        solid, solid_count = solid_result
        solid_status = "SOLID_WATERTIGHT"
    else:
        solid = cq.Shape(sewed_shape)
        if topology.get("nonmanifold_edges", 0) > 0:
            solid_status = "INVALID_GEOMETRY"
        elif topology.get("boundary_edges", 0) > 0:
            solid_status = "OPEN_SURFACE"
        else:
            solid_status = "INVALID_GEOMETRY"

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid.wrapped, props)
    volume = float(props.Mass())
    if not math.isfinite(volume):
        raise ValueError("SMART_SOLID_WORKER_VOLUME_INVALID")
    output_dir.mkdir(parents=True, exist_ok=True)
    # OpenCASCADE's Windows STL writer can reject absolute paths beyond MAX_PATH.
    # Change directory inside this dedicated child, then give OpenCASCADE basenames.
    with chdir(output_dir):
        solid.exportStep("model.step")
        solid.exportStl("model.stl")
    result = {
        "solid_status": solid_status,
        "solid_count": solid_count,
        "volume_mm3": volume,
    }
    (output_dir / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return result


def _count_unique_faces(shape: Any) -> int:
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape  # type: ignore[import-untyped]

    faces = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape.wrapped, TopAbs_FACE, faces)
    return int(faces.Extent())


def validate_step(path: Path) -> bool:
    """Apply the SMART pipeline's STEP roundtrip checks in this child process."""
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        import cadquery as cq

        with chdir(path.parent):
            shape = cq.importers.importStep(path.name).val()
        if not isinstance(shape, cq.Shape):
            return False
        solids = shape.Solids()
        if not shape.isValid() or not solids:
            return False
        volumes = [float(solid.Volume()) for solid in solids]
        represented_faces = sum(_count_unique_faces(solid) for solid in solids)
        return bool(
            all(solid.isValid() for solid in solids)
            and _count_unique_faces(shape) == represented_faces
            and all(math.isfinite(volume) and volume > 0 for volume in volumes)
        )
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build-solid", action="store_true")
    mode.add_argument("--validate-step", type=Path)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--request", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--result", type=Path)
    args = parser.parse_args(argv)
    if args.build_solid and not all((args.input, args.request, args.output)):
        parser.error("--build-solid requires --input, --request and --output")
    if args.validate_step and not args.result:
        parser.error("--validate-step requires --result")
    if sys.stdin.buffer.readline() != b"GO\n":
        return 73
    try:
        if args.build_solid:
            build_and_export(args.input, args.request, args.output)
        else:
            args.result.parent.mkdir(parents=True, exist_ok=True)
            args.result.write_text(
                json.dumps({"valid": validate_step(args.validate_step)}),
                encoding="utf-8",
            )
    except Exception as exc:
        error_dir = args.output if args.build_solid else args.result.parent
        error_dir.mkdir(parents=True, exist_ok=True)
        (error_dir / "error.json").write_text(
            json.dumps(
                {"error": f"{type(exc).__name__}: {exc}"[:1000]},
            ),
            encoding="utf-8",
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
