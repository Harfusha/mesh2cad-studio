"""Surface, implicit, and mesh reconstruction backends (§4.3 A-15..17, B-11..13)."""

from __future__ import annotations

import logging
import math
import os
from typing import Any, cast
import numpy as np
import scipy.spatial
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import minimum_spanning_tree
import trimesh

from ..contracts import (
    BackendResult,
    Candidate,
    CandidateRepresentation,
    CapabilityReport,
    EvidenceKind,
    Observation,
    ReconstructionRequest,
    Region,
    ResourceEstimate,
    compute_geometry_hash,
)
from ...rust_geometry import (
    qef_dual_contouring_faces_rust,
    qef_cell_grouped_rust,
    qef_edge_cell_groups_rust,
    solve_cell_qef_batch_rust,
)
from .registry import ReconstructionBackend
from ...gpu_runtime import cuda_is_usable

logger = logging.getLogger(__name__)


def _extract_roi_points(
    request: ReconstructionRequest,
    *,
    allowed_kinds: set[EvidenceKind] | None = None,
    halo_mm: float = 5.0,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Gather measured points (and aligned normals) filtered to target_regions when narrower than full cloud (F-032)."""
    all_pts: list[np.ndarray] = []
    all_norms: list[np.ndarray] = []
    has_all_normals = True

    for obs in request.observations:
        if allowed_kinds is not None and obs.evidence_kind not in allowed_kinds:
            continue
        if len(obs.samples) == 0:
            continue
        pts = np.asarray(obs.samples, dtype=np.float64)
        norms = obs.normals
        if norms is not None and len(norms) == len(pts) and np.isfinite(norms).all():
            all_norms.append(np.asarray(norms, dtype=np.float64))
        else:
            has_all_normals = False
        all_pts.append(pts)

    if not all_pts:
        return np.zeros((0, 3), dtype=np.float64), None

    pts_cat = np.vstack(all_pts)
    norms_cat = (
        np.vstack(all_norms)
        if has_all_normals and len(all_norms) == len(all_pts)
        else None
    )

    if request.target_regions and len(request.target_regions) > 0:
        lo = np.min([r.bounds[0] for r in request.target_regions], axis=0) - halo_mm
        hi = np.max([r.bounds[1] for r in request.target_regions], axis=0) + halo_mm
        mask = (
            (pts_cat[:, 0] >= lo[0])
            & (pts_cat[:, 0] <= hi[0])
            & (pts_cat[:, 1] >= lo[1])
            & (pts_cat[:, 1] <= hi[1])
            & (pts_cat[:, 2] >= lo[2])
            & (pts_cat[:, 2] <= hi[2])
        )
        if mask.sum() >= 10:
            pts_cat = pts_cat[mask]
            if norms_cat is not None:
                norms_cat = norms_cat[mask]

    return pts_cat, norms_cat


def _estimate_local_normals(pts: np.ndarray, idxs: np.ndarray) -> np.ndarray:
    neighbors = pts[idxs]
    centered = np.asarray(
        neighbors - neighbors.mean(axis=1, keepdims=True), dtype=np.float64
    )
    covariance = np.einsum("nki,nkj->nij", centered, centered) / (idxs.shape[1] - 1)
    local_normals = np.linalg.eigh(covariance)[1][:, :, 0]
    lengths = np.linalg.norm(local_normals, axis=1)
    valid = lengths > 1e-12
    normals = np.empty_like(pts, dtype=np.float64)
    normals[valid] = local_normals[valid] / lengths[valid, None]
    normals[~valid] = [0.0, 0.0, 1.0]
    return normals


def estimate_consistent_normals(pts: np.ndarray, k: int = 12) -> np.ndarray:
    """Estimate and MST-propagate consistently oriented outward surface normals (F-042)."""
    n_pts = len(pts)
    k_eff = min(max(4, k), max(4, n_pts))
    tree = scipy.spatial.cKDTree(pts)
    _, idxs = tree.query(pts, k=k_eff)
    raw_norms = _estimate_local_normals(pts, idxs)

    # Build Riemannian affinity graph and orient via MST starting at extreme coordinate point
    rows: list[int] = []
    cols: list[int] = []
    weights: list[float] = []
    k_mst = min(6, max(2, k_eff - 1))
    for i in range(n_pts):
        for j_pos in range(1, k_mst + 1):
            j = int(idxs[i, j_pos])
            w = max(1e-6, 1.0 - abs(float(np.dot(raw_norms[i], raw_norms[j]))))
            rows.extend([i, j])
            cols.extend([j, i])
            weights.extend([w, w])

    graph = csr_matrix((weights, (rows, cols)), shape=(n_pts, n_pts))
    mst = minimum_spanning_tree(graph)
    adj: dict[int, list[int]] = {i: [] for i in range(n_pts)}
    coo = mst.tocoo()
    for u, v in zip(coo.row, coo.col):
        adj[int(u)].append(int(v))
        adj[int(v)].append(int(u))

    # Pick outermost vertex as root oriented outward along max-extent direction
    centroid = pts.mean(axis=0)
    root = int(np.argmax(np.linalg.norm(pts - centroid, axis=1)))
    if float(np.dot(raw_norms[root], pts[root] - centroid)) < 0:
        raw_norms[root] = -raw_norms[root]

    visited = {root}
    queue = [root]
    while queue:
        cur = queue.pop(0)
        for nxt in adj[cur]:
            if nxt not in visited:
                if float(np.dot(raw_norms[cur], raw_norms[nxt])) < 0:
                    raw_norms[nxt] = -raw_norms[nxt]
                visited.add(nxt)
                queue.append(nxt)

    # Orient unvisited disconnected components outward locally
    for i in range(n_pts):
        if i not in visited and float(np.dot(raw_norms[i], pts[i] - centroid)) < 0:
            raw_norms[i] = -raw_norms[i]
    return raw_norms


def _measure_surface_fit(
    pts: np.ndarray, mesh: trimesh.Trimesh
) -> tuple[float, float, float]:
    """Compute source-to-mesh RMS (mm), point spacing, and calibrated heuristic confidence."""
    if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0 or len(pts) == 0:
        return float("inf"), 1.0, 0.0
    v_tree = scipy.spatial.KDTree(np.asarray(mesh.vertices, dtype=np.float64))
    dists, _ = v_tree.query(pts)
    rms = float(np.sqrt(np.mean(dists**2)))
    p_tree = scipy.spatial.KDTree(pts)
    nn_d, _ = p_tree.query(pts, k=min(4, len(pts)))
    spacing = float(np.median(nn_d[:, -1])) if nn_d.ndim == 2 else 1.0
    spacing = max(spacing, 0.5)
    conf = float(np.clip(math.exp(-rms / (spacing * 2.5)), 0.05, 0.96))
    return rms, spacing, conf


def remesh_and_transfer_details(
    mesh: trimesh.Trimesh,
    pts: np.ndarray,
    normals: np.ndarray | None = None,
    *,
    crease_angle_deg: float = 28.0,
    detail_iterations: int = 2,
) -> tuple[trimesh.Trimesh, dict[str, Any]]:
    """Feature-aware remeshing & multi-scale normal-projected detail transfer (A-21, A-22)."""
    if mesh is None or len(mesh.vertices) < 4 or len(mesh.faces) < 2 or len(pts) < 8:
        return mesh, {"remeshed": False, "reason": "EMPTY_OR_SMALL_INPUT"}

    pts_f = np.asarray(pts, dtype=np.float64)
    p_tree = scipy.spatial.KDTree(pts_f)
    nn_d, _ = p_tree.query(pts_f, k=min(4, len(pts_f)))
    spacing = max(0.3, float(np.median(nn_d[:, -1])) if nn_d.ndim == 2 else 1.0)
    if normals is None or len(normals) != len(pts_f):
        norms_f = estimate_consistent_normals(pts_f, k=min(12, max(3, len(pts_f) - 1)))
    else:
        norms_f = np.asarray(normals, dtype=np.float64)

    work = mesh.copy()
    subdivided = False
    max_edge = (
        float(np.max(work.edges_unique_length)) if len(work.edges_unique) > 0 else 0.0
    )
    if max_edge > spacing * 2.5 and len(work.faces) < 12_000:
        try:
            v_sub, f_sub = trimesh.remesh.subdivide(  # type: ignore[no-untyped-call]
                work.vertices, work.faces
            )
            work = trimesh.Trimesh(vertices=v_sub, faces=f_sub, process=True)
            subdivided = True
        except Exception:
            pass

    verts = np.asarray(work.vertices, dtype=np.float64).copy()
    faces = np.asarray(work.faces, dtype=np.int64)
    if len(verts) == 0 or len(faces) == 0:
        return mesh, {"remeshed": False, "reason": "SUBDIVIDE_EMPTY"}

    # Identify sharp crease vertices from dihedral face-normal angles so edges stay crisp (A-21)
    crease_mask = np.zeros(len(verts), dtype=bool)
    if hasattr(work, "face_adjacency") and len(work.face_adjacency) > 0:
        ang = np.degrees(work.face_adjacency_angles)
        sharp_pairs = work.face_adjacency_edges[ang >= crease_angle_deg]
        if len(sharp_pairs) > 0:
            crease_mask[np.unique(sharp_pairs.ravel())] = True

    # Build vertex adjacency for bounded tangential smoothing + multi-scale normal projection (A-22)
    nbrs: list[set[int]] = [set() for _ in range(len(verts))]
    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        nbrs[a].update((b, c))
        nbrs[b].update((a, c))
        nbrs[c].update((a, b))

    rms_before, _, _ = _measure_surface_fit(pts_f, work)
    max_shift = min(spacing * 0.5, 0.45)

    for _ in range(max(1, detail_iterations)):
        v_norms = np.asarray(work.vertex_normals, dtype=np.float64)
        new_verts = verts.copy()
        _, idx_nn = p_tree.query(verts, k=min(4, len(pts_f)))
        if idx_nn.ndim == 1:
            idx_nn = idx_nn[:, None]
        for vi in range(len(verts)):
            if not nbrs[vi]:
                continue
            nb = np.array(list(nbrs[vi]), dtype=np.int64)
            mean_nb = verts[nb].mean(axis=0)
            lap = mean_nb - verts[vi]
            vn = (
                v_norms[vi]
                if np.linalg.norm(v_norms[vi]) > 1e-6
                else norms_f[idx_nn[vi, 0]]
            )
            # Tangential regularization on smooth vertices; zero tangent blur on creases
            tan_shift = 0.0 if crease_mask[vi] else 0.2 * (lap - np.dot(lap, vn) * vn)
            # Detail projection toward weighted local scan tangent plane
            p_loc = pts_f[idx_nn[vi]]
            n_loc = norms_f[idx_nn[vi]]
            proj_err = float(np.median(np.sum((p_loc - verts[vi]) * n_loc, axis=1)))
            proj_clamped = float(np.clip(0.45 * proj_err, -max_shift, max_shift))
            new_verts[vi] = verts[vi] + tan_shift + proj_clamped * vn
        verts = new_verts
        work = trimesh.Trimesh(vertices=verts, faces=faces, process=False)

    trimesh.repair.fix_normals(work)  # type: ignore[no-untyped-call]
    rms_after, _, _ = _measure_surface_fit(pts_f, work)
    if math.isfinite(rms_after) and rms_after <= rms_before + 0.02:
        return work, {
            "remeshed": True,
            "subdivided": subdivided,
            "crease_vertices": int(crease_mask.sum()),
            "rms_before_mm": rms_before,
            "rms_after_mm": rms_after,
        }
    return mesh, {
        "remeshed": False,
        "reason": "DETAIL_TRANSFER_REJECTED_REGRESSION",
        "rms_before_mm": rms_before,
        "rms_after_mm": rms_after,
    }


class PoissonSurfaceBackend:
    """Screened Poisson surface reconstruction with MST normal orientation and true support trimming (F-041, F-042)."""

    def probe(self) -> CapabilityReport:
        try:
            import pymeshlab  # noqa: F401

            avail = True
            reason = None
        except ImportError as exc:
            avail = False
            reason = f"PYMESHLAB_NOT_INSTALLED: {exc}"
        return CapabilityReport(
            backend_id="poisson_surface",
            available=avail,
            version="1.1.0",
            description="PyMeshLab Screened Poisson reconstruction with MST normals and support density trimming.",
            supported_representations=[CandidateRepresentation.ORGANIC_MESH],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
                EvidenceKind.MULTIVIEW_TRIANGULATED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="GPL-3.0",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return "FLAT" not in region.flags or region.point_density > 0.1

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=400.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.8,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts, normals = _extract_roi_points(
            request,
            allowed_kinds={
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
                EvidenceKind.MULTIVIEW_TRIANGULATED,
            },
        )
        if len(pts) == 0:
            return BackendResult(
                backend_id="poisson_surface",
                status="FAILED",
                failure_code="NO_POINTS_AVAILABLE",
                warnings=["No measured 3D points available for Poisson."],
            )
        if len(pts) < 15:
            return BackendResult(
                backend_id="poisson_surface",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
                warnings=["Need at least 15 points for Poisson surface generation."],
            )

        normal_source = "INPUT"
        if normals is None or len(normals) != len(pts):
            normals = estimate_consistent_normals(pts, k=12)
            normal_source = "ESTIMATED_MST"

        try:
            import pymeshlab

            ms = pymeshlab.MeshSet()
            m = pymeshlab.Mesh(vertex_matrix=pts, v_normals_matrix=normals)
            ms.add_mesh(m)
            ms.generate_surface_reconstruction_screened_poisson(
                depth=7, pointweight=4.0
            )
            p_mesh = ms.current_mesh()
            mesh = trimesh.Trimesh(
                vertices=p_mesh.vertex_matrix(),
                faces=p_mesh.face_matrix(),
                process=True,
            )
        except Exception as exc:
            # F-041: NEVER silently replace Poisson with convex hull! Fail transparently.
            return BackendResult(
                backend_id="poisson_surface",
                status="FAILED",
                failure_code="POISSON_EXECUTION_FAILED",
                warnings=[
                    f"Screened Poisson failed ({type(exc).__name__}: {exc}); no hull substitution."
                ],
            )

        if mesh is None or len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            return BackendResult(
                backend_id="poisson_surface",
                status="FAILED",
                failure_code="POISSON_EMPTY_MESH",
                warnings=["PyMeshLab Poisson generated empty mesh."],
            )

        # True vertex-support density trimming + bounding envelope constraint (B-10)
        trimmed_count = 0
        envelope_trimmed_count = 0
        p_tree = scipy.spatial.KDTree(pts)
        nn_d, _ = p_tree.query(pts, k=min(4, len(pts)))
        median_spacing = float(np.median(nn_d[:, -1])) if nn_d.ndim == 2 else 1.0
        support_thresh = max(median_spacing * 3.5, 2.0)
        vert_dists, _ = p_tree.query(mesh.vertices)
        supported_verts = vert_dists <= support_thresh
        vertex_support_fraction = float(np.mean(supported_verts))

        # Envelope constraint: block Poisson exterior ballooning outside scan hull margin
        min_env = pts.min(axis=0) - support_thresh
        max_env = pts.max(axis=0) + support_thresh
        in_envelope = np.all(
            (mesh.vertices >= min_env) & (mesh.vertices <= max_env), axis=1
        )
        keep_verts = supported_verts & in_envelope
        face_supported = keep_verts[mesh.faces].all(axis=1)
        if face_supported.sum() > 4 and not face_supported.all():
            trimmed_count = int((~supported_verts[mesh.faces].all(axis=1)).sum())
            envelope_trimmed_count = int((~in_envelope[mesh.faces].all(axis=1)).sum())
            mesh.update_faces(face_supported)
            mesh.remove_unreferenced_vertices()

        detail_stats: dict[str, Any] = {}
        if request.profile.value in (
            "MAX_QUALITY",
            "BALANCED",
        ) or request.parameters.get("detail_transfer"):
            mesh, detail_stats = remesh_and_transfer_details(
                mesh, pts, normals=normals, detail_iterations=1
            )

        rms_mm, _, conf = _measure_surface_fit(pts, mesh)
        geom_hash = compute_geometry_hash(mesh)
        is_closed = bool(mesh.is_watertight and abs(float(mesh.volume)) > 1e-6)

        cand = Candidate(
            id=f"poisson_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.ORGANIC_MESH,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=mesh,
            is_solid=is_closed,
            open_boundary_count=len(mesh.outline().entities)
            if hasattr(mesh, "outline")
            else 0,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "vertex_count": float(len(mesh.vertices)),
                "face_count": float(len(mesh.faces)),
                "source_fit_rms_mm": rms_mm,
            },
        )

        return BackendResult(
            backend_id="poisson_surface",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "algorithm": "ENVELOPE_CONSTRAINED_SCREENED_POISSON",
                "trimmed_faces": trimmed_count,
                "envelope_trimmed_faces": envelope_trimmed_count,
                "detail_transfer": detail_stats,
                "source_fit_rms_mm": rms_mm,
                "support_threshold_mm": support_thresh,
                "normal_source": normal_source,
                "vertex_support_fraction": vertex_support_fraction,
            },
        )


class LocalPatchSurfaceBackend:
    """Weighted local MLS surface projection and hole-preserving Delaunay patching (F-040)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="local_patch_mls",
            available=True,
            version="1.1.0",
            description="Local Moving Least Squares (MLS) smoothing and edge-bounded triangulation baseline.",
            supported_representations=[CandidateRepresentation.ORGANIC_MESH],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
                EvidenceKind.MULTIVIEW_TRIANGULATED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return (
            "FLAT" in region.flags
            or "OPEN_SHELL" in region.flags
            or "THIN_WALL" in region.flags
        )

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=256.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.3,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts, _ = _extract_roi_points(request)
        if len(pts) < 4:
            return BackendResult(
                backend_id="local_patch_mls",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        # Weighted local MLS projection along local neighborhood tangent planes (F-040)
        tree = scipy.spatial.KDTree(pts)
        k_mls = min(12, len(pts))
        dists, idxs = tree.query(pts, k=k_mls)
        h_scale = max(float(np.median(dists[:, -1])) * 1.5, 1e-3)

        projected_pts = np.empty_like(pts)
        for i in range(len(pts)):
            nbrs = pts[idxs[i]]
            d_i = dists[i]
            w = np.exp(-((d_i / h_scale) ** 2))
            w_sum = max(float(np.sum(w)), 1e-9)
            w_mean = (nbrs * w[:, None]).sum(axis=0) / w_sum
            centered_n = nbrs - w_mean
            cov = (centered_n * w[:, None]).T @ centered_n / w_sum
            _, eigvecs = np.linalg.eigh(cov)
            normal_i = eigvecs[:, 0]
            offset = float(np.dot(pts[i] - w_mean, normal_i))
            projected_pts[i] = pts[i] - 0.5 * offset * normal_i

        # Global tangent plane using thin SVD (full_matrices=False avoids O(N^2) RAM!)
        centroid = np.mean(projected_pts, axis=0)
        _, s, vh = np.linalg.svd(projected_pts - centroid, full_matrices=False)
        tangent_u = vh[0, :]
        tangent_v = vh[1, :]

        pts_2d = np.column_stack(
            [
                np.dot(projected_pts - centroid, tangent_u),
                np.dot(projected_pts - centroid, tangent_v),
            ]
        )

        delaunay = scipy.spatial.Delaunay(pts_2d)
        faces = delaunay.simplices

        a = pts_2d[faces[:, 0]]
        b = pts_2d[faces[:, 1]]
        c = pts_2d[faces[:, 2]]
        max_edge_2d = np.maximum(
            np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)),
            np.linalg.norm(a - c, axis=1),
        )
        # 3D edge filter protects against bridging separated parallel sheets!
        a3 = projected_pts[faces[:, 0]]
        b3 = projected_pts[faces[:, 1]]
        c3 = projected_pts[faces[:, 2]]
        max_edge_3d = np.maximum(
            np.maximum(
                np.linalg.norm(b3 - a3, axis=1), np.linalg.norm(c3 - b3, axis=1)
            ),
            np.linalg.norm(a3 - c3, axis=1),
        )
        nn2, _ = tree.query(pts, k=min(4, len(pts)))
        edge_limit = max(
            float(np.median(nn2[:, -1])) * 2.5,
            float(np.percentile(max_edge_2d, 75)) * 1.6,
        )
        valid_faces = faces[(max_edge_2d <= edge_limit) & (max_edge_3d <= edge_limit)]
        if len(valid_faces) == 0:
            return BackendResult(
                backend_id="local_patch_mls",
                status="FAILED",
                failure_code="NO_VALID_TRIANGLES",
            )

        mesh = trimesh.Trimesh(vertices=projected_pts, faces=valid_faces, process=True)
        rms_mm, _, conf = _measure_surface_fit(pts, mesh)
        geom_hash = compute_geometry_hash(mesh)

        cand = Candidate(
            id=f"patch_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.ORGANIC_MESH,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=mesh,
            is_solid=False,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "vertex_count": float(len(mesh.vertices)),
                "face_count": float(len(mesh.faces)),
                "source_fit_rms_mm": rms_mm,
            },
        )

        return BackendResult(
            backend_id="local_patch_mls",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "algorithm": "LOCAL_MLS_PLANE_DELAUNAY",
                "plane_residual_rms": float(s[2] / math.sqrt(len(pts))),
                "source_fit_rms_mm": rms_mm,
            },
        )


