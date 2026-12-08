from __future__ import annotations

import inspect
import json

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.reconstruction import geometric_evidence
from test_general_primitive_evidence import _extruded_rounded_profile

pytestmark = pytest.mark.unit


def test_large_disconnected_rounded_mesh_matches_scalar_component_grouping(monkeypatch):
    original = geometric_evidence._detect_mesh_transition_evidence
    code = inspect.getsource(original)
    start = "    if len(flat_labels) < 4096:\n"
    end = "        weights = areas[face_indices]\n"
    before, tail = code.split(start, 1)
    _, after = tail.split(end, 1)
    scalar = """    precomputed = {}
    for label in np.unique(flat_labels):
        face_indices = np.flatnonzero(flat_labels == label)
        if len(face_indices) < 2:
            continue
        cached = None
"""
    code = before + scalar + end + after
    before, tail = code.split("    if len(face_adjacency) >= 10_000:\n", 1)
    end = "    _, labels = connected_face_components(len(strict_supports), patch_pairs)\n"
    _, after = tail.split(end, 1)
    old_pairs = """    patch_pairs = set()
    for (left_face, right_face), angle in zip(face_adjacency, face_angles):
        left_patch = face_to_support.get(int(left_face))
        right_patch = face_to_support.get(int(right_face))
        if left_patch is None or right_patch is None or left_patch == right_patch:
            continue
        if 1.0 <= angle <= 35.0:
            patch_pairs.add(tuple(sorted((left_patch, right_patch))))
    if not patch_pairs:
        return [], []
    patch_pairs = np.asarray(sorted(patch_pairs), dtype=np.int64)
"""
    code = before + old_pairs + end + after
    replacements = {
        "_weighted_transition_average(canonical_normals[face_indices], weights)": "np.average(canonical_normals[face_indices], axis=0, weights=weights)",
        "_weighted_transition_average(centroids[face_indices], weights)": "np.average(centroids[face_indices], axis=0, weights=weights)",
        "_weighted_transition_average(\n                normals[face_indices] * orientation_sign, weights\n            )": "np.average(\n                normals[face_indices] * orientation_sign, axis=0, weights=weights\n            )",
    }
    for optimized, baseline in replacements.items():
        assert code.count(optimized) == 1
        code = code.replace(optimized, baseline)
    preparation = "    contact_index: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None\n"
    loop = "    for candidate in candidates.values():\n"
    before, tail = code.split(preparation, 1)
    _, after = tail.split(loop, 1)
    code = before + loop + after
    before, tail = code.split("        contacts: dict[int, int] | None = None\n", 1)
    end = "        supports = []\n"
    _, after = tail.split(end, 1)
    scalar_contacts = """        contacts = {}
        for left_face, right_face in face_adjacency:
            left_face, right_face = int(left_face), int(right_face)
            if left_face in transition_faces and right_face in face_to_support:
                support_index = face_to_support[right_face]
            elif right_face in transition_faces and left_face in face_to_support:
                support_index = face_to_support[left_face]
            else:
                continue
            contacts[support_index] = contacts.get(support_index, 0) + 1
"""
    code = before + scalar_contacts + end + after
    namespace = dict(vars(geometric_evidence))
    exec(compile(code, geometric_evidence.__file__, "exec"), namespace)
    reference = namespace["_detect_mesh_transition_evidence"]
    part = _extruded_rounded_profile(groove=False)
    mesh = trimesh.util.concatenate([part.copy().apply_translation((i * 100, 0, 0)) for i in range(110)])
    assert len(mesh.faces) >= 4096
    assert len(mesh.face_adjacency) >= 10_000
    args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces),
            np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), 1.0, 0.1)
    calls = []
    indexed = geometric_evidence._indexed_transition_contacts
    def observe(*args):
        calls.append(1)
        return indexed(*args)
    monkeypatch.setattr(geometric_evidence, "_indexed_transition_contacts", observe)
    expected, actual = reference(*args), original(*args)
    assert calls
    assert expected[0]
    encode = lambda value: json.dumps(value, sort_keys=True, default=lambda obj: obj.tolist())
    assert encode(actual) == encode(expected)


def test_transition_contact_index_memory_failure_uses_scalar_fallback(monkeypatch):
    part = _extruded_rounded_profile(groove=False)
    mesh = trimesh.util.concatenate([part.copy().apply_translation((i * 100, 0, 0)) for i in range(4)])
    args = (np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(mesh.area_faces),
            np.asarray(mesh.face_adjacency), np.asarray(mesh.face_normals), 1.0, 0.1)
    expected = geometric_evidence._detect_mesh_transition_evidence(*args)
    assert len(expected[0]) == 4
    def fail(*_args):
        raise MemoryError("simulated allocation failure")
    monkeypatch.setattr(geometric_evidence, "_transition_contact_index", fail)
    actual = geometric_evidence._detect_mesh_transition_evidence(*args)
    encode = lambda value: json.dumps(value, sort_keys=True, default=lambda obj: obj.tolist())
    assert encode(actual) == encode(expected)
