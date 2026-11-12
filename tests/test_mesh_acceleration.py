"""Parity and fallback checks for topology-preserving vertex deduplication."""
import unittest
from unittest import mock
import ast
from pathlib import Path
from unittest.mock import patch

import numpy as np

from scan2cad_recovery.mesh_acceleration import (
    compact_referenced_vertices,
    deduplicate_vertices,
    deduplicate_mesh,
    mesh_edge_incidence,
    _torch_mesh_edge_incidence,
    prefer_gpu_mesh_deduplication,
)


class VertexDeduplicationTests(unittest.TestCase):
    def test_open_surface_path_uses_the_accelerated_deduplicator(self):
        source = Path(__file__).parents[1] / "scan2cad_recovery" / "general_reconstruction.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "prepare_open_surface_draft"
        )
        calls = {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("deduplicate_mesh", calls)
        dedup_call = next(
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "deduplicate_mesh"
        )
        keywords = {keyword.arg: keyword.value for keyword in dedup_call.keywords}
        self.assertEqual(ast.literal_eval(keywords["min_gpu_vertices"]), 1_000_000)
        self.assertEqual(keywords["prefer_gpu"].func.id, "prefer_gpu_mesh_deduplication")

    def test_stl_open_surface_path_skips_redundant_vertex_compaction(self):
        source = Path(__file__).parents[1] / "scan2cad_recovery" / "general_reconstruction.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "prepare_open_surface_draft"
        )
        call = next(
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "prepare_with_adaptive_face_budget"
        )
        self.assertIsInstance(call.args[0], ast.Name)
        self.assertEqual(call.args[0].id, "prepare_reviewed_mesh")
        keywords = {item.arg: item.value for item in call.keywords}
        self.assertIn("all_vertices_referenced", keywords)

    def test_compaction_fast_path_preserves_mesh_arrays_and_default_removes_orphans(self):
        vertices = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [99.0, 99.0, 99.0],
        ])
        faces = np.array([[0, 1, 2], [2, 1, 0]])

        same_vertices, same_faces = compact_referenced_vertices(
            vertices, faces, all_vertices_referenced=True
        )
        compact_vertices, compact_faces = compact_referenced_vertices(vertices, faces)

        self.assertIs(same_vertices, vertices)
        self.assertIs(same_faces, faces)
        np.testing.assert_array_equal(compact_vertices, vertices[:3])
        np.testing.assert_array_equal(compact_faces, faces)

    def test_cpu_result_matches_numpy_and_preserves_float64_precision(self):
        vertices = np.array([
            [1.0000000001, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [1.0000000002, 0.0, 0.0],
            [0.0, 0.0, 0.0],
        ], dtype=np.float64)

        actual, inverse, backend = deduplicate_vertices(vertices, prefer_gpu=False)
        expected, expected_inverse = np.unique(vertices, axis=0, return_inverse=True)

        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(inverse, expected_inverse)
        self.assertEqual(len(actual), 3)

    def test_cuda_result_matches_cpu_when_available(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch unavailable")
        if not torch.cuda.is_available():
            self.skipTest("CUDA unavailable")

        rng = np.random.default_rng(19)
        source = rng.normal(size=(5000, 3)).astype(np.float64)
        vertices = np.concatenate((source, source[:500], source[10:20]), axis=0)
        expected, expected_inverse = np.unique(vertices, axis=0, return_inverse=True)

        actual, inverse, backend = deduplicate_vertices(
            vertices, prefer_gpu=True, min_gpu_vertices=0
        )

        self.assertEqual(backend, "cuda")
        np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(inverse, expected_inverse)

    def test_small_mesh_uses_cpu_even_when_gpu_is_preferred(self):
        vertices = np.array([[2.0, 0.0, 0.0], [0.0, 0.0, 0.0]])

        actual, inverse, backend = deduplicate_vertices(
            vertices, prefer_gpu=True, min_gpu_vertices=100
        )

        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(actual, [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
        np.testing.assert_array_equal(inverse, [1, 0])

    def test_cuda_failure_falls_back_to_cpu(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch unavailable")
        vertices = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
        with patch.object(torch.cuda, "is_available", return_value=True), patch.object(
            torch, "from_numpy", side_effect=RuntimeError("simulated CUDA allocation failure")
        ):
            actual, inverse, backend = deduplicate_vertices(
                vertices, prefer_gpu=True, min_gpu_vertices=0
            )

        expected, expected_inverse = np.unique(vertices, axis=0, return_inverse=True)
        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(actual, expected)
        np.testing.assert_array_equal(inverse, expected_inverse)

    def test_rejects_non_finite_or_malformed_vertices(self):
        with self.assertRaises(ValueError):
            deduplicate_vertices(np.zeros((3, 2)))
        with self.assertRaises(ValueError):
            deduplicate_vertices(np.array([[0.0, np.nan, 0.0]]))


class MeshDeduplicationTests(unittest.TestCase):
    def test_cpu_mesh_backend_is_preferred_over_cuda_when_available(self):
        fake_torch = mock.Mock()
        fake_torch.cuda.is_available.return_value = True
        points = np.repeat(np.arange(90, dtype=np.float64).reshape(30, 3), 4, axis=0)
        with mock.patch.dict("sys.modules", {"pymeshlab": mock.Mock(), "torch": fake_torch}):
            self.assertFalse(
                prefer_gpu_mesh_deduplication(
                    points, min_gpu_vertices=100, sample_size=120
                )
            )

    def test_cuda_is_selected_for_duplicate_heavy_mesh_without_cpu_mesh_backend(self):
        fake_torch = mock.Mock()
        fake_torch.cuda.is_available.return_value = True
        points = np.repeat(np.arange(90, dtype=np.float64).reshape(30, 3), 4, axis=0)
        with mock.patch.dict("sys.modules", {"torch": fake_torch, "pymeshlab": None}):
            self.assertTrue(
                prefer_gpu_mesh_deduplication(
                    points, min_gpu_vertices=100, sample_size=120
                )
            )

    def test_gpu_is_not_selected_when_sample_has_no_duplicates(self):
        fake_torch = mock.Mock()
        fake_torch.cuda.is_available.return_value = True
        points = np.arange(450, dtype=np.float64).reshape(150, 3)
        with mock.patch.dict("sys.modules", {"torch": fake_torch}):
            self.assertFalse(
                prefer_gpu_mesh_deduplication(
                    points, min_gpu_vertices=100, sample_size=150
                )
            )

    def test_missing_cuda_keeps_cpu_fallback(self):
        fake_torch = mock.Mock()
        fake_torch.cuda.is_available.return_value = False
        points = np.repeat(np.arange(90, dtype=np.float64).reshape(30, 3), 4, axis=0)
        with mock.patch.dict("sys.modules", {"torch": fake_torch}):
            self.assertFalse(
                prefer_gpu_mesh_deduplication(
                    points, min_gpu_vertices=100, sample_size=120
                )
            )

    def test_default_deduplication_uses_measured_cpu_path_even_when_cuda_exists(self):
        vertices = np.array([
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
        ])
        faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)

        with mock.patch("torch.cuda.is_available", return_value=True), mock.patch.dict(
            "sys.modules", {"pymeshlab": None}
        ), mock.patch(
            "scan2cad_recovery.mesh_acceleration.deduplicate_vertices",
            wraps=deduplicate_vertices,
        ) as exact_deduplicate:
            actual_vertices, actual_faces, backend = deduplicate_mesh(
                vertices, faces, min_gpu_vertices=0, min_pymeshlab_vertices=0
            )

        self.assertEqual(backend, "cpu")
        self.assertFalse(exact_deduplicate.call_args.kwargs.get("prefer_gpu", True))
        np.testing.assert_array_equal(vertices[faces], actual_vertices[actual_faces])

    def test_available_cuda_deduplicates_before_cpu_pymeshlab(self):
        vertices = np.array([
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
        ])
        faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
        expected_vertices, inverse = np.unique(vertices, axis=0, return_inverse=True)

        with mock.patch("torch.cuda.is_available", return_value=True), mock.patch(
            "scan2cad_recovery.mesh_acceleration.deduplicate_vertices",
            return_value=(expected_vertices, inverse, "cuda"),
        ) as gpu_deduplicate:
            actual_vertices, actual_faces, backend = deduplicate_mesh(
                vertices,
                faces,
                prefer_gpu=True,
                min_gpu_vertices=0,
                min_pymeshlab_vertices=0,
            )

        self.assertEqual(backend, "cuda")
        gpu_deduplicate.assert_called_once()
        np.testing.assert_array_equal(vertices[faces], actual_vertices[actual_faces])

    def test_pymeshlab_preserves_triangle_geometry_and_topology(self):
        try:
            import pymeshlab  # noqa: F401
        except ImportError:
            self.skipTest("PyMeshLab is optional")
        vertices = np.array([
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
        ])
        faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)

        reduced_vertices, reduced_faces, backend = deduplicate_mesh(
            vertices, faces, min_pymeshlab_vertices=0
        )

        self.assertEqual(backend, "pymeshlab")
        self.assertEqual(len(reduced_vertices), 4)
        np.testing.assert_array_equal(vertices[faces], reduced_vertices[reduced_faces])

    def test_missing_pymeshlab_uses_exact_numpy_fallback(self):
        vertices = np.array([
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
        ])
        faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)

        with mock.patch.dict("sys.modules", {"pymeshlab": None}):
            reduced_vertices, reduced_faces, backend = deduplicate_mesh(
                vertices, faces, min_pymeshlab_vertices=0
            )

        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(vertices[faces], reduced_vertices[reduced_faces])


class MeshEdgeIncidenceTests(unittest.TestCase):
    def test_default_edge_counting_stays_cpu_even_when_cuda_exists(self):
        faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)

        with mock.patch("torch.cuda.is_available", return_value=True), mock.patch(
            "scan2cad_recovery.mesh_acceleration._torch_mesh_edge_incidence"
        ) as accelerated:
            edges, counts, backend = mesh_edge_incidence(
                faces, vertex_count=4, min_gpu_edges=0
            )

        self.assertEqual(backend, "cpu")
        accelerated.assert_not_called()
        self.assertEqual(len(edges), 5)
        self.assertEqual(int((counts == 2).sum()), 1)

    def test_torch_edge_encoding_matches_cpu_counts(self):
        faces = np.array([[0, 1, 2], [2, 1, 3], [1, 2, 4]], dtype=np.int64)

        expected_edges, expected_counts, _ = mesh_edge_incidence(
            faces, vertex_count=5, prefer_gpu=False
        )
        edges, counts = _torch_mesh_edge_incidence(faces, vertex_count=5, device="cpu")

        np.testing.assert_array_equal(edges, expected_edges)
        np.testing.assert_array_equal(counts, expected_counts)

    def test_cuda_branch_delegates_edge_encoding_before_cpu_fallback(self):
        try:
            import torch  # noqa: F401
        except ImportError:
            self.skipTest("Torch is optional")
        faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
        expected_edges, expected_counts, _ = mesh_edge_incidence(
            faces, vertex_count=4, prefer_gpu=False
        )

        with mock.patch("torch.cuda.is_available", return_value=True), mock.patch(
            "scan2cad_recovery.mesh_acceleration._torch_mesh_edge_incidence",
            return_value=(expected_edges, expected_counts),
        ) as accelerated:
            edges, counts, backend = mesh_edge_incidence(
                faces, vertex_count=4, prefer_gpu=True, min_gpu_edges=0
            )

        self.assertEqual(backend, "cuda")
        accelerated.assert_called_once_with(
            faces, vertex_count=4, device="cuda"
        )
        np.testing.assert_array_equal(edges, expected_edges)
        np.testing.assert_array_equal(counts, expected_counts)

    def test_cpu_classifies_boundary_shared_and_nonmanifold_edges(self):
        faces = np.array([[0, 1, 2], [2, 1, 3], [1, 2, 4]], dtype=np.int64)

        edges, counts, backend = mesh_edge_incidence(
            faces, vertex_count=5, prefer_gpu=False
        )

        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(edges, np.array([
            [0, 1], [0, 2], [1, 2], [1, 3], [1, 4], [2, 3], [2, 4]
        ]))
        np.testing.assert_array_equal(counts, [1, 1, 3, 1, 1, 1, 1])

    def test_small_mesh_stays_on_cpu_and_invalid_indices_are_rejected(self):
        faces = np.array([[0, 1, 2]], dtype=np.int64)

        _, _, backend = mesh_edge_incidence(
            faces, vertex_count=3, prefer_gpu=True, min_gpu_edges=10
        )

        self.assertEqual(backend, "cpu")
        with self.assertRaises(ValueError):
            mesh_edge_incidence(np.array([[0, 1, 3]]), vertex_count=3)

    def test_cuda_failure_falls_back_to_exact_cpu_result(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch unavailable")
        faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
        with patch.object(torch.cuda, "is_available", return_value=True), patch.object(
            torch, "from_numpy", side_effect=RuntimeError("simulated CUDA allocation failure")
        ):
            edges, counts, backend = mesh_edge_incidence(
                faces, vertex_count=4, prefer_gpu=True, min_gpu_edges=0
            )

        self.assertEqual(backend, "cpu")
        np.testing.assert_array_equal(edges, [[0, 1], [0, 2], [1, 2], [1, 3], [2, 3]])
        np.testing.assert_array_equal(counts, [1, 1, 2, 1, 1])

    def test_cuda_edge_counts_match_cpu_exactly_when_available(self):
        try:
            import torch
        except ImportError:
            self.skipTest("PyTorch unavailable")
        if not torch.cuda.is_available():
            self.skipTest("CUDA unavailable")

        rng = np.random.default_rng(73)
        faces = rng.integers(0, 800, size=(100_000, 3), dtype=np.int64)
        cpu_edges, cpu_counts, _ = mesh_edge_incidence(
            faces, vertex_count=800, prefer_gpu=False
        )
        gpu_edges, gpu_counts, backend = mesh_edge_incidence(
            faces, vertex_count=800, prefer_gpu=True, min_gpu_edges=0
        )

        self.assertEqual(backend, "cuda")
        np.testing.assert_array_equal(gpu_edges, cpu_edges)
        np.testing.assert_array_equal(gpu_counts, cpu_counts)

    def test_open_surface_topology_uses_accelerated_edge_incidence(self):
        source = Path(__file__).parents[1] / "scan2cad_recovery" / "general_reconstruction.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "prepare_open_surface_draft"
        )
        calls = {
            node.func.id
            for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("mesh_edge_incidence", calls)


if __name__ == "__main__":
    unittest.main()