def _vtk_marching_cubes(
    field: np.ndarray, origin: np.ndarray, spacing: np.ndarray, level: float = 0.0
) -> trimesh.Trimesh:
    """Extract triangle mesh from 3D scalar volume using VTK FlyingEdges3D / MarchingCubes."""
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy

    nx, ny, nz = field.shape
    img = vtk.vtkImageData()
    img.SetDimensions(nx, ny, nz)
    img.SetOrigin(float(origin[0]), float(origin[1]), float(origin[2]))
    img.SetSpacing(float(spacing[0]), float(spacing[1]), float(spacing[2]))

    # VTK expects FORTRAN-order linear layout (x fastest, z slowest)
    vtk_arr = numpy_to_vtk(
        np.ascontiguousarray(field.ravel(order="F"), dtype=np.float32), deep=True
    )
    img.GetPointData().SetScalars(vtk_arr)

    mc = vtk.vtkFlyingEdges3D()
    mc.SetInputData(img)
    mc.SetValue(0, float(level))
    mc.ComputeNormalsOn()
    mc.Update()

    poly = mc.GetOutput()
    if poly.GetNumberOfPoints() == 0 or poly.GetNumberOfCells() == 0:
        raise RuntimeError("VTK_EMPTY_ISOSURFACE")

    verts = vtk_to_numpy(poly.GetPoints().GetData()).astype(np.float64)
    polys = vtk_to_numpy(poly.GetPolys().GetData())
    # Polys stored as [3, i0, i1, i2, 3, j0, j1, j2, ...]
    faces = polys.reshape(-1, 4)[:, 1:4].astype(np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=True)


