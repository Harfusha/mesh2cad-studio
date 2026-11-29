import numpy as np
import pytest
from scipy.spatial import cKDTree

from scan2cad_recovery.scan_cleaning import (
    _nearest,
    apply_fixture_removal,
    apply_mirror_completion,
    apply_rotational_completion,
    propose_fixture_removal,
    propose_mirror_completion,
    propose_rotational_symmetry,
    propose_statistical_outlier_removal,
    protected_point_mask,
)
pytestmark = pytest.mark.unit


def test_statistical_outlier_proposal_is_review_only_and_preserves_thin_detail_mask():
    rng = np.random.default_rng(906)
    body = rng.normal(0.0, 0.25, (160, 3))
    thin_detail = np.array([[4.0, 0.0, z] for z in np.linspace(-0.3, 0.3, 5)])
    outlier = np.array([[30.0, 30.0, 30.0]])
    points = np.vstack([body, thin_detail, outlier])
    source = points.copy()
    protected = np.zeros(len(points), dtype=bool)
    protected[len(body):len(body) + len(thin_detail)] = True

    result = propose_statistical_outlier_removal(
        points, nb_neighbors=12, std_ratio=1.5, protected_mask=protected,
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    assert result["source_unchanged"] is True
    assert result["removed_indices"] == [len(points) - 1]
    assert np.array_equal(points, source)
    assert len(result["removed_preview"]) == 1
    assert result["display_points"]
    assert all(np.linalg.norm(point) < 10 for point in result["display_points"])


def test_statistical_outlier_proposal_auto_protects_supported_thin_detail():
    rng = np.random.default_rng(906)
    body = rng.normal(0.0, 0.25, (160, 3))
    thin_detail = np.array([[4.0, 0.0, z] for z in np.linspace(-0.3, 0.3, 5)])
    outlier = np.array([[30.0, 30.0, 30.0]])
    points = np.vstack([body, thin_detail, outlier])

    result = propose_statistical_outlier_removal(points, nb_neighbors=12, std_ratio=1.5)

    assert result["thin_feature_protected_count"] >= len(thin_detail)
    assert result["removed_indices"] == [len(points) - 1]


def test_statistical_outlier_proposal_protects_sparse_planar_thin_detail():
    rng = np.random.default_rng(99)
    body = rng.normal(0.0, 0.03, (200, 3))
    y, z = np.meshgrid(np.linspace(-0.8, 0.8, 3), np.linspace(-0.8, 0.8, 3))
    thin_sheet = np.column_stack((np.full(y.size, 4.0), y.ravel(), z.ravel()))
    outlier = np.asarray([[30.0, 30.0, 30.0]])
    points = np.vstack((body, thin_sheet, outlier))
    original = points.copy()

    result = propose_statistical_outlier_removal(points, nb_neighbors=8, std_ratio=0.25)

    sheet_indices = set(range(len(body), len(body) + len(thin_sheet)))
    assert not sheet_indices.intersection(result["removed_indices"])
    assert result["removed_indices"] == [len(points) - 1]
    assert result["thin_feature_protected_count"] >= len(thin_sheet)
    assert np.array_equal(points, original)


def test_statistical_outlier_proposal_skips_thin_detection_without_support():
    points = np.random.default_rng(906).normal(0.0, 0.25, (32, 3))

    result = propose_statistical_outlier_removal(points, nb_neighbors=2)

    assert result["thin_feature_protected_count"] == 0


def test_statistical_outlier_proposal_rejects_bad_protection_mask():
    with pytest.raises(ValueError, match="OUTLIER_FILTER_PROTECTED_MASK_INVALID"):
        propose_statistical_outlier_removal(
            np.zeros((8, 3)), nb_neighbors=3, protected_mask=np.zeros(7, dtype=bool),
        )


def test_protected_point_mask_applies_keep_brush_in_source_coordinates():
    points = np.array([
        [0.0, 0.0, 0.0], [0.9, 0.0, 0.0], [1.1, 0.0, 0.0],
        [2.0, 0.0, 0.0], [3.0, 0.0, 0.0], [4.0, 0.0, 0.0],
    ])

    mask = protected_point_mask(points, [{"center": [0, 0, 0], "radius": 1.0}])

    assert mask.tolist() == [True, True, False, False, False, False]


def test_protected_point_mask_rejects_malformed_keep_brush():
    with pytest.raises(ValueError, match="INVALID_PROTECTED_REGION"):
        protected_point_mask(np.zeros((3, 3)), [{"center": [0, 0], "radius": 1.0}])


def test_statistical_outlier_preview_binds_source_and_project_revision(tmp_path, monkeypatch):
    import json

    from scan2cad_recovery.store import Store
    import scan2cad_recovery.mcp_server as mcp_server

    rng = np.random.default_rng(906)
    points = np.vstack([rng.normal(0.0, 0.25, (160, 3)), [[30.0, 30.0, 30.0]]])
    store = Store(tmp_path / "outlier-preview")
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-outliers", "Outlier preview", 1, "now"),
        )
    asset = {"id": "asset-outliers", "sha256": "source-hash"}
    monkeypatch.setattr(mcp_server, "_cleaning_asset", lambda *_args, **_kwargs: (asset, 1.0, points.copy()))

    result = mcp_server._statistical_outlier_preview_impl(
        store, "project-outliers", "asset-outliers", 1, nb_neighbors=12, std_ratio=1.5,
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    assert result["asset_sha256"] == asset["sha256"]
    assert result["revision"] == 2
    assert result["workflow_id"]
    assert result["removed_preview"] == [{"index": len(points) - 1, "point": [30.0, 30.0, 30.0]}]
    assert isinstance(result["thin_feature_protected_count"], int)
    with store.connect() as connection:
        assert connection.execute("SELECT revision FROM projects WHERE id=?", ("project-outliers",)).fetchone()[0] == 2
        payload = json.loads(connection.execute(
            "SELECT payload FROM workflows WHERE id=?", (result["workflow_id"],),
        ).fetchone()[0])
    assert payload["thin_feature_protected_count"] == result["thin_feature_protected_count"]


def test_statistical_outlier_preview_applies_keep_brush_to_outlier_points(tmp_path, monkeypatch):
    from scan2cad_recovery.store import Store
    import scan2cad_recovery.mcp_server as mcp_server

    rng = np.random.default_rng(906)
    outlier = np.array([[30.0, 30.0, 30.0]])
    points = np.vstack([rng.normal(0.0, 0.25, (160, 3)), outlier])
    store = Store(tmp_path / "outlier-keep-brush")
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            ("project-keep-brush", "Outlier keep brush", 1, "now"),
        )
    asset = {"id": "asset-keep-brush", "sha256": "source-hash"}
    monkeypatch.setattr(mcp_server, "_cleaning_asset", lambda *_args, **_kwargs: (asset, 1.0, points.copy()))

    result = mcp_server._statistical_outlier_preview_impl(
        store, "project-keep-brush", "asset-keep-brush", 1,
        nb_neighbors=12, std_ratio=1.5,
        protected_regions=[{"center": [30.0, 30.0, 30.0], "radius": 0.5}],
    )

    assert result["status"] == "NEEDS_REVIEW"
    assert result["reason"] == "NO_OUTLIERS_DETECTED"
    assert result["removed_count"] == 0
    assert result["protected_point_count"] == 1
    assert result["candidate_created"] is False


