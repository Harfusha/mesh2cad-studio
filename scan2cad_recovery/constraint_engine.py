"""General Constraint Engine conforming to Master Spec v10.0 §21.

Supports HARD, SOFT, RELATIONAL, and TOPOLOGICAL constraints, conflict detection,
parameter locking, and deterministic constraint solving without arbitrary averaging.
"""

from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Any, Literal, cast

ConstraintType = Literal["HARD", "SOFT", "RELATIONAL", "TOPOLOGICAL"]


class ConstraintConflictError(ValueError):
    """Raised when contradictory HARD constraints or impossible bounds occur (§21.5)."""

    pass


@dataclass
class Constraint:
    id: str
    type: ConstraintType
    target: str
    operator: str = "=="  # ==, <=, >=, ≈, EQUALS, THROUGH_HOLE, INSIDE_BOUNDS
    value: Any = None
    source: str = "USER_CONFIRMED"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "target": self.target,
            "operator": self.operator,
            "value": self.value,
            "source": self.source,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Constraint:
        return cls(
            id=data["id"],
            type=data["type"],
            target=data["target"],
            operator=data.get("operator", "=="),
            value=data.get("value"),
            source=data.get("source", "USER_CONFIRMED"),
            description=data.get("description", ""),
        )


@dataclass
class ParameterSpec:
    value: float
    unit: str = "mm"
    locked: bool = False
    source: str = "MEASURED"
    lower_bound: float | None = None
    upper_bound: float | None = None


