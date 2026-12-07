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

    use_native = face_count >= 128 and len(pairs) >= 128
    if not use_native and 2 <= face_count < 128 and rust_geometry.rust_library_loaded():
        use_native = getattr(rust_geometry._get_rust_lib(), "s2c_rust_face_components", None) is not None
    if use_native:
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


def _component_euler_batched(
    triangles: np.ndarray,
    component_ids: np.ndarray,
    face_counts: np.ndarray,
) -> tuple[int, ...]:
    vertex_keys = np.empty(
        len(triangles) * 3, dtype=[("component", np.intp), ("vertex", triangles.dtype)]
    )
    vertex_keys["component"] = np.repeat(component_ids, 3)
    vertex_keys["vertex"] = triangles.reshape(-1)
    unique_vertices = np.unique(vertex_keys)
    del vertex_keys
    vertex_counts = np.bincount(unique_vertices["component"], minlength=len(face_counts))
    del unique_vertices
    edges = np.sort(
        np.concatenate((triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]])),
        axis=1,
    )
    edge_keys = np.empty(
        len(edges), dtype=[("component", np.intp), ("a", triangles.dtype), ("b", triangles.dtype)]
    )
    edge_keys["component"] = np.tile(component_ids, 3)
    edge_keys["a"], edge_keys["b"] = edges[:, 0], edges[:, 1]
    del edges
    unique_edges = np.unique(edge_keys)
    edge_counts = np.bincount(unique_edges["component"], minlength=len(face_counts))
    return tuple(int(value) for value in sorted(vertex_counts - edge_counts + face_counts))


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

    unique_labels = np.unique(labels)
    if len(labels) >= 4096 and len(unique_labels) > 64:
        if len(labels) <= 250_000:
            try:
                _, ids, counts = np.unique(labels, return_inverse=True, return_counts=True)
                if rust_geometry.rust_library_loaded():
                    try:
                        native = rust_geometry.component_euler_rust(triangles, ids, len(counts))
                    except MemoryError:
                        native = None
                    if native is not None:
                        return tuple(sorted(map(int, native)))
                return _component_euler_batched(triangles, ids, counts)
            except MemoryError:
                pass
        try:
            order = np.argsort(labels, kind="stable")
            ordered_labels = labels[order]
            starts = np.concatenate(
                ([0], np.flatnonzero(ordered_labels[1:] != ordered_labels[:-1]) + 1, [len(order)])
            )
            groups = (triangles[order[start:end]] for start, end in zip(starts[:-1], starts[1:]))
        except MemoryError:
            groups = (triangles[labels == label] for label in unique_labels)
    else:
        groups = (triangles[labels == label] for label in unique_labels)
    signature = []
    for component_faces in groups:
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

    unique_labels = np.unique(labels)
    dense_owners: np.ndarray | None = None
    if (4096 <= len(triangles) <= 250_000 and len(unique_labels) > 64
            and rust_geometry.rust_library_loaded()):
        try:
            if len(unique_labels) <= 250_000:
                dense_owners = np.searchsorted(unique_labels, labels)
                native = rust_geometry.full_boundary_rust(triangles, dense_owners, len(unique_labels))
                if native is not None:
                    return tuple(sorted(map(int, native)))
        except MemoryError:
            dense_owners = None

    edges = np.concatenate(
        (
            triangles[:, [0, 1]],
            triangles[:, [1, 2]],
            triangles[:, [2, 0]],
        )
    )
    if labels.dtype.kind == "u" and labels.dtype.itemsize == 8:
        if dense_owners is None:
            _, component_ids = np.unique(labels, return_inverse=True)
        else:
            component_ids = dense_owners
        component_numbers = np.arange(len(unique_labels), dtype=np.int64)
    else:
        component_ids = labels
        component_numbers = unique_labels
    edge_components = np.tile(component_ids, 3)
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

    if not len(boundary_edges):
        return (0,) * len(unique_labels)
    if (
        len(labels) >= 4096 and 64 < len(unique_labels) <= 250_000
        and len(boundary_edges) <= 750_000 and rust_geometry.rust_library_loaded()
    ):
        try:
            owner_indices = np.searchsorted(component_numbers, boundary_owners)
            if (np.all(owner_indices < len(component_numbers))
                    and np.array_equal(component_numbers[owner_indices], boundary_owners)):
                native = rust_geometry.boundary_components_rust(
                    boundary_edges, owner_indices, len(unique_labels)
                )
                if native is not None:
                    return tuple(sorted(map(int, native)))
        except MemoryError:
            pass
    if len(labels) >= 4096 and len(unique_labels) > 64:
        try:
            order = np.argsort(boundary_owners, kind="stable")
            ordered_owners = boundary_owners[order]
            starts = np.searchsorted(ordered_owners, component_numbers, side="left")
            ends = np.searchsorted(ordered_owners, component_numbers, side="right")
            groups = (boundary_edges[order[start:end]] for start, end in zip(starts, ends))
        except MemoryError:
            groups = (boundary_edges[boundary_owners == index] for index in component_numbers)
    else:
        groups = (boundary_edges[boundary_owners == index] for index in component_numbers)
    signature = []
    for component_edges in groups:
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
