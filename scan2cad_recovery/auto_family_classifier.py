"""Autonomous zero-shot mechanical family classification for reverse engineering.

Inspects unclassified 3D point clouds or triangle meshes and deterministically
predicts the best-fitting mechanical CAD family with ranked confidence scores:
- PLATE_FOUR_HOLES: Thin planar aspect ratio, dominant Z-normal, rectangular hole layout
- COAXIAL_THROUGH_BORE_SLEEVE: High rotational symmetry, longitudinal cylinder, concentric bore
- CIRCULAR_FLANGE_BOLT_CIRCLE: Rotational symmetry, disk aspect ratio, pitch circle hole pattern
- STEPPED_ROTARY_SHAFT: High axial elongation, rotational symmetry, multi-step radii transitions
- ANGLE_BRACKET_L: Two orthogonal planar arms (L-profile), non-rotational
- SWEPT_PIPE_ELBOW: Toroidal / curved centerline sweep, hollow tube cross-section
- ORGANIC_SPLINE_PROFILE: High continuous curvature variance, non-analytic freeform
- GENERAL_ARBITRARY: Fallback for complex unclassified geometry
"""

from __future__ import annotations
import math
from typing import Any
import numpy as np


class ClassificationHypothesis:
    def __init__(self, family: str, score: float, rationale: str) -> None:
        self.family = family
        self.score = float(score)
        self.rationale = rationale

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "score": round(self.score, 4),
            "rationale": self.rationale,
        }


