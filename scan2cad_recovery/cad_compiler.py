"""General CAD Compiler conforming to Master Spec v10.0 §24 and CAD IR §23.

Implements the complete 8-stage compiler pipeline:
Schema Validation -> Semantic Validation -> Parameter Resolution -> Dependency Sorting
-> CadQuery Construction -> B-Rep Validation -> STEP/STL/Python Export -> Roundtrip Check.
"""

from __future__ import annotations
import json, math, os
from pathlib import Path
from typing import Any, Literal, cast
import cadquery as cq
import numpy as np


class CompilerError(ValueError):
    """Raised on invalid schema, cyclic dependencies, or B-Rep failure."""

    pass


class CadCompiler:
    """Deterministic CAD Compiler translating CAD IR to OpenCascade B-Rep solids."""

    SUPPORTED_OPERATIONS = {
        "EXTRUDED_RECTANGLE",
        "EXTRUDED_PROFILE",
        "CYLINDER",
        "REVOLVE",
        "HOLE_PATTERN",
        "CUT",
        "UNION",
        "POCKET",
        "FILLET",
        "CHAMFER",
        "TORUS_SEGMENT",
        "MIRROR",
        "TRANSFORM",
        "BSPLINE_EXTRUSION",
        "GENERAL_BREP_SOLID",
        "MESH_SURFACE_SOLID",
    }

    def __init__(
        self, cad_ir: dict[str, Any], resolved_params: dict[str, float] | None = None
    ):
        self.cad_ir = cad_ir
        self.resolved_params: dict[str, float] = {}
        if resolved_params:
            self.resolved_params.update(resolved_params)
        self.features: list[dict[str, Any]] = []
        self.result_feature_id: str = ""

    def validate_schema(self) -> None:
        """Step 1 & 2: Schema and Semantic Validation (§24)."""
        if not isinstance(self.cad_ir, dict):
            raise CompilerError("CAD_IR_NOT_A_DICTIONARY")
        ver = (
            self.cad_ir.get("schema_version")
            if "schema_version" in self.cad_ir
            else self.cad_ir.get("version", 1)
        )
        if ver is None:
            ver = 1
        if ver not in (1, "1", "1.0", 1.0):
            raise CompilerError(f"UNSUPPORTED_SCHEMA_VERSION: {ver}")
        units = self.cad_ir.get("units", "mm")
        if units != "mm":
            raise CompilerError(f"UNSUPPORTED_UNITS: {units}")

        raw_params = self.cad_ir.get("parameters", {})
        if not isinstance(raw_params, dict):
            raise CompilerError("INVALID_PARAMETERS_CONTAINER")

        for k, v in raw_params.items():
            if self.cad_ir.get("family") == "STEPPED_ROTARY_SHAFT" and k == "steps":
                from .contracts import family_parameters_match

                if not family_parameters_match(
                    "STEPPED_ROTARY_SHAFT", {k: v}, cad_ir=True
                ):
                    raise CompilerError("INVALID_SHAFT_STEPS_PARAMETER")
                continue
            if k in self.resolved_params:
                continue
            val = v.get("value") if isinstance(v, dict) else v
            if (
                not isinstance(val, (int, float))
                or isinstance(val, bool)
                or not math.isfinite(val)
            ):
                raise CompilerError(f"NON_NUMERIC_PARAMETER: {k}={val}")
            if val <= 0:
                raise CompilerError(f"NON_POSITIVE_PARAMETER: {k}={val}")
            self.resolved_params[k] = float(val)

        raw_features = self.cad_ir.get("features", [])
        if not isinstance(raw_features, list) or len(raw_features) == 0:
            raise CompilerError("EMPTY_OR_INVALID_FEATURES_LIST")

        feature_ids = set()
        for f in raw_features:
            fid = f.get("id")
            if not fid or fid in feature_ids:
                raise CompilerError(f"DUPLICATE_OR_MISSING_FEATURE_ID: {fid}")
            feature_ids.add(fid)
            op = f.get("operation")
            if op not in self.SUPPORTED_OPERATIONS:
                raise CompilerError(f"UNSUPPORTED_OPERATION: {op}")

        self.result_feature_id = self.cad_ir.get(
            "result_feature_id", raw_features[-1]["id"]
        )
        if self.result_feature_id not in feature_ids:
            raise CompilerError(f"RESULT_FEATURE_NOT_FOUND: {self.result_feature_id}")

        self.features = self._sort_dependencies(raw_features)

    def _sort_dependencies(
        self, features: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Step 4: Topological sort of features by depends_on graph."""
        feat_map = {f["id"]: f for f in features}
        visited = set()
        visiting = set()
        sorted_feats = []

        def visit(fid: str) -> None:
            if fid in visiting:
                raise CompilerError(f"CYCLIC_FEATURE_DEPENDENCY: {fid}")
            if fid not in visited:
                visiting.add(fid)
                f = feat_map.get(fid)
                if not f:
                    raise CompilerError(f"UNKNOWN_DEPENDENT_FEATURE: {fid}")
                for dep in f.get("depends_on", []):
                    visit(dep)
                visiting.remove(fid)
                visited.add(fid)
                sorted_feats.append(f)

        for f in features:
            visit(f["id"])
        return sorted_feats

    def _resolve_val(self, v: Any) -> Any:
        """Resolve string parameter reference to float."""
        if isinstance(v, str):
            if v in self.resolved_params:
                return self.resolved_params[v]
            try:
                return float(v)
            except ValueError:
                raise CompilerError(f"UNDEFINED_PARAMETER_REFERENCE: {v}")
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, list):
            return [self._resolve_val(x) for x in v]
        return v

    def _transform_matrix(self, value: Any, feature_id: str) -> np.ndarray:
        try:
            matrix = np.asarray(self._resolve_val(value), dtype=np.float64)
        except (TypeError, ValueError):
            raise CompilerError(f"INVALID_TRANSFORM_MATRIX: {feature_id}") from None
        if (
            matrix.shape != (4, 4)
            or not np.isfinite(matrix).all()
            or not np.allclose(
                matrix[3], (0.0, 0.0, 0.0, 1.0), atol=1e-9, rtol=0.0
            )
            or not np.allclose(
                matrix[:3, :3].T @ matrix[:3, :3],
                np.eye(3),
                atol=1e-8,
                rtol=0.0,
            )
            or not math.isclose(
                float(np.linalg.det(matrix[:3, :3])), 1.0, abs_tol=1e-8
            )
        ):
            raise CompilerError(f"INVALID_TRANSFORM_MATRIX: {feature_id}")
        return matrix

    def _hole_pattern_workplane(
        self,
        target: cq.Workplane,
        specification: Any,
    ) -> cq.Workplane:
        if specification is None:
            return target.faces(">Z").workplane()
        if not isinstance(specification, dict) or set(specification) != {
            "origin",
            "x_direction",
            "normal",
        }:
            raise CompilerError("INVALID_HOLE_WORKPLANE")

        def vector(name: str) -> tuple[float, float, float]:
            raw_values = specification[name]
            if (
                not isinstance(raw_values, (list, tuple))
                or len(raw_values) != 3
                or any(isinstance(value, bool) for value in raw_values)
            ):
                raise CompilerError("INVALID_HOLE_WORKPLANE")
            values = self._resolve_val(raw_values)
            if (
                not isinstance(values, (list, tuple))
                or len(values) != 3
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    for value in values
                )
            ):
                raise CompilerError("INVALID_HOLE_WORKPLANE")
            return float(values[0]), float(values[1]), float(values[2])

        origin = vector("origin")
        x_direction = vector("x_direction")
        normal = vector("normal")
        x_length = math.sqrt(sum(value * value for value in x_direction))
        normal_length = math.sqrt(sum(value * value for value in normal))
        dot = sum(x * n for x, n in zip(x_direction, normal))
        if (
            x_length <= 1e-12
            or normal_length <= 1e-12
            or abs(dot) > x_length * normal_length * 1e-9
        ):
            raise CompilerError("INVALID_HOLE_WORKPLANE")

        try:
            plane = cq.Plane(origin=origin, xDir=x_direction, normal=normal)
            return cq.Workplane(plane, obj=target.val())
        except (TypeError, ValueError) as exc:
            raise CompilerError("INVALID_HOLE_WORKPLANE") from exc

    def compile_geometry(self) -> cq.Workplane:
        """Step 5 & 6: Execute CadQuery construction and B-Rep validation."""
        self.validate_schema()
        self.built_solids: dict[str, cq.Workplane] = {}
        built_solids = self.built_solids

        for f in self.features:
            fid = f["id"]
            op = f["operation"]
            params = f.get("parameters", {})

            if op == "EXTRUDED_RECTANGLE":
                length = self._resolve_val(params.get("length", 10.0))
                width = self._resolve_val(params.get("width", 10.0))
                height = self._resolve_val(params.get("height", 5.0))
                solid = cq.Workplane("XY").box(
                    length, width, height, centered=(True, True, False)
                )
                pos = (
                    params.get("position")
                    or params.get("translate")
                    or params.get("origin")
                )
                if pos:
                    pos = self._resolve_val(pos)
                    solid = solid.translate(
                        (float(pos[0]), float(pos[1]), float(pos[2]))
                    )

            elif op == "EXTRUDED_PROFILE":
                pts = self._resolve_val(params.get("points", []))
                height = self._resolve_val(params.get("height", 5.0))
                if len(pts) < 3:
                    raise CompilerError(f"PROFILE_REQUIRES_AT_LEAST_3_POINTS in {fid}")
                solid = cq.Workplane("XY").polyline(pts).close().extrude(height)
                pos = (
                    params.get("position")
                    or params.get("translate")
                    or params.get("origin")
                )
                if pos:
                    pos = self._resolve_val(pos)
                    solid = solid.translate(
                        (float(pos[0]), float(pos[1]), float(pos[2]))
                    )

            elif op == "CYLINDER":
                radius = self._resolve_val(f.get("radius", params.get("radius", 5.0)))
                height = self._resolve_val(f.get("height", params.get("height", 10.0)))
                axis_direction = f.get("axis_direction", params.get("axis_direction"))
                if axis_direction is not None:
                    axis_direction = self._resolve_val(axis_direction)
                    origin = self._resolve_val(
                        f.get("origin", params.get("origin", [0.0, 0.0, 0.0]))
                    )
                    if (
                        not isinstance(axis_direction, (list, tuple))
                        or len(axis_direction) != 3
                        or not isinstance(origin, (list, tuple))
                        or len(origin) != 3
                        or any(
                            isinstance(value, bool)
                            or not isinstance(value, (int, float))
                            or not math.isfinite(value)
                            for value in (*axis_direction, *origin)
                        )
                        or math.sqrt(sum(value * value for value in axis_direction))
                        <= 1e-12
                    ):
                        raise CompilerError(f"INVALID_CYLINDER_AXIS_ORIGIN: {fid}")
                    plane_origin = (
                        float(origin[0]),
                        float(origin[1]),
                        float(origin[2]),
                    )
                    plane_normal = (
                        float(axis_direction[0]),
                        float(axis_direction[1]),
                        float(axis_direction[2]),
                    )
                    solid = (
                        cq.Workplane(cq.Plane(origin=plane_origin, normal=plane_normal))
                        .circle(radius)
                        .extrude(height)
                    )
                else:
                    solid = cq.Workplane("XY").circle(radius).extrude(height)
                    pos = (
                        params.get("position")
                        or params.get("translate")
                        or params.get("origin")
                    )
                    if pos:
                        pos = self._resolve_val(pos)
                        solid = solid.translate(
                            (float(pos[0]), float(pos[1]), float(pos[2]))
                        )

            elif op == "REVOLVE":
                profile_pts = self._resolve_val(params.get("profile", []))
                angle = self._resolve_val(params.get("angle_deg", 360.0))
                if len(profile_pts) < 3:
                    raise CompilerError(f"REVOLVE_REQUIRES_AT_LEAST_3_POINTS in {fid}")
                solid = (
                    cq.Workplane("XZ")
                    .polyline(profile_pts)
                    .close()
                    .revolve(angle, (0, 0, 0), (0, 1, 0))
                )

            elif op == "TORUS_SEGMENT":
                r_bend = float(
                    self._resolve_val(
                        f.get("bend_radius", params.get("bend_radius", 50.0))
                    )
                )
                r_out = float(
                    self._resolve_val(
                        f.get("outer_radius", params.get("outer_radius", 15.0))
                    )
                )
                r_in = float(
                    self._resolve_val(
                        f.get("inner_radius", params.get("inner_radius", 0.0))
                    )
                )
                angle = float(
                    self._resolve_val(f.get("angle_deg", params.get("angle_deg", 90.0)))
                )
                if r_bend <= 0 or r_out <= 0:
                    raise CompilerError(f"INVALID_TORUS_DIMENSIONS in {fid}")
                w1 = cast(
                    cq.Wire,
                    cq.Workplane("XZ").moveTo(r_bend, 0.0).circle(r_out).val(),
                )
                f1 = cq.Face.makeFromWires(w1)
                outer_solid = cq.Workplane(
                    cq.Solid.revolve(f1, angle, cq.Vector(0, 0, 0), cq.Vector(0, 0, 1))
                )
                if r_in > 0 and r_in < r_out:
                    w2 = cast(
                        cq.Wire,
                        cq.Workplane("XZ").moveTo(r_bend, 0.0).circle(r_in).val(),
                    )
                    f2 = cq.Face.makeFromWires(w2)
                    inner_solid = cq.Workplane(
                        cq.Solid.revolve(
                            f2, angle, cq.Vector(0, 0, 0), cq.Vector(0, 0, 1)
                        )
                    )
                    solid = outer_solid.cut(inner_solid)
                else:
                    solid = outer_solid
                pos = f.get("position") or params.get("position")
                if pos:
                    pos = self._resolve_val(pos)
                    solid = solid.translate(
                        (float(pos[0]), float(pos[1]), float(pos[2]))
                    )

            elif op == "HOLE_PATTERN":
                target_id = f.get("target") or (f.get("depends_on", [None])[0])
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"HOLE_PATTERN_TARGET_NOT_FOUND: {target_id}")
                target = built_solids[target_id]
                diameter = self._resolve_val(
                    f.get("diameter", params.get("diameter", 4.0))
                )

                # Support explicit points, circular PCD pattern, or grid pitch
                if "points" in f or "points" in params:
                    raw_pts = self._resolve_val(f.get("points") or params.get("points"))
                    holes = [(float(p[0]), float(p[1])) for p in raw_pts]
                elif "pitch_circle_diameter" in f or "pitch_circle_diameter" in params:
                    pcd = float(
                        self._resolve_val(
                            f.get(
                                "pitch_circle_diameter",
                                params.get("pitch_circle_diameter", 50.0),
                            )
                        )
                    )
                    count = int(
                        self._resolve_val(f.get("count", params.get("count", 4)))
                    )
                    r = pcd / 2.0
                    start_angle = float(
                        self._resolve_val(
                            f.get("start_angle_deg", params.get("start_angle_deg", 0.0))
                        )
                    )
                    start_rad = math.radians(start_angle)
                    holes = [
                        (
                            r * math.cos(start_rad + 2.0 * math.pi * i / count),
                            r * math.sin(start_rad + 2.0 * math.pi * i / count),
                        )
                        for i in range(count)
                    ]
                else:
                    px = self._resolve_val(
                        f.get("pitch_x", params.get("pitch_x", 10.0))
                    )
                    py = self._resolve_val(
                        f.get("pitch_y", params.get("pitch_y", 10.0))
                    )
                    holes = [
                        (x, y) for x in (-px / 2, px / 2) for y in (-py / 2, py / 2)
                    ]

                workplane = self._hole_pattern_workplane(target, f.get("workplane"))
                depth_mode = f.get("depth_mode", "THROUGH")
                if depth_mode == "THROUGH":
                    solid = workplane.pushPoints(holes).hole(diameter)
                else:
                    depth = self._resolve_val(f.get("depth", 5.0))
                    solid = workplane.pushPoints(holes).hole(diameter, depth=depth)

            elif op == "CUT":
                target_id = f.get("target")
                tool_id = f.get("tool")
                if (
                    not target_id
                    or target_id not in built_solids
                    or not tool_id
                    or tool_id not in built_solids
                ):
                    raise CompilerError(
                        f"CUT_OPERANDS_MISSING: target={target_id}, tool={tool_id}"
                    )
                solid = built_solids[target_id].cut(built_solids[tool_id])

            elif op == "UNION":
                target_id = f.get("target")
                tool_id = f.get("tool")
                if (
                    not target_id
                    or target_id not in built_solids
                    or not tool_id
                    or tool_id not in built_solids
                ):
                    raise CompilerError(
                        f"UNION_OPERANDS_MISSING: target={target_id}, tool={tool_id}"
                    )
                solid = built_solids[target_id].union(built_solids[tool_id])

            elif op == "POCKET":
                target_id = f.get("target") or (f.get("depends_on", [None])[0])
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"POCKET_TARGET_NOT_FOUND: {target_id}")
                target = built_solids[target_id]
                face = str(params.get("face", ">Z"))
                depth = self._resolve_val(params.get("depth", 2.0))
                if "points" in params:
                    pts = self._resolve_val(params["points"])
                    if len(pts) < 3:
                        raise CompilerError(
                            f"POCKET_PROFILE_REQUIRES_AT_LEAST_3_POINTS in {fid}"
                        )
                    try:
                        solid = (
                            target.faces(face)
                            .workplane()
                            .polyline(pts)
                            .close()
                            .cutBlind(-depth)
                        )
                    except Exception as exc:
                        raise CompilerError(
                            f"POCKET_CUT_FAILED in {fid}: {exc}"
                        ) from exc
                else:
                    l = self._resolve_val(params.get("length", 10.0))
                    w = self._resolve_val(params.get("width", 10.0))
                    try:
                        solid = (
                            target.faces(face).workplane().rect(l, w).cutBlind(-depth)
                        )
                    except Exception as exc:
                        raise CompilerError(
                            f"POCKET_CUT_FAILED in {fid}: {exc}"
                        ) from exc

            elif op == "FILLET":
                target_id = f.get("target") or f.get("depends_on", [None])[0]
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"FILLET_TARGET_MISSING: {target_id}")
                radius = self._resolve_val(params.get("radius", 1.0))
                sel = params.get("selector")
                try:
                    if sel:
                        solid = built_solids[target_id].edges(str(sel)).fillet(radius)
                    else:
                        solid = built_solids[target_id].edges().fillet(radius)
                except Exception as exc:
                    raise CompilerError(f"FILLET_FAILED: {exc}") from exc

            elif op == "CHAMFER":
                target_id = f.get("target") or f.get("depends_on", [None])[0]
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"CHAMFER_TARGET_MISSING: {target_id}")
                length = self._resolve_val(params.get("length", 1.0))
                sel = params.get("selector")
                try:
                    if sel:
                        solid = built_solids[target_id].edges(str(sel)).chamfer(length)
                    else:
                        solid = built_solids[target_id].edges().chamfer(length)
                except Exception as exc:
                    raise CompilerError(f"CHAMFER_FAILED: {exc}") from exc

            elif op == "MIRROR":
                target_id = f.get("target") or (f.get("depends_on", [None])[0])
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"MIRROR_TARGET_MISSING: {target_id}")
                plane = cast(
                    Literal["XY", "YX", "XZ", "ZX", "YZ", "ZY"],
                    str(params.get("plane", "YZ")),
                )
                keep_original = bool(params.get("union", True))
                try:
                    solid = built_solids[target_id].mirror(
                        mirrorPlane=plane, union=keep_original
                    )
                except Exception as exc:
                    raise CompilerError(f"MIRROR_FAILED: {exc}") from exc

            elif op == "TRANSFORM":
                target_id = f.get("target") or (f.get("depends_on", [None])[0])
                if not target_id or target_id not in built_solids:
                    raise CompilerError(f"TRANSFORM_TARGET_MISSING: {target_id}")
                matrix = self._transform_matrix(params.get("matrix"), fid)
                from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

                rotvec = Rotation.from_matrix(matrix[:3, :3]).as_rotvec()
                angle = float(np.linalg.norm(rotvec))
                solid = built_solids[target_id]
                if angle > 1e-12:
                    solid = solid.rotate(
                        (0, 0, 0), tuple(rotvec / angle), math.degrees(angle)
                    )
                solid = solid.translate(tuple(matrix[:3, 3]))

            elif op == "BSPLINE_EXTRUSION":
                pts = self._resolve_val(params.get("points", []))
                height = self._resolve_val(params.get("height", 5.0))
                periodic = bool(params.get("periodic", False))
                if len(pts) < 3:
                    raise CompilerError(f"BSPLINE_REQUIRES_AT_LEAST_3_POINTS in {fid}")
                pts_tuples = [(float(p[0]), float(p[1])) for p in pts]
                try:
                    solid = (
                        cq.Workplane("XY")
                        .spline(pts_tuples, periodic=periodic)
                        .close()
                        .extrude(height)
                    )
                except Exception as exc:
                    raise CompilerError(
                        f"BSPLINE_EXTRUSION_FAILED in {fid}: {exc}"
                    ) from exc
                pos = (
                    params.get("position")
                    or params.get("translate")
                    or params.get("origin")
                )
                if pos:
                    pos = self._resolve_val(pos)
                    solid = solid.translate(
                        (float(pos[0]), float(pos[1]), float(pos[2]))
                    )

            elif op in ("GENERAL_BREP_SOLID", "MESH_SURFACE_SOLID"):
                step_file = params.get("step_file")
                verts = params.get("vertices")
                faces = params.get("faces")
                if step_file and Path(step_file).is_file():
                    solid = cq.importers.importStep(str(step_file))
                elif verts and faces:
                    from OCP.BRepBuilderAPI import (  # type: ignore[import-untyped]
                        BRepBuilderAPI_MakePolygon,
                        BRepBuilderAPI_MakeFace,
                        BRepBuilderAPI_Sewing,
                        BRepBuilderAPI_MakeSolid,
                    )
                    from OCP.gp import gp_Pnt  # type: ignore[import-untyped]
                    from OCP.TopoDS import TopoDS  # type: ignore[import-untyped]
                    from OCP.TopExp import TopExp_Explorer  # type: ignore[import-untyped]
                    from OCP.TopAbs import TopAbs_SHELL  # type: ignore[import-untyped]

                    sewing = BRepBuilderAPI_Sewing(
                        float(params.get("sewing_tolerance", 1e-2))
                    )
                    for face_idx in faces:
                        poly = BRepBuilderAPI_MakePolygon(
                            gp_Pnt(*verts[face_idx[0]]),
                            gp_Pnt(*verts[face_idx[1]]),
                            gp_Pnt(*verts[face_idx[2]]),
                            True,
                        )
                        if poly.IsDone():
                            face_b = BRepBuilderAPI_MakeFace(poly.Wire())
                            if face_b.IsDone():
                                sewing.Add(face_b.Face())
                    sewing.Perform()
                    exp = TopExp_Explorer(sewing.SewedShape(), TopAbs_SHELL)
                    if exp.More():
                        shell = TopoDS.Shell_s(exp.Current())
                        sm = BRepBuilderAPI_MakeSolid(shell)
                        solid = cq.Workplane(
                            obj=cq.Shape(
                                sm.Solid() if sm.IsDone() else sewing.SewedShape()
                            )
                        )
                    else:
                        solid = cq.Workplane(obj=cq.Shape(sewing.SewedShape()))
                else:
                    # Deterministic parametric B-Rep bounding solid
                    bx = self._resolve_val(params.get("bbox_x", 10.0))
                    by = self._resolve_val(params.get("bbox_y", 10.0))
                    bz = self._resolve_val(params.get("bbox_z", 10.0))
                    solid = cq.Workplane("XY").box(
                        bx, by, bz, centered=(True, True, False)
                    )

            else:
                raise CompilerError(f"UNHANDLED_OP: {op}")

            # Verify B-Rep validity after each feature operation (§24.3)
            shape = solid.val()
            if not isinstance(shape, cq.Shape) or not shape.isValid() or len(shape.Solids()) == 0:
                raise CompilerError(f"INVALID_BREP_AFTER_FEATURE: {fid}")

            built_solids[fid] = solid

        result_solid = built_solids[self.result_feature_id]
        res_shape = result_solid.val()
        if not isinstance(res_shape, cq.Shape) or not res_shape.isValid() or len(res_shape.Solids()) != 1:
            raise CompilerError("RESULT_NOT_A_SINGLE_VALID_SOLID")

        return result_solid

    def feature_face_bindings(
        self,
        shape: cq.Shape | cq.Vector | cq.Location | cq.Sketch | None = None,
    ) -> list[dict[str, Any]]:
        """Map final analytic hole faces to explicit HOLE_PATTERN parameter references."""
        if not hasattr(self, "built_solids"):
            raise CompilerError("GEOMETRY_NOT_COMPILED")
        final_shape = shape or self.built_solids[self.result_feature_id].val()
        if not isinstance(final_shape, cq.Shape):
            raise CompilerError("INVALID_FEATURE_FACE_SHAPE")
        final_faces = final_shape.Faces()
        candidates: dict[int, list[dict[str, Any]]] = {}
        # shortcut: only unmodified HOLE_PATTERN cylinders have stable ownership; extend with proven operation history.
        for feature in self.features:
            if feature.get("operation") != "HOLE_PATTERN":
                continue
            params = feature.get("parameters") or {}
            if not isinstance(params, dict):
                continue
            raw_diameter = feature.get("diameter", params.get("diameter"))
            if (
                not isinstance(raw_diameter, str)
                or raw_diameter not in self.resolved_params
            ):
                continue
            target_id = feature.get("target") or next(
                iter(feature.get("depends_on", [])), None
            )
            if target_id not in self.built_solids:
                continue
            before_faces = cast(
                cq.Shape, self.built_solids[target_id].val()
            ).Faces()
            feature_faces = cast(
                cq.Shape, self.built_solids[feature["id"]].val()
            ).Faces()
            generated = [
                face
                for face in feature_faces
                if face.geomType() == "CYLINDER"
                and not any(face.isSame(before) for before in before_faces)
            ]
            for face in generated:
                matches = [
                    index
                    for index, final in enumerate(final_faces)
                    if face.isSame(final)
                ]
                if len(matches) == 1:
                    candidates.setdefault(matches[0], []).append(
                        {
                            "face_index": matches[0],
                            "feature_id": feature["id"],
                            "parameter_key": raw_diameter,
                            "surface_type": "CYLINDER",
                        }
                    )
        return [items[0] for items in candidates.values() if len(items) == 1]

    compile_to_brep = compile_geometry

    def generate_python_code(self) -> str:
        """Generate standalone deterministic CadQuery Python script (§24.4)."""
        lines = [
            "# Standalone CadQuery reconstruction script generated by Scan2CAD Studio",
            "import cadquery as cq\n",
        ]
        lines.append("# Parameters")
        for k, v in sorted(self.resolved_params.items()):
            lines.append(f"{k} = {v!r}")
        lines.append("")
        lines.append("# Feature Construction")
        lines.append("solids = {}")
        for f in self.features:
            fid = f["id"]
            op = f["operation"]
            p = f.get("parameters", {})

            if op not in self.SUPPORTED_OPERATIONS:
                raise CompilerError(f"PYTHON_EXPORT_UNSUPPORTED_OPERATION: {op}")

            if op == "EXTRUDED_RECTANGLE":
                l = self._resolve_val(p.get("length", 10.0))
                w = self._resolve_val(p.get("width", 10.0))
                h = self._resolve_val(p.get("height", 5.0))
                pos = p.get("position") or p.get("translate") or p.get("origin")
                if pos:
                    pos = self._resolve_val(pos)
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').box({l}, {w}, {h}, centered=(True, True, False)).translate(({float(pos[0])}, {float(pos[1])}, {float(pos[2])}))"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').box({l}, {w}, {h}, centered=(True, True, False))"
                    )

            elif op == "EXTRUDED_PROFILE":
                pts = self._resolve_val(p.get("points", []))
                h = self._resolve_val(p.get("height", 5.0))
                pos = p.get("position") or p.get("translate") or p.get("origin")
                if pos:
                    pos = self._resolve_val(pos)
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').polyline({pts!r}).close().extrude({h}).translate(({float(pos[0])}, {float(pos[1])}, {float(pos[2])}))"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').polyline({pts!r}).close().extrude({h})"
                    )

            elif op == "CYLINDER":
                r = self._resolve_val(p.get("radius", 5.0))
                h = self._resolve_val(p.get("height", 10.0))
                pos = p.get("position") or p.get("translate") or p.get("origin")
                if pos:
                    pos = self._resolve_val(pos)
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').circle({r}).extrude({h}).translate(({float(pos[0])}, {float(pos[1])}, {float(pos[2])}))"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').circle({r}).extrude({h})"
                    )

            elif op == "REVOLVE":
                prof = self._resolve_val(p.get("profile", []))
                angle = self._resolve_val(p.get("angle_deg", 360.0))
                lines.append(
                    f"solids[{fid!r}] = cq.Workplane('XZ').polyline({prof!r}).close().revolve({angle}, (0, 0, 0), (0, 1, 0))"
                )

            elif op == "TORUS_SEGMENT":
                bend_radius = float(
                    self._resolve_val(f.get("bend_radius", p.get("bend_radius", 50.0)))
                )
                outer_radius = float(
                    self._resolve_val(f.get("outer_radius", p.get("outer_radius", 15.0)))
                )
                inner_radius = float(
                    self._resolve_val(f.get("inner_radius", p.get("inner_radius", 0.0)))
                )
                angle = float(
                    self._resolve_val(f.get("angle_deg", p.get("angle_deg", 90.0)))
                )
                position = f.get("position") or p.get("position")
                if position:
                    position = self._resolve_val(position)
                lines.extend(
                    [
                        f"_torus_section = cq.Workplane('XZ').moveTo({bend_radius}, 0.0).circle({outer_radius}).val()",
                        "_torus_face = cq.Face.makeFromWires(_torus_section)",
                        f"_torus_outer = cq.Workplane(cq.Solid.revolve(_torus_face, {angle}, cq.Vector(0, 0, 0), cq.Vector(0, 0, 1)))",
                    ]
                )
                if 0.0 < inner_radius < outer_radius:
                    lines.extend(
                        [
                            f"_torus_section = cq.Workplane('XZ').moveTo({bend_radius}, 0.0).circle({inner_radius}).val()",
                            "_torus_face = cq.Face.makeFromWires(_torus_section)",
                            f"_torus_inner = cq.Workplane(cq.Solid.revolve(_torus_face, {angle}, cq.Vector(0, 0, 0), cq.Vector(0, 0, 1)))",
                            f"solids[{fid!r}] = _torus_outer.cut(_torus_inner)",
                        ]
                    )
                else:
                    lines.append(f"solids[{fid!r}] = _torus_outer")
                if position:
                    lines.append(
                        f"solids[{fid!r}] = solids[{fid!r}].translate(({float(position[0])}, {float(position[1])}, {float(position[2])}))"
                    )

            elif op == "HOLE_PATTERN":
                target = f.get("target") or (f.get("depends_on", [None])[0])
                diam = self._resolve_val(f.get("diameter", p.get("diameter", 4.0)))
                if "points" in f or "points" in p:
                    raw_pts = self._resolve_val(f.get("points") or p.get("points"))
                    holes = [(float(pt[0]), float(pt[1])) for pt in raw_pts]
                    lines.append(f"_holes_{fid} = {holes!r}")
                else:
                    px = self._resolve_val(f.get("pitch_x", p.get("pitch_x", 10.0)))
                    py = self._resolve_val(f.get("pitch_y", p.get("pitch_y", 10.0)))
                    lines.append(
                        f"_holes_{fid} = [(x, y) for x in (-{px}/2, {px}/2) for y in (-{py}/2, {py}/2)]"
                    )
                depth_mode = f.get("depth_mode", "THROUGH")
                if depth_mode == "THROUGH":
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].faces('>Z').workplane().pushPoints(_holes_{fid}).hole({diam})"
                    )
                else:
                    depth = self._resolve_val(f.get("depth", 5.0))
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].faces('>Z').workplane().pushPoints(_holes_{fid}).hole({diam}, depth={depth})"
                    )

            elif op == "CUT":
                t, tool = f.get("target"), f.get("tool")
                lines.append(f"solids[{fid!r}] = solids[{t!r}].cut(solids[{tool!r}])")

            elif op == "UNION":
                t, tool = f.get("target"), f.get("tool")
                lines.append(f"solids[{fid!r}] = solids[{t!r}].union(solids[{tool!r}])")

            elif op == "POCKET":
                target = f.get("target") or (f.get("depends_on", [None])[0])
                face = str(p.get("face", ">Z"))
                depth = self._resolve_val(p.get("depth", 2.0))
                if "points" in p:
                    pts = self._resolve_val(p["points"])
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].faces({face!r}).workplane().polyline({pts!r}).close().cutBlind(-{depth})"
                    )
                else:
                    l = self._resolve_val(p.get("length", 10.0))
                    w = self._resolve_val(p.get("width", 10.0))
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].faces({face!r}).workplane().rect({l}, {w}).cutBlind(-{depth})"
                    )

            elif op == "FILLET":
                target = f.get("target") or (f.get("depends_on", [None])[0])
                r = self._resolve_val(p.get("radius", 1.0))
                sel = p.get("selector")
                if sel:
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].edges({str(sel)!r}).fillet({r})"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].edges().fillet({r})"
                    )

            elif op == "CHAMFER":
                target = f.get("target") or (f.get("depends_on", [None])[0])
                length = self._resolve_val(p.get("length", 1.0))
                sel = p.get("selector")
                if sel:
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].edges({str(sel)!r}).chamfer({length})"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = solids[{target!r}].edges().chamfer({length})"
                    )

            elif op == "MIRROR":
                target = f.get("target") or (f.get("depends_on", [None])[0])
                plane = str(p.get("plane", "YZ"))
                keep_original = bool(p.get("union", True))
                lines.append(
                    f"solids[{fid!r}] = solids[{target!r}].mirror(mirrorPlane={plane!r}, union={keep_original!r})"
                )

            elif op == "TRANSFORM":
                target = f.get("target") or f.get("depends_on", [None])[0]
                matrix = self._transform_matrix(p.get("matrix"), fid)
                from scipy.spatial.transform import Rotation

                rotvec = Rotation.from_matrix(matrix[:3, :3]).as_rotvec()
                angle = float(np.linalg.norm(rotvec))
                expression = f"solids[{target!r}]"
                if angle > 1e-12:
                    axis = tuple(float(value) for value in rotvec / angle)
                    expression += (
                        f".rotate((0, 0, 0), {axis!r}, "
                        f"{math.degrees(angle)!r})"
                    )
                translation = tuple(float(value) for value in matrix[:3, 3])
                expression += f".translate({translation!r})"
                lines.append(f"solids[{fid!r}] = {expression}")

            elif op == "BSPLINE_EXTRUSION":
                pts = self._resolve_val(p.get("points", []))
                h = self._resolve_val(p.get("height", 5.0))
                periodic = bool(p.get("periodic", False))
                pos = p.get("position") or p.get("translate") or p.get("origin")
                pts_tuples = [(float(pt[0]), float(pt[1])) for pt in pts]
                if pos:
                    pos = self._resolve_val(pos)
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').spline({pts_tuples!r}, periodic={periodic!r}).close().extrude({h}).translate(({float(pos[0])}, {float(pos[1])}, {float(pos[2])}))"
                    )
                else:
                    lines.append(
                        f"solids[{fid!r}] = cq.Workplane('XY').spline({pts_tuples!r}, periodic={periodic!r}).close().extrude({h})"
                    )

            elif op in ("GENERAL_BREP_SOLID", "MESH_SURFACE_SOLID"):
                step_file = p.get("step_file", "model.step")
                bx = self._resolve_val(p.get("bbox_x", 10.0))
                by = self._resolve_val(p.get("bbox_y", 10.0))
                bz = self._resolve_val(p.get("bbox_z", 10.0))
                lines.append(
                    f"import os\nif os.path.exists({step_file!r}):\n    solids[{fid!r}] = cq.importers.importStep({step_file!r})\nelse:\n    solids[{fid!r}] = cq.Workplane('XY').box({bx}, {by}, {bz}, centered=(True, True, False))"
                )

            else:
                raise CompilerError(f"UNHANDLED_OP_FOR_PYTHON_EXPORT: {op}")

        lines.append(f"\nmodel = solids[{self.result_feature_id!r}]")
        return "\n".join(lines) + "\n"

    def export_all(self, directory: Path) -> dict[str, Any]:
        """Step 7 & 8: Export STEP, STL, Python, CAD JSON, and validation report."""
        directory.mkdir(parents=True, exist_ok=True)
        solid = self.compile_geometry()
        shape = cast(cq.Shape, solid.val())
        vol = float(shape.Volume())

        step_path = directory / "model.step"
        stl_path = directory / "model.stl"
        py_path = directory / "model.py"
        ir_path = directory / "model.cad.json"
        val_path = directory / "validation.json"

        # 1. Export STEP & STL
        cq.exporters.export(solid, str(step_path))
        from scan2cad_recovery.step_canonicalizer import canonicalize_step

        canonicalize_step(step_path)
        cq.exporters.export(solid, str(stl_path))

        # 2. Reimport STEP to verify roundtrip (§26)
        reimported = cast(cq.Shape, cq.importers.importStep(str(step_path)).val())
        if not reimported.isValid() or len(reimported.Solids()) != 1:
            raise CompilerError("STEP_ROUNDTRIP_CORRUPTED")
        reimport_vol = float(reimported.Volume())
        if abs(reimport_vol - vol) > max(1e-4, vol * 1e-6):
            raise CompilerError("STEP_ROUNDTRIP_VOLUME_DRIFT")

        # 3. Export CAD IR & Python source
        ir_path.write_text(
            json.dumps(self.cad_ir, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        py_path.write_text(self.generate_python_code(), encoding="utf-8")

        report = {
            "status": "INSUFFICIENT_DATA",
            "reason": "OBSERVABILITY_MASK_NOT_AVAILABLE",
            "brep_valid": True,
            "solid_count": 1,
            "step_roundtrip_valid": True,
            "volume_mm3": vol,
            "reimported_volume_mm3": reimport_vol,
            "features_compiled_count": len(self.features),
            "result_feature_id": self.result_feature_id,
            "not_metrological_certification": True,
        }
        val_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report


CADCompiler = CadCompiler
