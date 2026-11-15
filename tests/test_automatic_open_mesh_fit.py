import numpy as np
import pytest
import trimesh

from scan2cad_recovery import general_reconstruction as reconstruction
pytestmark = pytest.mark.unit


class _FitDetectorReached(Exception):
    pass


def _open_square():
    return trimesh.Trimesh(
        vertices=np.asarray(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
            dtype=np.float64,
        ),
        faces=np.asarray([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        process=False,
    )


def _open_cylinder_surface(segments=32):
    angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    ring = np.column_stack((np.cos(angles), np.sin(angles)))
    vertices = np.vstack((
        np.column_stack((ring, np.full(segments, -1.0))),
        np.column_stack((ring, np.full(segments, 1.0))),
    ))
    faces = []
    for index in range(segments):
        following = (index + 1) % segments
        faces.extend((
            [index, following, segments + following],
            [index, segments + following, segments + index],
        ))
    return trimesh.Trimesh(
        vertices=vertices,
        faces=np.asarray(faces, dtype=np.int64),
        process=False,
    )


def _patch_dense_open_route(monkeypatch):
    monkeypatch.setattr(reconstruction, "HAS_OCP", True)
    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)

    def raw_surface_return(*args, **kwargs):
        raise AssertionError("unexpected raw tessellated early return")

    monkeypatch.setattr(reconstruction, "_write_tessellated_open_surface_draft", raw_surface_return)


def test_default_open_mesh_path_uses_bounded_automatic_fit_tolerance(tmp_path, monkeypatch):
    _patch_dense_open_route(monkeypatch)
    observed = {}

    def stop_at_fit_detection(vertices, faces, **kwargs):
        observed.update(kwargs)
        raise _FitDetectorReached

    monkeypatch.setattr(reconstruction, "detect_geometric_primitives", stop_at_fit_detection)
    with pytest.raises(_FitDetectorReached):
        reconstruction.reconstruct_arbitrary_scan(
            tmp_path / "scan.stl",
            tmp_path / "candidate",
            preloaded_mesh=_open_square(),
        )

    assert observed["_planar_fit_tolerance_mm"] > 0
    assert observed["_planar_fit_tolerance_mm"] <= 0.25


def test_default_open_cylinder_uses_bounded_automatic_fit_tolerance(tmp_path, monkeypatch):
    monkeypatch.setattr(reconstruction, "HAS_OCP", True)
    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)
    observed = {}
    mesh = _open_cylinder_surface()

    def propose_cylinder(vertices, faces, **kwargs):
        observed["planar_tolerance"] = kwargs["_planar_fit_tolerance_mm"]
        return {
            "planar_faces": [],
            "cylindrical_patches": [{
                "status": "PROPOSED",
                "face_count": len(faces),
                "max_angular_gap_degrees": 5.0,
                "radius_mm": 1.0,
                "fit_residual_mm": 0.0001,
            }],
        }

    def stop_at_analytic_cylinder(vertices, fit):
        observed["cylinder_fit"] = fit
        raise _FitDetectorReached

    monkeypatch.setattr(reconstruction, "detect_geometric_primitives", propose_cylinder)
    monkeypatch.setattr(reconstruction, "_make_analytic_cylinder_face", stop_at_analytic_cylinder)
    with pytest.raises(_FitDetectorReached):
        reconstruction.reconstruct_arbitrary_scan(
            tmp_path / "cylinder.stl",
            tmp_path / "candidate",
            preloaded_mesh=mesh,
        )

    assert observed["planar_tolerance"] > 0
    assert 0 < observed["cylinder_fit"]["tolerance_mm"] <= 0.25
    assert observed["cylinder_fit"]["max_deviation_mm"] <= observed["cylinder_fit"]["tolerance_mm"]


def test_explicit_zero_fit_tolerances_keep_observed_open_surface_route(tmp_path, monkeypatch):
    _patch_dense_open_route(monkeypatch)
    with pytest.raises(AssertionError, match="unexpected raw tessellated early return"):
        reconstruction.reconstruct_arbitrary_scan(
            tmp_path / "scan.stl",
            tmp_path / "candidate",
            planar_patch_tolerance_mm=0.0,
            cylindrical_patch_tolerance_mm=0.0,
            preloaded_mesh=_open_square(),
        )
