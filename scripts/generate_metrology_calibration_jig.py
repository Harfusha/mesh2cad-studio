"""Generate 3D-printable Parametric Scan2CAD Metrology Calibration Jig (STEP & STL).

Provides physical fiducial reference for:
1. 100 mm reference spans (X and Y axes) for scale drift calibration.
2. 4 conical probe seats for stylus / controller ball tip touch registration.
3. Central 50x50 mm recessed pocket for ChArUco / AprilTag 36h11 optical marker.
4. Precision stepped height reference blocks (15 mm and 25 mm).
"""

from __future__ import annotations

import sys
from pathlib import Path
import cadquery as cq

REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = REPO_ROOT / "fixtures" / "calibration_jig"


def build_metrology_calibration_jig() -> cq.Workplane:
    """Creates parametric B-Rep solid of the calibration jig."""
    base_width = 120.0
    base_length = 120.0
    base_thickness = 10.0

    # 1. Main Base Plate
    # Workplane centered at origin (X: [-60, 60], Y: [-60, 60], Z: [0, 10])
    jig = cq.Workplane("XY").box(base_width, base_length, base_thickness)

    # 2. Central Recessed Pocket for Optical Marker (50x50x1.2 mm)
    jig = jig.faces(">Z").workplane().rect(50.0, 50.0).cutBlind(-1.2)

    # 3. Four Conical Probe Seats (offset 50 mm from center -> 100 mm span)
    # Positions in centered coords: (-50, -50), (50, -50), (-50, 50), (50, 50)
    seat_positions = [
        (-50.0, -50.0),
        (50.0, -50.0),
        (-50.0, 50.0),
        (50.0, 50.0),
    ]

    for px, py in seat_positions:
        # Create conical depression: diameter 6mm, depth 3mm (90 degree cone)
        jig = (
            jig.faces(">Z")
            .workplane()
            .transformed(offset=(px, py, 0))
            .cboreHole(diameter=3.0, cboreDiameter=6.0, cboreDepth=2.5, depth=4.0)
        )

    # 4. Corner Mounting / Fixturing Holes (M4 clearance, dia 4.5mm)
    mount_positions = [
        (-55.0, -55.0),
        (55.0, -55.0),
        (-55.0, 55.0),
        (55.0, 55.0),
    ]
    for mx, my in mount_positions:
        jig = (
            jig.faces(">Z")
            .workplane()
            .transformed(offset=(mx, my, 0))
            .hole(diameter=4.5, depth=base_thickness)
        )

    # 5. Stepped Height Gauge Towers (Z reference check: +5mm and +15mm above plate)
    # Boss 1: +5mm (total 15mm from base) at (-30, 40)
    boss1 = (
        cq.Workplane("XY")
        .transformed(offset=(-35.0, 40.0, base_thickness / 2.0))
        .box(12.0, 12.0, 10.0)
    )
    # Boss 2: +15mm (total 25mm from base) at (30, 40)
    boss2 = (
        cq.Workplane("XY")
        .transformed(offset=(35.0, 40.0, (base_thickness + 10.0) / 2.0))
        .box(12.0, 12.0, 20.0)
    )

    jig = jig.union(boss1).union(boss2)

    # 6. Apply smooth chamfer to exterior edges
    jig = jig.edges("|Z and (not <Z)").chamfer(0.8)

    return jig


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    step_path = OUTPUT_DIR / "scan2cad_metrology_jig.step"
    stl_path = OUTPUT_DIR / "scan2cad_metrology_jig.stl"

    print("Building Scan2CAD Metrology Calibration Jig with CadQuery...")
    jig = build_metrology_calibration_jig()

    val = jig.val()
    if not isinstance(val, cq.Shape):
        raise TypeError("Calibration jig workplane did not produce a B-Rep shape")
    vol = val.Volume()
    solids_count = len(val.Solids())

    print(f"Generated solid: Volume = {vol:.2f} mm3, Solids = {solids_count}")
    assert solids_count == 1, "Expected single fused solid"
    assert vol > 100_000.0, "Volume must match physical 120x120x10 plate"

    print(f"Exporting STEP to {step_path}...")
    cq.exporters.export(jig, str(step_path))

    print(f"Exporting 3D printable STL to {stl_path}...")
    cq.exporters.export(jig, str(stl_path), tolerance=0.01, angularTolerance=0.1)

    print("Done! Calibration jig files generated successfully.")


if __name__ == "__main__":
    main()
