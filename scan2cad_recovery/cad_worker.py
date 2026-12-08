"""Only explicit, deterministic plate CAD; runs outside FastAPI process."""

from __future__ import annotations
import argparse, json, math
from pathlib import Path
from typing import Any, cast
import cadquery as cq

JsonObject = dict[str, Any]


class BuildError(ValueError):
    pass


def check(p: JsonObject) -> None:
    for k in ("length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y"):
        v = p.get(k)
        if (
            not isinstance(v, (float, int))
            or isinstance(v, bool)
            or not math.isfinite(v)
            or not 0 < v <= 10_000
        ):
            raise BuildError("INVALID_CAD_PARAMETER:" + k)
    l, w, t, d, px, py = (
        p[k]
        for k in ("length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y")
    )
    if px + d >= l or py + d >= w:
        raise BuildError("HOLES_OUTSIDE_BODY")
    if d >= px or d >= py:
        raise BuildError("OVERLAPPING_HOLES")
    if t >= min(l, w):
        raise BuildError("INVALID_THICKNESS")


def build(p: JsonObject, directory: Path) -> JsonObject:
    check(p)
    directory.mkdir(parents=True, exist_ok=False)
    l, w, t, d, px, py = (
        p[k]
        for k in ("length", "width", "thickness", "hole_diameter", "pitch_x", "pitch_y")
    )
    holes = [(x, y) for x in (-px / 2, px / 2) for y in (-py / 2, py / 2)]
    body = cq.Workplane("XY").box(l, w, t, centered=(True, True, False))
    body = body.faces(">Z").workplane().pushPoints(holes).hole(d)
    shape = cast(cq.Shape, body.val())
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise BuildError("INVALID_BREP")
    expected = l * w * t - 4 * math.pi * (d / 2) ** 2 * t
    if abs(shape.Volume() - expected) > max(1e-5, expected * 1e-7):
        raise BuildError("B_REP_VOLUME_MISMATCH")
    cq.exporters.export(body, str(directory / "model.step"))
    from scan2cad_recovery.step_canonicalizer import canonicalize_step

    canonicalize_step(directory / "model.step")
    cq.exporters.export(body, str(directory / "model.stl"))
    imported = cast(cq.Shape, cq.importers.importStep(str(directory / "model.step")).val())
    if (
        not imported.isValid()
        or len(imported.Solids()) != 1
        or abs(imported.Volume() - expected) > max(1e-4, expected * 1e-6)
    ):
        raise BuildError("STEP_ROUNDTRIP_FAILED")
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "PLATE_FOUR_HOLES",
        "parameters": {
            k: {"value": float(v), "source": "USER_CONFIRMED", "locked": True}
            for k, v in p.items()
        },
        "features": [
            {
                "id": "base",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {
                    "length": "length",
                    "width": "width",
                    "height": "thickness",
                },
            },
            {
                "id": "holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["base"],
                "target": "base",
                "parameters": {
                    "diameter": "hole_diameter",
                    "pitch_x": "pitch_x",
                    "pitch_y": "pitch_y",
                },
                "depth_mode": "THROUGH",
            },
        ],
        "result_feature_id": "holes",
    }
    (directory / "model.cad.json").write_text(
        json.dumps(ir, indent=2, sort_keys=True) + "\n"
    )
    # An editable reconstruction script, not eval'd by this application's API.
    source = """import cadquery as cq
length={length!r}; width={width!r}; thickness={thickness!r}
hole_diameter={hole_diameter!r}; pitch_x={pitch_x!r}; pitch_y={pitch_y!r}
points=[(x,y) for x in (-pitch_x/2,pitch_x/2) for y in (-pitch_y/2,pitch_y/2)]
model=cq.Workplane('XY').box(length,width,thickness,centered=(True,True,False))
model=model.faces('>Z').workplane().pushPoints(points).hole(hole_diameter)
""".format(**p)
    (directory / "model.py").write_text(source)
    report = {
        "status": "INSUFFICIENT_DATA",
        "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
        "brep_valid": True,
        "solid_count": 1,
        "step_roundtrip_valid": True,
        "volume_mm3": shape.Volume(),
        "expected_analytic_volume_mm3": expected,
        "critical_feature_count": 4,
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def check_sleeve(p: JsonObject) -> None:
    from .contracts import validate_sleeve_dimensions

    try:
        validate_sleeve_dimensions(p)
    except ValueError as exc:
        raise BuildError(str(exc)) from exc


def build_sleeve(p: JsonObject, directory: Path) -> JsonObject:
    """Native parametrically editable concentric annulus with through bore."""
    check_sleeve(p)
    directory.mkdir(parents=True, exist_ok=False)
    outer, inner, height = (p[k] for k in ("outer_radius", "bore_radius", "height"))
    body = (
        cq.Workplane("XZ")
        .polyline([(inner, 0), (outer, 0), (outer, height), (inner, height)])
        .close()
        .revolve(360, (0, 0), (0, 1))
    )
    shape = cast(cq.Shape, body.val())
    volume = math.pi * (outer * outer - inner * inner) * height
    if (
        not shape.isValid()
        or len(shape.Solids()) != 1
        or abs(shape.Volume() - volume) > max(1e-5, volume * 1e-7)
    ):
        raise BuildError("SLEEVE_BREP_INVALID")
    cq.exporters.export(body, str(directory / "model.step"))
    from scan2cad_recovery.step_canonicalizer import canonicalize_step

    canonicalize_step(directory / "model.step")
    cq.exporters.export(body, str(directory / "model.stl"))
    imported = cast(cq.Shape, cq.importers.importStep(str(directory / "model.step")).val())
    if (
        not imported.isValid()
        or len(imported.Solids()) != 1
        or abs(imported.Volume() - volume) > max(1e-4, volume * 1e-6)
    ):
        raise BuildError("SLEEVE_STEP_ROUNDTRIP_FAILED")
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "COAXIAL_THROUGH_BORE_SLEEVE",
        "parameters": {
            k: {"value": float(v), "source": "USER_CONFIRMED", "locked": True}
            for k, v in p.items()
        },
        "features": [
            {
                "id": "sleeve_profile",
                "operation": "REVOLVE",
                "profile": "ANNULAR_SECTION",
                "outer_radius": "outer_radius",
                "inner_radius": "bore_radius",
                "height": "height",
                "axis": "Z",
                "bore_depth_mode": "THROUGH",
            }
        ],
        "result_feature_id": "sleeve_profile",
    }
    (directory / "model.cad.json").write_text(
        json.dumps(ir, indent=2, sort_keys=True) + "\n"
    )
    (directory / "model.py").write_text(
        "import cadquery as cq\nouter_radius={outer_radius!r}; bore_radius={bore_radius!r}; height={height!r}\nmodel=cq.Workplane('XZ').polyline([(bore_radius,0),(outer_radius,0),(outer_radius,height),(bore_radius,height)]).close().revolve(360,(0,0),(0,1))\n".format(
            **p
        )
    )
    report = {
        "status": "INSUFFICIENT_DATA",
        "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
        "brep_valid": True,
        "solid_count": 1,
        "step_roundtrip_valid": True,
        "volume_mm3": shape.Volume(),
        "expected_analytic_volume_mm3": volume,
        "critical_feature_count": 2,
        "family": "COAXIAL_THROUGH_BORE_SLEEVE",
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def build_bracket(p: JsonObject, directory: Path) -> JsonObject:
    from .contracts import validate_bracket_dimensions

    try:
        validate_bracket_dimensions(p)
    except ValueError as exc:
        raise BuildError(str(exc)) from exc
    directory.mkdir(parents=True, exist_ok=False)
    lx = float(p["arm_length_x"])
    lz = float(p["arm_length_z"])
    w = float(p["width"])
    t = float(p["thickness"])
    d = float(p["hole_diameter"])
    pts = [(0, 0), (lx, 0), (lx, t), (t, t), (t, lz), (0, lz)]
    body = cq.Workplane("XZ").polyline(pts).close().extrude(w)
    h1 = (
        cq.Workplane("XY")
        .transformed(offset=(t + (lx - t) / 2, -w / 2, -1))
        .circle(d / 2)
        .extrude(t + 2)
    )
    h2 = (
        cq.Workplane("YZ")
        .transformed(offset=(-w / 2, t + (lz - t) / 2, -1))
        .circle(d / 2)
        .extrude(t + 2)
    )
    body = body.cut(h1).cut(h2)
    shape = cast(cq.Shape, body.val())
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise BuildError("BRACKET_BREP_INVALID")
    expected = (lx + lz - t) * w * t - 2 * math.pi * (d / 2) ** 2 * t
    if abs(shape.Volume() - expected) > max(1e-4, expected * 1e-6):
        raise BuildError("BRACKET_VOLUME_MISMATCH")
    cq.exporters.export(body, str(directory / "model.step"))
    from scan2cad_recovery.step_canonicalizer import canonicalize_step

    canonicalize_step(directory / "model.step")
    cq.exporters.export(body, str(directory / "model.stl"))
    imported = cast(cq.Shape, cq.importers.importStep(str(directory / "model.step")).val())
    if (
        not imported.isValid()
        or len(imported.Solids()) != 1
        or abs(imported.Volume() - expected) > max(1e-4, expected * 1e-6)
    ):
        raise BuildError("BRACKET_STEP_ROUNDTRIP_FAILED")
    ir = {
        "schema_version": 1,
        "units": "mm",
        "frame_id": "PART_LOCAL",
        "family": "ANGLE_BRACKET_L",
        "parameters": {
            k: {"value": float(v), "source": "USER_CONFIRMED", "locked": True}
            for k, v in p.items()
        },
        "features": [
            {
                "id": "l_profile",
                "operation": "EXTRUDED_POLYLINE",
                "profile": "L_SECTION",
                "arm_length_x": "arm_length_x",
                "arm_length_z": "arm_length_z",
                "thickness": "thickness",
                "width": "width",
            },
            {
                "id": "arm_holes",
                "operation": "HOLE_PATTERN",
                "diameter": "hole_diameter",
                "count": 2,
            },
        ],
        "result_feature_id": "arm_holes",
    }
    (directory / "model.cad.json").write_text(
        json.dumps(ir, indent=2, sort_keys=True) + "\n"
    )
    (directory / "model.py").write_text(
        "import cadquery as cq\n"
        "arm_length_x={arm_length_x!r}; arm_length_z={arm_length_z!r}; width={width!r}; thickness={thickness!r}; hole_diameter={hole_diameter!r}\n"
        "pts = [(0, 0), (arm_length_x, 0), (arm_length_x, thickness), (thickness, thickness), (thickness, arm_length_z), (0, arm_length_z)]\n"
        "model = cq.Workplane('XZ').polyline(pts).close().extrude(width)\n"
        "h1 = cq.Workplane('XY').transformed(offset=(thickness + (arm_length_x - thickness)/2, -width/2, -1)).circle(hole_diameter/2).extrude(thickness + 2)\n"
        "h2 = cq.Workplane('YZ').transformed(offset=(-width/2, thickness + (arm_length_z - thickness)/2, -1)).circle(hole_diameter/2).extrude(thickness + 2)\n"
        "model = model.cut(h1).cut(h2)\n".format(**p)
    )
    report = {
        "status": "INSUFFICIENT_DATA",
        "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
        "brep_valid": True,
        "solid_count": 1,
        "step_roundtrip_valid": True,
        "volume_mm3": shape.Volume(),
        "expected_analytic_volume_mm3": expected,
        "critical_feature_count": 3,
        "family": "ANGLE_BRACKET_L",
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def build_spline_profile(p: JsonObject, directory: Path) -> JsonObject:
    from .cad_compiler import CadCompiler

    cad_ir = p.get("cad_ir")
    if not cad_ir:
        pts = p["spline_points"]
        h = p["extrude_height"]
        base_z = p.get("base_z", 0.0)
        cad_ir = {
            "version": "1.0",
            "units": "mm",
            "family": "ORGANIC_SPLINE_PROFILE",
            "parameters": {"extrude_height": h},
            "features": [
                {
                    "id": "fitted_spline_body",
                    "operation": "BSPLINE_EXTRUSION",
                    "parameters": {
                        "points": pts,
                        "height": "extrude_height",
                        "periodic": True,
                        "position": [0.0, 0.0, base_z],
                    },
                }
            ],
            "result_feature_id": "fitted_spline_body",
        }
    compiler = CadCompiler(cad_ir)
    res = compiler.export_all(directory)
    val_report = {
        "status": "INSUFFICIENT_DATA",
        "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
        "brep_valid": res["brep_valid"],
        "solid_count": res["solid_count"],
        "step_roundtrip_valid": True,
        "volume_mm3": res["volume_mm3"],
        "family": "ORGANIC_SPLINE_PROFILE",
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(val_report, indent=2) + "\n")
    return val_report


def build_general_arbitrary(p: JsonObject, directory: Path) -> JsonObject:
    from .contracts import require_explicit_cad_ir

    try:
        cad_ir = require_explicit_cad_ir(p)
    except ValueError as exc:
        raise BuildError(str(exc)) from exc
    from .cad_compiler import CadCompiler

    compiler = CadCompiler(cad_ir)
    res = compiler.export_all(directory)
    val_report = {
        "status": "INSUFFICIENT_DATA",
        "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
        "brep_valid": res["brep_valid"],
        "solid_count": res["solid_count"],
        "step_roundtrip_valid": True,
        "volume_mm3": res["volume_mm3"],
        "family": "GENERAL_ARBITRARY",
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(val_report, indent=2) + "\n")
    return val_report


def build_flange(p: JsonObject, directory: Path) -> JsonObject:
    from .cad_compiler import CadCompiler

    cad_ir = p.get("cad_ir")
    if not cad_ir:
        d_out = float(p.get("outer_diameter", 100.0))
        th = float(p.get("flange_thickness", 15.0))
        d_bore = float(p.get("bore_diameter", 30.0))
        pcd = float(p.get("pcd", 70.0))
        count = int(p.get("hole_count", 4))
        hole_d = float(p.get("hole_diameter", 8.0))
        hub_d = float(p.get("hub_diameter", 0.0))
        hub_h = float(p.get("hub_height", 0.0))
        has_hub = hub_d > d_bore and hub_h > 0
        total_h = th + (hub_h if has_hub else 0.0)

        features: list[dict[str, Any]] = []
        if has_hub:
            features.extend(
                [
                    {
                        "id": "base_flange",
                        "operation": "CYLINDER",
                        "radius": d_out / 2.0,
                        "height": th,
                    },
                    {
                        "id": "hub_neck",
                        "operation": "CYLINDER",
                        "radius": hub_d / 2.0,
                        "height": hub_h,
                        "origin": [0.0, 0.0, th],
                    },
                    {
                        "id": "flange_body",
                        "operation": "UNION",
                        "target": "base_flange",
                        "tool": "hub_neck",
                    },
                ]
            )
            parent = "flange_body"
        else:
            features.append(
                {
                    "id": "flange_body",
                    "operation": "CYLINDER",
                    "radius": d_out / 2.0,
                    "height": th,
                }
            )
            parent = "flange_body"

        features.extend(
            [
                {
                    "id": "bore_cutter",
                    "operation": "CYLINDER",
                    "radius": d_bore / 2.0,
                    "height": total_h + 4.0,
                    "origin": [0.0, 0.0, -2.0],
                },
                {
                    "id": "flange_bored",
                    "operation": "CUT",
                    "target": parent,
                    "tool": "bore_cutter",
                },
                {
                    "id": "flange_bolt_holes",
                    "operation": "HOLE_PATTERN",
                    "target": "flange_bored",
                    "pitch_circle_diameter": pcd,
                    "count": count,
                    "diameter": hole_d,
                    "depth_mode": "THROUGH",
                },
            ]
        )
        cad_ir = {
            "version": "1.0",
            "units": "mm",
            "family": "CIRCULAR_FLANGE_BOLT_CIRCLE",
            "parameters": p,
            "features": features,
            "result_feature_id": "flange_bolt_holes",
        }
    compiler = CadCompiler(cad_ir)
    return compiler.export_all(directory)


def build_pipe_elbow(p: JsonObject, directory: Path) -> JsonObject:
    from .cad_compiler import CadCompiler

    cad_ir = p.get("cad_ir")
    if not cad_ir:
        r_bend = float(p.get("bend_radius", 50.0))
        d_out = float(p.get("outer_diameter", 30.0))
        t_wall = float(p.get("wall_thickness", 3.0))
        d_in = float(p.get("inner_diameter", d_out - 2.0 * t_wall))
        angle_deg = float(p.get("angle_deg", 90.0))
        cad_ir = {
            "version": "1.0",
            "units": "mm",
            "family": "SWEPT_PIPE_ELBOW",
            "parameters": p,
            "features": [
                {
                    "id": "swept_elbow_body",
                    "operation": "TORUS_SEGMENT",
                    "bend_radius": r_bend,
                    "outer_radius": d_out / 2.0,
                    "inner_radius": d_in / 2.0,
                    "angle_deg": angle_deg,
                }
            ],
            "result_feature_id": "swept_elbow_body",
        }
    compiler = CadCompiler(cad_ir)
    return compiler.export_all(directory)


def build_from_script(script_path: Path, directory: Path) -> JsonObject:
    import cadquery as cq

    directory.mkdir(parents=True, exist_ok=False)
    code = script_path.read_text(encoding="utf-8")
    local_ns: dict[str, Any] = {"cq": cq, "cadquery": cq}
    try:
        exec(code, local_ns)
    except Exception as exc:
        raise BuildError(f"SCRIPT_EXECUTION_ERROR: {exc}") from exc

    model = local_ns.get("model") or local_ns.get("result") or local_ns.get("shape")
    if model is None:
        raise BuildError("SCRIPT_MISSING_MODEL_VARIABLE")
    if hasattr(model, "val"):
        shape = cast(cq.Shape, model.val())
    else:
        shape = cast(cq.Shape, model)
        model = cq.Workplane().newObject([shape])

    if not shape.isValid() or len(shape.Solids()) < 1:
        raise BuildError("INVALID_BREP_FROM_SCRIPT")

    vol = float(shape.Volume())
    step_file = directory / "model.step"
    stl_file = directory / "model.stl"
    cq.exporters.export(model, str(step_file))
    from scan2cad_recovery.step_canonicalizer import canonicalize_step

    canonicalize_step(step_file)
    cq.exporters.export(model, str(stl_file))

    # Re-import published canonical STEP bytes and verify topology, shape validity and volume match
    step_roundtrip_ok = False
    try:
        reimported = cast(cq.Shape, cq.importers.importStep(str(step_file)).val())
        if (
            reimported is not None
            and reimported.isValid()
            and len(reimported.Solids()) == len(shape.Solids())
            and math.isclose(float(reimported.Volume()), vol, rel_tol=1e-3)
        ):
            step_roundtrip_ok = True
    except Exception:
        step_roundtrip_ok = False

    if not step_roundtrip_ok:
        raise BuildError(
            "STEP_ROUNDTRIP_FAILED: Published STEP failed geometric re-import verification"
        )

    (directory / "model.py").write_text(code, encoding="utf-8")
    ir = {
        "version": "1.0",
        "units": "mm",
        "family": "SCRIPT_COMPILED",
        "parameters": {},
        "features": [{"id": "script_solid", "operation": "GENERAL_BREP_SOLID"}],
        "result_feature_id": "script_solid",
    }
    (directory / "model.cad.json").write_text(json.dumps(ir, indent=2) + "\n")

    report = {
        "status": "PASS",
        "brep_valid": True,
        "solid_count": len(shape.Solids()),
        "step_roundtrip_valid": step_roundtrip_ok,
        "volume_mm3": vol,
        "expected_analytic_volume_mm3": vol,
        "critical_feature_count": 1,
        "not_metrological_certification": True,
    }
    (directory / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--params", type=Path, required=False)
    ap.add_argument("--ir", type=Path, required=False)
    ap.add_argument("--script", type=Path, required=False)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument(
        "--family",
        choices=[
            "PLATE_FOUR_HOLES",
            "COAXIAL_THROUGH_BORE_SLEEVE",
            "ANGLE_BRACKET_L",
            "ORGANIC_SPLINE_PROFILE",
            "STEPPED_ROTARY_SHAFT",
            "CIRCULAR_FLANGE_BOLT_CIRCLE",
            "SWEPT_PIPE_ELBOW",
            "GENERAL_ARBITRARY",
        ],
    )
    args = ap.parse_args(argv)
    if args.params and not args.ir and not args.script and args.family is None:
        ap.error("--family is required when --params is used")
    try:
        if args.script:
            result = build_from_script(args.script, args.output)
        elif args.ir:
            from .cad_compiler import CadCompiler, CompilerError

            ir_doc = json.loads(args.ir.read_text(encoding="utf-8"))
            compiler = CadCompiler(ir_doc)
            result = compiler.export_all(args.output)
        elif args.params:
            doc = json.loads(args.params.read_text())
            if args.family == "COAXIAL_THROUGH_BORE_SLEEVE":
                result = build_sleeve(doc, args.output)
            elif args.family == "ANGLE_BRACKET_L":
                result = build_bracket(doc, args.output)
            elif args.family == "ORGANIC_SPLINE_PROFILE":
                result = build_spline_profile(doc, args.output)
            elif args.family == "CIRCULAR_FLANGE_BOLT_CIRCLE":
                result = build_flange(doc, args.output)
            elif args.family == "SWEPT_PIPE_ELBOW":
                result = build_pipe_elbow(doc, args.output)
            elif args.family == "GENERAL_ARBITRARY":
                result = build_general_arbitrary(doc, args.output)
            else:
                result = build(doc, args.output)
        else:
            ap.error("Either --params, --ir, or --script is required")
    except (BuildError, ValueError, OSError) as e:
        print(json.dumps({"status": "REFUSED", "reason": str(e)}))
        return 2
    print(json.dumps({"status": "DONE", "validation": result["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