def test_confirmed_outlier_cleaning_creates_new_source_and_preserves_original(tmp_path):
    import hashlib
    import json
    from scan2cad_recovery.importers import load_scan, write_binary_ply
    from scan2cad_recovery.store import Store, ident
    import scan2cad_recovery.mcp_server as mcp_server

    rng = np.random.default_rng(906)
    source_points = np.vstack([
        rng.normal(0.0, 0.25, (160, 3)),
        [[30.0, 30.0, 30.0], [-30.0, -30.0, -30.0]],
    ])
    store = Store(tmp_path / "confirmed-outlier")
    project_id, asset_id = ident("project"), ident("asset")
    input_path = tmp_path / "original.ply"
    write_binary_ply(input_path, source_points)
    source_bytes = input_path.read_bytes()
    source_digest = hashlib.sha256(source_bytes).hexdigest()
    source_relative = f"raw/{asset_id}.ply"
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Confirmed outlier", 1, "now"),
        )
        published_digest = store.publish(project_id, source_relative, source_bytes)
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "ply", source_relative, published_digest, "original.ply", "now"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
            (asset_id, project_id, 0.25, "known gauge", "now",
             json.dumps({"method": "USER_CONFIRMED_REFERENCE", "scale_mm_per_source_unit": 0.25})),
        )

    preview = mcp_server._statistical_outlier_preview_impl(
        store, project_id, asset_id, 1, nb_neighbors=12, std_ratio=1.5,
        protected_regions=[{"center": [7.5, 7.5, 7.5], "radius": 0.5}],
    )
    assert preview["status"] == "REVIEW_REQUIRED"
    assert preview["revision"] == 2
    assert preview["workflow_id"]
    assert preview["protected_point_count"] == 1
    assert preview["removed_preview"] == [{"index": len(source_points) - 1, "point": [-7.5, -7.5, -7.5]}]
    invalid_retention = mcp_server._scan_cleaning_confirm_impl(
        store, project_id, preview["workflow_id"], preview["revision"], True,
        retained_indices=[0], proposal_sha256=preview["proposal_sha256"],
    )
    assert invalid_retention["status"] == "INVALID_MASK_EDIT"
    empty_removal = mcp_server._scan_cleaning_confirm_impl(
        store, project_id, preview["workflow_id"], preview["revision"], True,
        retained_indices=[len(source_points) - 1], proposal_sha256=preview["proposal_sha256"],
    )
    assert empty_removal["status"] == "NEEDS_REVIEW"
    assert empty_removal["reason"] == "EMPTY_REMOVAL_MASK"

    confirmed = mcp_server._scan_cleaning_confirm_impl(
        store, project_id, preview["workflow_id"], preview["revision"], True,
        proposal_sha256=preview["proposal_sha256"],
    )

    assert confirmed["status"] == "DERIVED_SOURCE_CREATED"
    assert confirmed["candidate_created"] is False
    assert confirmed["source_asset_id"] == asset_id
    assert confirmed["removed_count"] == 1
    assert confirmed["revision"] == 3
    assert store.read_checked(project_id, source_relative, source_digest) == source_bytes
    derived_asset = store.read_checked(project_id, confirmed["relative_path"], confirmed["sha256"])
    derived_path = tmp_path / "derived.ply"
    derived_path.write_bytes(derived_asset)
    derived_points = load_scan(derived_path, "ply")
    assert np.any(np.all(np.isclose(derived_points, [30.0, 30.0, 30.0]), axis=1))
    assert not np.any(np.all(np.isclose(derived_points, [-30.0, -30.0, -30.0]), axis=1))
    with store.connect() as connection:
        calibration = connection.execute(
            "SELECT scale,reference_id,evidence_json FROM calibrations WHERE asset_id=?",
            (confirmed["derived_asset_id"],),
        ).fetchone()
    assert calibration["scale"] == 0.25
    assert calibration["reference_id"] == "known gauge"
    derived_evidence = json.loads(calibration["evidence_json"])
    assert derived_evidence["method"] == "DERIVED_CLEANING"
    assert derived_evidence["source_asset_id"] == asset_id
    assert derived_evidence["proposal_sha256"] == preview["proposal_sha256"]
    derived_path = tmp_path / "derived.ply"
    derived_path.write_bytes(derived_asset)
    assert len(load_scan(derived_path, "ply")) == len(source_points) - 1
    replayed = mcp_server._scan_cleaning_confirm_impl(
        store, project_id, preview["workflow_id"], confirmed["revision"], True,
        proposal_sha256=preview["proposal_sha256"],
    )
    assert replayed["status"] == "ALREADY_BUILT"
    assert replayed["asset_id"] == confirmed["derived_asset_id"]


