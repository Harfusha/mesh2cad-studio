"""Tests for General Arbitrary B-Rep Scan-to-CAD Reconstruction Engine."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery.general_reconstruction import (
    reconstruct_arbitrary_scan,
    detect_geometric_primitives,
    HAS_OCP,
)
from scan2cad_recovery import general_reconstruction
from scan2cad_recovery import planar_patches
from scan2cad_recovery.cli import main as cli_main

FANDISK = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / "fandisk.ply"


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE is required for STEP reconstruction")
def test_open_surface_candidate_reuses_its_planar_patch_fit(tmp_path, monkeypatch):
    import trimesh

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    mesh = mesh.subdivide()
    mesh.update_faces(mesh.face_normals[:, 2] < 0.9)
    source = tmp_path / "open_box.stl"
    source.write_bytes(mesh.export(file_type="stl"))

    original_grouping = general_reconstruction.group_coplanar_triangle_patches
    grouping_calls = []

    def count_grouping_calls(*args, **kwargs):
        grouping_calls.append(kwargs.copy())
        return original_grouping(*args, **kwargs)

    monkeypatch.setattr(
        general_reconstruction, "group_coplanar_triangle_patches", count_grouping_calls
    )
    result = reconstruct_arbitrary_scan(
        source,
        tmp_path / "candidate",
        scale_mm=1.0,
        max_faces=len(mesh.faces) + 1,
        planar_patch_tolerance_mm=0.01,
    )

    assert len(grouping_calls) == 1
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["planar_patch_aggregation"]["patch_count"] > 0


def test_planar_fit_skips_when_maximum_possible_reduction_is_below_export_gate(monkeypatch):
    vertices = [
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [2, 0, 0],
    ]
    faces = [[0, 1, 2], [1, 3, 2], [1, 4, 3]]
    for index in range(97):
        base = len(vertices)
        x = 10.0 + index * 2.0
        vertices.extend([[x, 0, 0], [x + 1, 0, 0], [x, 1, 0]])
        faces.append([base, base + 1, base + 2])

    def fitting_must_be_skipped(_faces):
        raise AssertionError("patch loops are useless below the CAD face-reduction gate")

    monkeypatch.setattr(planar_patches, "_boundary_loops", fitting_must_be_skipped)
    result = planar_patches.group_coplanar_triangle_patches(
        np.asarray(vertices, dtype=float),
        np.asarray(faces, dtype=np.int64),
        tolerance=1e-6,
        minimum_faces=3,
        minimum_export_reduction_ratio=0.1,
    )

    assert result == []


def test_primitive_detection_finds_plane_independent_of_world_orientation():
    normal = np.asarray((1.0, 1.0, 1.0), dtype=float)
    normal /= np.linalg.norm(normal)
    axis = np.asarray([1.0, -1.0, 0.0])
    axis /= np.linalg.norm(axis)
    other = np.cross(normal, axis)
    vertices = np.asarray([[0.0, 0.0, 0.0], axis, other, axis + other])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]])

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["planar_faces"]) == 1
    detected = np.asarray(result["planar_faces"][0]["normal"])
    assert abs(float(detected @ normal)) == pytest.approx(1.0, abs=1e-8)
    assert result["planar_faces"][0]["face_count"] == 2


def test_primitive_detection_keeps_disconnected_parallel_planes_separate():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0],
        [0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0], [1.0, 1.0, 1.0],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2], [4, 5, 6], [5, 7, 6]])

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["planar_faces"]) == 2
    offsets = sorted(plane["distance_mm"] for plane in result["planar_faces"])
    assert offsets == pytest.approx([0.0, 1.0])
    assert all(plane["face_count"] == 2 for plane in result["planar_faces"])


def test_primitive_detection_finds_cylindrical_side_and_reports_fit_confidence():
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces[side], dtype=np.int64)

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["cylindrical_patches"]) == 1
    cylinder = result["cylindrical_patches"][0]
    assert cylinder["radius_mm"] == pytest.approx(5.0, abs=0.02)
    assert cylinder["fit_residual_mm"] < 0.02
    assert cylinder["angular_coverage_degrees"] > 350
    assert 0.8 <= cylinder["confidence"] <= 1.0
    assert cylinder["status"] == "PROPOSED"
    assert cylinder["fit_kind"] == "SAMPLED_ESTIMATE"


def test_primitive_detection_marks_short_cylindrical_arc_uncertain():
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    centers = np.asarray(mesh.triangles_center, dtype=float)
    angles = np.mod(np.arctan2(centers[:, 1], centers[:, 0]), 2.0 * np.pi)
    arc = (angles < np.deg2rad(95.0)) & (np.abs(mesh.face_normals[:, 2]) < 0.1)

    result = detect_geometric_primitives(
        np.asarray(mesh.vertices, dtype=float), np.asarray(mesh.faces[arc], dtype=np.int64)
    )

    assert len(result["cylindrical_patches"]) == 1
    cylinder = result["cylindrical_patches"][0]
    assert cylinder["angular_coverage_degrees"] < 120
    assert cylinder["status"] == "UNCERTAIN"
    assert cylinder["confidence"] < 0.65


def test_primitive_detection_does_not_call_sphere_a_cylinder():
    import trimesh

    mesh = trimesh.creation.icosphere(subdivisions=2, radius=5.0)

    result = detect_geometric_primitives(
        np.asarray(mesh.vertices, dtype=float), np.asarray(mesh.faces, dtype=np.int64)
    )

    assert result["cylindrical_patches"] == []


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_open_cylindrical_scan_exports_fit_as_uncertified_cad_ir(tmp_path):
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=24)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    mesh.update_faces(side)
    source = tmp_path / "open-cylinder.ply"
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))

    result = reconstruct_arbitrary_scan(
        source, tmp_path / "open-cylinder-output", cylindrical_patch_tolerance_mm=0.05
    )

    assert result["candidate_kind"] == "OPEN_SURFACE"
    cad_ir = json.loads(Path(result["files"]["cad_json"]).read_text(encoding="utf-8"))
    cylinder = cad_ir["primitives"]["cylindrical_patches"][0]
    assert cylinder["status"] == "PROPOSED"
    assert cylinder["fit_kind"] == "SAMPLED_ESTIMATE"
    assert cad_ir["parameters"]["detected_cylinders_count"] == 1
    assert cad_ir["parameters"]["surface_representation"] == "ANALYTIC_CYLINDER"
    assert cad_ir["parameters"]["face_count"] == len(mesh.faces)
    assert cad_ir["parameters"]["exported_face_count"] == 1
    validation = json.loads(Path(result["files"]["validation"]).read_text(encoding="utf-8"))
    assert validation["step_roundtrip_valid"] is True
    assert validation["unknown_regions"][0]["status"] == "UNKNOWN"


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_noisy_cylindrical_scan_falls_back_to_triangle_faces(tmp_path):
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=24)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    mesh.update_faces(side)
    vertices = np.asarray(mesh.vertices, dtype=float)
    radial = vertices[:, :2] / np.maximum(np.linalg.norm(vertices[:, :2], axis=1, keepdims=True), 1e-12)
    vertices[:, :2] += radial * np.random.default_rng(7).normal(0.0, 0.15, len(vertices))[:, None]
    mesh.vertices = vertices
    source = tmp_path / "noisy-open-cylinder.ply"
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))

    result = reconstruct_arbitrary_scan(source, tmp_path / "noisy-open-cylinder-output")

    assert result["candidate_kind"] == "OPEN_SURFACE"
    cad_ir = json.loads(Path(result["files"]["cad_json"]).read_text(encoding="utf-8"))
    assert cad_ir["primitives"]["cylindrical_patches"][0]["status"] == "UNCERTAIN"
    assert cad_ir["parameters"]["surface_representation"] == "TRIANGULATED_FALLBACK"
    assert cad_ir["parameters"]["face_count"] == len(mesh.faces)


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_reconstruct_closed_triangle_scan_produces_one_valid_solid(tmp_path):
    import trimesh
    mesh=trimesh.creation.icosphere(subdivisions=2,radius=10.)
    source=tmp_path/'closed-scan.ply'
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh,encoding='binary_little_endian'))

    result=reconstruct_arbitrary_scan(source,tmp_path/'closed-output',scale_mm=1.)

    assert result['status']=='SUCCESS'
    assert result['candidate_kind']=='SOLID'
    assert result['solid_count']==1
    assert result['volume_mm3']>0
    assert Path(result['files']['step']).is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_reconstruct_arbitrary_fandisk(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "fandisk_out"
    res = reconstruct_arbitrary_scan(FANDISK, out)

    assert res["status"] == "SUCCESS"
    assert res["is_valid"] is True
    assert res["volume_mm3"] > 0
    assert (out / "model.step").is_file()
    assert (out / "model.step").stat().st_size > 1000
    assert (out / "model.stl").is_file()
    assert (out / "model.cad.json").is_file()
    assert (out / "model.py").is_file()
    assert (out / "validation.json").is_file()

    val_data = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert val_data["status"] == "VALID"
    assert val_data["solid_count"] == 1


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_cli_general_arbitrary_scan(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "cli_out"
    ret = cli_main([
        str(FANDISK),
        "--output", str(out),
        "--family", "GENERAL_ARBITRARY",
        "--confirm-scale",
        "--confirm-cad",
    ])
    assert ret == 0
    assert (out / "model.step").is_file()
    assert (out / "model.cad.json").is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_api_arbitrary_object_e2e(fixture_client):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    client, root = fixture_client
    # 1. Create project
    proj_resp = client.post("/api/v1/projects", json={"name": "Fandisk Arbitrary Test"})
    assert proj_resp.status_code == 201, proj_resp.text
    pid = proj_resp.json()["id"]

    # 2. Upload real fandisk PLY
    upload_resp = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=fandisk.ply",
        content=FANDISK.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    aid = upload_resp.json()["asset_id"]

    # 3. Calibrate
    cal_resp = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "fandisk-mm-direct",
            "user_confirmed": True,
        },
    )
    assert cal_resp.status_code == 200, cal_resp.text

    # 4. Propose automatic PCA frame
    prop_frame = client.post(f"/api/v1/projects/{pid}/frame/{aid}/propose")
    assert prop_frame.status_code == 200, prop_frame.text
    frame_data = prop_frame.json()
    assert frame_data["status"] == "PROPOSED_PENDING_CONFIRMATION"

    # 5. Analyze as GENERAL_ARBITRARY
    analyze_resp = client.post(
        f"/api/v1/projects/{pid}/analyze",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "family": "GENERAL_ARBITRARY",
        },
    )
    assert analyze_resp.status_code == 201, analyze_resp.text
    proposal = analyze_resp.json()
    assert proposal["family"] == "GENERAL_ARBITRARY"
    assert "bbox_x" in proposal["parameters"]
    assert "bbox_y" in proposal["parameters"]
    assert "bbox_z" in proposal["parameters"]
    assert "point_count" in proposal["parameters"]

    # 6. Build General CAD B-Rep Solid Candidate
    build_resp = client.post(
        f"/api/v1/projects/{pid}/cad/build/general",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            **proposal["parameters"],
        },
    )
    assert build_resp.status_code == 201, build_resp.text
    cand = build_resp.json()
    assert "model.step" in cand["artifacts"]
    assert "model.stl" in cand["artifacts"]
    assert cand["validation"]["status"] in ("VALID", "INSUFFICIENT_DATA")

    # 7. Verify step download
    dl_resp = client.get(cand["artifacts"]["model.step"]["url"])
    assert dl_resp.status_code == 200
    assert len(dl_resp.content) > 10_000


def test_face_component_count_does_not_require_optional_networkx(monkeypatch):
    import sys
    import trimesh

    mesh = trimesh.util.concatenate([trimesh.creation.box(), trimesh.creation.box()])
    monkeypatch.setitem(sys.modules, "networkx", None)

    assert general_reconstruction._count_face_components(mesh) == 2