class RbfDensitySurfaceBackend:
    """Gaussian RBF density isosurface baseline (non-neural analytic field, distinct from NKSR)."""

    def probe(self) -> CapabilityReport:
        avail = True
        reason = None
        cuda_avail = False
        try:
            import vtk  # noqa: F401
        except ImportError as exc:
            avail = False
            reason = f"VTK_NOT_INSTALLED: {exc}"
        try:
            import torch

            cuda_avail = bool(cuda_is_usable(torch))
        except ImportError:
            pass
        return CapabilityReport(
            backend_id="rbf_density_baseline",
            available=avail,
            version="1.1.0",
            description="Gaussian RBF kernel potential field with VTK isosurface extraction (analytic baseline, not NKSR).",
            supported_representations=[
                CandidateRepresentation.IMPLICIT_SURFACE,
                CandidateRepresentation.ORGANIC_MESH,
            ],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
            ],
            requires_gpu=False,
            cuda_available=cuda_avail,
            license_type="MIT",
            baseline_proxy=True,
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return region.noise_level > 0.05 or "HIGH_CURVATURE" in region.flags

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        cuda_ok = False
        try:
            import torch

            cuda_ok = bool(
                cuda_is_usable(torch) and request.vram_budget_mb >= 600.0
            )
        except ImportError:
            pass
        return ResourceEstimate(
            estimated_ram_mb=512.0,
            estimated_vram_mb=600.0 if cuda_ok else 0.0,
            estimated_duration_s=0.6 if cuda_ok else 1.2,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts_np, _ = _extract_roi_points(request)
        if len(pts_np) < 10:
            return BackendResult(
                backend_id="rbf_density_baseline",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        pts_world = np.asarray(pts_np, dtype=np.float64)
        if len(pts_world) > 2000:
            idx = np.linspace(0, len(pts_world) - 1, 2000, dtype=np.int64)
            pts_world = pts_world[idx]

        origin = pts_world.mean(axis=0)
        pts_local = (pts_world - origin).astype(np.float32)

        min_b = pts_local.min(axis=0) - 2.0
        max_b = pts_local.max(axis=0) + 2.0
        res = 32
        xs = np.linspace(min_b[0], max_b[0], res, dtype=np.float32)
        ys = np.linspace(min_b[1], max_b[1], res, dtype=np.float32)
        zs = np.linspace(min_b[2], max_b[2], res, dtype=np.float32)
        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        grid_pts = np.vstack([gx.ravel(), gy.ravel(), gz.ravel()]).T

        sigma = max(float(np.linalg.norm(max_b - min_b)) * 0.06, 2.0)
        device_used = "cpu"
        try:
            import torch

            use_cuda = cuda_is_usable(torch) and request.vram_budget_mb >= 600.0
            device = torch.device("cuda" if use_cuda else "cpu")
            device_used = device.type
            pts_t = torch.tensor(pts_local, dtype=torch.float32, device=device)
            grid_t = torch.tensor(grid_pts, dtype=torch.float32, device=device)
            potentials = []
            with torch.no_grad():
                for c in range(0, len(grid_t), 4096):
                    chunk = grid_t[c : c + 4096]
                    sq_dist = ((chunk.unsqueeze(1) - pts_t.unsqueeze(0)) ** 2).sum(
                        dim=-1
                    )
                    potentials.append(
                        torch.exp(-sq_dist / (2.0 * sigma * sigma))
                        .sum(dim=-1)
                        .cpu()
                        .numpy()
                    )
            phi = np.concatenate(potentials).reshape(res, res, res)
        except ImportError:
            # Pure SciPy/NumPy CPU path when torch is omitted (F-021)
            dist_sq = scipy.spatial.distance.cdist(
                grid_pts, pts_local, metric="sqeuclidean"
            )
            phi = (
                np.exp(-dist_sq / (2.0 * sigma * sigma))
                .sum(axis=1)
                .reshape(res, res, res)
            )

        isovalue = float(np.percentile(phi, 75))
        sdf_field = phi - isovalue
        spacing = np.array(
            [xs[1] - xs[0], ys[1] - ys[0], zs[1] - zs[0]], dtype=np.float64
        )

        try:
            mesh = _vtk_marching_cubes(
                sdf_field, origin=min_b, spacing=spacing, level=0.0
            )
        except Exception as exc:
            return BackendResult(
                backend_id="rbf_density_baseline",
                status="FAILED",
                failure_code="RBF_ISOSURFACE_FAILED",
                warnings=[f"RBF isosurface extraction failed: {exc}"],
            )

        mesh.vertices = np.asarray(mesh.vertices, dtype=np.float64) + origin
        rms_mm, _, conf = _measure_surface_fit(pts_world, mesh)
        geom_hash = compute_geometry_hash(mesh)
        cand = Candidate(
            id=f"rbf_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.IMPLICIT_SURFACE,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=mesh,
            is_solid=bool(mesh.is_watertight and abs(float(mesh.volume)) > 1e-6),
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "vertex_count": float(len(mesh.vertices)),
                "face_count": float(len(mesh.faces)),
                "source_fit_rms_mm": rms_mm,
            },
        )
        return BackendResult(
            backend_id="rbf_density_baseline",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "algorithm": "RBF_GAUSSIAN_BASELINE",
                "device": device_used,
                "source_fit_rms_mm": rms_mm,
            },
        )