def test_fixture_nearest_matches_exact_distances_for_large_cloud():
    rng = np.random.default_rng(2401)
    target = rng.normal(size=(4000, 3))
    query = rng.normal(size=(73, 3))
    distances, indices = _nearest(query, target)
    expected = np.linalg.norm(query[:, None, :] - target[None, :, :], axis=2)
    assert np.array_equal(indices, np.argmin(expected, axis=1))
    assert np.allclose(distances, expected[np.arange(len(query)), indices])


def test_fixture_removal_proposes_registered_points_and_unknown_occlusion():
    fixture = np.array([
        [x, y, z]
        for x in (-1.0, 1.0)
        for y in (-1.0, 1.0)
        for z in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
    ])
    part = np.array([[x, y, z] for x in (-0.5, 0.5) for y in (-0.5, 0.5)
                     for z in np.linspace(0.0, 1.0, 11)])
    combined = np.vstack([fixture, part])

    result = propose_fixture_removal(combined, fixture, part_scale=1.0, fixture_scale=1.0)

    assert result["status"] == "REVIEW_REQUIRED"
    assert len(result["removed_indices"]) == len(fixture)
    assert result["unknown_regions"]
    assert result["registration"]["scale_applied"] is False
    assert result["confidence"] >= 0.7


def test_fixture_removal_stops_on_scale_mismatch():
    points = np.array([[x, y, z] for x in (0.0, 1.0) for y in (0.0, 1.0)
                       for z in (0.0, 1.0)])
    result = propose_fixture_removal(points, points, part_scale=1.0, fixture_scale=1.4)
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["removed_indices"] == []
    assert result["reason"] in {"WEAK_REGISTRATION", "AMBIGUOUS_REGISTRATION", "INSUFFICIENT_EVIDENCE"}


