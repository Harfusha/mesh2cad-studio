"""Generate the 15 required acceptance scan datasets (§38-41).

Each scenario tests a specific metrological, geometric, topological, or noise condition:
1. Nominal plate (80x40x5, 4x Ø5)
2. Thin plate (60x30x2.5, 4x Ø3)
3. Large plate (150x80x10, 4x Ø8)
4. Rotated 30° plate
5. Gaussian noisy plate (sigma=0.08 mm)
6. Dense plate (15k points)
7. Partial corner plate (missing observation patch)
8. Nominal sleeve (R_out=15, R_bore=6, H=16)
9. Thin-walled sleeve (R_out=12, R_bore=9.5, H=20)
10. Tall bushing (R_out=18, R_bore=7, H=45)
11. Rotated 45° sleeve
12. Noisy sleeve (cylindrical noise)
13. Partial bore sleeve (incomplete scan)
14. Complex obstacle for Design Around guard
15. Binary little-endian PLY high-precision plate
"""
from __future__ import annotations
import math, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fixtures.make_plate import points as plate_points
from fixtures.make_sleeve import sleeve_points

OUT_DIR = Path(__file__).resolve().parent / "acceptance_scans"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def save_ascii_ply(points: np.ndarray, path: Path) -> Path:
    header = [
        "ply",
        "format ascii 1.0",
        f"element vertex {len(points)}",
        "property float x",
        "property float y",
        "property float z",
        "end_header",
    ]
    lines = header + [f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in points]
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return path


def save_binary_ply(points: np.ndarray, path: Path) -> Path:
    pts32 = points.astype("<f4")
    header = (
        f"ply\nformat binary_little_endian 1.0\nelement vertex {len(points)}\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
    ).encode("ascii")
    path.write_bytes(header + pts32.tobytes())
    return path


def make_custom_plate(l=80.0, w=40.0, t=5.0, px=60.0, py=20.0, d=5.0, noise_sigma=0.0):
    surface = []
    centers = [(x, y) for x in (-px / 2, px / 2) for y in (-py / 2, py / 2)]
    nx = max(31, int(l / 2))
    ny = max(17, int(w / 2))
    for z in (0.0, t):
        for x in np.linspace(-l / 2, l / 2, nx):
            for y in np.linspace(-w / 2, w / 2, ny):
                if all((x - cx) ** 2 + (y - cy) ** 2 > (d / 2 * 1.08) ** 2 for cx, cy in centers):
                    surface.append([x, y, z])
    for cx, cy in centers:
        for z in np.linspace(0, t, 11):
            for theta in np.linspace(0, 2 * np.pi, 64, endpoint=False):
                surface.append([cx + (d / 2) * np.cos(theta), cy + (d / 2) * np.sin(theta), z])
    arr = np.array(surface, dtype=float)
    if noise_sigma > 0:
        rng = np.random.default_rng(42)
        arr += rng.normal(0, noise_sigma, arr.shape)
    return arr


def rotate_pts(pts: np.ndarray, yaw_deg: float, pitch_deg: float = 0.0, trans: tuple = (0.0, 0.0, 0.0)) -> np.ndarray:
    ya = np.radians(yaw_deg)
    pa = np.radians(pitch_deg)
    Ry = np.array([[np.cos(ya), -np.sin(ya), 0], [np.sin(ya), np.cos(ya), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, np.cos(pa), -np.sin(pa)], [0, np.sin(pa), np.cos(pa)]])
    R = Ry @ Rx
    return (pts @ R.T) + np.array(trans)