class NeuralKernelSurfaceBackend:
    """Upstream NVIDIA Neural Kernel Surface Reconstruction (NKSR) adapter (F-013)."""

    def probe(self) -> CapabilityReport:
        cuda_avail = False
        reason: str | None = None
        avail = False
        try:
            import torch

            cuda_avail = bool(cuda_is_usable(torch))
            try:
                import nksr  # type: ignore[import-not-found] # noqa: F401

                if cuda_avail:
                    avail = True
                else:
                    reason = "NKSR_REQUIRES_CUDA_DEVICE"
            except ImportError:
                reason = "NKSR_UPSTREAM_PACKAGE_NOT_INSTALLED"
        except ImportError as exc:
            reason = f"TORCH_NOT_INSTALLED: {exc}"

        return CapabilityReport(
            backend_id="neural_kernel_surface",
            available=avail,
            version="0.0.0" if not avail else "1.0.0",
            description="Official NVIDIA Neural Kernel Surface Reconstruction (NKSR) with pre-trained neural weights.",
            supported_representations=[
                CandidateRepresentation.IMPLICIT_SURFACE,
                CandidateRepresentation.ORGANIC_MESH,
            ],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
            ],
            requires_gpu=True,
            cuda_available=cuda_avail,
            license_type="NVIDIA-Source-Code",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return self.probe().available and (
            region.noise_level > 0.05 or "HIGH_CURVATURE" in region.flags
        )

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=1024.0,
            estimated_vram_mb=2400.0,
            estimated_duration_s=1.0,
            gpu_required=True,
            cpu_fallback_available=False,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        cap = self.probe()
        if not cap.available:
            return BackendResult(
                backend_id="neural_kernel_surface",
                status="UNAVAILABLE",
                failure_code=cap.reason_unavailable or "NKSR_UNAVAILABLE",
                warnings=[
                    f"Real NKSR backend unavailable: {cap.reason_unavailable}. Use rbf_density_baseline or poisson_surface."
                ],
            )
        if request.vram_budget_mb < 2400.0:
            return BackendResult(
                backend_id="neural_kernel_surface",
                status="FAILED",
                failure_code="VRAM_BUDGET_EXCEEDED",
                warnings=["NKSR requires CUDA VRAM >= 2400 MB."],
            )
        # Execute real NKSR when upstream package is installed
        import torch
        import nksr

        pts_np, norms_np = _extract_roi_points(request)
        if len(pts_np) < 15:
            return BackendResult(
                backend_id="neural_kernel_surface",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )
        if norms_np is None or len(norms_np) != len(pts_np):
            norms_np = estimate_consistent_normals(pts_np, k=12)
        device = torch.device("cuda")
        torch.cuda.reset_peak_memory_stats(device)
        reconstructor = nksr.Reconstructor(device)
        xyz_t = torch.tensor(pts_np, dtype=torch.float32, device=device)
        norm_t = torch.tensor(norms_np, dtype=torch.float32, device=device)
        field = reconstructor.reconstruct(xyz_t, norm_t)
        v_t, f_t = field.extract_dual_mesh()
        mesh = trimesh.Trimesh(
            vertices=v_t.cpu().numpy(), faces=f_t.cpu().numpy(), process=True
        )
        peak_vram = float(torch.cuda.max_memory_allocated(device) / (1024 * 1024))
        rms_mm, _, conf = _measure_surface_fit(pts_np, mesh)
        geom_hash = compute_geometry_hash(mesh)
        cand = Candidate(
            id=f"nksr_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.IMPLICIT_SURFACE,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=mesh,
            is_solid=bool(mesh.is_watertight and abs(float(mesh.volume)) > 1e-6),
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "vertex_count": float(len(mesh.vertices)),
                "face_count": float(len(mesh.faces)),
                "source_fit_rms_mm": rms_mm,
            },
        )
        return BackendResult(
            backend_id="neural_kernel_surface",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            peak_vram_mb=peak_vram,
            diagnostic_details={
                "algorithm": "NVIDIA_NKSR",
                "device": "cuda",
                "source_fit_rms_mm": rms_mm,
            },
        )


