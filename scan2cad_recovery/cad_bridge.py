"""Live CAD Bridge for real-time synchronization with FreeCAD and parametric CAD editors.

Translates Scan2Cad CAD IR into executable native FreeCAD Python macro scripts
and provides WebSocket/streaming protocol for live parametric updates.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


class FreeCadScriptBridge:
    """Translates CAD IR features and parameters into standalone FreeCAD Python scripts."""

    def __init__(
        self, cad_ir_or_params: dict[str, Any], family: str = "GENERAL_ARBITRARY"
    ) -> None:
        self.data = cad_ir_or_params
        self.family = family

    def generate_freecad_script(self, document_name: str = "Scan2Cad_Model") -> str:
        """Generate executable FreeCAD Python script using native Part and Draft modules."""
        lines = [
            "# ===================================================================",
            "# Scan2Cad Studio -> FreeCAD Live Synchronization Macro",
            "# Automatically generated parametric CAD feature tree",
            "# ===================================================================",
            "import FreeCAD as App",
            "import Part",
            "import math",
            "",
            f"doc = App.newDocument('{document_name}') if App.ActiveDocument is None else App.ActiveDocument",
            "doc.openTransaction('Scan2Cad Reconstruction')",
            "",
            "solids = []",
        ]

        features = self.data.get("features", [])
        params = self.data.get("parameters", self.data)

        if not isinstance(params, dict) or not isinstance(features, list):
            raise ValueError("CAD_FREECAD_IR_INVALID")
        params = {
            key: value.get("value") if isinstance(value, dict) else value
            for key, value in params.items()
        }
        if features and any(
            feat.get("operation") not in {
                "EXTRUDED_RECTANGLE", "BOX", "CYLINDER", "HOLE", "HOLE_PATTERN", "TRANSFORM"
            }
            for feat in features
        ):
            raise ValueError("CAD_FREECAD_OPERATION_UNSUPPORTED")
        if not features:
            required = {"length", "width", "thickness", "pitch_x", "pitch_y", "hole_diameter"}
            if self.family != "PLATE_FOUR_HOLES" or not required <= params.keys():
                raise ValueError("CAD_FREECAD_PARAMETERS_UNAVAILABLE")
            if any(not isinstance(params[k], (int, float)) or not math.isfinite(params[k]) for k in required):
                raise ValueError("CAD_FREECAD_PARAMETERS_INVALID")

        if features:
            transform_compiler = None
            transform_index = next(
                (
                    index
                    for index, feature in enumerate(features)
                    if feature.get("operation") == "TRANSFORM"
                ),
                None,
            )
            if transform_index is not None:
                transform = features[transform_index]
                target_id = transform.get("target") or next(
                    iter(transform.get("depends_on", [])), None
                )
                prefix = features[:transform_index]
                primitive_count = sum(
                    feature.get("operation")
                    in ("EXTRUDED_RECTANGLE", "BOX", "CYLINDER")
                    for feature in prefix
                )
                if (
                    transform_index != len(features) - 1
                    or transform_index == 0
                    or target_id != features[transform_index - 1].get("id")
                    or primitive_count != 1
                    or features[0].get("operation")
                    not in ("EXTRUDED_RECTANGLE", "BOX", "CYLINDER")
                    or self.data.get("result_feature_id", features[-1].get("id"))
                    != features[-1].get("id")
                ):
                    raise ValueError("CAD_FREECAD_TRANSFORM_CHAIN_UNSUPPORTED")
                from .cad_compiler import CadCompiler

                transform_compiler = CadCompiler(self.data)
                transform_compiler.validate_schema()

            for idx, feat in enumerate(features):
                fid = feat.get("id", f"feature_{idx}")
                op = feat.get("operation", "")
                p = feat.get("parameters", {})
                if not isinstance(p, dict):
                    raise ValueError("CAD_FREECAD_FEATURE_PARAMETERS_INVALID")

                def value(*names: str) -> float:
                    raw = next((p[n] for n in names if n in p), None)
                    if isinstance(raw, str):
                        raw = params.get(raw)
                    if isinstance(raw, dict):
                        raw = raw.get("value")
                    if not isinstance(raw, (int, float)) or not math.isfinite(raw):
                        raise ValueError("CAD_FREECAD_FEATURE_PARAMETER_UNRESOLVED")
                    return float(raw)

                def point() -> list[float]:
                    raw = p.get("position", p.get("origin", [0.0, 0.0, 0.0]))
                    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
                        raise ValueError("CAD_FREECAD_FEATURE_POSITION_INVALID")
                    result = []
                    for coordinate in raw:
                        if isinstance(coordinate, str):
                            coordinate = params.get(coordinate)
                        if isinstance(coordinate, dict):
                            coordinate = coordinate.get("value")
                        if not isinstance(coordinate, (int, float)) or not math.isfinite(coordinate):
                            raise ValueError("CAD_FREECAD_FEATURE_POSITION_INVALID")
                        result.append(float(coordinate))
                    return result

                if op in ("EXTRUDED_RECTANGLE", "BOX"):
                    l, w, h = value("length", "dx"), value("width", "dy"), value("height", "dz")
                    pos = point()
                    lines.extend(
                        [
                            f"# Feature: {fid} (BOX)",
                            f"b_{idx} = Part.makeBox({l:.4f}, {w:.4f}, {h:.4f}, App.Vector({pos[0] - l / 2:.4f}, {pos[1] - w / 2:.4f}, {pos[2]:.4f}))",
                            f"solids.append(b_{idx})",
                        ]
                    )
                elif op == "CYLINDER":
                    r, h = value("radius"), value("height")
                    pos = point()
                    lines.extend(
                        [
                            f"# Feature: {fid} (CYLINDER)",
                            f"c_{idx} = Part.makeCylinder({r:.4f}, {h:.4f}, App.Vector({pos[0]:.4f}, {pos[1]:.4f}, {pos[2]:.4f}))",
                            f"solids.append(c_{idx})",
                        ]
                    )
                elif op == "HOLE":
                    d = value("diameter") if "diameter" in p else value("radius") * 2
                    pos = point()
                    depth = value("depth")
                    lines.extend(
                        [
                            f"# Feature: {fid} (HOLE CUT)",
                            f"h_{idx} = Part.makeCylinder({d / 2:.4f}, {depth:.4f}, App.Vector({pos[0]:.4f}, {pos[1]:.4f}, {pos[2] - 5:.4f}))",
                            f"if len(solids) > 0:",
                            f"    solids[0] = solids[0].cut(h_{idx})",
                        ]
                    )
                elif op == "HOLE_PATTERN":
                    target = feat.get("target") or next(iter(feat.get("depends_on", [])), None)
                    if not features or target != features[0].get("id"):
                        raise ValueError("CAD_FREECAD_HOLE_PATTERN_TARGET_UNSUPPORTED")
                    diameter = value("diameter")
                    points = p.get("points")
                    if points is None:
                        pitch_x, pitch_y = value("pitch_x"), value("pitch_y")
                        points = [
                            (-pitch_x / 2, -pitch_y / 2),
                            (-pitch_x / 2, pitch_y / 2),
                            (pitch_x / 2, -pitch_y / 2),
                            (pitch_x / 2, pitch_y / 2),
                        ]
                    if not isinstance(points, (list, tuple)) or not points:
                        raise ValueError("CAD_FREECAD_HOLE_PATTERN_POINTS_INVALID")
                    points = [
                        [float(pt[0]), float(pt[1])]
                        for pt in points
                        if isinstance(pt, (list, tuple)) and len(pt) == 2
                    ]
                    if not points:
                        raise ValueError("CAD_FREECAD_HOLE_PATTERN_POINTS_INVALID")
                    if any(not math.isfinite(c) for pt in points for c in pt):
                        raise ValueError("CAD_FREECAD_HOLE_PATTERN_POINTS_INVALID")
                    lines.extend([
                        f"# Feature: {fid} (THROUGH HOLE PATTERN)",
                        f"for hx, hy in {tuple(tuple(pt) for pt in points)!r}:",
                        f"    cutter = Part.makeCylinder({diameter / 2:.4f}, solids[0].BoundBox.ZLength + 2.0, App.Vector(hx, hy, solids[0].BoundBox.ZMin - 1.0))",
                        "    solids[0] = solids[0].cut(cutter)",
                    ])
                elif op == "TRANSFORM":
                    if transform_compiler is None:
                        raise ValueError("CAD_FREECAD_TRANSFORM_COMPILER_UNAVAILABLE")
                    matrix = transform_compiler._transform_matrix(
                        p.get("matrix"), fid
                    )
                    from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]

                    rotvec = Rotation.from_matrix(matrix[:3, :3]).as_rotvec()
                    angle_radians = math.sqrt(
                        sum(float(component) ** 2 for component in rotvec)
                    )
                    angle = math.degrees(angle_radians)
                    if angle > 1e-12:
                        axis = tuple(float(component / angle_radians) for component in rotvec)
                        lines.append(
                            "solids[0].rotate(App.Vector(0, 0, 0), "
                            f"App.Vector({axis[0]!r}, {axis[1]!r}, "
                            f"{axis[2]!r}), {angle!r})"
                        )
                    translation = tuple(float(value) for value in matrix[:3, 3])
                    lines.append(
                        f"solids[0].translate(App.Vector({translation[0]!r}, "
                        f"{translation[1]!r}, {translation[2]!r}))"
                    )
                else:
                    raise ValueError("CAD_FREECAD_OPERATION_UNSUPPORTED")
        else:
            # Fallback to family parameters
            l = float(params["length"])
            w = float(params["width"])
            t = float(params["thickness"])
            lines.extend(
                [
                    f"# Base plate solid",
                    f"base = Part.makeBox({l:.4f}, {w:.4f}, {t:.4f}, App.Vector({-l / 2:.4f}, {-w / 2:.4f}, 0.0))",
                    "solids.append(base)",
                ]
            )
            px = float(params.get("pitch_x", 0.0))
            py = float(params.get("pitch_y", 0.0))
            hd = float(params.get("hole_diameter", 0.0))
            if px > 0 and py > 0 and hd > 0:
                for h_i, (hx, hy) in enumerate(
                    [
                        (-px / 2, -py / 2),
                        (px / 2, -py / 2),
                        (-px / 2, py / 2),
                        (px / 2, py / 2),
                    ]
                ):
                    lines.extend(
                        [
                            f"hole_{h_i} = Part.makeCylinder({hd / 2:.4f}, {t + 4:.4f}, App.Vector({hx:.4f}, {hy:.4f}, -2.0))",
                            f"solids[0] = solids[0].cut(hole_{h_i})",
                        ]
                    )

        lines.extend(
            [
                "",
                "# Finalize FreeCAD Part Feature",
                "if len(solids) > 0:",
                "    final_shape = solids[0]",
                "    for s in solids[1:]:",
                "        final_shape = final_shape.fuse(s)",
                "    obj = doc.addObject('Part::Feature', 'Scan2Cad_Parametric_Part')",
                "    obj.Shape = final_shape",
                "    obj.ViewObject.ShapeColor = (0.2, 0.5, 0.8)",
                "",
                "doc.commitTransaction()",
                "doc.recompute()",
                "App.Console.PrintMessage('Scan2Cad Studio model successfully synchronized into FreeCAD.\\n')",
            ]
        )
        return "\n".join(lines) + "\n"

    def export_script(self, output_path: Path) -> Path:
        """Write FreeCAD script macro to file."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        script_text = self.generate_freecad_script()
        output_path.write_text(script_text, encoding="utf-8")
        return output_path
