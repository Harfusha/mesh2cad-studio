"""Design for Manufacturability (DFM) & 3D Printability Analyzer (Pillar 26).

Evaluates reverse-engineered CAD models for manufacturing feasibility:
  1. Min wall thickness check (warns if thin walls < 1.0mm risk breaking or warping).
  2. CNC machinability (identifies inaccessible sharp internal corners lacking tool radius).
  3. 3D printability (detects steep overhangs > 45° requiring support material).
  4. Injection molding / casting (verifies minimum draft angles >= 1.0° along pull direction).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh


# ---------------------------------------------------------------------------
# Standard CNC tool radii recommendations
# ---------------------------------------------------------------------------
STANDARD_ENDMILL_RADII_MM = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0]


class DFMAnalyzer:
    """Automated manufacturing rules checker for reverse-engineered CAD geometry."""

    def __init__(
        self,
        min_wall_thickness_mm: float = 1.0,
        max_overhang_angle_deg: float = 45.0,
        min_draft_angle_deg: float = 1.0,
        parting_direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
    ) -> None:
        self.min_wall_thickness_mm = min_wall_thickness_mm
        self.max_overhang_angle_deg = max_overhang_angle_deg
        self.min_draft_angle_deg = min_draft_angle_deg
        p_dir = np.asarray(parting_direction, dtype=np.float64)
        norm = np.linalg.norm(p_dir)
        self.parting_direction = p_dir / (norm if norm > 1e-9 else 1.0)

    def analyze_mesh(
        self,
        vertices: np.ndarray,
        faces: np.ndarray,
    ) -> dict[str, Any]:
        """Run complete DFM analysis on triangle mesh.

        Args:
            vertices: (V, 3) array.
            faces: (F, 3) array.

        Returns:
            Dict containing DFM scores, warnings, and manufacturing recommendations.
        """
        mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
        warnings: list[str] = []
        recommendations: list[str] = []

        # 1. 3D Printability Overhang Analysis
        # Overhang is measured where normal points downward (Z component < 0)
        face_normals = mesh.face_normals
        downward_mask = face_normals[:, 2] < -1e-4
        overhang_area = 0.0

        if np.any(downward_mask):
            # Normal points downward: n_z < 0. Overhang critical if normal tilts towards -Z
            threshold_nz = -math.cos(math.radians(self.max_overhang_angle_deg))
            critical_mask = face_normals[downward_mask, 2] <= threshold_nz
            if np.any(critical_mask):
                crit_faces = np.where(downward_mask)[0][critical_mask]
                # Exclude build plate contact plane (faces whose all vertices lie on min z)
                z_min = float(mesh.bounds[0, 2])
                face_vertices = mesh.vertices[mesh.faces[crit_faces]]
                is_contact_plane = np.all(
                    np.isclose(face_vertices[:, :, 2], z_min, atol=1e-3), axis=1
                )
                crit_overhang_faces = crit_faces[~is_contact_plane]
                if len(crit_overhang_faces) > 0:
                    overhang_area = float(mesh.area_faces[crit_overhang_faces].sum())
                    warnings.append(
                        f"Overhang area of {overhang_area:.2f} mm² exceeds {self.max_overhang_angle_deg}° threshold; requires support."
                    )
                    recommendations.append(
                        "Consider re-orienting part or adding 45° chamfers to eliminate supports."
                    )

        # 2. Injection Molding / Casting Draft Angle Analysis
        # Near-vertical faces must have >= min_draft_angle_deg
        dot_pull = np.abs(np.einsum("ij,j->i", face_normals, self.parting_direction))
        # Faces almost parallel to pull direction have dot_pull ≈ 0 (angle with parting plane ≈ 0)
        draft_angles_deg = np.degrees(np.arcsin(np.clip(dot_pull, 0.0, 1.0)))
        zero_draft_mask = draft_angles_deg < self.min_draft_angle_deg
        if np.any(zero_draft_mask):
            zero_draft_area = float(mesh.area_faces[zero_draft_mask].sum())
            warnings.append(
                f"{zero_draft_area:.2f} mm² of vertical walls lack recommended {self.min_draft_angle_deg}° draft angle for mold release."
            )
            recommendations.append(
                f"Add {self.min_draft_angle_deg}° taper to vertical walls for moldability."
            )

        # 3. CNC Internal Sharp Corner Analysis
        # Concave edges between adjacent faces
        try:
            face_adjacency = mesh.face_adjacency
            face_adjacency_angles = mesh.face_adjacency_angles
            # Concave edges: dihedral angle > pi
            concave_edges = face_adjacency_angles > math.pi + 0.1
            if np.any(concave_edges):
                n_concave = int(np.sum(concave_edges))
                warnings.append(
                    f"Found {n_concave} sharp internal corner edges unmachinable with standard cylindrical CNC endmills."
                )
                recommendations.append(
                    "Add fillet radius (R1.5 to R3.0 mm) to internal vertical edges for CNC milling."
                )
        except Exception:
            pass

        # 4. Wall Thickness Estimation (approximated via bounding extent vs volume)
        vol = (
            float(mesh.volume) if mesh.is_watertight else float(mesh.convex_hull.volume)
        )
        area = float(mesh.area)
        approx_thickness = (2.0 * vol / area) if area > 1e-9 else 0.0
        if approx_thickness < self.min_wall_thickness_mm:
            warnings.append(
                f"Estimated characteristic wall thickness ({approx_thickness:.2f} mm) is below {self.min_wall_thickness_mm:.2f} mm minimum."
            )

        is_printable = overhang_area < 0.20 * area
        is_machinable = len(warnings) < 3
        is_moldable = not np.any(zero_draft_mask)

        return {
            "status": "DFM_ASSESSED",
            "printable_fdm": is_printable,
            "machinable_cnc": is_machinable,
            "moldable_injection": is_moldable,
            "overhang_area_mm2": round(overhang_area, 3),
            "estimated_thickness_mm": round(approx_thickness, 3),
            "warnings": warnings,
            "recommendations": recommendations,
            "total_area_mm2": round(area, 3),
        }


def analyze_dfm(
    vertices: np.ndarray,
    faces: np.ndarray,
    min_wall_thickness_mm: float = 1.0,
) -> dict[str, Any]:
    """Helper function to analyze DFM feasibility."""
    analyzer = DFMAnalyzer(min_wall_thickness_mm=min_wall_thickness_mm)
    return analyzer.analyze_mesh(vertices, faces)