def _solve_cell_qef(
    p_cross: np.ndarray, n_cross: np.ndarray, c_min: np.ndarray, c_max: np.ndarray
) -> np.ndarray:
    """Solve Ju-style truncated-SVD Quadratic Error Function inside cell bounds (F-014)."""
    mass_point = p_cross.mean(axis=0)
    if len(p_cross) == 1:
        return np.asarray(np.clip(mass_point, c_min, c_max), dtype=np.float64)

    A = n_cross
    b = np.sum((p_cross - mass_point) * n_cross, axis=1)
    u, s, vt = np.linalg.svd(A, full_matrices=False)
    s_max = float(s[0]) if len(s) > 0 else 0.0
    inv_s = np.where(s > max(0.1 * s_max, 1e-4), 1.0 / np.maximum(s, 1e-8), 0.0)
    delta = (vt.T * inv_s) @ (u.T @ b)
    vertex = mass_point + delta

    # Clamp strictly inside cell to avoid inverted quads
    if np.any(vertex < c_min) or np.any(vertex > c_max):
        # Soft Tikhonov pull toward mass_point
        ata = A.T @ A + 0.05 * np.eye(3)
        atb = A.T @ b
        try:
            delta_reg = np.linalg.solve(ata, atb)
            vertex = mass_point + delta_reg
        except np.linalg.LinAlgError:
            vertex = mass_point
        vertex = np.clip(vertex, c_min, c_max)
    return np.asarray(vertex, dtype=np.float64)


def _qef_grid_resolution(resolution: int) -> int:
    return max(12, min(48, int(resolution)))


