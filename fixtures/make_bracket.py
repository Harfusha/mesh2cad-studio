"""Deterministic actual observed L-bracket surfaces (RE-002)."""
from __future__ import annotations
import argparse
from pathlib import Path
import numpy as np
from numpy.typing import NDArray


def bracket_points(
    arm_x: float = 50.0,
    arm_z: float = 40.0,
    width: float = 30.0,
    thickness: float = 5.0,
    hole_diam: float = 4.0,
) -> NDArray[np.float64]:
    pts = []
    # 1. Arm X bottom face: Z=0, X in [0, arm_x], Y in [0, width]
    xs = np.linspace(0, arm_x, 35)
    ys = np.linspace(0, width, 25)
    for x in xs:
        for y in ys:
            pts.append([x, y, 0.0])

    # 2. Arm X top face: Z=thickness, X in [thickness, arm_x], Y in [0, width]
    xs_top = np.linspace(thickness, arm_x, 30)
    for x in xs_top:
        for y in ys:
            pts.append([x, y, thickness])

    # 3. Arm Z back face: X=0, Z in [0, arm_z], Y in [0, width]
    zs = np.linspace(0, arm_z, 30)
    for z in zs:
        for y in ys:
            pts.append([0.0, y, z])

    # 4. Arm Z front face: X=thickness, Z in [thickness, arm_z], Y in [0, width]
    zs_front = np.linspace(thickness, arm_z, 25)
    for z in zs_front:
        for y in ys:
            pts.append([thickness, y, z])

    # 5. Arm Z top end: Z=arm_z, X in [0, thickness], Y in [0, width]
    xs_end = np.linspace(0, thickness, 8)
    for x in xs_end:
        for y in ys:
            pts.append([x, y, arm_z])

    # 6. Arm X right end: X=arm_x, Z in [0, thickness], Y in [0, width]
    zs_end = np.linspace(0, thickness, 8)
    for z in zs_end:
        for y in ys:
            pts.append([arm_x, y, z])

    # 7. Side faces Y=0 and Y=width (L profile)
    for y in (0.0, width):
        for x in np.linspace(0, arm_x, 20):
            pts.append([x, y, thickness / 2])
        for z in np.linspace(thickness, arm_z, 20):
            pts.append([thickness / 2, y, z])

    # 8. Cylindrical holes: hole on arm X and hole on arm Z
    angles = np.linspace(0, 2 * np.pi, 32, endpoint=False)
    hx = thickness + (arm_x - thickness) / 2
    hy = width / 2
    r = hole_diam / 2
    for z in np.linspace(0, thickness, 6):
        for a in angles:
            pts.append([hx + r * np.cos(a), hy + r * np.sin(a), z])

    hz = thickness + (arm_z - thickness) / 2
    for x in np.linspace(0, thickness, 6):
        for a in angles:
            pts.append([x, hy + r * np.cos(a), hz + r * np.sin(a)])

    return np.array(pts, dtype=np.float64)


def save_ply(points: NDArray[np.float64], path: Path) -> Path:
    path = Path(path)
    lines = [
        'ply',
        'format ascii 1.0',
        f'element vertex {len(points)}',
        'property float x',
        'property float y',
        'property float z',
        'end_header',
    ] + [f'{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}' for p in points]
    path.write_text('\n'.join(lines) + '\n', encoding='ascii')
    return path


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, default=Path(__file__).parent / 'synthetic_angle_bracket.ply')
    args = p.parse_args()
    save_ply(bracket_points(), args.output)
    print(f'Saved bracket ply with {len(bracket_points())} points to {args.output}')
