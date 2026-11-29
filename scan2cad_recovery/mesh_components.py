"""Fast connected components for sparse mesh-face adjacency graphs."""

from __future__ import annotations

import numpy as np

from . import rust_geometry


def connected_face_components(
    face_count: int,
    adjacent_face_pairs: np.ndarray,
) -> tuple[int, np.ndarray]:
    """Return component labels for an undirected graph of adjacent faces."""
    if (
        isinstance(face_count, bool)
        or not isinstance(face_count, (int, np.integer))
        or face_count < 0
    ):
        raise ValueError("face_count must be a nonnegative integer")
    pairs = np.asarray(adjacent_face_pairs)
    if (
        pairs.ndim != 2
        or pairs.shape[1:] != (2,)
        or not np.issubdtype(pairs.dtype, np.integer)
    ):
        raise ValueError("adjacent_face_pairs must be an integer M by 2 array")
    if len(pairs) and (np.any(pairs < 0) or np.any(pairs >= face_count)):
        raise ValueError("adjacent face index is out of range")
    if face_count == 0:
        return 0, np.empty(0, dtype=np.int32)
    if not len(pairs):
        return int(face_count), np.arange(face_count, dtype=np.int32)

    if face_count >= 128 and len(pairs) >= 128:
        native = rust_geometry.connected_face_components_fast(face_count, pairs)
        if native is not None:
            return native

    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    rows = np.concatenate((pairs[:, 0], pairs[:, 1]))
    columns = np.concatenate((pairs[:, 1], pairs[:, 0]))
    graph = coo_matrix(
        (np.ones(len(rows), dtype=np.uint8), (rows, columns)),
        shape=(int(face_count), int(face_count)),
    ).tocsr()
    count, labels = connected_components(graph, directed=False, return_labels=True)
    return int(count), labels


def component_euler_signature(
    faces: np.ndarray, component_labels: np.ndarray
) -> tuple[int, ...]:
    """Return sorted Euler characteristics, one per edge-connected face component."""
    triangles = np.asarray(faces)
    labels = np.asarray(component_labels)
    if (
        triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not np.issubdtype(triangles.dtype, np.integer)
        or not len(triangles)
        or np.any(triangles < 0)
        or labels.ndim != 1
        or labels.shape != (len(triangles),)
        or not np.issubdtype(labels.dtype, np.integer)
        or np.any(labels < 0)
    ):
        raise ValueError("INVALID_COMPONENT_TOPOLOGY_SIGNATURE")

    signature = []
    for label in np.unique(labels):
        component_faces = triangles[labels == label]
        unique_vertices = len(np.unique(component_faces))
        directed_edges = np.concatenate(
            (
                component_faces[:, [0, 1]],
                component_faces[:, [1, 2]],
                component_faces[:, [2, 0]],
            )
        )
        unique_edges = len(np.unique(np.sort(directed_edges, axis=1), axis=0))
        signature.append(unique_vertices - unique_edges + len(component_faces))
    return tuple(sorted(signature))


def component_boundary_signature(
    faces: np.ndarray,
    component_labels: np.ndarray,
) -> tuple[int, ...]:
    """Return connected boundary-edge counts, one per face component."""
    triangles = np.asarray(faces)
    labels = np.asarray(component_labels)
    if (
        triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not np.issubdtype(triangles.dtype, np.integer)
        or not len(triangles)
        or np.any(triangles < 0)
        or np.any(
            (triangles[:, 0] == triangles[:, 1])
            | (triangles[:, 1] == triangles[:, 2])
            | (triangles[:, 2] == triangles[:, 0])
        )
        or labels.ndim != 1
        or labels.shape != (len(triangles),)
        or not np.issubdtype(labels.dtype, np.integer)
        or np.any(labels < 0)
    ):
        raise ValueError("INVALID_COMPONENT_BOUNDARY_SIGNATURE")

    edges = np.concatenate(
        (
            triangles[:, [0, 1]],
            triangles[:, [1, 2]],
            triangles[:, [2, 0]],
        )
    )
    edge_components = np.tile(labels, 3)
    edges = np.sort(edges, axis=1)
    unique_edges, inverse, counts = np.unique(
        edges, axis=0, return_inverse=True, return_counts=True
    )
    owner_by_edge = np.full(len(unique_edges), np.iinfo(np.int64).max, dtype=np.int64)
    maximum_owner_by_edge = np.full(len(unique_edges), -1, dtype=np.int64)
    np.minimum.at(owner_by_edge, inverse, edge_components)
    np.maximum.at(maximum_owner_by_edge, inverse, edge_components)
    if np.any((counts > 1) & (owner_by_edge != maximum_owner_by_edge)):
        raise ValueError("INVALID_COMPONENT_BOUNDARY_SIGNATURE")
    boundary_edges = unique_edges[counts == 1]
    boundary_owners = owner_by_edge[counts == 1]

    signature = []
    for label in np.unique(labels):
        component_edges = boundary_edges[boundary_owners == label]
        if not len(component_edges):
            signature.append(0)
            continue

        parent: dict[int, int] = {}

        def find(vertex: int) -> int:
            parent.setdefault(vertex, vertex)
            root = vertex
            while parent[root] != root:
                root = parent[root]
            while parent[vertex] != vertex:
                next_vertex = parent[vertex]
                parent[vertex] = root
                vertex = next_vertex
            return root

        for first, second in component_edges:
            first_root, second_root = find(int(first)), find(int(second))
            if first_root != second_root:
                parent[second_root] = first_root
        signature.append(len({find(vertex) for vertex in parent}))
    return tuple(sorted(signature))