def test_fixture_different_source_units_can_describe_same_physical_size():
    fixture_mm = np.array([[x, y, z] for x in (-1., 1.) for y in (-1., 1.)
                           for z in (0., .2, .4, .6, .8, 1.)])
    part_mm = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5)
                        for z in np.linspace(0., 1., 11)])
    combined_mm = np.vstack([fixture_mm, part_mm])
    result = propose_fixture_removal(combined_mm, fixture_mm / 10,
                                     part_scale=1., fixture_scale=10.)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert len(result['removed_indices']) == len(fixture_mm)
    assert result['registration']['scale_applied'] is False


def test_fixture_removal_aligns_rotated_and_translated_fixture():
    rng = np.random.default_rng(17)
    fixture = np.column_stack([rng.uniform(-4, 4, 180), rng.uniform(-2, 2, 180), rng.uniform(0, 1, 180)])
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.]])
    placed = fixture @ rotation + np.array([12, 7, 0])
    part = np.column_stack([rng.uniform(10, 14, 600), rng.uniform(4, 10, 600), rng.uniform(2, 20, 600)])
    combined = np.vstack([placed, part])
    result = propose_fixture_removal(combined, fixture, part_scale=1., fixture_scale=1.)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert set(result['removed_indices']) == set(range(len(fixture)))
    assert result['unknown_regions'] and result['source_unchanged'] is True


def test_fixture_registration_handles_independently_sampled_meshes_in_same_frame(tmp_path):
    import trimesh
    from scan2cad_recovery.importers import load_scan
    stand = trimesh.creation.icosphere(subdivisions=1, radius=2)
    stand.apply_scale([1, 1.5, .6])
    detail = trimesh.creation.box(extents=[2, 3, 5])
    detail.apply_translation([0, 0, 7])
    part_path, stand_path = tmp_path / 'part.stl', tmp_path / 'stand.stl'
    part_path.write_bytes(trimesh.util.concatenate([stand, detail]).export(file_type='stl'))
    stand_path.write_bytes(stand.export(file_type='stl'))
    result = propose_fixture_removal(load_scan(part_path, 'stl'), load_scan(stand_path, 'stl'),
                                     part_scale=1., fixture_scale=1.)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert len(result['removed_indices']) > 0
    assert result['unknown_regions']


def test_fixture_registration_keeps_dense_target_correspondences():
    rng = np.random.default_rng(17)
    fixture = rng.uniform([-4, -2, 0], [4, 2, 1], size=(3000, 3))
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.]])
    part = rng.uniform([10, 4, 2], [14, 10, 20], size=(8000, 3))
    combined = np.vstack([fixture @ rotation + [12, 7, 0], part])
    result = propose_fixture_removal(combined, fixture, part_scale=1., fixture_scale=1.)
    assert result['status'] == 'REVIEW_REQUIRED'
    assert set(result['removed_indices']) == set(range(len(fixture)))


def test_fixture_grid_mask_matches_existing_exact_nearest_distances():
    rng = np.random.default_rng(4231)
    aligned = rng.uniform(-2.0, 2.0, size=(240, 3))
    tolerance = 0.025
    part = np.vstack([
        aligned + rng.normal(0.0, tolerance / 4, size=aligned.shape),
        aligned + [tolerance, 0.0, 0.0],
        aligned + [tolerance * 1.01, 0.0, 0.0],
        rng.uniform(-4.0, 4.0, size=(600, 3)),
    ])
    cells = {}
    for index, cell in enumerate(np.floor(aligned / tolerance).astype(np.int64)):
        cells.setdefault(tuple(cell), []).append(index)
    grid_removed = []
    part_grid = np.floor(part / tolerance).astype(np.int64)
    for index, (point, cell) in enumerate(zip(part, part_grid)):
        candidates = [
            candidate
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for dz in (-1, 0, 1)
            for candidate in cells.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ())
        ]
        if candidates and np.min(np.linalg.norm(aligned[candidates] - point, axis=1)) <= tolerance:
            grid_removed.append(index)

    exact_removed = np.flatnonzero(cKDTree(aligned).query(part, k=1, workers=1)[0] <= tolerance)
    np.testing.assert_array_equal(grid_removed, exact_removed)


def test_fixture_removal_rejects_two_plausible_placements():
    rng = np.random.default_rng(17)
    fixture = rng.uniform([-4, -2, 0], [4, 2, 1], size=(180, 3))
    part = rng.uniform([-8, -8, 4], [28, 8, 20], size=(600, 3))
    combined = np.vstack([fixture, fixture + [20, 0, 0], part])
    result = propose_fixture_removal(combined, fixture, part_scale=1., fixture_scale=1.)
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] == 'AMBIGUOUS_REGISTRATION'
    assert result['removed_indices'] == []