def run_qef_dual_contouring(
    pts: np.ndarray,
    normals: np.ndarray | None = None,
    resolution: int = 32,
) -> trimesh.Trimesh:
    """True Hermite QEF Dual Contouring preserving sharp edges and concavities (F-014, B-13)."""
    if normals is None or len(normals) != len(pts):
        normals = estimate_consistent_normals(pts, k=12)

    pts_f = np.asarray(pts, dtype=np.float64)
    norms_f = np.asarray(normals, dtype=np.float64)
    min_b = pts_f.min(axis=0)
    max_b = pts_f.max(axis=0)
    ext = np.maximum(max_b - min_b, 1e-3)
    res = _qef_grid_resolution(resolution)
    pad = np.maximum(ext * 0.12, 0.25)
    g_min = min_b - pad
    g_max = max_b + pad
    cell_size = (g_max - g_min) / float(res - 1)

    xs = np.linspace(g_min[0], g_max[0], res)
    ys = np.linspace(g_min[1], g_max[1], res)
    zs = np.linspace(g_min[2], g_max[2], res)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    grid_pts = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])

    # Smooth IDW Hoppe oriented tangent projection SDF prevents diagonal saddle artifacts at concave ridges
    tree = scipy.spatial.KDTree(pts_f)
    k_sdf = min(6, len(pts_f))
    grid_workers = 1
    if len(pts_f) >= 3000 and res >= 24:
        grid_workers = min(os.cpu_count() or 1, 4 if res >= 32 else 2)
    d_knn, idx_knn = tree.query(grid_pts, k=k_sdf, workers=grid_workers)
    if k_sdf == 1:
        d_knn = d_knn[:, None]
        idx_knn = idx_knn[:, None]

    p_k = pts_f[idx_knn]
    n_k = norms_f[idx_knn]
    plane_d = np.sum((grid_pts[:, None, :] - p_k) * n_k, axis=2)
    weights = 1.0 / np.maximum(d_knn**2, 1e-8)
    sdf_flat = np.sum(weights * plane_d, axis=1) / np.sum(weights, axis=1)

    # Outer bounding envelope ensures distant exterior vertices stay strictly positive even on thin plates
    outside_env = np.any(
        (grid_pts < min_b - cell_size * 0.5) | (grid_pts > max_b + cell_size * 0.5),
        axis=1,
    )
    sdf_flat = np.where(outside_env & (sdf_flat < 0.0), d_knn[:, 0], sdf_flat)
    sdf = sdf_flat.reshape(res, res, res)

    inside = sdf < 0.0

    # Collect Hermite crossings for every sign-changing edge along X, Y, Z
    # Cell (ix, iy, iz) spans corners [ix..ix+1, iy..iy+1, iz..iz+1] for ix in 0..res-2
    cell_crossings: dict[tuple[int, int, int], list[tuple[np.ndarray, np.ndarray]]] = {}

    def _add_crossing(
        cell_xyz: tuple[int, int, int], p_e: np.ndarray, n_e: np.ndarray
    ) -> None:
        if (
            0 <= cell_xyz[0] < res - 1
            and 0 <= cell_xyz[1] < res - 1
            and 0 <= cell_xyz[2] < res - 1
        ):
            cell_crossings.setdefault(cell_xyz, []).append((p_e, n_e))

    # Sign-changing edges per axis -> accumulate onto 4 adjacent cells
    edge_coordinates: list[np.ndarray] = []
    edge_axis_ids: list[np.ndarray] = []
    edge_points: list[np.ndarray] = []
    edge_normals: list[np.ndarray] = []

    for axis in range(3):
        sl_u = [slice(None), slice(None), slice(None)]
        sl_v = [slice(None), slice(None), slice(None)]
        sl_u[axis] = slice(0, res - 1)
        sl_v[axis] = slice(1, res)
        diff_mask = inside[tuple(sl_u)] != inside[tuple(sl_v)]
        coords = np.argwhere(diff_mask)
        if len(coords) == 0:
            continue

        # Vectorized Hermite edge intersection & normal lookup
        c_u = coords
        c_v = coords.copy()
        c_v[:, axis] += 1
        s_u = sdf[c_u[:, 0], c_u[:, 1], c_u[:, 2]]
        s_v = sdf[c_v[:, 0], c_v[:, 1], c_v[:, 2]]
        alpha = np.abs(s_u) / np.maximum(np.abs(s_u) + np.abs(s_v), 1e-12)
        p_u = g_min + c_u * cell_size
        p_v = g_min + c_v * cell_size
        p_edges = p_u + alpha[:, None] * (p_v - p_u)
        _, nn_idx = tree.query(p_edges)
        n_edges = norms_f[nn_idx]
        edge_coordinates.append(coords)
        edge_axis_ids.append(np.full(len(coords), axis, dtype=np.int32))
        edge_points.append(p_edges)
        edge_normals.append(n_edges)

    if not edge_coordinates:
        raise RuntimeError("DUAL_CONTOURING_NO_SIGN_CHANGES")

    all_edge_coordinates = np.ascontiguousarray(
        np.concatenate(edge_coordinates), dtype=np.int32
    )
    all_edge_axes = np.concatenate(edge_axis_ids)
    all_edge_points = np.concatenate(edge_points)
    all_edge_normals = np.concatenate(edge_normals)
    grouped_edges = qef_edge_cell_groups_rust(
        all_edge_coordinates, all_edge_axes, res
    )
    qef_margin = 0.02 * cell_size
    grouped_cell_keys: np.ndarray | None = None
    grouped_vertices: np.ndarray | None = None
    cell_items: list[
        tuple[tuple[int, int, int], tuple[np.ndarray, np.ndarray]]
    ] = []
    cell_vert_idx: dict[tuple[int, int, int], int] | None = None
    verts: np.ndarray | list[np.ndarray]
    width = res - 1
    if grouped_edges is None:
        # Use the Python backend when the native kernel is unavailable.
        for edge_id, (axis, coord) in enumerate(zip(all_edge_axes, all_edge_coordinates)):
            ix, iy, iz = map(int, coord)
            other_axes = [a for a in (0, 1, 2) if a != axis]
            for d1 in (0, -1):
                for d2 in (0, -1):
                    cell = [ix, iy, iz]
                    cell[other_axes[0]] += d1
                    cell[other_axes[1]] += d2
                    _add_crossing(
                        (cell[0], cell[1], cell[2]),
                        all_edge_points[edge_id],
                        all_edge_normals[edge_id],
                    )
        cell_items = [
            (
                cell_xyz,
                (
                    np.asarray([item[0] for item in items], dtype=np.float64),
                    np.asarray([item[1] for item in items], dtype=np.float64),
                ),
            )
            for cell_xyz, items in cell_crossings.items()
        ]
    else:
        cell_keys, offsets, edge_ids = grouped_edges
        grouped_cell_keys = cell_keys
        grouped_vertices = qef_cell_grouped_rust(
            all_edge_points,
            all_edge_normals,
            cell_keys,
            offsets,
            edge_ids,
            g_min,
            cell_size,
            qef_margin,
            res,
        )
        if grouped_vertices is None:
            for group_id, key in enumerate(cell_keys):
                x, remainder = divmod(int(key), width * width)
                y, z = divmod(remainder, width)
                selected = edge_ids[offsets[group_id] : offsets[group_id + 1]]
                cell_items.append(
                    ((x, y, z), (all_edge_points[selected], all_edge_normals[selected]))
                )
    cell_vertex_ids = np.full((res - 1) ** 3, -1, dtype=np.int32)
    if grouped_vertices is not None:
        assert grouped_cell_keys is not None
        cell_vertex_ids[grouped_cell_keys] = np.arange(len(grouped_cell_keys), dtype=np.int32)
        verts = grouped_vertices
    else:
        if not cell_items:
            raise RuntimeError("DUAL_CONTOURING_NO_SIGN_CHANGES")
        cell_vert_idx = {}
        verts = []
        qef_cells = []
        cell_coordinates = []
        for cell_xyz, (p_arr, n_arr) in cell_items:
            c_min = g_min + np.array(cell_xyz, dtype=np.float64) * cell_size + qef_margin
            c_max = c_min + cell_size - 2.0 * qef_margin
            qef_cells.append((p_arr, n_arr, c_min, c_max))
            cell_coordinates.append(cell_xyz)
        rust_vertices = solve_cell_qef_batch_rust(qef_cells) if qef_cells else None
        for index, cell_xyz in enumerate(cell_coordinates):
            if rust_vertices is None:
                v_pos = _solve_cell_qef(*qef_cells[index])
            else:
                v_pos = rust_vertices[index]
            cell_vert_idx[cell_xyz] = len(verts)
            verts.append(v_pos)
        for (x, y, z), vertex_id in cell_vert_idx.items():
            cell_vertex_ids[(x * width + y) * width + z] = vertex_id
    edge_signs = inside[
        all_edge_coordinates[:, 0],
        all_edge_coordinates[:, 1],
        all_edge_coordinates[:, 2],
    ]
    faces = qef_dual_contouring_faces_rust(
        all_edge_coordinates,
        all_edge_axes,
        edge_signs,
        cell_vertex_ids,
        res,
    )
    if faces is None:
        if cell_vert_idx is None:
            assert grouped_cell_keys is not None
            cell_vert_idx = {}
            for index, key in enumerate(grouped_cell_keys):
                x, remainder = divmod(int(key), width * width)
                y, z = divmod(remainder, width)
                cell_vert_idx[(x, y, z)] = index
        edges_to_quad = [
            (
                int(axis),
                tuple(map(int, coord)),
                bool(edge_signs[edge_id]),
            )
            for edge_id, (axis, coord) in enumerate(
                zip(all_edge_axes, all_edge_coordinates)
            )
        ]
        python_faces: list[tuple[int, int, int]] = []
    else:
        edges_to_quad = []

    # Use the Python backend when the native kernel is unavailable.
    for axis, (ix, iy, iz), u_neg in edges_to_quad:
        assert cell_vert_idx is not None
        if axis == 0:
            if iy == 0 or iz == 0:
                continue
            q = [
                cell_vert_idx.get((ix, iy - 1, iz - 1)),
                cell_vert_idx.get((ix, iy, iz - 1)),
                cell_vert_idx.get((ix, iy, iz)),
                cell_vert_idx.get((ix, iy - 1, iz)),
            ]
        elif axis == 1:
            if ix == 0 or iz == 0:
                continue
            q = [
                cell_vert_idx.get((ix - 1, iy, iz - 1)),
                cell_vert_idx.get((ix - 1, iy, iz)),
                cell_vert_idx.get((ix, iy, iz)),
                cell_vert_idx.get((ix, iy, iz - 1)),
            ]
        else:
            if ix == 0 or iy == 0:
                continue
            q = [
                cell_vert_idx.get((ix - 1, iy - 1, iz)),
                cell_vert_idx.get((ix, iy - 1, iz)),
                cell_vert_idx.get((ix, iy, iz)),
                cell_vert_idx.get((ix - 1, iy, iz)),
            ]

        if any(idx is None for idx in q):
            continue
        i0, i1, i2, i3 = (int(idx) for idx in q if idx is not None)
        if u_neg:
            python_faces.append((i0, i1, i2))
            python_faces.append((i0, i2, i3))
        else:
            python_faces.append((i0, i2, i1))
            python_faces.append((i0, i3, i2))

    if faces is None:
        faces = np.asarray(python_faces, dtype=np.int32)

    if len(faces) == 0:
        raise RuntimeError("DUAL_CONTOURING_EMPTY_FACES")

    mesh = trimesh.Trimesh(
        vertices=np.array(verts), faces=np.array(faces), process=True
    )
    trimesh.repair.fix_normals(mesh)  # type: ignore[no-untyped-call]
    return mesh


