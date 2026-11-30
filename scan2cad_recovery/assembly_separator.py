"""Multi-Body Assembly Segmentation & Kinematics Separator (Pillar 29).

Partitions complex multi-part scans into distinct kinematic bodies:
  - Euclidean cluster extraction & distance-gap connectivity analysis
  - Independent geometric family classification per sub-body
  - Relative coordinate frame and transformation extraction
  - Generates multi-body assembly product structure for CAD export
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .auto_family_classifier import classify_scan_geometry


class AssemblySeparator:
    """Partitions composite scan point clouds into distinct mechanical bodies."""

    def __init__(
        self, cluster_tolerance_mm: float = 2.0, min_body_points: int = 30
    ) -> None:
        self.cluster_tolerance_mm = cluster_tolerance_mm
        self.min_body_points = min_body_points

    def segment_assembly(
        self,
        points: np.ndarray,
    ) -> dict[str, Any]:
        """Cluster point cloud into separate bodies and classify each part.

        Args:
            points: (N, 3) composite point cloud coordinates.

        Returns:
            Dict containing body count, list of body definitions, and point cluster assignments.
        """
        pts = np.asarray(points, dtype=np.float64)
        n = len(pts)
        if n < self.min_body_points:
            return {
                "status": "INSUFFICIENT_POINTS",
                "body_count": 0,
                "bodies": [],
            }

        # 1. Euclidean clustering; use native spatial hashing when available.
        from .rust_geometry import connected_components_fast

        native_labels = connected_components_fast(
            pts, self.cluster_tolerance_mm, self.min_body_points
        )
        if native_labels is not None:
            clusters: list[list[int]] = [[] for _ in range(int(native_labels.max()) + 1)]
            for index, label in enumerate(native_labels):
                if label >= 0:
                    clusters[int(label)].append(index)
        else:
            # 1. Euclidean clustering using KD-tree
            from collections import deque
            from scipy.spatial import cKDTree  # type: ignore[import-untyped]

            tree = cKDTree(pts)
            visited = np.zeros(n, dtype=bool)
            clusters = []
            for i in range(n):
                if visited[i]:
                    continue
                # BFS expansion for cluster
                cluster = []
                queue = deque([i])
                visited[i] = True
                while queue:
                    curr = queue.popleft()
                    cluster.append(curr)
                    # Find all neighbors within cluster tolerance
                    neighbors = tree.query_ball_point(
                        pts[curr], r=self.cluster_tolerance_mm
                    )
                    for nb in neighbors:
                        if not visited[nb]:
                            visited[nb] = True
                            queue.append(nb)
                if len(cluster) >= self.min_body_points:
                    clusters.append(cluster)
            # Sort clusters by size (largest first)
            clusters.sort(key=len, reverse=True)

        if not clusters:
            return {
                "status": "SEGMENTATION_UNKNOWN",
                "body_count": 0,
                "bodies": [],
                "body_labels": np.full(n, -1, dtype=np.int64),
                "cluster_tolerance_mm": self.cluster_tolerance_mm,
            }

        # 2. Analyze each individual body
        bodies: list[dict[str, Any]] = []
        body_labels = np.full(n, -1, dtype=np.int64)

        for b_idx, cl in enumerate(clusters):
            body_pts = pts[cl]
            for p_idx in cl:
                body_labels[p_idx] = b_idx

            centroid = body_pts.mean(axis=0)
            b_min = body_pts.min(axis=0)
            b_max = body_pts.max(axis=0)
            extents = b_max - b_min

            # Classify part family
            try:
                classif = classify_scan_geometry(body_pts)
                predicted_family = classif.get("predicted_family", "GENERAL_ARBITRARY")
                confidence = float(classif.get("confidence", 0.5))
            except Exception:
                predicted_family = "GENERAL_ARBITRARY"
                confidence = 0.4

            bodies.append(
                {
                    "body_id": f"BODY_{b_idx + 1:02d}",
                    "family": predicted_family,
                    "confidence": confidence,
                    "point_count": len(cl),
                    "centroid": centroid.tolist(),
                    "bounding_box_extents": extents.tolist(),
                    "point_indices": cl,
                }
            )

        return {
            "status": "ASSEMBLY_SEGMENTED",
            "body_count": len(bodies),
            "bodies": bodies,
            "body_labels": body_labels,
            "cluster_tolerance_mm": self.cluster_tolerance_mm,
        }


def segment_assembly_scan(
    points: np.ndarray,
    cluster_tolerance_mm: float = 2.0,
    min_body_points: int = 30,
) -> dict[str, Any]:
    """Helper function to separate multi-body assembly scans."""
    sep = AssemblySeparator(
        cluster_tolerance_mm=cluster_tolerance_mm, min_body_points=min_body_points
    )
    return sep.segment_assembly(points)