def test_fixture_removal_checks_alternative_even_after_strong_icp_match():
    rng = np.random.default_rng(17)
    fixture = rng.uniform([-4, -2, 0], [4, 2, 1], size=(180, 3))
    part = rng.uniform([-7, -2, 0], [-5, 2, 1], size=(600, 3))
    combined = np.vstack([fixture, fixture + [20, 0, 0], part])
    result = propose_fixture_removal(combined, fixture, part_scale=1., fixture_scale=1.)
    assert result['status'] == 'NEEDS_CLARIFICATION'
    assert result['reason'] == 'AMBIGUOUS_REGISTRATION'
    assert result['removed_indices'] == []


def test_fixture_removal_stops_when_registration_is_weak_or_overlap_ambiguous():
    fixture = np.array([[x, y, z] for x in (0., 1.) for y in (0., 1.) for z in (0., 1.)])
    far = fixture * np.array([5.0, 1.0, 0.35])
    weak = propose_fixture_removal(far, fixture, part_scale=1.0, fixture_scale=1.0)
    assert weak["status"] == "NEEDS_CLARIFICATION"
    assert weak["removed_indices"] == []

    ambiguous = propose_fixture_removal(np.vstack([fixture, fixture]), fixture,
                                        part_scale=1.0, fixture_scale=1.0)
    assert ambiguous["status"] == "NEEDS_REVIEW"
    assert ambiguous["uncertainty"]
    assert ambiguous["removed_indices"] == []


def test_mirror_completion_is_proposal_and_respects_excluded_detail():
    half = np.array([[x, y, z] for x in (0.0, 0.5, 1.0)
                     for y in (-0.2, 0.2) for z in (-0.2, 0.2)])
    result = propose_mirror_completion(
        half, plane_point=[0.0, 0.0, 0.0], plane_normal=[1.0, 0.0, 0.0],
        excluded_regions=[{"center": [0.5, 0.0, 0.0], "radius": 0.15}],
    )
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["added_points"]
    assert result["excluded_regions"]
    assert result["added_count"] == len(result["added_points"])
    assert result["unknown_regions"]
    assert result["unknown_regions"][0]["kind"] == "inferred_mirror_region"
    assert result["unknown_regions"][0]["directly_scanned"] is False
    assert result["added_preview"]
    assert len(result["added_preview"]) <= 128
    assert result["source_unchanged"] is True
    with pytest.raises(ValueError, match="SYMMETRY_CONFIRMATION_REQUIRED"):
        apply_mirror_completion(half, result, confirmed=False)
    completed = apply_mirror_completion(half, result, confirmed=True)
    assert len(completed) > len(half)
    assert np.array_equal(half[:, 0], np.array([0., 0., 0., 0., .5, .5, .5, .5, 1., 1., 1., 1.]))


def test_automatic_mirror_plane_asks_when_pca_has_no_symmetry_evidence():
    asymmetric = np.array([
        [x, y, z]
        for x, y, z in ((0, 0, 0), (1, 0, 0), (2, 0.2, 0),
                        (0, 1, 0), (1, 1.4, 0), (2, 1.8, 0.3),
                        (0.1, 0, 1), (1.3, 0.4, 1.2), (2.1, 1.7, 1.5),
                        (0, 2, 2), (1.7, 2.2, 2.4), (2.3, 0.7, 2.1))
    ])

    result = propose_mirror_completion(asymmetric)

    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["question"]
    assert result["candidate_created"] is False
    assert result["confidence"] is None or result["confidence"] < 0.7


def test_automatic_mirror_plane_finds_supported_plane_without_duplicate_fill():
    half = np.array([
        [x, y, z]
        for x in (0.2, 0.6, 1.0)
        for y, z in ((0, 0), (0.5, 0), (0, 0.8), (0.5, 1.0), (0.2, 0.3), (0.7, 0.4))
    ])
    symmetric = np.vstack([half, half * np.array([-1, 1, 1])])

    result = propose_mirror_completion(symmetric)

    assert result["status"] == "NEEDS_REVIEW"
    assert result["reason"] == "NO_MISSING_SURFACE"
    assert result["plane"]["normal"] == pytest.approx([1, 0, 0])
    assert result["symmetry_support_ratio"] == pytest.approx(1.0)
    assert result["added_count"] == 0
    assert result["candidate_created"] is False