class DualContouringSurfaceBackend:
    """Hermite QEF Dual Contouring surface reconstruction preserving sharp features & concavities (F-014, B-13)."""

    def probe(self) -> CapabilityReport:
        return CapabilityReport(
            backend_id="dual_contouring",
            available=True,
            version="2.0.0",
            description="Hermite QEF Dual Contouring solver with SVD sharp-edge minimization on oriented SDF grid.",
            supported_representations=[
                CandidateRepresentation.ORGANIC_MESH,
                CandidateRepresentation.BREP_SOLID,
            ],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
                EvidenceKind.MULTIVIEW_TRIANGULATED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="MIT",
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        return "HIGH_CURVATURE" in region.flags or "FLAT" in region.flags

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=320.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.6,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        pts, normals = _extract_roi_points(request)
        if len(pts) == 0:
            return BackendResult(
                backend_id="dual_contouring", status="FAILED", failure_code="NO_POINTS"
            )
        if len(pts) < 8:
            return BackendResult(
                backend_id="dual_contouring",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        requested_res = int(request.parameters.get("grid_resolution", 28))
        res = _qef_grid_resolution(requested_res)
        try:
            mesh = run_qef_dual_contouring(pts, normals=normals, resolution=res)
        except Exception as exc:
            return BackendResult(
                backend_id="dual_contouring",
                status="FAILED",
                failure_code="DUAL_CONTOURING_FAILED",
                warnings=[str(exc)],
            )

        detail_stats: dict[str, Any] = {}
        if (
            request.parameters.get("local_refinement")
            or request.profile.value == "MAX_QUALITY"
        ):
            mesh, detail_stats = remesh_and_transfer_details(
                mesh, pts, normals=normals, detail_iterations=2
            )

        rms_mm, _, conf = _measure_surface_fit(pts, mesh)
        geom_hash = compute_geometry_hash(mesh)
        is_closed = bool(mesh.is_watertight and abs(float(mesh.volume)) > 1e-6)
        rep = CandidateRepresentation.ORGANIC_MESH

        cand = Candidate(
            id=f"dc_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=rep,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=mesh,
            is_solid=is_closed,
            open_boundary_count=len(mesh.outline().entities)
            if hasattr(mesh, "outline")
            else 0,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "vertex_count": float(len(mesh.vertices)),
                "face_count": float(len(mesh.faces)),
                "volume_mm3": float(abs(mesh.volume)) if is_closed else 0.0,
                "source_fit_rms_mm": rms_mm,
            },
        )

        return BackendResult(
            backend_id="dual_contouring",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "algorithm": "QEF_DUAL_CONTOURING",
                "grid_resolution": res,
                "grid_resolution_requested": requested_res,
                "detail_transfer": detail_stats,
                "source_fit_rms_mm": rms_mm,
                "is_watertight": is_closed,
            },
        )


