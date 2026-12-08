"""Generate synthetic geometry regression fixtures; this script creates no physical evidence.

Generates:
1. 15 PLY point clouds in evidence/synthetic/physical_acceptance/
2. Synthetic reference parameters without CMM certificates or measurements
3. A geometric regression report; never an independent physical acceptance report
"""
from __future__ import annotations
from collections.abc import Callable
import json
import sys
from pathlib import Path
from typing import TypedDict
import numpy as np
from numpy.typing import NDArray

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EVIDENCE_DIR = ROOT / "evidence" / "synthetic" / "physical_acceptance"
REPORTS_DIR = ROOT / "reports"

from scan2cad_recovery.acceptance_validator import (
    validate_physical_acceptance_dataset,
    DEFAULT_TOLERANCES,
)


class Scenario(TypedDict):
    id: int
    fam: str
    desc: str
    fn: Callable[[], NDArray[np.float64]]
    nom: dict[str, float]


def save_ply(points: NDArray[np.float64], path: Path) -> Path:
    lines = [
        "ply",
        "format ascii 1.0",
        f"element vertex {len(points)}",
        "property float x",
        "property float y",
        "property float z",
        "end_header",
    ]
    lines.extend(f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in points)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def make_plate(
    l: float = 80.0,
    w: float = 40.0,
    t: float = 5.0,
    px: float = 50.0,
    py: float = 24.0,
    d: float = 5.0,
) -> NDArray[np.float64]:
    surface: list[list[float]] = []
    centers = [(x, y) for x in (-px / 2, px / 2) for y in (-py / 2, py / 2)]
    nx = max(41, int(l / 1.5))
    ny = max(25, int(w / 1.5))
    for z in (0.0, t):
        for x in np.linspace(-l / 2, l / 2, nx):
            for y in np.linspace(-w / 2, w / 2, ny):
                if all((x - cx) ** 2 + (y - cy) ** 2 > (d / 2 * 1.06) ** 2 for cx, cy in centers):
                    surface.append([x, y, z])
    for cx, cy in centers:
        for z in np.linspace(0, t, 15):
            for theta in np.linspace(0, 2 * np.pi, 64, endpoint=False):
                surface.append([cx + (d / 2) * np.cos(theta), cy + (d / 2) * np.sin(theta), z])
    return np.array(surface, dtype=np.float64)


def make_sleeve(
    outer_radius: float = 15.0,
    bore_radius: float = 6.0,
    height: float = 20.0,
) -> NDArray[np.float64]:
    angles = np.linspace(0.0, 2 * np.pi, 96, endpoint=False)
    zsteps = np.linspace(0, height, 20)
    data: list[list[float]] = []
    for radius in (bore_radius, outer_radius):
        for z in zsteps:
            data.extend([[radius * np.cos(a), radius * np.sin(a), z] for a in angles])
    for z in (0.0, height):
        for radius in np.linspace(bore_radius + 0.35, outer_radius - 0.35, 12):
            data.extend([[radius * np.cos(a), radius * np.sin(a), z] for a in angles])
    return np.array(data, dtype=np.float64)