def test_rotational_cross_detects_offset_axis_and_returns_editable_gizmo():
    axis = np.array([2.0, -1.0, 0.0])
    points = []
    for z in np.linspace(-2.0, 2.0, 17):
        for angle in np.linspace(0.0, 2 * np.pi, 24, endpoint=False):
            points.append(axis + [np.cos(angle), np.sin(angle), z])
    result = propose_rotational_symmetry(np.array(points), gizmo="cross")
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["gizmo"] == "cross"
    assert np.allclose(result["axis"]["origin"][:2], axis[:2], atol=0.15)
    assert result["confidence"] > 0.75
    assert result["added_count"] == 0
    assert result["repair_available"] is False
    assert result["source_unchanged"] is True
    assert np.allclose(result["initial_axis"]["origin"], np.mean(points, axis=0))
    assert result["sector_point_counts"] and len(result["sector_point_counts"]) == 4
    assert result["sector_profile_similarity"] and len(result["sector_profile_similarity"]) == 4
    assert "translation" in result["suggested_adjustment"]
    assert len(result["suggested_adjustment"]["rotation_degrees"]) == 3
    rx, ry, rz = np.radians(result["suggested_adjustment"]["rotation_degrees"])
    rotate_x = np.array([[1, 0, 0], [0, np.cos(rx), -np.sin(rx)], [0, np.sin(rx), np.cos(rx)]])
    rotate_y = np.array([[np.cos(ry), 0, np.sin(ry)], [0, 1, 0], [-np.sin(ry), 0, np.cos(ry)]])
    rotate_z = np.array([[np.cos(rz), -np.sin(rz), 0], [np.sin(rz), np.cos(rz), 0], [0, 0, 1]])
    expected_direction = rotate_z @ rotate_y @ rotate_x @ result["initial_axis"]["direction"]
    assert result["axis"]["direction"] == pytest.approx(expected_direction, abs=1e-6)


def test_rotational_cross_reports_four_sector_imbalance_and_corrects_gizmo_offset():
    points = []
    for z in np.linspace(-3, 3, 25):
        for angle in np.linspace(0, 2 * np.pi, 16, endpoint=False):
            # Sampling density varies by sector, but object profile remains circular.
            repeat = 4 if 0 <= angle < np.pi / 2 else 1
            points.extend([[0.35 + np.cos(angle), -0.2 + np.sin(angle), z]] * repeat)
    result = propose_rotational_symmetry(np.asarray(points), gizmo="cross")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["reason"] == "FOUR_SECTOR_IMBALANCE"
    assert result["question"]
    assert result["gizmo_center"]["origin"] == pytest.approx(np.mean(points, axis=0))
    # The score compares observed point distributions, not the ideal cylinder;
    # uneven sampling must not be presented as a near-perfect profile match.
    assert result["four_sector_similarity"] < 0.8
    assert max(result["sector_point_counts"]) > min(result["sector_point_counts"])
    # Initial cross is centered on the scan; suggested correction moves toward its axis.
    moved = np.asarray(result["gizmo_center"]["origin"]) + np.asarray(result["suggested_adjustment"]["translation"])
    assert np.linalg.norm(moved[:2] - [0.35, -0.2]) < np.linalg.norm(np.mean(points, axis=0)[:2] - [0.35, -0.2])


def test_missing_quadrant_is_not_hidden_by_automatic_cross_adjustment():
    points = np.array([[np.cos(angle), np.sin(angle), z]
                       for z in np.linspace(-2, 2, 17)
                       for angle in np.linspace(0, 2*np.pi, 24, endpoint=False)
                       if angle < 1.5*np.pi])
    result = propose_rotational_symmetry(points, gizmo="cross")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["reason"] == "FOUR_SECTOR_IMBALANCE"
    assert result["sector_balance"] < 0.35
    assert result["candidate_created"] is False


def test_cross_fit_cannot_move_axis_to_hide_source_supported_missing_patch():
    points = np.array([[np.cos(angle), np.sin(angle), z]
                       for z in np.linspace(-2, 2, 17)
                       for angle in np.linspace(0, 2*np.pi, 24, endpoint=False)
                       if not (np.isclose(z, -1.75) and angle >= 1.5*np.pi)])
    result = propose_rotational_symmetry(points, gizmo="cross")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["reason"] == "AUTO_FIT_HIDES_MISSING_SECTORS"
    assert result["question"]
    assert result["candidate_created"] is False


def test_rotational_symmetry_refuses_ambiguous_intent_and_requires_confirmed_axis():
    points = np.array([[x, y, z] for x in (-1., 1.) for y in (-1., 1.)
                       for z in (-1., 1.)])
    result = propose_rotational_symmetry(points, gizmo="line")
    assert result["status"] == "NEEDS_CLARIFICATION"
    assert result["question"]
    assert result["candidate_created"] is False