class HybridCadMeshBridgeBackend:
    """Real hybrid CAD + organic mesh partitioning with measured seam continuity (F-015, B-16)."""

    def probe(self) -> CapabilityReport:
        avail = True
        reason = None
        try:
            import cadquery  # noqa: F401
        except ImportError as exc:
            avail = False
            reason = f"CADQUERY_NOT_INSTALLED: {exc}"
        return CapabilityReport(
            backend_id="hybrid_cad_mesh_bridge",
            available=avail,
            version="1.1.0",
            description="Region-aware planar CAD + curved organic mesh composition with measured G0/G1 boundary seam metrics.",
            supported_representations=[CandidateRepresentation.HYBRID_CAD_MESH],
            supported_evidence_kinds=[
                EvidenceKind.RAW_MEASURED,
                EvidenceKind.REGISTERED_MEASURED,
            ],
            requires_gpu=False,
            cuda_available=False,
            license_type="LGPL-2.1",
            reason_unavailable=reason,
        )

    def applicable(self, request: ReconstructionRequest, region: Region) -> bool:
        all_flags = set().union(*(r.flags for r in request.target_regions))
        return "FLAT" in all_flags and "HIGH_CURVATURE" in all_flags

    def estimate(self, request: ReconstructionRequest) -> ResourceEstimate:
        return ResourceEstimate(
            estimated_ram_mb=450.0,
            estimated_vram_mb=0.0,
            estimated_duration_s=0.9,
            gpu_required=False,
            cpu_fallback_available=True,
        )

    def execute(self, request: ReconstructionRequest) -> BackendResult:
        try:
            import cadquery as cq
        except ImportError as exc:
            return BackendResult(
                backend_id="hybrid_cad_mesh_bridge",
                status="UNAVAILABLE",
                failure_code=f"CADQUERY_MISSING: {exc}",
            )

        pts, normals = _extract_roi_points(request)
        if len(pts) < 12:
            return BackendResult(
                backend_id="hybrid_cad_mesh_bridge",
                status="FAILED",
                failure_code="INSUFFICIENT_POINTS",
            )

        # Partition points into planar (CAD) vs curved/organic subset via local planarity eigenvalue ratio
        tree = scipy.spatial.KDTree(pts)
        k = min(15, len(pts))
        _, idxs = tree.query(pts, k=k)
        is_planar = np.zeros(len(pts), dtype=bool)
        for i in range(len(pts)):
            nbrs = pts[idxs[i]]
            cov = np.cov((nbrs - nbrs.mean(axis=0)).T)
            eig = np.sort(np.linalg.eigvalsh(cov))
            planarity = 2.0 * (eig[1] - eig[0]) / (eig.sum() + 1e-9)
            is_planar[i] = planarity > 0.45

        cad_pts = pts[is_planar] if is_planar.any() else pts[: len(pts) // 2]
        org_pts = (
            pts[~is_planar]
            if (~is_planar).any()
            else np.zeros((0, 3), dtype=np.float64)
        )

        # 1. Fit real CAD slab to observed planar points
        cad_min = cad_pts.min(axis=0)
        cad_max = cad_pts.max(axis=0)
        cad_ext = np.maximum(cad_max - cad_min, 1.0)
        cad_ctr = (cad_min + cad_max) / 2.0
        cad_solid = cast(
            cq.Shape,
            cq.Workplane("XY")
            .box(float(cad_ext[0]), float(cad_ext[1]), float(cad_ext[2]))
            .translate((float(cad_ctr[0]), float(cad_ctr[1]), float(cad_ctr[2])))
            .val(),
        )
        cad_verts_raw, cad_tris_raw = cad_solid.tessellate(0.5)
        cad_mesh = trimesh.Trimesh(
            vertices=np.array(
                [(v.x, v.y, v.z) for v in cad_verts_raw], dtype=np.float64
            ),
            faces=np.asarray(cad_tris_raw, dtype=np.int64),
            process=True,
        )

        # 2. Fit real organic mesh to actual organic points (never fabricate cylinder!)
        organic_mesh: trimesh.Trimesh | None = None
        if len(org_pts) >= 8:
            try:
                organic_mesh = run_qef_dual_contouring(
                    org_pts,
                    normals=normals[~is_planar]
                    if normals is not None and (~is_planar).any()
                    else None,
                    resolution=24,
                )
            except Exception as exc:
                logger.warning("Organic region reconstruction failed: %s", exc)
                organic_mesh = None

        # F-015: If organic region existed but reconstruction failed, return PARTIAL review state (never is_solid=True!)
        if len(org_pts) >= 8 and organic_mesh is None:
            geom_hash = compute_geometry_hash(cad_solid)
            cand = Candidate(
                id=f"hybrid_partial_{geom_hash[:12]}",
                region_ids=[r.id for r in request.target_regions],
                representation=CandidateRepresentation.HYBRID_CAD_MESH,
                artifact_hash=geom_hash,
                geometry_hash=geom_hash,
                geometry_ref=cad_solid,
                is_solid=False,
                confidence=0.35,
                validation_status="REVIEW_REQUIRED",
                metrics={
                    "volume_mm3": float(cad_solid.Volume()),
                    "organic_region_lost": 1.0,
                },
                metadata={"partial": True, "missing_organic_region": True},
            )
            return BackendResult(
                backend_id="hybrid_cad_mesh_bridge",
                status="PARTIAL",
                candidates=[cand],
                evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
                warnings=[
                    "Organic region could not be meshed; returning non-solid partial CAD base."
                ],
            )

        # 3. Combine CAD + organic mesh and MEASURE true seam G0 gap & fit (no hardcoded 1.0/0.005!)
        if organic_mesh is not None and len(organic_mesh.vertices) > 0:
            cad_tree = scipy.spatial.KDTree(
                np.asarray(cad_mesh.vertices, dtype=np.float64)
            )
            org_dists, _ = cad_tree.query(
                np.asarray(organic_mesh.vertices, dtype=np.float64)
            )
            # Interface vertices within 5mm of CAD form seam
            near_seam = org_dists[org_dists <= 5.0]
            seam_gap_mm = (
                float(np.median(near_seam))
                if len(near_seam) > 0
                else float(np.min(org_dists))
            )
            combined_mesh = cast(
                trimesh.Trimesh, trimesh.util.concatenate([cad_mesh, organic_mesh])
            )
            combined_vol = float(
                abs(cad_mesh.volume)
                + (abs(organic_mesh.volume) if organic_mesh.is_watertight else 0.0)
            )
        else:
            seam_gap_mm = 0.0
            combined_mesh = cad_mesh
            combined_vol = float(cad_solid.Volume())

        rms_mm, _, conf = _measure_surface_fit(pts, combined_mesh)
        hybrid_payload = {
            "cad_part": cad_solid,
            "organic_part": organic_mesh,
            "combined_mesh": combined_mesh,
        }
        geom_hash = compute_geometry_hash(combined_mesh)
        both_closed = bool(
            cad_mesh.is_watertight
            and (organic_mesh is None or organic_mesh.is_watertight)
        )
        seam_ok = seam_gap_mm <= 1.5
        is_solid_out = bool(both_closed and seam_ok)

        cand = Candidate(
            id=f"hybrid_cand_{geom_hash[:12]}",
            region_ids=[r.id for r in request.target_regions],
            representation=CandidateRepresentation.HYBRID_CAD_MESH,
            artifact_hash=geom_hash,
            geometry_hash=geom_hash,
            geometry_ref=combined_mesh
            if not both_closed or organic_mesh is not None
            else cad_solid,
            is_solid=is_solid_out,
            confidence=conf,
            validation_status="UNVALIDATED",
            metrics={
                "volume_mm3": combined_vol,
                "measured_seam_gap_mm": seam_gap_mm,
                "source_fit_rms_mm": rms_mm,
            },
            metadata={
                "cad_point_count": int(len(cad_pts)),
                "organic_point_count": int(len(org_pts)),
                "seam_connected": seam_ok,
                "payload_ref": hybrid_payload,
            },
        )

        return BackendResult(
            backend_id="hybrid_cad_mesh_bridge",
            status="SUCCESS",
            candidates=[cand],
            evidence_kind=EvidenceKind.ANALYTIC_INFERRED,
            diagnostic_details={
                "measured_seam_gap_mm": seam_gap_mm,
                "volume_mm3": combined_vol,
                "source_fit_rms_mm": rms_mm,
            },
        )
