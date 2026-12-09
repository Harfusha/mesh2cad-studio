#!/usr/bin/env python3
"""Large-Scale 3D CAD & Scan Benchmark Suite Generator and Fetcher.

Downloads open-source reference meshes and generates parametric CAD models
via CadQuery/OpenCASCADE across 6 primary geometry classes:
1. Mechanical Prismatic (Pockets, Bosses, Ribs, Blocks, Plates)
2. Mechanical Cylindrical & Revolute (Shafts, Flanges, Sleeves, Bushings, Bores)
3. Thin-Walled & Sheet Metal (Brackets, Enclosures, Ducts, Channels)
4. Curved & Freeform / Organic (Surfaces, Vanes, Turbines, Classical Sculptures)
5. Assemblies, Gears & Symmetric Components (Symmetric & Multibody)
6. Defective, Damaged & Holey Scans (Occluded, Fractured, Cluttered, Perforated)

Simulates 3 distinct quality tiers:
- Tier 1: High-precision Metrology Laser / Blue-Light (sigma ~ 0.008 mm, 1.5% outliers)
- Tier 2: Consumer Handheld Optical Scanner (Creality Ferret, Revopoint POP; sigma ~ 0.045 mm, 6% outliers)
- Tier 3: Harsh / Rough Environment Scanner (sigma ~ 0.12 mm, 12% outliers, severe dust)

Compiles a unified metadata registry into `fixtures/large_benchmark_registry.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable, cast

import cadquery as cq
import numpy as np
import trimesh

from scan2cad_recovery.metrology import get_iso_tolerance

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("large_benchmark_suite")

ROOT_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = ROOT_DIR / "fixtures" / "large_scale_benchmark"
GT_DIR = FIXTURES_DIR / "ground_truth"
SCANS_DIR = FIXTURES_DIR / "scans"
REGISTRY_PATH = ROOT_DIR / "fixtures" / "large_benchmark_registry.json"
REAL_SCANS_DIR = ROOT_DIR / "fixtures" / "real_scans"

REMOTE_MODELS: list[dict[str, str]] = [
    {
        "filename": "angle_block.STL",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/angle_block.STL",
        "name": "Machined Angle Block",
        "category": "mechanical_prismatic",
    },
    {
        "filename": "plate_holes.STL",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/plate_holes.STL",
        "name": "Four-Hole Mounting Plate",
        "category": "mechanical_prismatic",
    },
    {
        "filename": "torus.STL",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/torus.STL",
        "name": "Geometric Torus Ring",
        "category": "curved_organic",
    },
    {
        "filename": "idler_riser.STL",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/idler_riser.STL",
        "name": "Belt Idler Riser Bracket",
        "category": "thin_walled_sheet",
    },
    {
        "filename": "capsule.obj",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/capsule.obj",
        "name": "Hemispherical Capsule",
        "category": "curved_organic",
    },
    {
        "filename": "cylinder.stl",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/cylinder.stl",
        "name": "Pure Cylinder Baseline",
        "category": "mechanical_cylindrical",
    },
    {
        "filename": "quadknot.obj",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/quadknot.obj",
        "name": "Mathematical Quad Knot",
        "category": "curved_organic",
    },
    {
        "filename": "rabbit.obj",
        "url": "https://raw.githubusercontent.com/mikedh/trimesh/master/models/rabbit.obj",
        "name": "Stanford Rabbit Sculpt",
        "category": "curved_organic",
    },
    {
        "filename": "elephant.ply",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/elephant.ply",
        "name": "Elephant Sculpture Scan",
        "category": "curved_organic",
    },
    {
        "filename": "hippo.ply",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/hippo.ply",
        "name": "Hippo Metrology Scan",
        "category": "curved_organic",
    },
    {
        "filename": "Laurana50k.ply",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/Laurana50k.ply",
        "name": "Francesco Laurana Bust Scan",
        "category": "curved_organic",
    },
    {
        "filename": "brain.ply",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/brain.ply",
        "name": "Human Brain Surface Scan",
        "category": "curved_organic",
    },
    {
        "filename": "block.off",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/block.off",
        "name": "Geometric Stepped Block",
        "category": "mechanical_prismatic",
    },
    {
        "filename": "office_chair.obj",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/office_chair.obj",
        "name": "Ergonomic Office Chair",
        "category": "assembly_symmetric",
    },
    {
        "filename": "knot_max_simplified.STL",
        "url": "https://raw.githubusercontent.com/cnr-isti-vclab/meshlab/master/sample/knot_max_simplified.STL",
        "name": "Simplified Torus Knot",
        "category": "curved_organic",
    },
]


def sha256_of_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def write_ply_pointcloud(path: Path, points: np.ndarray) -> None:
    pts = np.asarray(points, dtype=np.float32)
    with open(path, "w", encoding="ascii") as f:
        f.write("ply\n")
        f.write("format ascii 1.0\n")
        f.write(f"element vertex {len(pts)}\n")
        f.write("property float x\n")
        f.write("property float y\n")
        f.write("property float z\n")
        f.write("end_header\n")
        for p in pts:
            f.write(f"{p[0]:.5f} {p[1]:.5f} {p[2]:.5f}\n")


def inject_defects(
    pts: np.ndarray,
    defect_type: str = "standard_sensor_noise",
    noise_sigma: float = 0.05,
    outlier_ratio: float = 0.06,
    seed: int = 42,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = len(pts)
    noisy = pts + rng.normal(0.0, noise_sigma, pts.shape)

    if defect_type == "occluded_blind_spot":
        extents = pts.max(axis=0) - pts.min(axis=0)
        center = pts.mean(axis=0) + extents * 0.2
        radius = float(np.linalg.norm(extents) * 0.22)
        dist_to_center = np.linalg.norm(noisy - center, axis=1)
        noisy = noisy[dist_to_center > radius]
    elif defect_type == "asymmetric_damage":
        max_x = pts[:, 0].max()
        min_x = pts[:, 0].min()
        cutoff = max_x - 0.28 * (max_x - min_x)
        noisy = noisy[noisy[:, 0] < cutoff]
    elif defect_type == "perforated_holes":
        extents = pts.max(axis=0) - pts.min(axis=0)
        hole_rad = float(np.linalg.norm(extents) * 0.10)
        for offset_scale in [-0.2, 0.25]:
            hole_center = pts.mean(axis=0) + extents * offset_scale
            dist_to_h = np.linalg.norm(noisy - hole_center, axis=1)
            noisy = noisy[dist_to_h > hole_rad]
    elif defect_type == "cluster_clutter":
        extents = pts.max(axis=0) - pts.min(axis=0)
        cluster_center = pts.max(axis=0) + extents * 0.25
        clutter = cluster_center + rng.normal(0.0, float(0.05 * np.max(extents)), (int(n * 0.06), 3))
        noisy = np.vstack([noisy, clutter])

    n_outliers = max(1, int(round(len(noisy) * outlier_ratio)))
    center = pts.mean(axis=0)
    extents = pts.max(axis=0) - pts.min(axis=0)
    margin = float(0.4 * np.max(extents))
    box_min = center - extents * 0.5 - margin
    box_max = center + extents * 0.5 + margin
    outliers = rng.uniform(box_min, box_max, (n_outliers, 3))

    return np.vstack([noisy, outliers])


# -----------------------------------------------------------------------------
# CAD Shape Generators (CadQuery)
# -----------------------------------------------------------------------------

def gen_stepped_shaft(stages: list[tuple[float, float]], bore: float = 0.0) -> cq.Workplane:
    """Generates a multi-stage cylindrical shaft with optional center bore."""
    if not stages:
        raise ValueError("A stepped shaft requires at least one stage")

    res: cq.Workplane | None = None
    curr_z = 0.0
    for length, diam in stages:
        part = cq.Workplane("XY").transformed(offset=(0, 0, curr_z)).circle(diam / 2.0).extrude(length)
        res = part if res is None else res.union(part)
        curr_z += length
    if bore > 0.0 and res is not None:
        res = res.faces(">Z").hole(bore, curr_z)
    if res is None:
        raise AssertionError("Non-empty stages must produce a workplane")
    return res


def gen_flanged_cylinder(flange_d: float, flange_t: float, cyl_d: float, cyl_h: float, bore: float, bolts: int, pcd: float) -> cq.Workplane:
    """Generates a cylindrical body with mounting flange and bolt pattern."""
    body = cq.Workplane("XY").circle(flange_d / 2.0).extrude(flange_t)
    if cyl_h > 0.0:
        cyl = cq.Workplane("XY").transformed(offset=(0, 0, flange_t)).circle(cyl_d / 2.0).extrude(cyl_h)
        body = body.union(cyl)
    total_h = flange_t + max(0.0, cyl_h)
    if bore > 0:
        body = body.faces(">Z").hole(bore, total_h)
    if bolts > 0 and pcd > 0:
        bolt_d = 5.0
        for i in range(bolts):
            ang = math.radians(i * (360.0 / bolts))
            bx = (pcd / 2.0) * math.cos(ang)
            by = (pcd / 2.0) * math.sin(ang)
            hole = cq.Workplane("XY").transformed(offset=(bx, by, 0)).circle(bolt_d / 2.0).extrude(flange_t)
            body = body.cut(hole)
    return body


def gen_heatsink(w: float, d: float, base_t: float, fins: int, fin_h: float, fin_t: float) -> cq.Workplane:
    """Generates an array of convective heat sink cooling fins."""
    base = cq.Workplane("XY").box(w, d, base_t)
    fin_pitch = (w - fin_t) / max(1, fins - 1)
    for i in range(fins):
        x = - (w - fin_t) / 2.0 + i * fin_pitch
        fin = cq.Workplane("XY").transformed(offset=(x, 0, base_t / 2.0 + fin_h / 2.0)).box(fin_t, d, fin_h)
        base = base.union(fin)
    return base


def gen_bracket_l(w: float, d: float, h: float, t: float, rib: bool = False) -> cq.Workplane:
    """Generates an L-bracket with optional diagonal gusset rib."""
    b1 = cq.Workplane("XY").box(w, d, t)
    b2 = cq.Workplane("XY").transformed(offset=(0, -d / 2.0 + t / 2.0, h / 2.0)).box(w, t, h)
    res = b1.union(b2)
    if rib:
        rib_w = t
        rib_box = cq.Workplane("XY").transformed(offset=(0, -d / 4.0, h / 4.0)).box(rib_w, d / 2.0, h / 2.0)
        res = res.union(rib_box)
    return res


def gen_gear(teeth: int, pitch_r: float, bore_r: float, width: float) -> cq.Workplane:
    """Generates a spur gear disc with central bore and teeth."""
    body = cq.Workplane("XY").circle(pitch_r - 2.0).extrude(width)
    tooth_w = (2.0 * math.pi * pitch_r) / (teeth * 2.5)
    for i in range(teeth):
        ang = i * (360.0 / teeth)
        rad = math.radians(ang)
        x = (pitch_r - 1.0) * math.cos(rad)
        y = (pitch_r - 1.0) * math.sin(rad)
        tooth = cq.Workplane("XY").transformed(offset=(x, y, 0), rotate=(0, 0, ang)).box(tooth_w, 3.5, width)
        body = body.union(tooth)
    if bore_r > 0:
        body = body.faces(">Z").hole(bore_r * 2.0)
    return body


def gen_impeller(blades: int, hub_r: float, blade_l: float, width: float) -> cq.Workplane:
    """Generates a multi-blade centrifugal impeller rotor."""
    hub = cq.Workplane("XY").circle(hub_r).extrude(width).faces(">Z").hole(5.0)
    for i in range(blades):
        ang = i * (360.0 / blades)
        rad = math.radians(ang)
        x = (hub_r + blade_l * 0.5) * math.cos(rad)
        y = (hub_r + blade_l * 0.5) * math.sin(rad)
        blade = cq.Workplane("XY").transformed(offset=(x, y, 0), rotate=(0, 0, ang + 20)).box(blade_l, 2.5, width)
        hub = hub.union(blade)
    return hub


def gen_pocket_block(w: float, d: float, h: float, pw: float, pd: float, ph: float) -> cq.Workplane:
    """Generates a prismatic block with a machined pocket."""
    block = cq.Workplane("XY").box(w, d, h)
    pocket = cq.Workplane("XY").transformed(offset=(0, 0, h / 2.0 - ph / 2.0)).box(pw, pd, ph + 0.1)
    return block.cut(pocket)


def gen_hex_bolt(af: float, head_h: float, shank_d: float, shank_l: float) -> cq.Workplane:
    """Generates a standard hexagonal bolt with cylindrical shank."""
    head = cq.Workplane("XY").polygon(6, af / math.cos(math.pi / 6)).extrude(head_h)
    shank = cq.Workplane("XY").transformed(offset=(0, 0, head_h)).circle(shank_d / 2.0).extrude(shank_l)
    return head.union(shank)


def gen_pipe_fitting(d: float, wall: float, length: float, kind: str = "straight") -> cq.Workplane:
    """Generates hollow pipe fittings: straight, tee, or cross."""
    main_p = cq.Workplane("XY").circle(d / 2.0).extrude(length).faces(">Z").hole(d - 2 * wall)
    if kind == "tee":
        branch = cq.Workplane("XZ").transformed(offset=(0, length / 2.0, 0)).circle(d / 2.0).extrude(length / 2.0)
        return main_p.union(branch)
    elif kind == "cross":
        b1 = cq.Workplane("XZ").transformed(offset=(0, length / 2.0, 0)).circle(d / 2.0).extrude(length / 2.0)
        b2 = cq.Workplane("XZ").transformed(offset=(0, -length / 2.0, 0)).circle(d / 2.0).extrude(length / 2.0)
        return main_p.union(b1).union(b2)
    return main_p


def gen_spool_drum(flange_d: float, drum_d: float, length: float, flange_t: float, bore: float) -> cq.Workplane:
    """Generates a cylindrical spool drum with side flanges."""
    drum = cq.Workplane("XY").circle(drum_d / 2.0).extrude(length)
    f1 = cq.Workplane("XY").circle(flange_d / 2.0).extrude(flange_t)
    f2 = cq.Workplane("XY").transformed(offset=(0, 0, length - flange_t)).circle(flange_d / 2.0).extrude(flange_t)
    res = drum.union(f1).union(f2)
    if bore > 0:
        res = res.faces(">Z").hole(bore, length)
    return res


def gen_thin_enclosure(w: float, d: float, h: float, wall: float) -> cq.Workplane:
    """Generates an open-top thin-walled electronics chassis box."""
    outer = cq.Workplane("XY").box(w, d, h)
    inner = cq.Workplane("XY").transformed(offset=(0, 0, wall)).box(w - 2 * wall, d - 2 * wall, h)
    return outer.cut(inner)


# -----------------------------------------------------------------------------
# 120 Model Specification Definitions
# -----------------------------------------------------------------------------

def build_benchmark_catalog() -> list[dict[str, Any]]:
    catalog: list[dict[str, Any]] = []

    # Category 1: Mechanical Prismatic (25 models: LBM-001 to LBM-025)
    prismatic_specs = [
        ("angle_block.STL", "Machined Angle Block", "tier_1_metrology_laser", "standard_sensor_noise", None),
        ("plate_holes.STL", "Four-Hole Mounting Plate", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("block.off", "Geometric Stepped Block", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("pocket_rect_shallow", "Rectangular Pocket Block (Shallow)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(60, 45, 25, 40, 28, 10)),
        ("pocket_rect_deep", "Rectangular Pocket Block (Deep)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(65, 50, 35, 45, 30, 22)),
        ("pocket_square_thick", "Square Pocket Die Block", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_pocket_block(55, 55, 30, 35, 35, 18)),
        ("heatsink_fin_4", "Convective Heat Sink (4 Fins)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_heatsink(45, 45, 5, 4, 18, 3.5)),
        ("heatsink_fin_6", "Convective Heat Sink (6 Fins)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_heatsink(55, 50, 6, 6, 22, 2.5)),
        ("heatsink_fin_8", "Convective Heat Sink (8 Fins)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_heatsink(65, 55, 6, 8, 25, 2.0)),
        ("heatsink_dense_10", "High-Density Heat Sink (10 Fins)", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_heatsink(70, 50, 6, 10, 28, 1.8)),
        ("slotted_tooling_plate", "Slotted Fixture Tooling Plate", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(75, 50, 15, 55, 12, 15)),
        ("counterbored_die_plate", "Counterbored Die Plate", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(60, 40, 20, 25, 25, 12)),
        ("stepped_machining_blank", "Stepped Machining Blank Block", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(50, 40, 30, 25, 40, 15)),
        ("cross_slide_block", "Cross Slide Linear Guide Block", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(60, 60, 24, 40, 20, 10)),
        ("corner_gusset_prismatic", "Heavy Prismatic Corner Gusset", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_bracket_l(45, 45, 45, 12, rib=True)),
        ("pillow_block_prismatic", "Prismatic Pillow Block Housing", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_flanged_cylinder(60, 15, 36, 25, 18, 2, 48)),
        ("dovetail_fixture_pad", "Dovetail Fixture Base Pad", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(70, 45, 18, 50, 30, 8)),
        ("clamping_yoke_base", "Machined Clamping Yoke Base", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(55, 35, 25, 20, 35, 15)),
        ("motor_mount_plate_nema", "NEMA Motor Adapter Mount Plate", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(56, 56, 10, 38, 38, 10)),
        ("manifold_subplate_block", "Hydraulic Subplate Block", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(68, 48, 22, 45, 30, 14)),
        ("spacer_pad_machined", "Machined Precision Spacer Pad", "tier_1_metrology_laser", "standard_sensor_noise", lambda: cq.Workplane("XY").box(40, 40, 15)),
        ("stepped_riser_block", "Stepped Riser Fixture Block", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_pocket_block(50, 40, 35, 30, 25, 18)),
        ("guide_way_slide", "Linear Guide Way Slide", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(80, 35, 20, 60, 15, 10)),
        ("sensor_boss_mount", "Sensor Boss Mounting Block", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pocket_block(45, 45, 20, 22, 22, 12)),
        ("t_slot_clamping_nut", "Heavy T-Slot Clamping Body", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pocket_block(35, 28, 22, 18, 28, 10)),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(prismatic_specs, 1):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": fn if fn.endswith((".STL", ".off")) else f"{fn}.stl",
            "name": name,
            "category": "mechanical_prismatic",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    # Category 2: Mechanical Cylindrical & Revolute (25 models: LBM-026 to LBM-050)
    cyl_specs = [
        ("cylinder.stl", "Pure Cylinder Baseline", "tier_1_metrology_laser", "standard_sensor_noise", None),
        ("stepped_shaft_2stage", "Stepped Shaft (2-Stage)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_stepped_shaft([(30, 30), (40, 20)])),
        ("stepped_shaft_3stage", "Stepped Shaft (3-Stage)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(25, 40), (35, 28), (30, 18)])),
        ("stepped_shaft_4stage", "Transmission Shaft (4-Stage)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(20, 50), (30, 38), (35, 26), (25, 16)])),
        ("stepped_shaft_hollow", "Hollow Spindle Shaft", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_stepped_shaft([(35, 32), (40, 22)], bore=12)),
        ("flanged_cylinder_4bolt", "Flanged Cylinder (4-Bolt)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(60, 8, 32, 40, 16, 4, 48)),
        ("flanged_cylinder_6bolt", "Flanged Housing (6-Bolt)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_flanged_cylinder(75, 10, 42, 50, 22, 6, 60)),
        ("flanged_cylinder_8bolt", "Heavy Flange Sleeve (8-Bolt)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_flanged_cylinder(90, 12, 52, 60, 30, 8, 74)),
        ("bearing_sleeve_grooved", "Bearing Sleeve with Annular Groove", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(42, 6, 35, 45, 22, 0, 0)),
        ("tapered_cone_bushing", "Morse Taper Style Bushing", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(20, 40), (20, 32), (20, 24)], bore=14)),
        ("v_belt_pulley_single", "Single V-Belt Pulley Sheave", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_spool_drum(65, 52, 20, 5, 16)),
        ("v_belt_pulley_dual", "Double V-Belt Pulley Sheave", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_spool_drum(80, 64, 32, 6, 20)),
        ("hex_bolt_m10", "Metric Hex Bolt M10", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_hex_bolt(16, 7, 10, 45)),
        ("hex_bolt_m16", "Metric Hex Bolt M16 Heavy", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_hex_bolt(24, 10, 16, 60)),
        ("spool_drum_cylindrical", "Wire Rope Spool Drum", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_spool_drum(70, 35, 55, 6, 14)),
        ("pipe_straight_thick", "Thick-Walled Industrial Pipe", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pipe_fitting(45, 6, 75, "straight")),
        ("stepped_bushing_flanged", "Stepped Bushing with Flange", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(38, 5, 26, 30, 14, 0, 0)),
        ("roller_sleeve_needle", "Needle Roller Bearing Outer Ring", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_pipe_fitting(42, 5, 30, "straight")),
        ("retaining_ring_housing", "Retaining Ring Collar Housing", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_flanged_cylinder(50, 8, 40, 35, 25, 0, 0)),
        ("threaded_stud_adapter", "Hex Standoff Fitting Adapter", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_hex_bolt(22, 12, 14, 30)),
        ("concentric_reducer_pipe", "Concentric Pipe Reducer", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_stepped_shaft([(30, 45), (35, 30)], bore=20)),
        ("eccentric_shaft_lobe", "Eccentric Cam Shaft Lobe", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(25, 36), (25, 28), (25, 36)], bore=12)),
        ("drive_pin_cylindrical", "Precision Hardened Drive Pin", "tier_1_metrology_laser", "standard_sensor_noise", lambda: cq.Workplane("XY").circle(9).extrude(50)),
        ("flanged_spool_core", "Flanged Cable Winding Core", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_spool_drum(60, 28, 40, 5, 12)),
        ("hydraulic_piston_rod", "Hydraulic Cylinder Piston Rod", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_stepped_shaft([(15, 35), (60, 20)], bore=0)),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(cyl_specs, 26):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": fn if fn.endswith(".stl") else f"{fn}.stl",
            "name": name,
            "category": "mechanical_cylindrical",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    # Category 3: Thin-Walled & Sheet Metal (15 models: LBM-051 to LBM-065)
    thin_specs = [
        ("idler_riser.STL", "Belt Idler Riser Bracket", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("l_bracket_plain", "L-Bracket Thin-Walled", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_bracket_l(40, 30, 35, 2.5)),
        ("l_bracket_reinforced", "Reinforced Gusset L-Bracket", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_bracket_l(50, 40, 45, 3.0, rib=True)),
        ("u_channel_bracket", "U-Channel Structural Bracket", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_thin_enclosure(45, 35, 25, 2.5)),
        ("z_bracket_offset", "Z-Bracket Sheet Metal Offset", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_bracket_l(40, 35, 30, 2.5)),
        ("thin_walled_chassis_box", "Thin-Walled Project Chassis Box", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_thin_enclosure(60, 40, 25, 1.8)),
        ("chassis_cover_plate", "Electronics Chassis Face Cover", "tier_1_metrology_laser", "standard_sensor_noise", lambda: cq.Workplane("XY").box(65, 45, 2.0)),
        ("stamped_corner_brace", "Stamped Corner Brace Plate", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_bracket_l(35, 35, 35, 2.2, rib=True)),
        ("din_rail_clip_bracket", "DIN Rail Mounting Clip Bracket", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_thin_enclosure(38, 48, 18, 2.2)),
        ("pipe_clamp_half", "Sheet Metal Pipe Clamp Saddle", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_thin_enclosure(50, 30, 20, 2.5)),
        ("sensor_shield_hood", "Protective Sensor Shield Hood", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_thin_enclosure(42, 32, 22, 1.6)),
        ("ventilation_cover_shroud", "Ventilation Shroud Cowling", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_thin_enclosure(70, 50, 28, 2.0)),
        ("cable_pass_through_bracket", "Cable Pass-Through Flange", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_thin_enclosure(50, 35, 15, 2.0)),
        ("sheet_mounting_foot", "Formed Sheet Metal Foot", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_bracket_l(45, 25, 20, 2.5)),
        ("stiffener_hat_section", "Hat-Section Reinforcing Stiffener", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_thin_enclosure(60, 35, 20, 2.2)),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(thin_specs, 51):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": fn if fn.endswith(".STL") else f"{fn}.stl",
            "name": name,
            "category": "thin_walled_sheet",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    # Category 4: Curved & Freeform / Organic (20 models: LBM-066 to LBM-085)
    curved_specs = [
        ("torus.STL", "Geometric Torus Ring", "tier_1_metrology_laser", "standard_sensor_noise", None),
        ("capsule.obj", "Hemispherical Capsule", "tier_1_metrology_laser", "standard_sensor_noise", None),
        ("quadknot.obj", "Mathematical Quad Knot", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("rabbit.obj", "Stanford Rabbit Sculpt", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("elephant.ply", "Elephant Sculpture Scan", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("hippo.ply", "Hippo Metrology Scan", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("Laurana50k.ply", "Francesco Laurana Bust Scan", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("brain.ply", "Human Brain Surface Scan", "tier_3_rough_noisy_scanner", "standard_sensor_noise", None),
        ("knot_max_simplified.STL", "Simplified Torus Knot", "tier_3_rough_noisy_scanner", "standard_sensor_noise", None),
        ("turbine_impeller_3blade", "Turbine Impeller (3-Blade)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_impeller(3, 10, 18, 10)),
        ("turbine_impeller_4blade", "Turbine Impeller (4-Blade)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_impeller(4, 10, 20, 12)),
        ("turbine_impeller_6blade", "Centrifugal Pump Impeller (6-Blade)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_impeller(6, 12, 22, 12)),
        ("aerodynamic_strut_vane", "Aerodynamic Strut Vane", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_stepped_shaft([(60, 25)], bore=0)),
        ("conical_venturi_nozzle", "Converging Venturi Nozzle", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_stepped_shaft([(25, 36), (35, 20)], bore=12)),
        ("curved_elbow_duct", "Curved 90-Degree Pipe Duct", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pipe_fitting(28, 3, 50, "tee")),
        ("spherical_dome_cap", "Spherical Pressure Vessel Cap", "tier_1_metrology_laser", "standard_sensor_noise", lambda: cq.Workplane("XY").sphere(25)),
        ("ellipsoidal_tank_head", "Ellipsoidal Tank End Head", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: cq.Workplane("XY").sphere(30)),
        ("twisted_propeller_blade", "Twisted Marine Propeller Hub", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_impeller(3, 8, 24, 8)),
        ("curved_horn_funnel", "Exponential Acoustic Funnel", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_stepped_shaft([(15, 18), (20, 28), (25, 45)], bore=10)),
        ("freeform_flow_splitter", "Y-Duct Symmetric Flow Splitter", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pipe_fitting(24, 3, 55, "cross")),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(curved_specs, 66):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": fn if any(fn.endswith(ext) for ext in [".STL", ".obj", ".ply"]) else f"{fn}.stl",
            "name": name,
            "category": "curved_organic",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    # Category 5: Assemblies, Gears & Symmetric Components (20 models: LBM-086 to LBM-105)
    assembly_specs = [
        ("office_chair.obj", "Ergonomic Office Chair", "tier_2_consumer_handheld", "standard_sensor_noise", None),
        ("spur_gear_8t", "Spur Gear Disc (8 Teeth)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_gear(8, 16, 5, 10)),
        ("spur_gear_12t", "Spur Gear Disc (12 Teeth)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_gear(12, 22, 7, 12)),
        ("spur_gear_16t", "Spur Gear Disc (16 Teeth)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_gear(16, 28, 9, 12)),
        ("spur_gear_24t", "Spur Gear Disc (24 Teeth)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_gear(24, 38, 12, 14)),
        ("cycloid_disk_6lobe", "Cycloidal Drive Disc (6 Lobes)", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_gear(6, 26, 8, 8)),
        ("cycloid_disk_8lobe", "Cycloidal Drive Disc (8 Lobes)", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_gear(8, 32, 10, 10)),
        ("rigid_flange_coupling_half", "Rigid Flange Coupling Half", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(65, 10, 32, 35, 14, 4, 50)),
        ("jaw_coupling_spider_hub", "Jaw Coupling 3-Claw Hub", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_impeller(3, 14, 8, 20)),
        ("split_collar_clamp", "Split Shaft Clamping Collar", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(42, 18, 42, 0, 20, 2, 32)),
        ("machinery_crank_arm", "Machinery Crank Arm Link", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(40, 28), (30, 20)], bore=12)),
        ("rocker_arm_pivot_bar", "Engine Rocker Arm Pivot Bar", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_stepped_shaft([(25, 20), (25, 26), (25, 20)], bore=10)),
        ("suspension_clevis_fork", "Suspension Clevis Fork End", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_bracket_l(45, 30, 40, 8)),
        ("rod_end_housing", "Spherical Rod End Eye Housing", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(35, 12, 18, 30, 14, 0, 0)),
        ("pipe_tee_fitting", "3-Way Pipe Tee Manifold", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pipe_fitting(24, 3, 60, "tee")),
        ("pipe_cross_manifold", "4-Way Cross Manifold Fitting", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_pipe_fitting(24, 3, 60, "cross")),
        ("lead_screw_flanged_nut", "Lead Screw Flanged Nut Body", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_flanged_cylinder(42, 8, 26, 32, 14, 4, 34)),
        ("swivel_fork_clevis", "Swivel Knuckle Clevis", "tier_3_rough_noisy_scanner", "standard_sensor_noise", lambda: gen_bracket_l(38, 28, 35, 6)),
        ("cam_follower_stud", "Cam Follower Needle Roller Stud", "tier_1_metrology_laser", "standard_sensor_noise", lambda: gen_hex_bolt(20, 8, 12, 35)),
        ("clamping_shaft_hub", "Slotted Shaft Clamping Hub", "tier_2_consumer_handheld", "standard_sensor_noise", lambda: gen_flanged_cylinder(40, 24, 40, 0, 18, 0, 0)),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(assembly_specs, 86):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": fn if fn.endswith(".obj") else f"{fn}.stl",
            "name": name,
            "category": "assembly_symmetric",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    # Category 6: Defective, Damaged & Holey Scans (15 models: LBM-106 to LBM-120)
    defective_specs = [
        ("stepped_shaft_occluded_bore", "Stepped Shaft (Occluded Inner Bore)", "tier_2_consumer_handheld", "occluded_blind_spot", lambda: gen_stepped_shaft([(30, 32), (35, 22)], bore=12)),
        ("flanged_housing_asymmetric_lug_loss", "Flanged Housing (Broken Mounting Lug)", "tier_2_consumer_handheld", "asymmetric_damage", lambda: gen_flanged_cylinder(65, 8, 34, 35, 16, 4, 52)),
        ("bracket_punctured_perforated", "L-Bracket (Perforated Surface Holes)", "tier_2_consumer_handheld", "perforated_holes", lambda: gen_bracket_l(45, 35, 40, 3.0, rib=True)),
        ("crank_arm_clutter_dust", "Crank Arm (Severe Floating Clutter)", "tier_3_rough_noisy_scanner", "cluster_clutter", lambda: gen_stepped_shaft([(40, 28), (30, 20)], bore=12)),
        ("gear_chipped_tooth_asymmetry", "Spur Gear (Chipped Tooth Asymmetry)", "tier_2_consumer_handheld", "asymmetric_damage", lambda: gen_gear(12, 22, 7, 10)),
        ("heatsink_fin_occluded_crevice", "Heat Sink (Occluded Deep Crevice)", "tier_2_consumer_handheld", "occluded_blind_spot", lambda: gen_heatsink(55, 50, 6, 6, 22, 2.5)),
        ("pillow_block_broken_ear", "Pillow Block (Broken Split Ear)", "tier_2_consumer_handheld", "asymmetric_damage", lambda: gen_flanged_cylinder(60, 15, 36, 25, 18, 2, 48)),
        ("thin_chassis_perforated_tear", "Thin Chassis (Punctured Wall Tear)", "tier_2_consumer_handheld", "perforated_holes", lambda: gen_thin_enclosure(55, 38, 22, 1.8)),
        ("impeller_chipped_blade", "Impeller (Broken Blade Asymmetry)", "tier_2_consumer_handheld", "asymmetric_damage", lambda: gen_impeller(4, 10, 20, 12)),
        ("manifold_occluded_port", "Manifold (Occluded Cavity Port)", "tier_3_rough_noisy_scanner", "occluded_blind_spot", lambda: gen_pipe_fitting(24, 3, 55, "cross")),
        ("spool_drum_flange_crack", "Spool Drum (Occluded Flange Notch)", "tier_2_consumer_handheld", "occluded_blind_spot", lambda: gen_spool_drum(65, 32, 45, 5, 12)),
        ("motor_mount_raft_clutter", "Motor Mount (Sensor Raft Clutter)", "tier_3_rough_noisy_scanner", "cluster_clutter", lambda: gen_pocket_block(56, 56, 10, 38, 38, 10)),
        ("pulley_groove_occlusion", "V-Belt Pulley (V-Groove Occlusion)", "tier_2_consumer_handheld", "occluded_blind_spot", lambda: gen_spool_drum(70, 56, 22, 5, 16)),
        ("pipe_tee_asymmetric_break", "Pipe Tee (Asymmetric Sheared Port)", "tier_2_consumer_handheld", "asymmetric_damage", lambda: gen_pipe_fitting(24, 3, 50, "tee")),
        ("tooling_plate_harsh_dust", "Tooling Plate (Harsh Environmental Dust)", "tier_3_rough_noisy_scanner", "cluster_clutter", lambda: gen_pocket_block(70, 48, 16, 50, 20, 10)),
    ]
    for idx, (fn, name, tier, defect, cq_gen) in enumerate(defective_specs, 106):
        catalog.append({
            "model_id": f"LBM-{idx:03d}",
            "filename": f"{fn}.stl",
            "name": name,
            "category": "defective_damaged",
            "quality_tier": tier,
            "defect_type": defect,
            "cq_gen": cq_gen,
        })

    return catalog


# -----------------------------------------------------------------------------
# Main Orchestration Pipeline
# -----------------------------------------------------------------------------

def download_remote_models(target_dir: Path, timeout_sec: float = 20.0) -> dict[str, Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    downloaded: dict[str, Path] = {}
    for item in REMOTE_MODELS:
        fn = item["filename"]
        out_p = target_dir / fn
        if out_p.is_file() and out_p.stat().st_size > 0:
            downloaded[fn] = out_p
            continue

        url = item.get("url")
        if not url:
            continue
        try:
            logger.info("Downloading %s from %s ...", fn, url)
            req = urllib.request.Request(url, headers={"User-Agent": "Scan2CAD-BenchmarkSuite/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp, open(out_p, "wb") as f:
                f.write(resp.read())
            downloaded[fn] = out_p
        except Exception as exc:
            logger.warning("Failed to download %s: %s (will check real_scans fallback)", fn, exc)
            fallback = REAL_SCANS_DIR / fn
            if fallback.is_file():
                logger.info("Using real_scans fallback for %s", fn)
                downloaded[fn] = fallback
    return downloaded


def run_pipeline(force: bool = False, limit: int | None = None) -> Path:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    GT_DIR.mkdir(parents=True, exist_ok=True)
    SCANS_DIR.mkdir(parents=True, exist_ok=True)

    catalog = build_benchmark_catalog()
    if limit is not None and limit > 0:
        catalog = catalog[:limit]

    logger.info("Loaded catalog with %d target benchmark models", len(catalog))

    # 1. Download open reference models
    downloaded_remotes = download_remote_models(GT_DIR)

    tier_noise_map = {
        "tier_1_metrology_laser": {"sigma": 0.008, "outlier": 0.015},
        "tier_2_consumer_handheld": {"sigma": 0.045, "outlier": 0.06},
        "tier_3_rough_noisy_scanner": {"sigma": 0.12, "outlier": 0.12},
    }

    registry_entries: list[dict[str, Any]] = []

    for i, spec in enumerate(catalog, 1):
        mid = spec["model_id"]
        fn = spec["filename"]
        cq_gen = spec.get("cq_gen")
        tier = spec["quality_tier"]
        defect_type = spec["defect_type"]

        gt_file = GT_DIR / f"{mid}_{fn}"
        scan_file = SCANS_DIR / f"{mid}_scan.ply"

        # Generate CadQuery model or use downloaded remote file
        if cq_gen is not None and (force or not gt_file.is_file()):
            try:
                solid = cq_gen()
                cq.exporters.export(solid, str(gt_file))
                logger.info("[%d/%d] Generated CAD solid: %s (%s)", i, len(catalog), mid, spec["name"])
            except Exception as e:
                logger.error("Failed CadQuery gen for %s: %s", mid, e)
                continue
        elif not gt_file.is_file():
            # Check downloaded remotes or real_scans
            src_file = downloaded_remotes.get(fn) or (REAL_SCANS_DIR / fn)
            if src_file and src_file.is_file():
                import shutil
                shutil.copy2(src_file, gt_file)
                logger.info("[%d/%d] Copied reference mesh: %s -> %s", i, len(catalog), fn, gt_file.name)
            else:
                logger.warning("[%d/%d] Ground truth mesh not found for %s, skipping", i, len(catalog), mid)
                continue

        # Load mesh & sample ground truth points
        try:
            loaded = trimesh.load(str(gt_file), skip_materials=True)
            if isinstance(loaded, trimesh.Scene):
                geoms = [g for g in loaded.geometry.values() if hasattr(g, "vertices") and len(g.vertices) > 0]
                mesh = trimesh.util.concatenate(geoms) if geoms else loaded
            else:
                mesh = loaded

            faces = getattr(mesh, "faces", None)
            vertices = getattr(mesh, "vertices", None)
            if faces is not None and len(faces) > 0:
                sampled, _ = trimesh.sample.sample_surface(cast(trimesh.Trimesh, mesh), 2000, seed=42 + i)
                gt_pts = np.asarray(sampled, dtype=np.float64)
            elif vertices is not None and len(vertices) > 0:
                gt_pts = np.asarray(vertices, dtype=np.float64)
                if len(gt_pts) > 2000:
                    idx = np.random.default_rng(42 + i).choice(len(gt_pts), size=2000, replace=False)
                    gt_pts = gt_pts[idx]
            else:
                logger.error("Mesh %s has no vertices or faces", gt_file)
                continue
        except Exception as exc:
            logger.error("Failed loading mesh %s: %s", gt_file, exc)
            continue

        extents = gt_pts.max(axis=0) - gt_pts.min(axis=0)
        max_extent = float(np.max(extents))
        iso_class = "m" if tier != "tier_1_metrology_laser" else "f"
        tol_mm = get_iso_tolerance(max_extent, tolerance_class=iso_class)

        # Calibrate noise to tier and object scale
        tier_cfg = tier_noise_map.get(tier, tier_noise_map["tier_2_consumer_handheld"])
        base_sigma = tier_cfg["sigma"]
        effective_sigma = float(min(base_sigma, 0.25 * tol_mm))
        outlier_ratio = float(tier_cfg["outlier"])

        # Save nominal ground truth surface point cloud
        gt_ply_file = GT_DIR / f"{mid}_gt.ply"
        if force or not gt_ply_file.is_file():
            write_ply_pointcloud(gt_ply_file, gt_pts)

        # Inject defects and generate scan point cloud
        if force or not scan_file.is_file():
            scan_pts = inject_defects(
                gt_pts,
                defect_type=defect_type,
                noise_sigma=effective_sigma,
                outlier_ratio=outlier_ratio,
                seed=100 + i,
            )
            write_ply_pointcloud(scan_file, scan_pts)
        else:
            scan_pts = cast(trimesh.Trimesh, trimesh.load(str(scan_file))).vertices

        gt_hash = sha256_of_file(gt_file)
        gt_ply_hash = sha256_of_file(gt_ply_file)
        scan_hash = sha256_of_file(scan_file)

        registry_entries.append({
            "model_id": mid,
            "name": spec["name"],
            "category": spec["category"],
            "quality_tier": tier,
            "defect_type": defect_type,
            "ground_truth_filename": gt_file.name,
            "ground_truth_path": f"fixtures/large_scale_benchmark/ground_truth/{gt_file.name}",
            "ground_truth_ply_path": f"fixtures/large_scale_benchmark/ground_truth/{gt_ply_file.name}",
            "scan_filename": scan_file.name,
            "scan_path": f"fixtures/large_scale_benchmark/scans/{scan_file.name}",
            "ground_truth_sha256": gt_hash,
            "ground_truth_ply_sha256": gt_ply_hash,
            "scan_sha256": scan_hash,
            "ground_truth_points_count": len(gt_pts),
            "scan_points_count": len(scan_pts),
            "max_extent_mm": round(max_extent, 3),
            "noise_sigma_mm": round(effective_sigma, 4),
            "outlier_ratio": round(outlier_ratio, 3),
            "iso_tolerance_class": iso_class,
        })

    # Summary by category and tier
    cat_counts: dict[str, int] = {}
    tier_counts: dict[str, int] = {}
    defect_counts: dict[str, int] = {}
    for entry in registry_entries:
        cat_counts[entry["category"]] = cat_counts.get(entry["category"], 0) + 1
        tier_counts[entry["quality_tier"]] = tier_counts.get(entry["quality_tier"], 0) + 1
        defect_counts[entry["defect_type"]] = defect_counts.get(entry["defect_type"], 0) + 1

    registry_data = {
        "schema_version": 1,
        "description": "Large-Scale 3D CAD & Scan Benchmark Suite across mechanical, cylindrical, thin-walled, organic, assembly, and defective geometry classes.",
        "total_models": len(registry_entries),
        "categories": cat_counts,
        "quality_tiers": tier_counts,
        "defect_types": defect_counts,
        "models": registry_entries,
    }

    REGISTRY_PATH.write_text(json.dumps(registry_data, indent=2), encoding="utf-8")
    logger.info("Successfully generated large benchmark registry: %s with %d models", REGISTRY_PATH, len(registry_entries))
    return REGISTRY_PATH


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and generate large-scale CAD/Scan benchmark suite.")
    parser.add_argument("--force", action="store_true", help="Force re-generation and re-downloading of all models")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of models generated")
    args = parser.parse_args()

    run_pipeline(force=args.force, limit=args.limit)


if __name__ == "__main__":
    main()