def test_rotational_preview_combines_independent_sector_profiles():
    from scan2cad_recovery.scan_cleaning import _basis, _rotational_added_points
    axis=np.array([0.,0.,1.]);first,second=_basis(axis)
    points=[]
    for sector, (height, radius, count) in enumerate([(0.49,10.49,15),(0.10,10.10,3),(0.11,10.11,3)]):
        angle=(sector+.5)*np.pi/2
        point=height*axis+radius*(np.cos(angle)*first+np.sin(angle)*second)
        points.extend([point.copy() for _ in range(count)])
    points.append(160*axis+120*first)
    source=np.asarray(points)
    result=_rotational_added_points(source,axis_origin=[0,0,0],axis_direction=axis)
    assert result.shape==(1,3)
    assert result[0] @ axis == pytest.approx(.11)
    assert np.linalg.norm(result[0]-(result[0] @ axis)*axis) == pytest.approx(10.11)
    reordered=_rotational_added_points(source[::-1],axis_origin=[0,0,0],axis_direction=axis)
    assert reordered == pytest.approx(result)


def test_rotational_preview_is_invariant_to_origin_movement_along_same_axis():
    from scan2cad_recovery.scan_cleaning import _basis, _rotational_added_points
    axis=np.array([0.,0.,1.]);first,second=_basis(axis)
    points=[]
    for sector, (height, radius) in enumerate([(0.49,10.49),(0.10,10.10),(0.11,10.11)]):
        angle=(sector+.5)*np.pi/2
        point=height*axis+radius*(np.cos(angle)*first+np.sin(angle)*second)
        points.extend([point.copy() for _ in range(4)])
    points.append(160*axis+120*first)
    source=np.asarray(points)
    base=_rotational_added_points(source,axis_origin=[0,0,0],axis_direction=axis)
    shifted=_rotational_added_points(source,axis_origin=[0,0,-.3],axis_direction=axis)
    assert base.shape==(1,3)
    assert shifted.shape == base.shape
    assert shifted == pytest.approx(base)
    reversed_axis=_rotational_added_points(source,axis_origin=[0,0,0],axis_direction=-axis)
    assert reversed_axis.shape == base.shape
    assert reversed_axis == pytest.approx(base)


def test_confirmed_rotational_profile_adds_only_supported_missing_sectors():
    points = []
    for h in np.linspace(-2, 2, 17):
        for angle in np.linspace(0, 2 * np.pi, 24, endpoint=False):
            if not (np.isclose(h, -1.75) and angle >= 1.5 * np.pi):
                points.append([np.cos(angle), np.sin(angle), h])
    source = np.asarray(points)
    proposal = propose_rotational_symmetry(
        source, gizmo="line", axis_origin=[0, 0, 0], axis_direction=[0, 0, 1],
    )
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["added_count"] > 0
    assert proposal["added_preview"]
    assert len(proposal["added_preview"]) <= 128
    assert proposal["unknown_regions"]
    assert proposal["unknown_regions"][0]["directly_scanned"] is False
    result, added = apply_rotational_completion(
        source, axis_origin=[0, 0, 0], axis_direction=[0, 0, 1], confirmed=True,
    )
    assert proposal["added_count"] == added
    assert added > 0
    assert len(result) == len(source) + added
    with pytest.raises(ValueError, match="SYMMETRY_CONFIRMATION_REQUIRED"):
        apply_rotational_completion(source, axis_origin=[0, 0, 0],
                                    axis_direction=[0, 0, 1], confirmed=False)


def test_rotational_completion_does_not_use_protected_points_as_evidence():
    points = np.asarray([[np.cos(a), np.sin(a), z]
                         for z in (-2., -1., 1., 2.)
                         for a in (0.1, 1.7, 3.3)])
    _, baseline = apply_rotational_completion(points, axis_origin=[0,0,0],
                                              axis_direction=[0,0,1], confirmed=True)
    protected = [{'center':[np.cos(.1),np.sin(.1),-1.], 'radius':.05}]
    result, count = apply_rotational_completion(points, axis_origin=[0,0,0],
        axis_direction=[0,0,1], excluded_regions=protected, confirmed=True)
    assert baseline == 4
    assert count == 3
    assert np.array_equal(result[:len(points)], points)