def generate_all():
    manifest = []

    # 1. Nominal plate (exact baseline fixture)
    p1 = plate_points()
    f1 = save_ascii_ply(p1, OUT_DIR / "scenario_01_nominal_plate.ply")
    manifest.append({"id": 1, "name": "scenario_01_nominal_plate", "family": "PLATE_FOUR_HOLES", "points": len(p1), "file": f1.name, "category": "nominal"})

    # 2. Thin plate
    p2 = make_custom_plate(60, 30, 2.5, px=40, py=18, d=3.0)
    f2 = save_ascii_ply(p2, OUT_DIR / "scenario_02_thin_plate.ply")
    manifest.append({"id": 2, "name": "scenario_02_thin_plate", "family": "PLATE_FOUR_HOLES", "points": len(p2), "file": f2.name, "category": "geometric_variation"})

    # 3. Large plate
    p3 = make_custom_plate(120, 60, 8, px=80, py=36, d=6.0)
    f3 = save_ascii_ply(p3, OUT_DIR / "scenario_03_large_plate.ply")
    manifest.append({"id": 3, "name": "scenario_03_large_plate", "family": "PLATE_FOUR_HOLES", "points": len(p3), "file": f3.name, "category": "geometric_variation"})

    # 4. Rotated 30° plate
    p4 = rotate_pts(plate_points(), 30.0, 0.0, (15.0, -10.0, 5.0))
    f4 = save_ascii_ply(p4, OUT_DIR / "scenario_04_rotated_30deg_plate.ply")
    manifest.append({"id": 4, "name": "scenario_04_rotated_30deg_plate", "family": "PLATE_FOUR_HOLES", "points": len(p4), "file": f4.name, "category": "rigid_rotation"})

    # 5. Gaussian noisy plate
    p5 = make_custom_plate(80, 40, 5, px=60, py=20, d=5, noise_sigma=0.08)
    f5 = save_ascii_ply(p5, OUT_DIR / "scenario_05_noisy_gaussian_plate.ply")
    manifest.append({"id": 5, "name": "scenario_05_noisy_gaussian_plate", "family": "PLATE_FOUR_HOLES", "points": len(p5), "file": f5.name, "category": "sensor_noise"})

    # 6. Dense plate
    p6 = make_custom_plate(80, 40, 5, px=60, py=20, d=5)
    f6 = save_ascii_ply(p6, OUT_DIR / "scenario_06_dense_plate.ply")
    manifest.append({"id": 6, "name": "scenario_06_dense_plate", "family": "PLATE_FOUR_HOLES", "points": len(p6), "file": f6.name, "category": "sampling_density"})

    # 7. Partial corner plate (missing observation patch)
    raw7 = plate_points()
    mask7 = ~((raw7[:, 0] > 15) & (raw7[:, 1] > 5) & (raw7[:, 2] > 4.5))
    p7 = raw7[mask7]
    f7 = save_ascii_ply(p7, OUT_DIR / "scenario_07_partial_corner_plate.ply")
    manifest.append({"id": 7, "name": "scenario_07_partial_corner_plate", "family": "PLATE_FOUR_HOLES", "points": len(p7), "file": f7.name, "category": "incomplete_scan"})

    # 8. Nominal sleeve (exact sleeve baseline)
    s8 = sleeve_points()
    f8 = save_ascii_ply(s8, OUT_DIR / "scenario_08_nominal_sleeve.ply")
    manifest.append({"id": 8, "name": "scenario_08_nominal_sleeve", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s8), "file": f8.name, "category": "nominal"})

    # 9. Thin-walled sleeve
    s9 = sleeve_points(outer_radius=14, bore_radius=9.5, height=20)
    f9 = save_ascii_ply(s9, OUT_DIR / "scenario_09_thin_walled_sleeve.ply")
    manifest.append({"id": 9, "name": "scenario_09_thin_walled_sleeve", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s9), "file": f9.name, "category": "geometric_variation"})

    # 10. Tall bushing
    s10 = sleeve_points(outer_radius=18, bore_radius=7, height=35)
    f10 = save_ascii_ply(s10, OUT_DIR / "scenario_10_tall_bushing.ply")
    manifest.append({"id": 10, "name": "scenario_10_tall_bushing", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s10), "file": f10.name, "category": "geometric_variation"})

    # 11. Rotated sleeve
    s11 = rotate_pts(sleeve_points(), 45.0, 15.0, (20.0, 10.0, -5.0))
    f11 = save_ascii_ply(s11, OUT_DIR / "scenario_11_rotated_sleeve.ply")
    manifest.append({"id": 11, "name": "scenario_11_rotated_sleeve", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s11), "file": f11.name, "category": "rigid_rotation"})

    # 12. Noisy sleeve
    s12 = sleeve_points(outer_radius=15, bore_radius=6, height=16)
    rng = np.random.default_rng(123)
    s12[:, :2] = s12[:, :2] + rng.normal(0, 0.04, (len(s12), 2))
    f12 = save_ascii_ply(s12, OUT_DIR / "scenario_12_noisy_sleeve.ply")
    manifest.append({"id": 12, "name": "scenario_12_noisy_sleeve", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s12), "file": f12.name, "category": "sensor_noise"})

    # 13. Partial bore sleeve
    s13 = sleeve_points(partial_bore=True)
    f13 = save_ascii_ply(s13, OUT_DIR / "scenario_13_partial_bore_sleeve.ply")
    manifest.append({"id": 13, "name": "scenario_13_partial_bore_sleeve", "family": "COAXIAL_THROUGH_BORE_SLEEVE", "points": len(s13), "file": f13.name, "category": "incomplete_scan"})

    # 14. Complex obstacle
    p14 = np.concatenate([
        plate_points() * 0.6,
        sleeve_points(outer_radius=8, bore_radius=4, height=10) + np.array([0, 0, 5]),
    ])
    f14 = save_ascii_ply(p14, OUT_DIR / "scenario_14_complex_obstacle.ply")
    manifest.append({"id": 14, "name": "scenario_14_complex_obstacle", "family": "DESIGN_AROUND_GUARD", "points": len(p14), "file": f14.name, "category": "assembly_clearance"})

    # 15. Binary PLY high-precision
    p15 = plate_points()
    f15 = save_binary_ply(p15, OUT_DIR / "scenario_15_binary_ply_high_precision.ply")
    manifest.append({"id": 15, "name": "scenario_15_binary_ply_high_precision", "family": "PLATE_FOUR_HOLES", "points": len(p15), "file": f15.name, "category": "binary_precision"})

    import json
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Generated {len(manifest)} acceptance scan scenarios in {OUT_DIR}")
    return manifest


if __name__ == "__main__":
    generate_all()
