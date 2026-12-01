"""Sharp Crease & Geometric Feature Edge Extractor for Reverse Engineering.

Extracts CAD-grade feature lines, crease edges (dihedral angle thresholding),
and boundary contours from 3D surface meshes for parametric sketch reconstruction
and high-contrast wireframe visualization in VR and CAD viewports.
"""

from __future__ import annotations

import math
from typing import Any
import numpy as np


def _classify_native_edge_groups(
    groups: np.ndarray, normals: np.ndarray, valid_faces: np.ndarray, threshold: float
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    boundary = groups[groups[:, 4] == 1, :2]
    pairs = groups[groups[:, 4] == 2, :4]
    pairs = pairs[valid_faces[pairs[:, 2]] & valid_faces[pairs[:, 3]]]
    first, second = pairs[:, 2], pairs[:, 3]
    dots = np.einsum("ij,ij->i", normals[first], normals[second])
    # Three unit-vector products and their sums can round differently from np.dot.
    near = np.abs(dots - threshold) <= 16 * np.finfo(np.float64).eps
    for i in np.flatnonzero(near | ~np.isfinite(dots)):
        dots[i] = np.dot(normals[first[i]], normals[second[i]])
    return list(map(tuple, pairs[dots < threshold, :2].tolist())), list(map(tuple, boundary.tolist()))


class FeatureEdgeExtractor:
    """Extracts sharp crease edges and boundary loops from triangular meshes."""

    def __init__(self, threshold_deg: float = 35.0) -> None:
        self.threshold_deg = float(threshold_deg)
        self.threshold_cos = math.cos(math.radians(self.threshold_deg))

    def extract_features(
        self,
        vertices: np.ndarray | list[list[float]],
        faces: np.ndarray | list[list[int]],
        simplify: bool = True,
        simplify_tol_mm: float = 0.05,
    ) -> dict[str, Any]:
        """Extracts continuous crease polylines and boundary loops."""
        verts = np.asarray(vertices, dtype=np.float64)
        tris = np.asarray(faces, dtype=np.int64)

        if len(verts) < 3 or len(tris) == 0:
            return {
                "status": "EMPTY",
                "crease_segments_count": 0,
                "crease_polylines": [],
                "boundary_loops": [],
                "simplified": simplify,
            }

        # 1. Compute face normals
        v0 = verts[tris[:, 0]]
        v1 = verts[tris[:, 1]]
        v2 = verts[tris[:, 2]]
        face_normals = np.cross(v1 - v0, v2 - v0)
        norm_lens = np.linalg.norm(face_normals, axis=1, keepdims=True)
        # Avoid division by zero on degenerate faces
        valid_faces = norm_lens.ravel() > 1e-12
        norm_lens[~valid_faces] = 1.0
        face_normals /= norm_lens

        # 2. Build edge-to-face adjacency map
        # Each triangle has 3 directed edges: (0,1), (1,2), (2,0)
        groups = None
        if 4096 <= len(tris) <= 250_000:
            from scan2cad_recovery.rust_geometry import feature_edge_groups_rust

            groups = feature_edge_groups_rust(tris)
        edge_map: dict[tuple[int, int], list[int]] = {}
        if groups is None:
            for face_idx, tri in enumerate(tris):
                for k in range(3):
                    i0 = int(tri[k])
                    i1 = int(tri[(k + 1) % 3])
                    edge_key = (min(i0, i1), max(i0, i1))
                    edge_map.setdefault(edge_key, []).append(face_idx)

        # 3. Classify edges as crease or boundary
        if groups is not None:
            crease_edges, boundary_edges = _classify_native_edge_groups(
                groups, face_normals, valid_faces, self.threshold_cos
            )
        else:
            crease_edges = []
            boundary_edges = []
            for edge, adjacent in edge_map.items():
                if len(adjacent) == 1:
                    boundary_edges.append(edge)
                elif len(adjacent) == 2:
                    f0, f1 = adjacent
                    if valid_faces[f0] and valid_faces[f1]:
                        if float(np.dot(face_normals[f0], face_normals[f1])) < self.threshold_cos:
                            crease_edges.append(edge)

        # 4. Chain edges into continuous 3D polylines
        crease_polylines = self._chain_edges_to_polylines(
            verts, crease_edges, simplify=simplify, simplify_tol=simplify_tol_mm
        )
        boundary_loops = self._chain_edges_to_polylines(
            verts, boundary_edges, simplify=simplify, simplify_tol=simplify_tol_mm
        )

        return {
            "status": "FEATURES_EXTRACTED",
            "threshold_deg": self.threshold_deg,
            "simplified": simplify,
            "tolerance_mm": simplify_tol_mm,
            "total_edges": len(edge_map) if groups is None else len(groups),
            "crease_segments_count": len(crease_edges),
            "boundary_segments_count": len(boundary_edges),
            "crease_polylines": crease_polylines,
            "boundary_loops": boundary_loops,
        }

    def simplify_polyline(
        self,
        pts: list[list[float]],
        tol: float = 0.05,
    ) -> list[list[float]]:
        """Ramer-Douglas-Peucker 3D polyline simplification preserving corners and curves."""
        if len(pts) <= 2:
            return pts

        arr = np.asarray(pts, dtype=np.float64)
        start = arr[0]
        end = arr[-1]
        seg = end - start
        seg_len_sq = float(np.dot(seg, seg))

        if seg_len_sq < 1e-12:
            dists = np.linalg.norm(arr[1:-1] - start, axis=1)
        else:
            v = arr[1:-1] - start
            cross = np.cross(v, seg)
            dists = np.linalg.norm(cross, axis=1) / math.sqrt(seg_len_sq)

        max_idx = int(np.argmax(dists))
        max_dist = float(dists[max_idx])

        if max_dist > tol:
            split_idx = max_idx + 1
            left = self.simplify_polyline(pts[: split_idx + 1], tol)
            right = self.simplify_polyline(pts[split_idx:], tol)
            return left[:-1] + right
        else:
            return [pts[0], pts[-1]]

    def _chain_edges_to_polylines(
        self,
        vertices: np.ndarray,
        edges: list[tuple[int, int]],
        max_chain_len: int = 1000,
        simplify: bool = True,
        simplify_tol: float = 0.05,
    ) -> list[list[list[float]]]:
        """Chains adjacent edge indices into ordered 3D polylines."""
        if not edges:
            return []

        adj: dict[int, list[int]] = {}
        for i0, i1 in edges:
            adj.setdefault(i0, []).append(i1)
            adj.setdefault(i1, []).append(i0)

        visited_edges: set[tuple[int, int]] = set()
        polylines: list[list[list[float]]] = []

        # Start chains from degree-1 endpoints if any, else arbitrary
        start_nodes = [node for node, neighbors in adj.items() if len(neighbors) == 1]
        other_nodes = [node for node in adj.keys() if len(adj[node]) > 1]
        candidate_starts = start_nodes + other_nodes

        for start in candidate_starts:
            for neighbor in adj[start]:
                edge_key = (min(start, neighbor), max(start, neighbor))
                if edge_key in visited_edges:
                    continue

                chain = [start, neighbor]
                visited_edges.add(edge_key)

                curr = neighbor
                while len(chain) < max_chain_len:
                    nxt = next(
                        (n for n in adj[curr] if (min(curr, n), max(curr, n)) not in visited_edges),
                        None,
                    )
                    if nxt is None:
                        break
                    visited_edges.add((min(curr, nxt), max(curr, nxt)))
                    chain.append(nxt)
                    curr = nxt
                    if curr == start:
                        break  # closed loop

                if len(chain) >= 2:
                    poly_coords = vertices[chain].round(4).tolist()
                    if simplify and len(poly_coords) > 2:
                        poly_coords = self.simplify_polyline(
                            poly_coords, tol=simplify_tol
                        )
                    polylines.append(poly_coords)

        return polylines