def test_rotational_completion_rejects_invalid_protected_region():
    points = np.asarray([[np.cos(a), np.sin(a), z]
                         for z in (-2., -1., 1., 2.)
                         for a in (0.1, 1.7, 3.3)])
    with pytest.raises(ValueError, match='INVALID_PROTECTED_REGION'):
        apply_rotational_completion(points, axis_origin=[0,0,0], axis_direction=[0,0,1],
                                    excluded_regions=[{'center':[0,0,0], 'radius':-1}], confirmed=True)


def test_protected_outlier_does_not_change_rotational_profile_resolution():
    points = np.asarray([[np.cos(a), np.sin(a), z]
                         for z in (-2., -1., 1., 2.)
                         for a in (0.1, 1.7, 3.3)])
    expected, count = apply_rotational_completion(points, axis_origin=[0,0,0],
                                                  axis_direction=[0,0,1], confirmed=True)
    extended = np.vstack([points, [1000., 0., 1000.]])
    result, protected_count = apply_rotational_completion(extended, axis_origin=[0,0,0],
        axis_direction=[0,0,1], excluded_regions=[{'center':[1000,0,1000], 'radius':1}], confirmed=True)
    assert protected_count == count
    assert np.allclose(result[len(extended):], expected[len(points):])


def test_protected_geometry_does_not_change_automatic_rotational_axis():
    points = np.array([[np.cos(angle),np.sin(angle),z]
                       for z in np.linspace(-2,2,17)
                       for angle in np.linspace(0,2*np.pi,24,endpoint=False)])
    baseline = propose_rotational_symmetry(points, gizmo='line')
    extra = np.array([[20.+.1*np.cos(a),.1*np.sin(a),z]
                      for z in np.linspace(-1,1,5) for a in np.linspace(0,2*np.pi,12,endpoint=False)])
    proposal = propose_rotational_symmetry(np.vstack([points,extra]), gizmo='line',
        excluded_regions=[{'center':[20,0,0], 'radius':2}])
    assert proposal['status'] == baseline['status'] == 'REVIEW_REQUIRED'
    assert proposal['axis']['origin'] == pytest.approx(baseline['axis']['origin'], abs=1e-8)
    assert abs(np.dot(proposal['axis']['direction'],baseline['axis']['direction'])) == pytest.approx(1.)
    assert proposal['confidence'] == pytest.approx(baseline['confidence'])
    assert proposal['sector_point_counts'] == baseline['sector_point_counts']


def test_rotational_axis_stops_when_protected_regions_leave_too_little_evidence():
    points = np.array([[np.cos(a),np.sin(a),z] for z in (-1.,1.)
                       for a in np.linspace(0,2*np.pi,12,endpoint=False)])
    proposal = propose_rotational_symmetry(points, excluded_regions=[{'center':[0,0,0], 'radius':3}])
    assert proposal['status'] == 'NEEDS_CLARIFICATION'
    assert proposal['reason'] == 'INSUFFICIENT_UNPROTECTED_POINTS'
    assert proposal['question'] and not proposal['candidate_created']


def test_cross_automatically_finds_rotational_axis_when_part_is_short_and_recenters():
    points = []
    for z, radius in zip(np.linspace(-0.45, 0.45, 7),
                         [0.35, 0.55, 1.35, 1.35, 0.55, 0.55, 0.35]):
        for angle in np.linspace(0, 2 * np.pi, 48, endpoint=False):
            points.append([radius * np.cos(angle) + 0.12,
                           radius * np.sin(angle) - 0.08, z + 0.2])
    source = np.asarray(points)

    proposal = propose_rotational_symmetry(source, gizmo="cross")

    assert proposal["status"] == "REVIEW_REQUIRED"
    assert np.allclose(np.abs(proposal["axis"]["direction"]), [0, 0, 1], atol=0.08)
    assert np.allclose(proposal["initial_axis"]["origin"], source.mean(axis=0), atol=1e-8)
    assert np.allclose(proposal["axis"]["origin"], [0.12, -0.08, 0.2], atol=0.04)
    assert proposal["candidate_created"] is False
    assert proposal["source_unchanged"] is True


def test_fixture_mask_edits_cannot_remove_points_outside_preview():
    cloud = np.array([[x, y, z] for x in (0., 1.) for y in (0., 1.) for z in (0., 1.)])
    proposal = {"status": "REVIEW_REQUIRED", "candidate_created": False,
                "removed_indices": [0, 1, 2]}
    derived, removed = apply_fixture_removal(cloud, proposal, [0, 2])
    assert len(derived) == len(cloud) - 2
    assert removed.tolist() == [0, 2]
    with pytest.raises(ValueError, match="REMOVAL_SELECTION_OUTSIDE_PROPOSAL"):
        apply_fixture_removal(cloud, proposal, [7])
    assert len(cloud) == 8
