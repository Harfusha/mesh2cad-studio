"""Sharp Crease & Geometric Feature Edge Extractor for Reverse Engineering.

Extracts CAD-grade feature lines, crease edges (dihedral angle thresholding),
and boundary contours from 3D surface meshes for parametric sketch reconstruction
and high-contrast wireframe visualization in VR and CAD viewports.
"""
from __future__ import annotations

import math
from typing import Any
import numpy as np


class FeatureEdgeExtractor:
    """Extracts sharp crease edges and boundary loops from triangular meshes."""

    def __init__(self, threshold_deg: float = 35.0) -> None:
        self.threshold_deg = float(threshold_deg)
        self.threshold_cos = math.cos(math.radians(self.threshold_deg))

    def extract_features(
        self,
        vertices: np.ndarray | list[list[float]],
        faces: np.ndarray | list[list[int]],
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
            }

        # 1. Compute face normals
        v0 = verts[tris[:, 0]]
        v1 = verts[tris[:, 1]]
        v2 = verts[tris[:, 2]]
        face_normals = np.cross(v1 - v0, v2 - v0)
        norm_lens = np.linalg.norm(face_normals, axis=1, keepdims=True)
        # Avoid division by zero on degenerate faces
        valid_faces = (norm_lens.ravel() > 1e-12)
        norm_lens[~valid_faces] = 1.0
        face_normals /= norm_lens

        # 2. Build edge-to-face adjacency map
        # Each triangle has 3 directed edges: (0,1), (1,2), (2,0)
        edge_map: dict[tuple[int, int], list[int]] = {}
        for face_idx, tri in enumerate(tris):
            for k in range(3):
                i0 = int(tri[k])
                i1 = int(tri[(k + 1) % 3])
                # Canonical undirected edge key (min, max)
                edge_key = (min(i0, i1), max(i0, i1))
                edge_map.setdefault(edge_key, []).append(face_idx)

        crease_edges: list[tuple[int, int]] = []
        boundary_edges: list[tuple[int, int]] = []

        # 3. Classify edges as crease or boundary
        for (i0, i1), adjacent_faces in edge_map.items():
            if len(adjacent_faces) == 1:
                boundary_edges.append((i0, i1))
            elif len(adjacent_faces) == 2:
                f0, f1 = adjacent_faces
                if valid_faces[f0] and valid_faces[f1]:
                    dot = float(np.dot(face_normals[f0], face_normals[f1]))
                    # When dot product < cos(threshold), angle exceeds threshold -> sharp crease
                    if dot < self.threshold_cos:
                        crease_edges.append((i0, i1))

        # 4. Chain edges into continuous 3D polylines
        crease_polylines = self._chain_edges_to_polylines(verts, crease_edges)
        boundary_loops = self._chain_edges_to_polylines(verts, boundary_edges)

        return {
            "status": "FEATURES_EXTRACTED",
            "threshold_deg": self.threshold_deg,
            "total_edges": len(edge_map),
            "crease_segments_count": len(crease_edges),
            "boundary_segments_count": len(boundary_edges),
            "crease_polylines": crease_polylines,
            "boundary_loops": boundary_loops,
        }

    def _chain_edges_to_polylines(
        self,
        vertices: np.ndarray,
        edges: list[tuple[int, int]],
        max_chain_len: int = 1000,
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
                    next_nodes = [n for n in adj[curr] if (min(curr, n), max(curr, n)) not in visited_edges]
                    if not next_nodes:
                        break
                    nxt = next_nodes[0]
                    visited_edges.add((min(curr, nxt), max(curr, nxt)))
                    chain.append(nxt)
                    curr = nxt
                    if curr == start:
                        break  # closed loop

                if len(chain) >= 2:
                    poly_coords = vertices[chain].round(4).tolist()
                    polylines.append(poly_coords)

        return polylines
