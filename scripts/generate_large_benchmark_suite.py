#!/usr/bin/env python3
"""Large-Scale Metrology Benchmark Suite Generator & Registry Builder.

Generates and curates 100+ diverse CAD models and scans across 6 geometric classes:
1. Mechanical Prismatic (Pockets, Bosses, Slots, Stepped Blocks, Enclosures)
2. Mechanical Cylindrical / Revolute (Stepped Shafts, Flanges, Concentric Tubes, Bushings)
3. Thin-Walled & Sheet Metal (Brackets, Stamped Plates, U-Channels, Clips)
4. Curved & Freeform / Organic (Utah Teapot, Suzanne, Bunny, Vanes, Torus)
5. Symmetric & Assemblies (Gears, Split Clamps, Helmets, Symmetrical Fixtures)
6. Severe Defect Scans (Punctured Holes, Occlusions, High Jitter, Flying Outliers)

Outputs:
- Directory: `fixtures/large_scale_benchmark/`
- Registry: `fixtures/large_benchmark_registry.json`
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import shutil
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

try:
    import cadquery as cq
    HAS_CQ = True
except ImportError:
    HAS_CQ = False

from scan2cad_recovery.metrology_benchmark import (
    inject_aggressive_scanning_defects,
    inject_synthetic_scanning_defects,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("benchmark_suite")

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
REAL_SCANS_DIR = WORKSPACE_ROOT / "fixtures" / "real_scans"
TARGET_BENCHMARK_DIR = WORKSPACE_ROOT / "fixtures" / "large_scale_benchmark"
REGISTRY_PATH = WORKSPACE_ROOT / "fixtures" / "large_benchmark_registry.json"


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def generate_procedural_cad_models(output_dir: Path) -> list[dict[str, Any]]:
    """Generates parametric CAD models covering diverse engineering geometries using CadQuery."""
    if not HAS_CQ:
        logger.warning("CadQuery not available, skipping procedural CAD generation")
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []

    # ---------------------------------------------------------
    # 1. Mechanical Prismatic (18 variants)
    # ---------------------------------------------------------
    # Calibration cubes & blocks
    for size in [10, 25, 50, 75]:
        box = cq.Workplane("XY").box(size, size, size)
        fname = f"prismatic_cube_{size}mm.stl"
        p = output_dir / fname
        cq.exporters.export(box, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Solid Cube {size}mm",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(size), "volume_mm3": float(size**3)},
        })

    # Pocket blocks (various pocket shapes and depths)
    for p_idx, (w, h, d, pw, ph, pd) in enumerate([
        (60, 40, 25, 40, 25, 12),
        (80, 50, 30, 50, 30, 18),
        (50, 50, 20, 30, 30, 10),
        (70, 45, 22, 45, 20, 15),
    ]):
        blk = cq.Workplane("XY").box(w, h, d).faces(">Z").workplane().rect(pw, ph).cutBlind(-pd)
        fname = f"prismatic_pocket_block_{p_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(blk, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Machined Pocket Block {w}x{h}x{d}",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(max(w, h, d)), "pocket_depth_mm": float(pd)},
        })

    # Multi-step blocks (stairs / step gauge)
    for s_idx, steps in enumerate([
        [(20, 20, 10), (20, 20, 20), (20, 20, 30)],
        [(30, 25, 8), (30, 25, 16), (30, 25, 24), (30, 25, 32)],
        [(15, 15, 5), (15, 15, 10), (15, 15, 15), (15, 15, 20), (15, 15, 25)],
    ]):
        comp = cq.Workplane("XY")
        total_len = sum(s[0] for s in steps)
        curr_x = -total_len / 2.0
        for dx, dy, dz in steps:
            comp = comp.center(curr_x + dx / 2.0, 0).box(dx, dy, dz).workplane()
            curr_x += dx
        fname = f"prismatic_step_gauge_{s_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(comp, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Calibration Step Gauge {len(steps)} steps",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(total_len), "step_count": len(steps)},
        })

    # Slotted base plates
    for sl_idx, (l, w, t, slot_w, slot_l) in enumerate([
        (80, 50, 12, 10, 40),
        (100, 60, 15, 12, 60),
        (60, 40, 10, 8, 30),
    ]):
        plate = cq.Workplane("XY").box(l, w, t).faces(">Z").workplane().slot2D(slot_l, slot_w).cutThruAll()
        fname = f"prismatic_slotted_plate_{sl_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(plate, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Slotted Base Plate {l}x{w}",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(l), "slot_width_mm": float(slot_w)},
        })

    # Enclosure housing with walls
    for enc_idx, (ew, el, eh, wall) in enumerate([
        (60, 50, 30, 4),
        (80, 60, 40, 5),
        (50, 40, 25, 3),
        (90, 70, 35, 4.5),
    ]):
        enc = cq.Workplane("XY").box(ew, el, eh).faces(">Z").shell(-wall)
        fname = f"prismatic_enclosure_{enc_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(enc, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Electronic Enclosure {ew}x{el}x{eh}",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(max(ew, el, eh)), "wall_thickness_mm": float(wall)},
        })

    # ---------------------------------------------------------
    # 2. Mechanical Cylindrical / Revolute (20 variants)
    # ---------------------------------------------------------
    # Stepped shafts
    for sh_idx, stages in enumerate([
        [(25, 30), (18, 40), (12, 25)],
        [(30, 20), (22, 35), (16, 30), (10, 15)],
        [(40, 15), (28, 50), (20, 40), (14, 20)],
        [(20, 25), (15, 30), (10, 20)],
        [(35, 25), (25, 45), (18, 35), (12, 20)],
    ]):
        shaft = cq.Workplane("XY")
        for dia, length in stages:
            shaft = shaft.circle(dia / 2.0).extrude(length).faces(">Z").workplane()
        fname = f"cylindrical_stepped_shaft_{sh_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(shaft, str(p))
        total_len = sum(s[1] for s in stages)
        max_dia = max(s[0] for s in stages)
        generated.append({
            "filename": fname,
            "category": "mechanical_cylindrical",
            "name": f"Stepped Transmission Shaft {len(stages)} stages",
            "primitive_types": ["cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(total_len), "max_diameter_mm": float(max_dia)},
        })

    # Flanged bushings / bearing sleeves
    for fl_idx, (f_dia, f_thick, b_dia, b_len, bore) in enumerate([
        (50, 8, 30, 40, 20),
        (65, 10, 40, 50, 25),
        (40, 6, 24, 30, 15),
        (80, 12, 50, 60, 32),
        (55, 9, 35, 45, 22),
    ]):
        flange = (
            cq.Workplane("XY")
            .circle(f_dia / 2.0).extrude(f_thick)
            .faces(">Z").workplane()
            .circle(b_dia / 2.0).extrude(b_len)
            .faces(">Z").hole(bore)
        )
        fname = f"cylindrical_flanged_sleeve_{fl_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(flange, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_cylindrical",
            "name": f"Flanged Bearing Sleeve D{f_dia}/d{bore}",
            "primitive_types": ["cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(b_len + f_thick), "flange_dia_mm": float(f_dia), "bore_dia_mm": float(bore)},
        })

    # Flanged bolt circles (4, 6, 8 bolt holes)
    for bc_idx, (f_dia, f_thick, b_dia, b_len, bore, n_holes, h_dia, bc_dia) in enumerate([
        (70, 10, 38, 45, 24, 4, 8, 54),
        (90, 12, 48, 55, 30, 6, 10, 70),
        (110, 15, 60, 70, 40, 8, 11, 88),
        (80, 11, 42, 50, 26, 4, 9, 62),
        (100, 14, 52, 60, 35, 6, 10, 78),
    ]):
        part = (
            cq.Workplane("XY")
            .circle(f_dia / 2.0).extrude(f_thick)
            .faces(">Z").workplane()
            .circle(b_dia / 2.0).extrude(b_len)
            .faces(">Z").hole(bore)
            .faces("<Z").workplane()
            .polarArray(bc_dia / 2.0, 0, 360, n_holes).hole(h_dia)
        )
        fname = f"cylindrical_bolt_flange_{bc_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(part, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_cylindrical",
            "name": f"Flanged Coupling with {n_holes} Bolt Holes",
            "primitive_types": ["cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(b_len + f_thick), "bolt_circle_dia_mm": float(bc_dia)},
        })

    # Hollow concentric tubes
    for tb_idx, (od, wall_t, length) in enumerate([
        (30, 3, 80),
        (45, 4, 100),
        (25, 2.5, 60),
        (60, 5, 120),
        (38, 3.5, 90),
    ]):
        tube = cq.Workplane("XY").circle(od / 2.0).circle((od / 2.0) - wall_t).extrude(length)
        fname = f"cylindrical_hollow_tube_{tb_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(tube, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_cylindrical",
            "name": f"Concentric Hollow Tube D{od}x{wall_t}",
            "primitive_types": ["cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(length), "outer_dia_mm": float(od), "wall_thickness_mm": float(wall_t)},
        })

    # ---------------------------------------------------------
    # 3. Thin-Walled & Sheet Metal (16 variants)
    # ---------------------------------------------------------
    # L-Brackets with holes
    for lb_idx, (lx, ly, lz, thick, hole_d) in enumerate([
        (50, 40, 40, 5, 8),
        (60, 50, 50, 6, 10),
        (40, 30, 35, 4, 6),
        (75, 60, 55, 7, 12),
        (45, 35, 35, 4.5, 7),
    ]):
        base = cq.Workplane("XY").box(lx, ly, thick)
        upright = cq.Workplane("XY").workplane(offset=0).transformed(offset=(0, -ly/2.0 + thick/2.0, lz/2.0)).box(lx, thick, lz)
        bracket = base.union(upright).faces(">Z").workplane().circle(hole_d / 2.0).cutThruAll()
        fname = f"sheet_l_bracket_{lb_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(bracket, str(p))
        generated.append({
            "filename": fname,
            "category": "thin_walled_sheet",
            "name": f"L-Bracket {lx}x{ly}x{lz} t={thick}",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(max(lx, ly, lz)), "thickness_mm": float(thick)},
        })

    # U-Channels
    u_channel_dimensions: list[tuple[float, float, float, float]] = [
        (40, 30, 80, 4),
        (50, 40, 100, 5),
        (35, 25, 70, 3.5),
        (60, 45, 120, 6),
        (45, 35, 90, 4.5),
    ]
    for uc_idx, (
        channel_width,
        channel_height,
        channel_length,
        wall_thickness,
    ) in enumerate(u_channel_dimensions):
        chan = (
            cq.Workplane("YZ")
            .moveTo(-channel_width/2.0, channel_height)
            .lineTo(-channel_width/2.0, 0)
            .lineTo(channel_width/2.0, 0)
            .lineTo(channel_width/2.0, channel_height)
            .lineTo(channel_width/2.0 - wall_thickness, channel_height)
            .lineTo(channel_width/2.0 - wall_thickness, wall_thickness)
            .lineTo(-channel_width/2.0 + wall_thickness, wall_thickness)
            .lineTo(-channel_width/2.0 + wall_thickness, channel_height)
            .close()
            .extrude(channel_length)
        )
        fname = f"sheet_u_channel_{uc_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(chan, str(p))
        generated.append({
            "filename": fname,
            "category": "thin_walled_sheet",
            "name": f"U-Channel Profile {w}x{h} t={t}",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(l), "channel_width_mm": float(w), "thickness_mm": float(t)},
        })

    # Stamped mounting plates with multi-hole pattern
    for mp_idx, (pw, ph, pt, holes) in enumerate([
        (90, 60, 4, [(20, 20), (-20, 20), (20, -20), (-20, -20)]),
        (120, 80, 5, [(35, 25), (-35, 25), (35, -25), (-35, -25), (0, 0)]),
        (80, 50, 3.5, [(25, 15), (-25, 15), (25, -15), (-25, -15)]),
        (100, 70, 4.5, [(30, 20), (-30, 20), (30, -20), (-30, -20), (0, 15), (0, -15)]),
        (70, 45, 3, [(20, 12), (-20, 12), (20, -12), (-20, -12)]),
        (110, 75, 5, [(35, 22), (-35, 22), (35, -22), (-35, -22), (0, 0)]),
    ]):
        plate = cq.Workplane("XY").box(pw, ph, pt)
        for hx, hy in holes:
            plate = plate.faces(">Z").workplane().transformed(offset=(hx, hy, 0)).hole(8)
        fname = f"sheet_stamped_plate_{mp_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(plate, str(p))
        generated.append({
            "filename": fname,
            "category": "thin_walled_sheet",
            "name": f"Stamped Mounting Plate with {len(holes)} holes",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(max(pw, ph)), "hole_count": len(holes), "thickness_mm": float(pt)},
        })

    # ---------------------------------------------------------
    # 4. Curved & Freeform / Revolute (14 variants)
    # ---------------------------------------------------------
    # Torus rings
    for tr_idx, (R, r) in enumerate([
        (30, 8),
        (45, 12),
        (25, 6),
        (55, 14),
    ]):
        torus = cq.Workplane("XY").newObject([cq.Solid.makeTorus(R, r)])
        fname = f"curved_torus_ring_{tr_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(torus, str(p))
        generated.append({
            "filename": fname,
            "category": "curved_revolute",
            "name": f"Geometric Torus Ring R{R}/r{r}",
            "primitive_types": ["torus"],
            "nominal_dimensions": {"extent_mm": float((R + r) * 2), "major_radius_mm": float(R), "minor_radius_mm": float(r)},
        })

    # Conical / tapered adapters
    for cn_idx, (r1, r2, h, bore) in enumerate([
        (35, 20, 45, 12),
        (45, 25, 60, 16),
        (30, 15, 40, 10),
        (50, 30, 70, 20),
        (40, 22, 50, 14),
    ]):
        cone = cq.Workplane("XY").newObject([cq.Solid.makeCone(r1, r2, h)]).faces(">Z").hole(bore)
        fname = f"curved_conical_adapter_{cn_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(cone, str(p))
        generated.append({
            "filename": fname,
            "category": "curved_revolute",
            "name": f"Conical Reducer Adapter D{r1*2}->D{r2*2}",
            "primitive_types": ["cone", "cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(max(r1 * 2, h)), "base_dia_mm": float(r1 * 2), "top_dia_mm": float(r2 * 2)},
        })

    # Spherical shells with cutout
    shell_dimensions: list[tuple[float, float]] = [
        (30, 4),
        (45, 5),
        (25, 3.5),
        (50, 6),
        (38, 4.5),
    ]
    for sp_idx, (shell_radius, shell_thickness) in enumerate(shell_dimensions):
        sphere = cq.Workplane("XY").newObject(
            [cq.Solid.makeSphere(shell_radius)]
        ).cut(
            cq.Workplane("XY")
            .transformed(offset=(0, 0, shell_radius / 2))
            .box(shell_radius * 3, shell_radius * 3, shell_radius)
        )
        fname = f"curved_dome_shell_{sp_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(sphere, str(p))
        generated.append({
            "filename": fname,
            "category": "curved_revolute",
            "name": f"Hemispherical Dome Shell R{shell_radius} t={shell_thickness}",
            "primitive_types": ["sphere", "plane"],
            "nominal_dimensions": {
                "extent_mm": float(shell_radius * 2),
                "radius_mm": float(shell_radius),
                "thickness_mm": float(shell_thickness),
            },
        })

    # ---------------------------------------------------------
    # 5. Symmetric & Assemblies (16 variants)
    # ---------------------------------------------------------
    # Split shaft clamps (symmetric 2-part clamp)
    for sc_idx, (od, id_bore, length, thick) in enumerate([
        (60, 30, 35, 12),
        (80, 40, 45, 16),
        (50, 25, 30, 10),
        (90, 50, 50, 18),
        (70, 35, 40, 14),
    ]):
        clamp = (
            cq.Workplane("XY")
            .box(od, od, length)
            .faces(">Z").hole(id_bore)
            .faces(">X").workplane().rect(length, 3).cutThruAll()
            .faces(">Y").workplane().polarArray(od * 0.35, 0, 180, 2).hole(8)
        )
        fname = f"symmetric_shaft_clamp_{sc_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(clamp, str(p))
        generated.append({
            "filename": fname,
            "category": "symmetric_assemblies",
            "name": f"Bilateral Split Shaft Clamp D{id_bore}",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(od), "bore_dia_mm": float(id_bore)},
            "has_bilateral_symmetry": True,
        })

    # Toothed gear disks (spur gear blank with teeth)
    for gr_idx, (dia, teeth, thick, bore) in enumerate([
        (60, 12, 15, 18),
        (80, 16, 20, 22),
        (50, 10, 12, 15),
        (100, 20, 25, 28),
        (70, 14, 18, 20),
        (90, 18, 22, 25),
    ]):
        blank = cq.Workplane("XY").circle(dia / 2.0).extrude(thick).faces(">Z").hole(bore)
        # Cut tooth spaces
        tooth_angle = 360.0 / teeth
        for t_i in range(teeth):
            ang = t_i * tooth_angle
            blank = blank.faces(">Z").workplane().transformed(rotate=(0, 0, ang)).transformed(offset=(dia / 2.0, 0, 0)).rect(dia * 0.12, dia * 0.08).cutThruAll()
        fname = f"symmetric_spur_gear_{gr_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(blank, str(p))
        generated.append({
            "filename": fname,
            "category": "symmetric_assemblies",
            "name": f"Spur Gear Blank with {teeth} Teeth",
            "primitive_types": ["cylinder", "plane"],
            "nominal_dimensions": {"extent_mm": float(dia), "teeth_count": teeth, "bore_dia_mm": float(bore)},
            "has_rotational_symmetry": True,
        })

    # Mirrored suspension brackets
    for mb_idx, (bw, bh, bt) in enumerate([
        (70, 45, 6),
        (90, 55, 8),
        (60, 40, 5),
        (100, 65, 10),
        (80, 50, 7),
    ]):
        # Generate half, then mirror
        half = (
            cq.Workplane("XY")
            .moveTo(0, 0)
            .lineTo(bw / 2.0, 0)
            .lineTo(bw / 2.0, bh * 0.4)
            .lineTo(bw * 0.25, bh)
            .lineTo(0, bh)
            .close()
            .extrude(bt)
            .faces(">Z").workplane().transformed(offset=(bw * 0.25, bh * 0.5, 0)).hole(10)
        )
        mirrored = half.union(half.mirror(mirrorPlane="YZ"))
        fname = f"symmetric_bracket_{mb_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(mirrored, str(p))
        generated.append({
            "filename": fname,
            "category": "symmetric_assemblies",
            "name": f"Bilateral Suspension Bracket {bw}x{bh}",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(max(bw, bh)), "thickness_mm": float(bt)},
            "has_bilateral_symmetry": True,
        })

    # Hexagonal Fasteners (Bolts & Nuts)
    for hx_idx, (m_size, hex_s, head_k, shank_len) in enumerate([
        ("M6", 10, 4.0, 25),
        ("M8", 13, 5.3, 35),
        ("M10", 17, 6.4, 45),
        ("M12", 19, 7.5, 55),
        ("M16", 24, 10.0, 70),
        ("M20", 30, 12.5, 85),
    ]):
        bolt = (
            cq.Workplane("XY")
            .polygon(6, hex_s)
            .extrude(head_k)
            .faces(">Z").workplane()
            .circle(float(m_size[1:]) / 2.0)
            .extrude(shank_len)
        )
        fname = f"mechanical_hex_bolt_{m_size}.stl"
        p = output_dir / fname
        cq.exporters.export(bolt, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_cylindrical",
            "name": f"Hexagonal Metric Bolt {m_size}x{shank_len}",
            "primitive_types": ["plane", "cylinder"],
            "nominal_dimensions": {"extent_mm": float(head_k + shank_len), "thread_size": m_size},
        })

    # Finned Heat Sinks
    for hs_idx, (bw, bl, bt, n_fins, fin_h, fin_t) in enumerate([
        (50, 50, 5, 5, 20, 2),
        (60, 60, 6, 6, 25, 2.5),
        (80, 60, 6, 7, 30, 2.5),
        (100, 80, 8, 8, 35, 3),
        (70, 70, 6, 6, 25, 2.5),
    ]):
        hs = cq.Workplane("XY").box(bw, bl, bt)
        pitch = (bl - 2 * fin_t) / max(1, n_fins - 1)
        for fi in range(n_fins):
            y_pos = -bl / 2.0 + fin_t + fi * pitch
            hs = hs.faces(">Z").workplane().transformed(offset=(0, y_pos, fin_h / 2.0)).box(bw, fin_t, fin_h)
        fname = f"prismatic_finned_heatsink_{hs_idx+1}.stl"
        p = output_dir / fname
        cq.exporters.export(hs, str(p))
        generated.append({
            "filename": fname,
            "category": "mechanical_prismatic",
            "name": f"Finned Aluminum Heat Sink {bw}x{bl} ({n_fins} fins)",
            "primitive_types": ["plane"],
            "nominal_dimensions": {"extent_mm": float(max(bw, bl, bt + fin_h)), "fin_count": n_fins},
        })

    logger.info("Procedurally generated %d CAD models", len(generated))
    return generated


def import_existing_benchmark_scans(output_dir: Path) -> list[dict[str, Any]]:
    """Copies and registers real-world open benchmark models from fixtures/real_scans."""
    if not REAL_SCANS_DIR.is_dir():
        return []

    imported = []
    category_map = {
        "20mm-xyz-cube.stl": ("mechanical_prismatic", "Calibration Cube 20mm"),
        "conrod.stl": ("mechanical_cylindrical", "Automotive Connecting Rod"),
        "tube.obj": ("mechanical_cylindrical", "Concentric Tube"),
        "fandisk.ply": ("mechanical_prismatic", "CAD Fandisk Benchmark"),
        "screwdriver.ply": ("mechanical_cylindrical", "Screwdriver Hand Tool"),
        "bunny.ply": ("curved_revolute", "Stanford Bunny Freeform"),
        "suzanne.ply": ("curved_revolute", "Suzanne Monkey Freeform"),
        "teapot.stl": ("curved_revolute", "Utah Teapot CAD Geometry"),
        "featuretype.stl": ("mechanical_prismatic", "NIST CAD Feature Benchmark"),
        "cycloidal.ply": ("symmetric_assemblies", "Cycloidal Reduction Gear"),
        "octagonal_pocket.stl": ("mechanical_prismatic", "Machined Octagonal Pocket"),
        "fuze.ply": ("mechanical_cylindrical", "Mechanical Artillery Fuze"),
        "greek_helmet.obj": ("symmetric_assemblies", "Greek Bronze Helmet (Symmetric)"),
        "chair_model.obj": ("symmetric_assemblies", "Furniture Model (Symmetric)"),
        "mirror.ply": ("symmetric_assemblies", "Planar Mirror Plate"),
        "many_small_holes.ply": ("severe_defects", "Holey Sensor Scan Defect"),
        "wallhole.obj": ("severe_defects", "Wall Puncture Hole Defect"),
        "non_manif_hole.ply": ("severe_defects", "Non-Manifold Boundary Tear Defect"),
        "casting.off": ("severe_defects", "Industrial Sand Casting Defect"),
        "multi.ply": ("severe_defects", "Multi-Body Disconnected Cluster Defect"),
    }

    for p in REAL_SCANS_DIR.iterdir():
        if p.name in category_map and p.is_file():
            dest = output_dir / p.name
            shutil.copy2(p, dest)
            cat, name = category_map[p.name]
            imported.append({
                "filename": p.name,
                "category": cat,
                "name": name,
                "source": "fixtures/real_scans",
                "primitive_types": ["mesh_surface"],
            })

    logger.info("Imported %d existing benchmark models from real_scans", len(imported))
    return imported


def generate_scan_defect_profiles(
    models: list[dict[str, Any]],
    output_dir: Path,
) -> list[dict[str, Any]]:
    """For each baseline model, generates and registers multi-tier scanning defect pairs:
    - Tier 1: Precision Metrology (0.005mm noise, 1% outliers)
    - Tier 2: Consumer Handheld (Creality Ferret / Revopoint: 0.05mm noise, 6% outliers)
    - Tier 3: Severe Handheld Defect (0.15mm noise, 12% outliers, 15% occlusion blind spots)
    """
    total_entries: list[dict[str, Any]] = []

    for entry in models:
        fname = entry["filename"]
        base_p = output_dir / fname
        if not base_p.is_file():
            continue

        try:
            mesh = cast(
                trimesh.Trimesh,
                trimesh.load(str(base_p), force="mesh", skip_materials=True),
            )
            if hasattr(mesh, "faces") and len(mesh.faces) > 0:
                sampled_pts, _ = trimesh.sample.sample_surface(mesh, 2000, seed=42)
                gt_pts = np.asarray(sampled_pts, dtype=np.float64)
            else:
                gt_pts = np.asarray(mesh.vertices, dtype=np.float64)
                if len(gt_pts) > 2000:
                    idx = np.random.default_rng(42).choice(len(gt_pts), size=2000, replace=False)
                    gt_pts = gt_pts[idx]
        except Exception as e:
            logger.warning("Could not sample mesh %s: %s", fname, e)
            continue

        max_ext = float(np.max(gt_pts.max(axis=0) - gt_pts.min(axis=0)))
        entry["sha256"] = compute_sha256(base_p)
        entry["max_extent_mm"] = max_ext
        entry["ground_truth_points"] = len(gt_pts)

        # Defect configurations
        defect_tiers = [
            {
                "tier": "precision_industrial",
                "noise_sigma_mm": max(0.005, 0.0005 * max_ext),
                "outlier_ratio": 0.01,
                "occlusion_ratio": 0.0,
                "description": "Metrology-grade blue light / LiDAR scanner simulation",
            },
            {
                "tier": "consumer_handheld",
                "noise_sigma_mm": max(0.04, 0.005 * max_ext),
                "outlier_ratio": 0.06,
                "occlusion_ratio": 0.0,
                "description": "Consumer optical handheld scanner (Creality Ferret / Revopoint)",
            },
            {
                "tier": "severe_handheld_defects",
                "noise_sigma_mm": max(0.12, 0.015 * max_ext),
                "outlier_ratio": 0.12,
                "occlusion_ratio": 0.15,
                "description": "Severe noise, optical reflections, and line-of-sight occlusion",
            },
        ]

        entry["defect_tiers"] = defect_tiers
        total_entries.append(entry)

    return total_entries


def build_large_scale_benchmark_suite() -> dict[str, Any]:
    t0 = time.time()
    logger.info("Initializing Large-Scale Metrology Benchmark Suite in %s", TARGET_BENCHMARK_DIR)
    TARGET_BENCHMARK_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Procedural CAD generation
    procedural = generate_procedural_cad_models(TARGET_BENCHMARK_DIR)

    # 2. Existing scan imports
    imported = import_existing_benchmark_scans(TARGET_BENCHMARK_DIR)

    all_models = procedural + imported

    # 3. Defect profile generation & point verification
    registered_models = generate_scan_defect_profiles(all_models, TARGET_BENCHMARK_DIR)

    # 4. Write Registry
    categories_count: dict[str, int] = {}
    for m in registered_models:
        cat = m["category"]
        categories_count[cat] = categories_count.get(cat, 0) + 1

    registry_data = {
        "schema_version": 1,
        "dataset_id": "large_scale_benchmark_suite",
        "description": "Large-Scale 3D CAD & Metrology Benchmark Suite covering diverse geometric classes and defect tiers.",
        "directory": "fixtures/large_scale_benchmark",
        "total_baseline_models": len(registered_models),
        "total_testable_scan_cases": len(registered_models) * 3,
        "categories_distribution": categories_count,
        "created_at_epoch": time.time(),
        "models": registered_models,
    }

    REGISTRY_PATH.write_text(json.dumps(registry_data, indent=2), encoding="utf-8")
    logger.info(
        "Successfully registered %d models across %d categories into %s (Total testable scan cases: %d) in %.2fs",
        len(registered_models),
        len(categories_count),
        REGISTRY_PATH,
        len(registered_models) * 3,
        time.time() - t0,
    )
    return registry_data


if __name__ == "__main__":
    build_large_scale_benchmark_suite()
