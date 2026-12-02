from pathlib import Path
import json

import pytest
import numpy as np

from scan2cad_recovery.importers import ScanError
from scan2cad_recovery.multiscan_workflow import (
    _MeshMergeFallback,
    _checked_merged_face_count,
    _checked_merged_vertex_count,
    _multiscan_preview,
    _validate_staged_multiscan_ply,
    multiscan_adjust,
    multiscan_status,
    propose_multiscan,
    confirm_multiscan,
)
from scan2cad_recovery.store import Conflict, Corrupt, Store, ident, utc

pytestmark = pytest.mark.unit


def _ascii_mesh(vertex_count=3, face_count=1):
    rows = [
        "ply",
        "format ascii 1.0",
        f"element vertex {vertex_count}",
        "property float x",
        "property float y",
        "property float z",
        f"element face {face_count}",
        "property list uchar int vertex_indices",
        "end_header",
    ]
    rows.extend(["0 0 0", "1 0 0", "0 1 0"][:vertex_count])
    rows.extend(["3 0 1 2"][:face_count])
    return ("\n".join(rows) + "\n").encode("ascii")


def test_merged_mesh_limits_match_scan_reimport_contract(monkeypatch):
    import scan2cad_recovery.multiscan_workflow as workflow

    monkeypatch.setattr(workflow, "MAX_MULTISCAN_FACES", 3)
    monkeypatch.setattr(workflow, "MAX_MULTISCAN_VERTICES", 4)
    assert _checked_merged_face_count([2, 1]) == 3
    assert _checked_merged_vertex_count([3, 1]) == 4
    with pytest.raises(ValueError, match="MULTISCAN_FACE_COUNT_LIMIT"):
        _checked_merged_face_count([2, 2])
    with pytest.raises(ValueError, match="MULTISCAN_VERTEX_COUNT_LIMIT"):
        _checked_merged_vertex_count([3, 2])


def test_two_1_5m_face_sources_fail_before_merged_mesh_allocation():
    with pytest.raises(ValueError, match="MULTISCAN_FACE_COUNT_LIMIT"):
        _checked_merged_face_count([1_500_000, 1_500_000])


def test_preview_requires_explicit_unresolved_transforms():
    rows = [
        {"asset_id": f"asset-{index}", "points": np.array([[index, 0.0, 0.0]]), "scale": 1.0}
        for index in range(3)
    ]
    transforms = [np.eye(4).tolist(), np.eye(4).tolist()]
    with pytest.raises(Corrupt, match="MULTISCAN_TRANSFORM_SOURCE_MISMATCH"):
        _multiscan_preview(rows, transforms)

    preview = _multiscan_preview(rows, [*transforms, None])

    assert preview["alignment_state"] == "PARTIAL"
    assert preview["aligned_asset_ids"] == ["asset-0", "asset-1"]
    assert preview["unresolved_asset_ids"] == ["asset-2"]
    assert preview["alignment_views"][2]["status"] == "UNRESOLVED"
    assert preview["alignment_views"][2]["transform_4x4"] is None
    assert preview["display_points"] == [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]


