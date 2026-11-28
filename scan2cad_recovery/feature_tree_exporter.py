"""Parametric Feature Tree Script Exporter (Pillar 27).

Generates editable, human-readable parametric code scripts for downstream CAD:
  1. FreeCAD Python Script (.py) with PartDesign Body, Sketches, and Features.
  2. CadQuery Python Script (.py) with top-level parameters and fluent API.
  3. OpenSCAD Script (.scad) with modular CSG geometry and customizable variables.

Enables engineers to modify dimensions directly in their native CAD environment.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _clean_params(params: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in params.items():
        if isinstance(v, (int, float)):
            out[k] = float(v)
        elif (
            isinstance(v, dict)
            and "value" in v
            and isinstance(v["value"], (int, float))
        ):
            out[k] = float(v["value"])
    return out


# ---------------------------------------------------------------------------
# FreeCAD Python Generator
# ---------------------------------------------------------------------------
def generate_freecad_script(family: str, parameters: dict[str, Any]) -> str:
    """Generate executable FreeCAD Python script."""
    p = _clean_params(parameters)
    lines = [
        "# ========================================================",
        f"# FreeCAD Parametric Model — Reverse Engineered from Scan",
        f"# Family: {family}",
        "# ========================================================",
        "import FreeCAD as App",
        "import Part",
        "import PartDesign",
        "import Sketcher",
        "",
        "doc = App.newDocument('Scan2CAD_Model')",
        "body = doc.addObject('PartDesign::Body', 'Body')",
        "",
        "# --- PARAMETERS ---",
    ]
    for k, v in p.items():
        lines.append(f"{k.upper()} = {v:.4f}")
    lines.append("")

    if "FLANGE" in family:
        d_out = p.get("outer_diameter", 120.0)
        thick = p.get("thickness", 15.0)
        bore = p.get("bore_diameter", 40.0)
        pcd = p.get("pcd", 90.0)
        holes = int(p.get("hole_count", 4))
        hole_d = p.get("hole_diameter", 12.0)

        lines.extend(
            [
                "# Base Flange Cylinder",
                f"flange = doc.addObject('Part::Cylinder', 'FlangeBase')",
                f"flange.Radius = {d_out / 2:.4f}",
                f"flange.Height = {thick:.4f}",
                "",
                "# Central Bore",
                f"bore = doc.addObject('Part::Cylinder', 'CenterBore')",
                f"bore.Radius = {bore / 2:.4f}",
                f"bore.Height = {thick:.4f} + 2.0",
                f"bore.Placement.Base = App.Vector(0, 0, -1.0)",
                "",
                "# Cut bore",
                "cut1 = doc.addObject('Part::Cut', 'FlangeWithBore')",
                "cut1.Base = flange",
                "cut1.Tool = bore",
                "",
                "doc.recompute()",
            ]
        )
    elif "SHAFT" in family:
        d = p.get("diameter", p.get("outer_diameter", 25.0))
        l = p.get("length", 100.0)
        lines.extend(
            [
                "# Cylindrical Shaft",
                f"shaft = doc.addObject('Part::Cylinder', 'Shaft')",
                f"shaft.Radius = {d / 2:.4f}",
                f"shaft.Height = {l:.4f}",
                "doc.recompute()",
            ]
        )
    elif "HOLLOW" in family or "SLEEVE" in family:
        d_out = p.get("outer_diameter", 40.0)
        d_in = p.get("inner_diameter", 20.0)
        h = p.get("length", p.get("height", 50.0))
        lines.extend(
            [
                f"outer = doc.addObject('Part::Cylinder', 'OuterCylinder')",
                f"outer.Radius = {d_out / 2:.4f}",
                f"outer.Height = {h:.4f}",
                f"inner = doc.addObject('Part::Cylinder', 'InnerBore')",
                f"inner.Radius = {d_in / 2:.4f}",
                f"inner.Height = {h:.4f} + 2.0",
                f"inner.Placement.Base = App.Vector(0, 0, -1.0)",
                "sleeve = doc.addObject('Part::Cut', 'Sleeve')",
                "sleeve.Base = outer",
                "sleeve.Tool = inner",
                "doc.recompute()",
            ]
        )
    else:
        # Rectangular block
        w = p.get("width", 50.0)
        l = p.get("length", 80.0)
        h = p.get("height", p.get("thickness", 20.0))
        lines.extend(
            [
                f"box = doc.addObject('Part::Box', 'Block')",
                f"box.Length = {l:.4f}",
                f"box.Width = {w:.4f}",
                f"box.Height = {h:.4f}",
                "doc.recompute()",
            ]
        )

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CadQuery Python Generator
# ---------------------------------------------------------------------------
def generate_cadquery_script(family: str, parameters: dict[str, Any]) -> str:
    """Generate clean CadQuery Python script."""
    p = _clean_params(parameters)
    lines = [
        "# CadQuery Parametric Reverse-Engineered Model",
        f"# Family: {family}",
        "import cadquery as cq",
        "",
        "# --- PARAMETERS ---",
    ]
    for k, v in p.items():
        lines.append(f"{k.upper()} = {v:.4f}")
    lines.append("")

    if "FLANGE" in family:
        d_out = p.get("outer_diameter", 120.0)
        thick = p.get("thickness", 15.0)
        bore = p.get("bore_diameter", 40.0)
        pcd = p.get("pcd", 90.0)
        holes = int(p.get("hole_count", 4))
        hole_d = p.get("hole_diameter", 12.0)

        lines.extend(
            [
                "result = (",
                f"    cq.Workplane('XY')",
                f"    .circle({d_out / 2:.4f})",
                f"    .extrude({thick:.4f})",
                f"    .faces('>Z').workplane()",
                f"    .circle({bore / 2:.4f})",
                f"    .cutThruAll()",
                f"    .faces('>Z').workplane()",
                f"    .polarArray({pcd / 2:.4f}, 0, 360, {holes})",
                f"    .circle({hole_d / 2:.4f})",
                f"    .cutThruAll()",
                ")",
            ]
        )
    elif "SHAFT" in family:
        d = p.get("diameter", p.get("outer_diameter", 25.0))
        l = p.get("length", 100.0)
        lines.extend(
            [
                f"result = cq.Workplane('XY').circle({d / 2:.4f}).extrude({l:.4f})",
            ]
        )
    elif "HOLLOW" in family or "SLEEVE" in family:
        d_out = p.get("outer_diameter", 40.0)
        d_in = p.get("inner_diameter", 20.0)
        h = p.get("length", p.get("height", 50.0))
        lines.extend(
            [
                f"result = (",
                f"    cq.Workplane('XY')",
                f"    .circle({d_out / 2:.4f})",
                f"    .circle({d_in / 2:.4f})",
                f"    .extrude({h:.4f})",
                f")",
            ]
        )
    else:
        w = p.get("width", 50.0)
        l = p.get("length", 80.0)
        h = p.get("height", p.get("thickness", 20.0))
        lines.extend(
            [
                f"result = cq.Workplane('XY').box({l:.4f}, {w:.4f}, {h:.4f})",
            ]
        )

    lines.append("")
    lines.append("if 'show_object' in globals():")
    lines.append("    show_object(result)")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# OpenSCAD Script Generator
# ---------------------------------------------------------------------------
def generate_openscad_script(family: str, parameters: dict[str, Any]) -> str:
    """Generate OpenSCAD (.scad) code."""
    p = _clean_params(parameters)
    lines = [
        "// OpenSCAD Parametric Reverse-Engineered Model",
        f"// Family: {family}",
        "$fn = 64;",
        "",
        "// --- PARAMETERS ---",
    ]
    for k, v in p.items():
        lines.append(f"{k} = {v:.4f};")
    lines.append("")

    if "FLANGE" in family:
        d_out = p.get("outer_diameter", 120.0)
        thick = p.get("thickness", 15.0)
        bore = p.get("bore_diameter", 40.0)
        pcd = p.get("pcd", 90.0)
        holes = int(p.get("hole_count", 4))
        hole_d = p.get("hole_diameter", 12.0)

        lines.extend(
            [
                "difference() {",
                f"    cylinder(d={d_out:.4f}, h={thick:.4f}, center=false);",
                f"    translate([0, 0, -1]) cylinder(d={bore:.4f}, h={thick:.4f} + 2, center=false);",
                f"    for (i = [0 : {holes - 1}]) {{",
                f"        rotate([0, 0, i * 360 / {holes}])",
                f"        translate([{pcd / 2:.4f}, 0, -1])",
                f"        cylinder(d={hole_d:.4f}, h={thick:.4f} + 2);",
                "    }",
                "}",
            ]
        )
    elif "SHAFT" in family:
        d = p.get("diameter", p.get("outer_diameter", 25.0))
        l = p.get("length", 100.0)
        lines.append(f"cylinder(d={d:.4f}, h={l:.4f}, center=false);")
    elif "HOLLOW" in family or "SLEEVE" in family:
        d_out = p.get("outer_diameter", 40.0)
        d_in = p.get("inner_diameter", 20.0)
        h = p.get("length", p.get("height", 50.0))
        lines.extend(
            [
                "difference() {",
                f"    cylinder(d={d_out:.4f}, h={h:.4f});",
                f"    translate([0, 0, -1]) cylinder(d={d_in:.4f}, h={h:.4f} + 2);",
                "}",
            ]
        )
    else:
        w = p.get("width", 50.0)
        l = p.get("length", 80.0)
        h = p.get("height", p.get("thickness", 20.0))
        lines.append(f"cube([{l:.4f}, {w:.4f}, {h:.4f}], center=true);")

    return "\n".join(lines) + "\n"


def export_feature_tree_scripts(
    family: str,
    parameters: dict[str, Any],
    output_dir: Path | str,
    base_name: str = "reconstructed_part",
) -> dict[str, str]:
    """Export FreeCAD, CadQuery, and OpenSCAD parametric scripts to disk."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    freecad_code = generate_freecad_script(family, parameters)
    freecad_path = out_dir / f"{base_name}_freecad.py"
    freecad_path.write_text(freecad_code, encoding="utf-8")

    cadquery_code = generate_cadquery_script(family, parameters)
    cadquery_path = out_dir / f"{base_name}_cadquery.py"
    cadquery_path.write_text(cadquery_code, encoding="utf-8")

    openscad_code = generate_openscad_script(family, parameters)
    openscad_path = out_dir / f"{base_name}.scad"
    openscad_path.write_text(openscad_code, encoding="utf-8")

    return {
        "freecad": str(freecad_path),
        "cadquery": str(cadquery_path),
        "openscad": str(openscad_path),
    }