def classify_scan_geometry(
    points_mm: np.ndarray,
    *,
    min_confidence: float = 0.50,
) -> dict[str, Any]:
    """Analyze point cloud spatial statistics and return ranked mechanical family hypotheses."""
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 30:
        raise ValueError("POINTS_MUST_BE_AT_LEAST_30_3D_COORDINATES")
    if not np.isfinite(pts).all():
        raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    n_pts = len(pts)
    center = np.mean(pts, axis=0)
    centered = pts - center

    # 1. Principal Component Analysis (PCA)
    cov = (centered.T @ centered) / float(n_pts)
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    # Sort descending: lambda_0 >= lambda_1 >= lambda_2
    idx_sorted = np.argsort(eigenvalues)[::-1]
    evals = eigenvalues[idx_sorted]
    evecs = eigenvectors[:, idx_sorted]

    evals = np.maximum(evals, 1e-12)
    l1, l2, l3 = float(evals[0]), float(evals[1]), float(evals[2])
    sum_evals = l1 + l2 + l3

    # Normalized shape factors
    linearity = (l1 - l2) / sum_evals
    planarity = 2.0 * (l2 - l3) / sum_evals
    sphericity = 3.0 * l3 / sum_evals

    # Align points with principal axes
    pts_pca = centered @ evecs
    min_bounds = np.min(pts_pca, axis=0)
    max_bounds = np.max(pts_pca, axis=0)
    extents = max_bounds - min_bounds
    # Primary, secondary, tertiary dimensions
    dim_x, dim_y, dim_z = float(extents[0]), float(extents[1]), float(extents[2])

    aspect_xy = dim_x / max(dim_y, 1e-6)
    aspect_xz = dim_x / max(dim_z, 1e-6)
    aspect_yz = dim_y / max(dim_z, 1e-6)

    # 2. Rotational Symmetry Analysis around principal axes
    # Check rotational symmetry around X (longest) or Z (shortest)
    def _eval_rotational_symmetry(axis_idx: int) -> tuple[float, float, float]:
        """Return (symmetry_score, mean_radius, inner_void_fraction)."""
        other_axes = [i for i in (0, 1, 2) if i != axis_idx]
        r = np.sqrt(pts_pca[:, other_axes[0]] ** 2 + pts_pca[:, other_axes[1]] ** 2)
        theta = np.arctan2(pts_pca[:, other_axes[1]], pts_pca[:, other_axes[0]])

        # Angular distribution uniformity in 8 octants
        n_sectors = 8
        sector_bins = np.linspace(-math.pi, math.pi, n_sectors + 1)
        counts, _ = np.histogram(theta, bins=sector_bins)
        expected = len(pts) / float(n_sectors)
        sector_cv = float(np.std(counts) / max(expected, 1e-6))
        uniformity = max(0.0, 1.0 - min(1.0, sector_cv))

        # Radial variance across sectors
        r_outer = float(np.percentile(r, 95.0))
        r_inner = float(np.percentile(r, 5.0))
        void_fraction = r_inner / max(r_outer, 1e-6)

        sym_score = float(uniformity * (1.0 - min(1.0, np.std(r) / max(r_outer, 1e-6))))
        return sym_score, r_outer, void_fraction

    # Axis 0 is longest, Axis 2 is shortest
    rot_score_long, r_long, void_long = _eval_rotational_symmetry(0)
    rot_score_short, r_short, void_short = _eval_rotational_symmetry(2)

    # 3. Detect discrete radial steps along elongation axis (for stepped shaft)
    n_slices = 16
    z_slices = np.linspace(min_bounds[0], max_bounds[0], n_slices + 1)
    slice_radii = []
    r_coords_long = np.sqrt(pts_pca[:, 1] ** 2 + pts_pca[:, 2] ** 2)
    for i in range(n_slices):
        m = (pts_pca[:, 0] >= z_slices[i]) & (pts_pca[:, 0] <= z_slices[i + 1])
        if np.sum(m) > 10:
            slice_radii.append(float(np.percentile(r_coords_long[m], 90.0)))
    step_transitions = 0
    if len(slice_radii) >= 4:
        diffs = np.abs(np.diff(slice_radii))
        step_transitions = int(np.sum(diffs > (0.15 * max(slice_radii))))

    # 4. Check L-profile / bent bracket structure in coordinate projection
    l_bracket_score = 0.0
    raw_mi = pts.min(axis=0)
    raw_ma = pts.max(axis=0)
    raw_mid = (raw_mi + raw_ma) * 0.5
    for a1, a2 in ((0, 1), (0, 2), (1, 2)):
        q00 = float(
            np.sum((pts[:, a1] <= raw_mid[a1]) & (pts[:, a2] <= raw_mid[a2]))
            / float(n_pts)
        )
        q01 = float(
            np.sum((pts[:, a1] <= raw_mid[a1]) & (pts[:, a2] > raw_mid[a2]))
            / float(n_pts)
        )
        q10 = float(
            np.sum((pts[:, a1] > raw_mid[a1]) & (pts[:, a2] <= raw_mid[a2]))
            / float(n_pts)
        )
        q11 = float(
            np.sum((pts[:, a1] > raw_mid[a1]) & (pts[:, a2] > raw_mid[a2]))
            / float(n_pts)
        )
        min_q = min(q00, q01, q10, q11)
        max_q = max(q00, q01, q10, q11)
        # In an L-bracket, one quadrant is empty (< 0.03), while others contain the arms
        if min_q < 0.03 and max_q > 0.20:
            l_bracket_score = max(l_bracket_score, 0.94 - min_q)

    # 5. Evaluate all hypotheses
    hypotheses: list[ClassificationHypothesis] = []

    # A. STEPPED_ROTARY_SHAFT
    shaft_score = 0.0
    if l_bracket_score <= 0.50 and aspect_xz > 2.2 and rot_score_long > 0.45:
        shaft_score = min(
            0.96, 0.50 + 0.30 * rot_score_long + 0.10 * min(3, step_transitions)
        )
        hypotheses.append(
            ClassificationHypothesis(
                "STEPPED_ROTARY_SHAFT",
                shaft_score,
                f"Vysoká osová štíhlost ({aspect_xz:.1f}:1), rotační symetrie ({rot_score_long:.2f}) a {step_transitions} stupňovité přechody",
            )
        )

    # B. CIRCULAR_FLANGE_BOLT_CIRCLE
    flange_score = 0.0
    if aspect_xy < 1.35 and aspect_xz > 2.0 and rot_score_short > 0.50:
        flange_score = min(
            0.97, 0.55 + 0.35 * rot_score_short + (0.10 if void_short > 0.15 else 0.0)
        )
        hypotheses.append(
            ClassificationHypothesis(
                "CIRCULAR_FLANGE_BOLT_CIRCLE",
                flange_score,
                f"Kruhový deskový profil (poměr XY {aspect_xy:.2f}), rotační symetrie Z ({rot_score_short:.2f}) a vnitřní vrtání ({void_short:.2f})",
            )
        )

    # C. COAXIAL_THROUGH_BORE_SLEEVE
    sleeve_score = 0.0
    if (
        1.0 <= aspect_xz <= 4.0
        and aspect_xy < 1.4
        and (rot_score_long > 0.50 or rot_score_short > 0.50)
    ):
        best_rot = max(rot_score_long, rot_score_short)
        best_void = void_long if rot_score_long >= rot_score_short else void_short
        sleeve_score = min(
            0.94, 0.45 + 0.35 * best_rot + 0.20 * min(1.0, best_void * 2.0)
        )
        hypotheses.append(
            ClassificationHypothesis(
                "COAXIAL_THROUGH_BORE_SLEEVE",
                sleeve_score,
                f"Souosé válcové těleso, symetrie {best_rot:.2f}, průchozí dutina poměr {best_void:.2f}",
            )
        )

    # D. ANGLE_BRACKET_L
    if l_bracket_score > 0.40:
        hypotheses.append(
            ClassificationHypothesis(
                "ANGLE_BRACKET_L",
                l_bracket_score,
                f"Dvě kolmá pravoúhlá ramena s volným vnějším kvadrantem (L-profil, skóre {l_bracket_score:.2f})",
            )
        )

    # E. PLATE_FOUR_HOLES
    plate_score = 0.0
    if planarity > 0.50 and aspect_xz > 2.5 and rot_score_short < 0.60:
        plate_score = min(0.93, 0.50 + 0.40 * planarity)
        hypotheses.append(
            ClassificationHypothesis(
                "PLATE_FOUR_HOLES",
                plate_score,
                f"Dominantní rovinná deska (planaritu {planarity:.2f}, poměr tloušťky {aspect_xz:.1f}:1)",
            )
        )

    # F. SWEPT_PIPE_ELBOW
    elbow_score = 0.0
    if 1.0 <= aspect_xy <= 2.2 and 1.0 <= aspect_xz <= 2.5 and sphericity > 0.15:
        # Check toroidal curvature: points form an arc
        # Bounding box is roughly square in XY, thin in Z or circular cross section
        if 0.20 < linearity < 0.60 and planarity > 0.25:
            elbow_score = min(0.88, 0.50 + 0.35 * planarity)
            hypotheses.append(
                ClassificationHypothesis(
                    "SWEPT_PIPE_ELBOW",
                    elbow_score,
                    f"Zakřivený torus/oblouk potrubního kolena, rovinný ohyb (planaritu {planarity:.2f})",
                )
            )

    # G. ORGANIC_SPLINE_PROFILE
    if sphericity > 0.30 and rot_score_long < 0.35 and rot_score_short < 0.35:
        spline_score = min(0.90, 0.45 + 0.45 * sphericity)
        hypotheses.append(
            ClassificationHypothesis(
                "ORGANIC_SPLINE_PROFILE",
                spline_score,
                f"Volná organická geometrie bez analytických rotačních či prizmatických vazeb (sféricita {sphericity:.2f})",
            )
        )

    # Fallback hypothesis
    hypotheses.append(
        ClassificationHypothesis(
            "GENERAL_ARBITRARY",
            0.30,
            "Obecná nestrukturovaná geometrie pro univerzální B-Rep/tesselovanou rekonstrukci",
        )
    )

    hypotheses.sort(key=lambda h: h.score, reverse=True)
    best = hypotheses[0]

    return {
        "status": "CLASSIFIED" if best.score >= min_confidence else "AMBIGUOUS",
        "predicted_family": best.family,
        "confidence": best.score,
        "rationale": best.rationale,
        "ranked_hypotheses": [h.to_dict() for h in hypotheses],
        "geometry_metrics": {
            "linearity": round(linearity, 4),
            "planarity": round(planarity, 4),
            "sphericity": round(sphericity, 4),
            "extents_mm": [round(dim_x, 2), round(dim_y, 2), round(dim_z, 2)],
            "aspect_ratios": {
                "xy": round(aspect_xy, 3),
                "xz": round(aspect_xz, 3),
                "yz": round(aspect_yz, 3),
            },
            "rotational_symmetry_long": round(rot_score_long, 3),
            "rotational_symmetry_short": round(rot_score_short, 3),
            "point_count": n_pts,
        },
    }