class ConstraintSolver:
    """Deterministic constraint solver with fail-closed conflict resolution."""

    def __init__(
        self,
        parameters: dict[str, ParameterSpec | float | dict[str, Any]],
        constraints: list[Constraint] | None = None,
        cad_ir: dict[str, Any] | None = None,
        geometry: dict[str, Any] | None = None,
    ) -> None:
        self.parameters: dict[str, ParameterSpec] = {}
        for k, v in parameters.items():
            if isinstance(v, ParameterSpec):
                self.parameters[k] = ParameterSpec(
                    value=float(v.value),
                    unit=v.unit,
                    locked=v.locked,
                    source=v.source,
                    lower_bound=v.lower_bound,
                    upper_bound=v.upper_bound,
                )
            elif isinstance(v, dict):
                self.parameters[k] = ParameterSpec(
                    value=float(v.get("value", 0.0)),
                    unit=v.get("unit", "mm"),
                    locked=bool(v.get("locked", False)),
                    source=v.get("source", "MEASURED"),
                    lower_bound=v.get("lower_bound"),
                    upper_bound=v.get("upper_bound"),
                )
            else:
                self.parameters[k] = ParameterSpec(value=float(v))
        self.constraints: list[Constraint] = list(constraints or [])
        self.cad_ir = cad_ir
        self.geometry = geometry

    def add_constraint(self, c: Constraint) -> None:
        self.constraints.append(c)

    def _verify_inside_bounds(
        self, c: Constraint, resolved: dict[str, ParameterSpec]
    ) -> None:
        """Verify TOPOLOGICAL INSIDE_BOUNDS constraint against resolved parameters."""
        if isinstance(c.value, dict):
            b_name = c.value.get("bound") or c.value.get("boundary")
            if not b_name or b_name not in resolved:
                raise ConstraintConflictError(
                    f"UNKNOWN_CONSTRAINT_REFERENCE: '{b_name}' not found in parameters"
                )
            limit_val = resolved[b_name].value
            bound_label = b_name
            d_ref = c.value.get("feature_size") or c.value.get("hole_diameter")
            if isinstance(d_ref, str):
                if d_ref not in resolved:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: '{d_ref}' not found in parameters"
                    )
                size_val = resolved[d_ref].value
            elif isinstance(d_ref, (int, float)):
                size_val = float(d_ref)
            else:
                size_val = 0.0
            margin = float(c.value.get("margin", 0.0))
        elif isinstance(c.value, str):
            if c.value not in resolved:
                raise ConstraintConflictError(
                    f"UNKNOWN_CONSTRAINT_REFERENCE: '{c.value}' not found in parameters"
                )
            limit_val = resolved[c.value].value
            bound_label = c.value
            size_val = (
                resolved["hole_diameter"].value
                if "hole_diameter" in resolved and c.target in ("pitch_x", "pitch_y")
                else 0.0
            )
            margin = 0.0
        elif isinstance(c.value, (int, float)):
            limit_val = float(c.value)
            bound_label = str(limit_val)
            size_val = (
                resolved["hole_diameter"].value
                if "hole_diameter" in resolved and c.target in ("pitch_x", "pitch_y")
                else 0.0
            )
            margin = 0.0
        else:
            raise ConstraintConflictError(f"INVALID_TOPOLOGICAL_VALUE: {c.value}")

        if c.target not in resolved:
            raise ConstraintConflictError(
                f"UNKNOWN_CONSTRAINT_TARGET: '{c.target}' not found in parameters"
            )

        t_val = resolved[c.target].value
        total_extent = t_val + size_val + margin
        if total_extent >= limit_val:
            raise ConstraintConflictError(
                f"TOPOLOGICAL_VIOLATION_OUTSIDE_BOUNDS: {c.target}({t_val}) + size({size_val}) + margin({margin}) = {total_extent} >= {bound_label}({limit_val})"
            )

    def _verify_through_hole(
        self, c: Constraint, resolved: dict[str, ParameterSpec]
    ) -> None:
        """Verify that target hole is a confirmed through-hole penetrating full reference thickness (§17, §21.4, §23.6).

        Fails closed on missing data, unknown reference, fake flags, non-hole operations, or blind holes.
        """
        HOLE_CUT_OPERATIONS = {"HOLE_PATTERN", "CUT", "REVOLVE"}
        NON_HOLE_OPERATIONS = {
            "EXTRUDED_RECTANGLE",
            "EXTRUDED_PROFILE",
            "CYLINDER",
            "UNION",
            "POCKET",
            "FILLET",
            "CHAMFER",
            "MIRROR",
        }

        cad_ir = self.cad_ir
        if isinstance(c.value, dict) and "cad_ir" in c.value:
            cad_ir = c.value["cad_ir"]

        feature = None
        if cad_ir and isinstance(cad_ir, dict) and "features" in cad_ir:
            target_id = (
                c.value.get("feature_id")
                if isinstance(c.value, dict) and c.value.get("feature_id")
                else c.target
            )
            for f in cad_ir.get("features", []):
                if isinstance(f, dict) and f.get("id") == target_id:
                    feature = f
                    break

        if feature is not None:
            cad_ir = cast(dict[str, Any], cad_ir)
            op = feature.get("operation")
            # 1. Operation check: must be a supported hole/cut operation
            if op in NON_HOLE_OPERATIONS or op not in HOLE_CUT_OPERATIONS:
                raise ConstraintConflictError(
                    f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: feature '{feature.get('id')}' operation '{op}' is not a through hole or cut"
                )

            if op == "REVOLVE":
                angle_deg = feature.get("parameters", {}).get(
                    "angle_deg", feature.get("angle_deg", 360.0)
                )
                if isinstance(angle_deg, str):
                    angle_deg = (
                        resolved[angle_deg].value
                        if angle_deg in resolved
                        else float(angle_deg)
                    )
                if float(angle_deg) < 360.0 - 1e-4:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: revolve feature '{feature.get('id')}' angle {angle_deg}° is not full 360° closed rotation"
                    )

                raw_prof = feature.get("parameters", {}).get("profile") or feature.get(
                    "profile"
                )
                if not raw_prof or len(raw_prof) < 3:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: revolve feature '{feature.get('id')}' missing profile points"
                    )
                pts = []
                for p in raw_prof:
                    px = (
                        resolved[p[0]].value
                        if isinstance(p[0], str) and p[0] in resolved
                        else float(p[0])
                    )
                    pz = (
                        resolved[p[1]].value
                        if isinstance(p[1], str) and p[1] in resolved
                        else float(p[1])
                    )
                    pts.append((px, pz))
                min_r = min(p[0] for p in pts)
                if min_r <= 1e-5:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: revolve feature '{feature.get('id')}' profile touches revolution axis (min radius {min_r:.4f} <= 0); solid center is not a through bore"
                    )

                bore_param = feature.get("parameters", {}).get(
                    "bore_radius"
                ) or feature.get("bore_radius")
                if bore_param:
                    bore_val = (
                        resolved[bore_param].value
                        if isinstance(bore_param, str) and bore_param in resolved
                        else float(bore_param)
                    )
                    if bore_val <= 0:
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: revolve feature '{feature.get('id')}' bore_radius {bore_val} <= 0"
                        )
                    if bore_val > min_r + 1e-4:
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: declared bore_radius {bore_val} > profile inner radius {min_r:.4f}"
                        )

                # CadQuery B-Rep clash check for center core
                try:
                    import cadquery as cq

                    rev_solid = (
                        cq.Workplane("XZ")
                        .polyline(pts)
                        .close()
                        .revolve(float(angle_deg), (0, 0, 0), (0, 0, 1))
                    )
                    shape = cast(cq.Shape, rev_solid.val())
                    if not shape.isValid() or len(shape.Solids()) != 1:
                        raise ConstraintConflictError(
                            "TOPOLOGICAL_VIOLATION_INVALID_BREP: revolve solid is not a single valid solid"
                        )
                    bb = shape.BoundingBox()
                    test_r = min_r * 0.95
                    test_h = (bb.zmax - bb.zmin) + 2.0
                    test_cyl = (
                        cq.Workplane("XY")
                        .circle(test_r)
                        .extrude(test_h)
                        .translate((0, 0, bb.zmin - 1.0))
                    )
                    clash = shape.intersect(cast(cq.Shape, test_cyl.val()))
                    if clash.Volume() > 1e-5:
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: revolve center contains solid material (clash volume {clash.Volume():.4f})"
                        )
                except ConstraintConflictError:
                    raise
                except Exception as exc:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: failed to compile revolve solid: {exc}"
                    ) from exc
                return

            # 2. Check target base body exists
            base_id = feature.get("target")
            base_feature = None
            if base_id:
                base_feature = next(
                    (
                        f
                        for f in cad_ir.get("features", [])
                        if isinstance(f, dict) and f.get("id") == base_id
                    ),
                    None,
                )
                if base_feature is None and base_id not in resolved:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: target body '{base_id}' for hole '{feature.get('id')}' not found"
                    )
            elif op in ("HOLE_PATTERN", "CUT"):
                raise ConstraintConflictError(
                    f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: feature '{feature.get('id')}' missing target body reference"
                )

            # 3. Determine base thickness
            base_thickness = None
            if base_feature and isinstance(base_feature.get("parameters"), dict):
                b_params = base_feature["parameters"]
                h_ref = (
                    b_params.get("height")
                    or b_params.get("thickness")
                    or b_params.get("length")
                )
                if h_ref in resolved:
                    base_thickness = resolved[h_ref].value
                elif isinstance(h_ref, (int, float)):
                    base_thickness = float(h_ref)

            if base_thickness is None:
                if "thickness" in resolved:
                    base_thickness = resolved["thickness"].value
                elif "height" in resolved:
                    base_thickness = resolved["height"].value

            if (
                base_thickness is None
                or base_thickness <= 0
                or not math.isfinite(base_thickness)
            ):
                raise ConstraintConflictError(
                    f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: base thickness unknown or non-positive for hole feature '{feature.get('id')}'"
                )

            # 4. Check specific operation geometry
            if op == "HOLE_PATTERN":
                depth_mode = feature.get("depth_mode")
                depth_val = None
                if feature.get("depth") is not None:
                    d_ref = feature["depth"]
                    if isinstance(d_ref, str):
                        if d_ref not in resolved:
                            raise ConstraintConflictError(
                                f"UNKNOWN_CONSTRAINT_REFERENCE: depth param '{d_ref}' not found in parameters"
                            )
                        depth_val = resolved[d_ref].value
                    else:
                        depth_val = float(d_ref)

                if (
                    depth_mode in ("BLIND", "POCKET")
                    or feature.get("blind") is True
                    or feature.get("through") is False
                ):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: feature '{feature.get('id')}' is blind (depth_mode='{depth_mode}')"
                    )

                if depth_mode == "THROUGH" or (
                    depth_val is not None and depth_val >= base_thickness - 1e-7
                ):
                    if depth_val is not None and depth_val < base_thickness - 1e-7:
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: feature '{feature.get('id')}' depth {depth_val} < base thickness {base_thickness}"
                        )
                    # Verify hole coordinates lie within base body footprint if rectangular
                    if (
                        base_feature
                        and base_feature.get("operation") == "EXTRUDED_RECTANGLE"
                    ):
                        bp = base_feature.get("parameters", {})
                        bl_ref = bp.get("length")
                        bw_ref = bp.get("width")
                        bl = (
                            resolved[bl_ref].value
                            if isinstance(bl_ref, str) and bl_ref in resolved
                            else float(bl_ref or 100.0)
                        )
                        bw = (
                            resolved[bw_ref].value
                            if isinstance(bw_ref, str) and bw_ref in resolved
                            else float(bw_ref or 100.0)
                        )
                        if "points" in feature or "points" in feature.get(
                            "parameters", {}
                        ):
                            raw_pts = feature.get("points") or feature.get(
                                "parameters", {}
                            ).get("points")
                            holes = [(float(p[0]), float(p[1])) for p in raw_pts]
                        else:
                            px_ref = feature.get("pitch_x") or feature.get(
                                "parameters", {}
                            ).get("pitch_x", 10.0)
                            py_ref = feature.get("pitch_y") or feature.get(
                                "parameters", {}
                            ).get("pitch_y", 10.0)
                            px = (
                                resolved[px_ref].value
                                if isinstance(px_ref, str) and px_ref in resolved
                                else float(px_ref)
                            )
                            py = (
                                resolved[py_ref].value
                                if isinstance(py_ref, str) and py_ref in resolved
                                else float(py_ref)
                            )
                            holes = [
                                (x, y)
                                for x in (-px / 2, px / 2)
                                for y in (-py / 2, py / 2)
                            ]
                        if holes and all(
                            abs(hx) >= bl / 2 or abs(hy) >= bw / 2 for hx, hy in holes
                        ):
                            raise ConstraintConflictError(
                                f"TOPOLOGICAL_VIOLATION_NO_INTERSECTION: all hole coordinates lie outside target body '{base_id}' footprint"
                            )

                    # B-Rep pierce check for HOLE_PATTERN
                    try:
                        import cadquery as cq
                        from scan2cad_recovery.cad_compiler import CadCompiler

                        compiler = CadCompiler(
                            cad_ir,
                            resolved_params={k: p.value for k, p in resolved.items()},
                        )
                        compiler.compile_geometry()
                        if hasattr(compiler, "built_solids"):
                            base_s = compiler.built_solids.get(cast(str, base_id))
                            cut_s = compiler.built_solids.get(cast(str, feature.get("id")))
                            if base_s is not None and cut_s is not None:
                                base_bot = cast(list[cq.Face], base_s.faces("<Z").vals())
                                cut_bot = cast(list[cq.Face], cut_s.faces("<Z").vals())
                                base_top = cast(list[cq.Face], base_s.faces(">Z").vals())
                                cut_top = cast(list[cq.Face], cut_s.faces(">Z").vals())
                                if (
                                    base_bot
                                    and cut_bot
                                    and sum(float(f.Area()) for f in cut_bot)
                                    >= sum(float(f.Area()) for f in base_bot) - 1e-5
                                ):
                                    raise ConstraintConflictError(
                                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: HOLE_PATTERN does not pierce bottom face of '{base_id}'"
                                    )
                                if (
                                    base_top
                                    and cut_top
                                    and sum(float(f.Area()) for f in cut_top)
                                    >= sum(float(f.Area()) for f in base_top) - 1e-5
                                ):
                                    raise ConstraintConflictError(
                                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: HOLE_PATTERN does not pierce top face of '{base_id}'"
                                    )
                    except ConstraintConflictError:
                        raise
                    except Exception as exc:
                        raise ConstraintConflictError(
                            f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: failed to compile HOLE_PATTERN B-Rep geometry: {exc}"
                        ) from exc
                    return

                if depth_val is not None:
                    if depth_val < base_thickness - 1e-7:
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: hole depth {depth_val} < base thickness {base_thickness}"
                        )
                    return

                raise ConstraintConflictError(
                    f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: feature '{feature.get('id')}' missing verified through depth"
                )

            elif op == "CUT":
                tool_id = feature.get("tool")
                if not tool_id:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: CUT feature '{feature.get('id')}' missing tool"
                    )
                tool_feature = next(
                    (
                        f
                        for f in cad_ir.get("features", [])
                        if isinstance(f, dict) and f.get("id") == tool_id
                    ),
                    None,
                )
                if not tool_feature:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: CUT tool '{tool_id}' not found"
                    )

                # Strict CadQuery B-Rep geometric verification using CadCompiler
                try:
                    import cadquery as cq
                    from scan2cad_recovery.cad_compiler import CadCompiler

                    compiler = CadCompiler(
                        cad_ir,
                        resolved_params={k: p.value for k, p in resolved.items()},
                    )
                    compiler.compile_geometry()
                except Exception as exc:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: failed to compile CUT B-Rep geometry: {exc}"
                    ) from exc

                base_s = compiler.built_solids.get(cast(str, base_id))
                tool_s = compiler.built_solids.get(cast(str, tool_id))
                cut_s = compiler.built_solids.get(cast(str, feature.get("id")))
                if base_s is None or tool_s is None:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: CUT base '{base_id}' or tool '{tool_id}' solid missing"
                    )

                # 1. Intersection check
                try:
                    inter = base_s.intersect(tool_s)
                    inter_val = inter.val() if inter is not None else None
                    if (
                        inter_val is None
                        or not hasattr(inter_val, "Volume")
                        or inter_val.Volume() <= 1e-6
                    ):
                        raise ConstraintConflictError(
                            f"TOPOLOGICAL_VIOLATION_NO_INTERSECTION: CUT cutter '{tool_id}' does not intersect target body '{base_id}'"
                        )
                except ConstraintConflictError:
                    raise
                except Exception:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NO_INTERSECTION: CUT cutter '{tool_id}' does not intersect target body '{base_id}'"
                    )

                # 2. Z-range penetration check
                bb_base = cast(cq.Shape, base_s.val()).BoundingBox()
                bb_tool = cast(cq.Shape, tool_s.val()).BoundingBox()
                bb_inter = cast(cq.Shape, inter_val).BoundingBox()
                if (
                    bb_tool.zmin > bb_base.zmin + 1e-4
                    or bb_tool.zmax < bb_base.zmax - 1e-4
                ):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: CUT cutter '{tool_id}' Z-range [{bb_tool.zmin:.2f}, {bb_tool.zmax:.2f}] does not fully penetrate target body '{base_id}' Z-range [{bb_base.zmin:.2f}, {bb_base.zmax:.2f}]"
                    )
                if (
                    bb_inter.zmin > bb_base.zmin + 1e-4
                    or bb_inter.zmax < bb_base.zmax - 1e-4
                ):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: CUT intersection does not reach both opposing faces of '{base_id}'"
                    )

                # 3. Pierce both faces check
                if cut_s is not None:
                    base_bot = cast(list[cq.Face], base_s.faces("<Z").vals())
                    cut_bot = cast(list[cq.Face], cut_s.faces("<Z").vals())
                    base_top = cast(list[cq.Face], base_s.faces(">Z").vals())
                    cut_top = cast(list[cq.Face], cut_s.faces(">Z").vals())
                    if base_bot and cut_bot:
                        if (
                            sum(float(f.Area()) for f in cut_bot)
                            >= sum(float(f.Area()) for f in base_bot) - 1e-5
                        ):
                            raise ConstraintConflictError(
                                f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: CUT does not pierce bottom face of '{base_id}' (blind cut)"
                            )
                    if base_top and cut_top:
                        if (
                            sum(float(f.Area()) for f in cut_top)
                            >= sum(float(f.Area()) for f in base_top) - 1e-5
                        ):
                            raise ConstraintConflictError(
                                f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: CUT does not pierce top face of '{base_id}' (blind cut)"
                            )
                return

        if isinstance(c.value, dict):
            op_dict = c.value.get("operation")
            if op_dict and op_dict in NON_HOLE_OPERATIONS:
                raise ConstraintConflictError(
                    f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: operation '{op_dict}' is not a through hole or cut"
                )

            if op_dict == "CUT":
                tool_zmin = c.value.get("cutter_z_min")
                tool_zmax = c.value.get("cutter_z_max")
                base_zmin = c.value.get("base_z_min")
                base_zmax = c.value.get("base_z_max")
                overlap_xy = c.value.get("overlap_xy")
                if None in (tool_zmin, tool_zmax, base_zmin, base_zmax):
                    raise ConstraintConflictError(
                        "INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: CUT requires explicit cutter_z_min, cutter_z_max, base_z_min, and base_z_max to prove penetration"
                    )
                if overlap_xy is False:
                    raise ConstraintConflictError(
                        "TOPOLOGICAL_VIOLATION_NO_INTERSECTION: cutter does not overlap target body in XY plane"
                    )
                if (
                    float(cast(str | int | float, tool_zmin)) > float(cast(str | int | float, base_zmin)) + 1e-4
                    or float(cast(str | int | float, tool_zmax)) < float(cast(str | int | float, base_zmax)) - 1e-4
                ):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: cutter Z-range [{tool_zmin}, {tool_zmax}] does not fully penetrate base Z-range [{base_zmin}, {base_zmax}]"
                    )
                return

            if op_dict == "REVOLVE":
                prof = c.value.get("profile")
                if not prof or len(prof) < 3:
                    raise ConstraintConflictError(
                        "INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: revolve missing profile points"
                    )
                min_r = min(float(p[0]) for p in prof)
                if min_r <= 1e-5:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: revolve profile touches revolution axis (min_r={min_r:.4f} <= 0)"
                    )
                return

            thick_key = c.value.get("reference_thickness") or c.value.get("thickness")
            depth_key = c.value.get("depth") or c.value.get("hole_depth")

            if thick_key is None and depth_key is None:
                if "through" in c.value and c.value["through"] is False:
                    raise ConstraintConflictError(
                        "TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: hole specified as through=False"
                    )
                if c.value.get("depth_mode") in ("BLIND", "POCKET"):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: depth_mode='{c.value.get('depth_mode')}'"
                    )
                raise ConstraintConflictError(
                    "INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: metadata flag alone cannot prove through-hole without geometric depth and thickness evidence"
                )

            if not thick_key:
                raise ConstraintConflictError(
                    "INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: missing reference thickness in constraint value"
                )

            if isinstance(thick_key, str):
                if thick_key not in resolved:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: '{thick_key}' not found in parameters"
                    )
                thick_val = resolved[thick_key].value
            else:
                thick_val = float(thick_key)

            if depth_key is None:
                if c.target in resolved:
                    depth_val = resolved[c.target].value
                else:
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: no hole depth for '{c.target}'"
                    )
            elif isinstance(depth_key, str):
                if depth_key not in resolved:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: '{depth_key}' not found in parameters"
                    )
                depth_val = resolved[depth_key].value
            else:
                depth_val = float(depth_key)

            if depth_val < thick_val - 1e-7:
                raise ConstraintConflictError(
                    f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: hole depth {depth_val} < reference thickness {thick_val}"
                )
            return

            raise ConstraintConflictError(
                f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: cannot verify THROUGH_HOLE from constraint value {c.value}"
            )

        if isinstance(c.value, str):
            if c.value not in resolved:
                raise ConstraintConflictError(
                    f"UNKNOWN_CONSTRAINT_REFERENCE: '{c.value}' not found in parameters"
                )
            thick_val = resolved[c.value].value
            if c.target in resolved:
                depth_val = resolved[c.target].value
                if depth_val < thick_val - 1e-7:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: '{c.target}'({depth_val}) < reference '{c.value}'({thick_val})"
                    )
                return
            raise ConstraintConflictError(
                f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: cannot determine depth for '{c.target}' against '{c.value}'"
            )

        if isinstance(c.value, (int, float)):
            thick_val = float(c.value)
            if c.target in resolved:
                depth_val = resolved[c.target].value
                if depth_val < thick_val - 1e-7:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: '{c.target}'({depth_val}) < reference thickness {thick_val}"
                    )
                return
            raise ConstraintConflictError(
                f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: cannot determine depth for '{c.target}'"
            )

        if c.value is None:
            if c.target == "hole_depth" and "thickness" in resolved:
                depth_val = resolved["hole_depth"].value
                thick_val = resolved["thickness"].value
                if depth_val < thick_val - 1e-7:
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: hole_depth({depth_val}) < thickness({thick_val})"
                    )
                return

            if self.geometry and isinstance(self.geometry, dict):
                geom_topo = self.geometry.get("topology", "")
                if geom_topo in (
                    "FOUR_THROUGH_HOLES_HYPOTHESIS",
                    "THROUGH_BORE_CANDIDATE",
                ):
                    if c.source == "USER_CONFIRMED":
                        return
                    raise ConstraintConflictError(
                        f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: topology '{geom_topo}' requires user confirmation"
                    )
                if geom_topo in ("BLIND_HOLE", "BLIND_HOLE_HYPOTHESIS", "POCKET"):
                    raise ConstraintConflictError(
                        f"TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE: geometry topology is '{geom_topo}'"
                    )

            raise ConstraintConflictError(
                f"INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION: cannot verify THROUGH_HOLE on '{c.target}' without reference thickness, CAD IR, or geometry"
            )

    def solve(self) -> dict[str, Any]:
        """Solve all constraints and return resolved parameters and audit report."""
        resolved: dict[str, ParameterSpec] = {
            k: ParameterSpec(
                value=p.value,
                unit=p.unit,
                locked=p.locked,
                source=p.source,
                lower_bound=p.lower_bound,
                upper_bound=p.upper_bound,
            )
            for k, p in self.parameters.items()
        }

        # Step 0: Validate declared constraint types and target parameters exist
        VALID_TYPES = {"HARD", "SOFT", "RELATIONAL", "TOPOLOGICAL"}
        cad_features = set()
        if self.cad_ir and isinstance(self.cad_ir, dict):
            cad_features = {
                f.get("id")
                for f in self.cad_ir.get("features", [])
                if isinstance(f, dict) and f.get("id")
            }

        for c in self.constraints:
            if c.type not in VALID_TYPES:
                raise ConstraintConflictError(
                    f"UNSUPPORTED_CONSTRAINT_TYPE: '{c.type}' on '{c.target}'"
                )
            has_target = c.target in resolved or c.target in cad_features
            if not has_target and isinstance(c.value, dict) and "cad_ir" in c.value:
                val_ir = c.value["cad_ir"]
                if isinstance(val_ir, dict):
                    val_features = {
                        f.get("id")
                        for f in val_ir.get("features", [])
                        if isinstance(f, dict) and f.get("id")
                    }
                    if (
                        c.target in val_features
                        or c.value.get("feature_id") in val_features
                    ):
                        has_target = True
            if not has_target:
                raise ConstraintConflictError(
                    f"UNKNOWN_CONSTRAINT_TARGET: '{c.target}' not found in parameters"
                )

        # Step 1: Check parameter bounds consistency
        for name, p in resolved.items():
            if not math.isfinite(p.value) or p.value <= 0:
                raise ConstraintConflictError(
                    f"PARAMETER_NON_POSITIVE_OR_NON_FINITE: {name}={p.value}"
                )
            if p.lower_bound is not None and p.upper_bound is not None:
                if p.lower_bound > p.upper_bound:
                    raise ConstraintConflictError(
                        f"INVERTED_BOUNDS: {name} [{p.lower_bound}, {p.upper_bound}]"
                    )
            if p.lower_bound is not None and p.value < p.lower_bound:
                if p.locked:
                    raise ConstraintConflictError(
                        f"LOCKED_VALUE_OUT_OF_BOUNDS: {name}={p.value} < {p.lower_bound}"
                    )
                p.value = p.lower_bound
            if p.upper_bound is not None and p.value > p.upper_bound:
                if p.locked:
                    raise ConstraintConflictError(
                        f"LOCKED_VALUE_OUT_OF_BOUNDS: {name}={p.value} > {p.upper_bound}"
                    )
                p.value = p.upper_bound

        # Step 2: Process HARD constraints (==, =, <=, >=)
        hard_assignments: dict[str, float] = {}
        for c in self.constraints:
            if c.type == "HARD":
                p = resolved[c.target]
                if c.operator in ("==", "="):
                    val = float(c.value)
                    if c.target in hard_assignments:
                        if abs(hard_assignments[c.target] - val) > 1e-7:
                            # Contradictory hard constraints MUST NOT be averaged (§21.5)
                            raise ConstraintConflictError(
                                f"CONTRADICTORY_HARD_CONSTRAINTS on '{c.target}': {hard_assignments[c.target]} vs {val}"
                            )
                    hard_assignments[c.target] = val
                    if p.locked and abs(p.value - val) > 1e-7:
                        raise ConstraintConflictError(
                            f"LOCKED_PARAMETER_OVERRIDE_CONFLICT: '{c.target}' locked at {p.value}, hard constraint requires {val}"
                        )
                    if p.lower_bound is not None and val < p.lower_bound - 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_LOWER_BOUND: '{c.target}'={val} < lower_bound {p.lower_bound}"
                        )
                    if p.upper_bound is not None and val > p.upper_bound + 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_UPPER_BOUND: '{c.target}'={val} > upper_bound {p.upper_bound}"
                        )
                    p.value = val
                    p.locked = True
                    p.source = "USER_CONFIRMED"

                elif c.operator in ("<=", "=<"):
                    max_val = float(c.value)
                    if p.locked and p.value > max_val + 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_LOCKED: '{c.target}' locked at {p.value} exceeds <= {max_val}"
                        )
                    if p.lower_bound is not None and max_val < p.lower_bound - 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_BOUNDS: '{c.target}' <= {max_val} violates lower_bound {p.lower_bound}"
                        )
                    if not p.locked and p.value > max_val:
                        p.value = max_val
                    if p.upper_bound is None or max_val < p.upper_bound:
                        p.upper_bound = max_val

                elif c.operator in (">=", "=>"):
                    min_val = float(c.value)
                    if p.locked and p.value < min_val - 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_LOCKED: '{c.target}' locked at {p.value} violates >= {min_val}"
                        )
                    if p.upper_bound is not None and min_val > p.upper_bound + 1e-7:
                        raise ConstraintConflictError(
                            f"HARD_CONSTRAINT_VIOLATION_BOUNDS: '{c.target}' >= {min_val} violates upper_bound {p.upper_bound}"
                        )
                    if not p.locked and p.value < min_val:
                        p.value = min_val
                    if p.lower_bound is None or min_val > p.lower_bound:
                        p.lower_bound = min_val

                else:
                    raise ConstraintConflictError(
                        f"UNSUPPORTED_OPERATOR: '{c.operator}' for HARD constraint on '{c.target}'"
                    )

                if (
                    p.lower_bound is not None
                    and p.upper_bound is not None
                    and p.lower_bound > p.upper_bound + 1e-7
                ):
                    raise ConstraintConflictError(
                        f"CONTRADICTORY_BOUNDS_AFTER_HARD_CONSTRAINT: '{c.target}' lower [{p.lower_bound}] > upper [{p.upper_bound}]"
                    )

        # Step 3: Process RELATIONAL constraints (==, =, EQUALS) with chaining propagation
        relational_constraints = [c for c in self.constraints if c.type == "RELATIONAL"]
        locked_values: dict[str, float] = {
            k: p.value for k, p in resolved.items() if p.locked
        }
        for _ in range(len(resolved) + 1):
            changed = False
            for c in relational_constraints:
                if c.operator not in ("==", "=", "EQUALS"):
                    raise ConstraintConflictError(
                        f"UNSUPPORTED_OPERATOR: '{c.operator}' for RELATIONAL constraint on '{c.target}'"
                    )
                other = str(c.value)
                if other not in resolved:
                    raise ConstraintConflictError(
                        f"UNKNOWN_CONSTRAINT_REFERENCE: '{other}' not found in parameters"
                    )
                p_target = resolved[c.target]
                p_other = resolved[other]

                target_locked_val = locked_values.get(c.target)
                other_locked_val = locked_values.get(other)
                if target_locked_val is not None and other_locked_val is not None:
                    if abs(target_locked_val - other_locked_val) > 1e-7:
                        raise ConstraintConflictError(
                            f"RELATIONAL_CONFLICT_BOTH_LOCKED: {c.target}({target_locked_val}) != {other}({other_locked_val})"
                        )

                if other_locked_val is not None:
                    if abs(p_target.value - other_locked_val) > 1e-7:
                        p_target.value = other_locked_val
                        locked_values[c.target] = other_locked_val
                        changed = True
                elif target_locked_val is not None:
                    if abs(p_other.value - target_locked_val) > 1e-7:
                        p_other.value = target_locked_val
                        locked_values[other] = target_locked_val
                        changed = True
                elif abs(p_other.value - p_target.value) > 1e-7:
                    p_other.value = p_target.value
                    changed = True
            if not changed:
                break

        # Step 4: Process TOPOLOGICAL constraints (INSIDE_BOUNDS, THROUGH_HOLE)
        for c in self.constraints:
            if c.type == "TOPOLOGICAL":
                if c.operator == "INSIDE_BOUNDS":
                    self._verify_inside_bounds(c, resolved)
                elif c.operator == "THROUGH_HOLE":
                    self._verify_through_hole(c, resolved)
                else:
                    raise ConstraintConflictError(
                        f"UNSUPPORTED_OPERATOR: '{c.operator}' for TOPOLOGICAL constraint on '{c.target}'"
                    )

        # Step 5: Process SOFT constraints (guidance/approximate)
        for c in self.constraints:
            if c.type == "SOFT":
                if c.operator not in ("≈", "APPROX", "==", "="):
                    raise ConstraintConflictError(
                        f"UNSUPPORTED_OPERATOR: '{c.operator}' for SOFT constraint on '{c.target}'"
                    )
                p = resolved[c.target]
                if not p.locked:
                    target_val = float(c.value)
                    if p.lower_bound is not None:
                        target_val = max(target_val, p.lower_bound)
                    if p.upper_bound is not None:
                        target_val = min(target_val, p.upper_bound)
                    p.value = target_val

        # Step 6: Strict Final Verification of ALL Constraints Before Returning CONSTRAINTS_SATISFIED
        for c in self.constraints:
            final_spec = resolved.get(c.target)
            if c.type == "HARD":
                if final_spec is None:
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: target '{c.target}' missing"
                    )
                if c.operator in ("==", "="):
                    if abs(final_spec.value - float(c.value)) > 1e-7:
                        raise ConstraintConflictError(
                            f"CONSTRAINT_NOT_SATISFIED: {c.id} HARD {c.target} == {c.value} got {final_spec.value}"
                        )
                elif c.operator in ("<=", "=<"):
                    if final_spec.value > float(c.value) + 1e-7:
                        raise ConstraintConflictError(
                            f"CONSTRAINT_NOT_SATISFIED: {c.id} HARD {c.target} <= {c.value} got {final_spec.value}"
                        )
                elif c.operator in (">=", "=>"):
                    if final_spec.value < float(c.value) - 1e-7:
                        raise ConstraintConflictError(
                            f"CONSTRAINT_NOT_SATISFIED: {c.id} HARD {c.target} >= {c.value} got {final_spec.value}"
                        )
                else:
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: unsupported hard operator '{c.operator}'"
                    )
            elif c.type == "RELATIONAL":
                if final_spec is None:
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: target '{c.target}' missing"
                    )
                other_val = resolved[str(c.value)].value
                if abs(final_spec.value - other_val) > 1e-7:
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: {c.id} RELATIONAL {c.target} == {c.value} ({final_spec.value} != {other_val})"
                    )
            elif c.type == "TOPOLOGICAL":
                if c.operator == "INSIDE_BOUNDS":
                    self._verify_inside_bounds(c, resolved)
                elif c.operator == "THROUGH_HOLE":
                    self._verify_through_hole(c, resolved)
                else:
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: unsupported topological operator '{c.operator}'"
                    )
            elif c.type == "SOFT":
                if c.operator not in ("≈", "APPROX", "==", "="):
                    raise ConstraintConflictError(
                        f"CONSTRAINT_NOT_SATISFIED: unsupported soft operator '{c.operator}'"
                    )
            else:
                raise ConstraintConflictError(
                    f"CONSTRAINT_NOT_SATISFIED: unsupported constraint type '{c.type}'"
                )

        # Verify final parameter bounds
        for name, p in resolved.items():
            if p.lower_bound is not None and p.value < p.lower_bound - 1e-7:
                raise ConstraintConflictError(
                    f"FINAL_PARAMETER_OUT_OF_BOUNDS: {name}={p.value} < lower_bound {p.lower_bound}"
                )
            if p.upper_bound is not None and p.value > p.upper_bound + 1e-7:
                raise ConstraintConflictError(
                    f"FINAL_PARAMETER_OUT_OF_BOUNDS: {name}={p.value} > upper_bound {p.upper_bound}"
                )

        return {
            "parameters": {k: p.value for k, p in resolved.items()},
            "specs": {
                k: {
                    "value": p.value,
                    "unit": p.unit,
                    "locked": p.locked,
                    "source": p.source,
                    "lower_bound": p.lower_bound,
                    "upper_bound": p.upper_bound,
                }
                for k, p in resolved.items()
            },
            "constraints_applied_count": len(self.constraints),
            "status": "CONSTRAINTS_SATISFIED",
        }