@pytest.mark.parametrize("view_count,failed_index", [(3, 2), (4, 3), (8, 5)])
def test_partial_alignment_survives_reopen_and_keeps_all_later_views_unresolved(
    tmp_path: Path, monkeypatch, view_count: int, failed_index: int,
):
    import scan2cad_recovery.multiscan_workflow as workflow

    store = Store(tmp_path)
    project_id = ident("project")
    asset_ids = [ident("asset") for _ in range(view_count)]
    rows = [
        {
            "asset_id": asset_id,
            "sha256": f"{index:064x}",
            "original_name": f"view-{index}.ply",
            "scale": 1.0,
            "points": np.array([[index, 0.0, 0.0], [index, 1.0, 0.0], [index, 0.0, 1.0]]),
        }
        for index, asset_id in enumerate(asset_ids)
    ]
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "partial alignment", 5, utc()),
        )

    monkeypatch.setattr(workflow, "_assets", lambda *_: (rows, None))
    monkeypatch.setattr(workflow, "_surface_summary", lambda *_: {"status": "PARTIAL"})

    def align(reference, moving):
        moving_index = int(round(float(moving[0, 0])))
        reference_index = int(round(float(reference[0, 0])))
        # Disconnect the suffix from the anchored component, rather than
        # assuming that a failed earlier view blocks unrelated later views.
        if (reference_index < failed_index) != (moving_index < failed_index):
            return {"status": "UNRESOLVED", "reason": "LOW_OVERLAP", "matrix": None,
                    "confidence": 0.1}
        return {"status": "ALIGNED", "reason": None, "matrix": np.eye(4).tolist(),
                "confidence": 0.9}

    monkeypatch.setattr(workflow, "propose_pairwise_alignment", align)
    proposal = propose_multiscan(store, project_id, 5, asset_ids)

    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["candidate_created"] is False
    assert proposal["next_action"] == "ADJUST_UNRESOLVED_VIEWS"
    assert proposal["unresolved_asset_ids"] == asset_ids[failed_index:]
    assert proposal["preview"]["alignment_state"] == "PARTIAL"

    # A fresh Store instance models process restart: pending state lives in SQLite.
    reopened = Store(tmp_path)
    state = multiscan_status(reopened, project_id, proposal["workflow_id"])
    assert len(state["alignment_views"]) == view_count
    assert state["unresolved_asset_ids"] == asset_ids[failed_index:]
    assert all(view["transform_4x4"] is None
               for view in state["alignment_views"][failed_index:])

    adjusted = multiscan_adjust(
        reopened, project_id, proposal["workflow_id"], proposal["revision"],
        asset_ids[failed_index], [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
    )
    assert adjusted["unresolved_asset_ids"] == asset_ids[failed_index + 1:]
    resumed = multiscan_status(reopened, project_id, proposal["workflow_id"])
    assert resumed["alignment_views"][failed_index]["status"] == "USER_ADJUSTED"
    if failed_index + 1 < view_count:
        with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
            confirm_multiscan(
                reopened, project_id, proposal["workflow_id"], adjusted["revision"], True
            )


def test_staged_mesh_is_validated_by_actual_ply_import_contract(tmp_path: Path):
    staged = tmp_path / "merged.ply"
    staged.write_bytes(_ascii_mesh())
    assert _validate_staged_multiscan_ply(staged) == {
        "point_count": 3,
        "face_count": 1,
    }


def test_staged_mesh_rejects_truncated_face_before_publish(tmp_path: Path):
    staged = tmp_path / "merged.ply"
    staged.write_bytes(_ascii_mesh().rsplit(b"3 0 1 2", 1)[0] + b"3 0 1\n")
    with pytest.raises(ScanError):
        _validate_staged_multiscan_ply(staged)


def test_staged_mesh_rejects_vertex_count_above_reimport_limit(tmp_path: Path):
    staged = tmp_path / "merged.ply"
    staged.write_bytes(_ascii_mesh(vertex_count=500_001, face_count=0))
    with pytest.raises(ScanError, match="POINT_COUNT_LIMIT"):
        _validate_staged_multiscan_ply(staged)


def test_mesh_limit_fallback_publishes_point_scan_with_provenance(tmp_path: Path, monkeypatch):
    import scan2cad_recovery.multiscan_workflow as workflow_module

    store = Store(tmp_path)
    project_id = ident("project")
    workflow_id = ident("workflow")
    source_ids = [ident("asset"), ident("asset")]
    source_hashes = ["a" * 64, "b" * 64]
    identity = np.eye(4).tolist()
    payload = {
        "sources": [
            {"asset_id": asset_id, "sha256": digest, "original_name": f"{index}.ply"}
            for index, (asset_id, digest) in enumerate(zip(source_ids, source_hashes))
        ],
        "transforms": [identity, identity],
        "unresolved_asset_ids": [],
        "unknown_regions": "Unobserved geometry remains unknown.",
    }
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "mesh-limit-test", 5, utc()),
        )
        for index, (asset_id, digest) in enumerate(zip(source_ids, source_hashes)):
            connection.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (asset_id, project_id, "ply", f"raw/source-{index}.ply", digest,
                 f"source-{index}.ply", utc()),
            )
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, project_id, "MULTISCAN_REGISTRATION", "REVIEW_REQUIRED",
             "MULTISCAN_REVIEW", json.dumps(payload), utc(), utc()),
        )

    rows = [
        {
            "asset_id": asset_id,
            "sha256": digest,
            "original_name": f"source-{index}.ply",
            "scale": 1.0,
            "points": np.array([[float(index), 0, 0], [float(index), 1, 0], [float(index), 0, 1]]),
            "surface_mesh": {"vertices": np.zeros((3, 3)), "faces": np.array([[0, 1, 2]])},
        }
        for index, (asset_id, digest) in enumerate(zip(source_ids, source_hashes))
    ]
    monkeypatch.setattr(workflow_module, "_assets", lambda *_: (rows, None))
    monkeypatch.setattr(workflow_module, "_surface_summary", lambda *_: {"status": "READY"})
    monkeypatch.setattr(
        workflow_module,
        "_merge_observed_meshes",
        lambda *_: (_ for _ in ()).throw(_MeshMergeFallback("MULTISCAN_FACE_COUNT_LIMIT")),
    )

    result = confirm_multiscan(store, project_id, workflow_id, 5, True)
    derived = store.path(project_id, f"raw/{result['derived_asset_id']}.ply")
    imported_points = workflow_module.load_scan(derived, "ply")

    assert result["mesh_representation"] == "SAMPLED_POINT_CLOUD"
    assert result["mesh_fallback_reason"] == "MULTISCAN_FACE_COUNT_LIMIT"
    assert result["merged_point_count"] == len(imported_points)
    assert result["merged_face_count"] == 0
    assert b"sampling_provenance=" in derived.read_bytes()
    with store.connect() as connection:
        saved_sources = connection.execute(
            "SELECT id FROM assets WHERE project_id=? ORDER BY id", (project_id,)
        ).fetchall()
        assert len(saved_sources) == 3
        saved_workflow = connection.execute(
            "SELECT payload FROM workflows WHERE id=?", (workflow_id,)
        ).fetchone()
        saved_payload = json.loads(saved_workflow["payload"])
        assert [source["asset_id"] for source in saved_payload["sources"]] == source_ids
        assert saved_payload["point_sampling"]["source_asset_ids"] == source_ids