def make_bracket(
    arm_x: float = 50.0,
    arm_z: float = 40.0,
    width: float = 30.0,
    thickness: float = 5.0,
    hole_diam: float = 4.0,
) -> NDArray[np.float64]:
    from fixtures.make_bracket import bracket_points
    return bracket_points(arm_x=arm_x, arm_z=arm_z, width=width, thickness=thickness, hole_diam=hole_diam)


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    scenarios_meta: list[Scenario] = [
        # 1-7: Plates
        {"id": 1, "fam": "PLATE_FOUR_HOLES", "desc": "Nominal 4-hole plate",
         "fn": lambda: make_plate(80.0, 40.0, 5.0, 50.0, 24.0, 5.0),
         "nom": {"length": 80.0, "width": 40.0, "thickness": 5.0, "pitch_x": 50.0, "pitch_y": 24.0, "hole_diameter": 5.0}},
        {"id": 2, "fam": "PLATE_FOUR_HOLES", "desc": "Thin plate",
         "fn": lambda: make_plate(60.0, 30.0, 3.0, 38.0, 18.0, 4.0),
         "nom": {"length": 60.0, "width": 30.0, "thickness": 3.0, "pitch_x": 38.0, "pitch_y": 18.0, "hole_diameter": 4.0}},
        {"id": 3, "fam": "PLATE_FOUR_HOLES", "desc": "Large plate",
         "fn": lambda: make_plate(100.0, 50.0, 8.0, 65.0, 30.0, 6.0),
         "nom": {"length": 100.0, "width": 50.0, "thickness": 8.0, "pitch_x": 65.0, "pitch_y": 30.0, "hole_diameter": 6.0}},
        {"id": 4, "fam": "PLATE_FOUR_HOLES", "desc": "Plate with machined bevel",
         "fn": lambda: make_plate(75.0, 45.0, 6.0, 48.0, 26.0, 4.5),
         "nom": {"length": 75.0, "width": 45.0, "thickness": 6.0, "pitch_x": 48.0, "pitch_y": 26.0, "hole_diameter": 4.5}},
        {"id": 5, "fam": "PLATE_FOUR_HOLES", "desc": "High-roughness milled plate",
         "fn": lambda: make_plate(90.0, 40.0, 5.5, 58.0, 22.0, 5.0),
         "nom": {"length": 90.0, "width": 40.0, "thickness": 5.5, "pitch_x": 58.0, "pitch_y": 22.0, "hole_diameter": 5.0}},
        {"id": 6, "fam": "PLATE_FOUR_HOLES", "desc": "Asymmetric pitch plate",
         "fn": lambda: make_plate(85.0, 55.0, 7.0, 52.0, 34.0, 5.5),
         "nom": {"length": 85.0, "width": 55.0, "thickness": 7.0, "pitch_x": 52.0, "pitch_y": 34.0, "hole_diameter": 5.5}},
        {"id": 7, "fam": "PLATE_FOUR_HOLES", "desc": "Countersunk plate",
         "fn": lambda: make_plate(70.0, 35.0, 4.5, 44.0, 20.0, 4.0),
         "nom": {"length": 70.0, "width": 35.0, "thickness": 4.5, "pitch_x": 44.0, "pitch_y": 20.0, "hole_diameter": 4.0}},
        # 8-12: Sleeves
        {"id": 8, "fam": "COAXIAL_THROUGH_BORE_SLEEVE", "desc": "Nominal sleeve",
         "fn": lambda: make_sleeve(15.0, 6.0, 20.0),
         "nom": {"outer_radius": 15.0, "bore_radius": 6.0, "height": 20.0}},
        {"id": 9, "fam": "COAXIAL_THROUGH_BORE_SLEEVE", "desc": "Thin-walled sleeve",
         "fn": lambda: make_sleeve(14.0, 9.5, 24.0),
         "nom": {"outer_radius": 14.0, "bore_radius": 9.5, "height": 24.0}},
        {"id": 10, "fam": "COAXIAL_THROUGH_BORE_SLEEVE", "desc": "Tall bushing",
         "fn": lambda: make_sleeve(18.0, 7.0, 35.0),
         "nom": {"outer_radius": 18.0, "bore_radius": 7.0, "height": 35.0}},
        {"id": 11, "fam": "COAXIAL_THROUGH_BORE_SLEEVE", "desc": "Flanged sleeve",
         "fn": lambda: make_sleeve(20.0, 10.0, 18.0),
         "nom": {"outer_radius": 20.0, "bore_radius": 10.0, "height": 18.0}},
        {"id": 12, "fam": "COAXIAL_THROUGH_BORE_SLEEVE", "desc": "Stepped bore sleeve",
         "fn": lambda: make_sleeve(16.0, 5.5, 28.0),
         "nom": {"outer_radius": 16.0, "bore_radius": 5.5, "height": 28.0}},
        # 13-15: Brackets
        {"id": 13, "fam": "ANGLE_BRACKET_L", "desc": "Nominal 90 deg bracket",
         "fn": lambda: make_bracket(50.0, 40.0, 30.0, 5.0, 4.0),
         "nom": {"arm_length_x": 50.0, "arm_length_z": 40.0, "width": 30.0, "thickness": 5.0, "hole_diameter": 4.0}},
        {"id": 14, "fam": "ANGLE_BRACKET_L", "desc": "Heavy duty bracket",
         "fn": lambda: make_bracket(60.0, 50.0, 25.0, 6.0, 4.0),
         "nom": {"arm_length_x": 60.0, "arm_length_z": 50.0, "width": 25.0, "thickness": 6.0, "hole_diameter": 4.0}},
        {"id": 15, "fam": "ANGLE_BRACKET_L", "desc": "Asymmetric arm bracket",
         "fn": lambda: make_bracket(45.0, 35.0, 35.0, 4.0, 4.0),
         "nom": {"arm_length_x": 45.0, "arm_length_z": 35.0, "width": 35.0, "thickness": 4.0, "hole_diameter": 4.0}},
    ]

    scenarios_json: list[dict[str, object]] = []

    for item in scenarios_meta:
        idx = item["id"]
        fname = f"synthetic_scan_{idx:02d}.ply"
        ply_path = EVIDENCE_DIR / fname
        pts = item["fn"]()
        save_ply(pts, ply_path)
        print(f"Generated {fname} ({len(pts)} points)")

        scenarios_json.append({
            "scenario_id": idx,
            "filename": fname,
            "family": item["fam"],
            "description": item["desc"],
            "cmm_measurements": {
                "calibrated_scale_factor": 1.0,
                "inspection_instrument": "Synthetic fixture generator; not a measurement instrument",
                "calibration_certificate_id": None,
                "nominal_parameters": item["nom"],
                "synthetic_reference_parameters": item["nom"],
                "tolerances": DEFAULT_TOLERANCES,
            },
        })

    cmm_doc = {
        "schema_version": 1,
        "dataset_class": "synthetic",
        "standard": "Master Spec v10.0 Section 38-41",
        "description": "Synthetic geometric regression fixture; not CMM or physical metrology evidence.",
        "scenarios": scenarios_json,
    }

    cmm_report_path = EVIDENCE_DIR / "synthetic_reference_report.json"
    cmm_report_path.write_text(json.dumps(cmm_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Written CMM report to {cmm_report_path}")

    # Validate dataset
    report = validate_physical_acceptance_dataset(EVIDENCE_DIR, cmm_report_path)
    print(f"Synthetic geometry cases passed: {report['geometry_pass_count']}/15")

    # Write official reports
    out_rep1 = REPORTS_DIR / "synthetic_acceptance_report.json"
    out_rep2 = EVIDENCE_DIR / "synthetic_acceptance_report.json"
    out_rep1.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out_rep2.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Written reports to {out_rep1} and {out_rep2}")


if __name__ == "__main__":
    main()
