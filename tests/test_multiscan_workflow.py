from pathlib import Path
import json
import sqlite3
from unittest.mock import patch
from typing import Any, Callable, cast

from mcp.types import TextContent
import numpy as np
import pytest

from scan2cad_recovery.importers import write_binary_ply, load_scan
from scan2cad_recovery.multiscan_workflow import (
    _assets,
    _source_record,
    _source_record_matches,
    propose_multiscan,
    confirm_multiscan,
    multiscan_status,
    multiscan_adjust,
    multiscan_preview,
    confirmed_registration_for_asset,
)
from scan2cad_recovery.scan_units import NormalizedScan
from scan2cad_recovery.store import Conflict, Corrupt, Store, ident, utc

pytestmark = [pytest.mark.integration, pytest.mark.gpu]


def _mcp_text(response: Any) -> str:
    if not response.content or not isinstance(response.content[0], TextContent):
        raise AssertionError("Expected an MCP text response")
    return response.content[0].text


def _insert_confirmed_calibration(
    connection: sqlite3.Connection,
    project: str,
    asset_id: str,
    scale: float = 1.0,
) -> None:
    evidence = json.dumps(
        {
            "status": "USER_CONFIRMED",
            "method": "USER_DIRECT_SCALE",
            "source_coordinate_unit": "mm",
        }
    )
    connection.execute(
        "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
        "VALUES(?,?,?,?,?,?)",
        (asset_id, project, scale, "measured", utc(), evidence),
    )


def _project(
    root: Path,
    *,
    first_scale: float | None = 1.0,
    second_scale: float | None = 1.0,
    disjoint: bool = False,
    second_geometry_scale: float = 1.0,
) -> tuple[Store, str, list[str]]:
    store = Store(root)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    rng = np.random.default_rng(17)
    points = rng.normal(size=(900, 3)) * [13.0, 5.0, 2.0]
    points[:120] += [8.0, -2.0, 1.0]
    angle = 0.8
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    moving = (points[100:850] - [24.0, -11.0, 6.0]) @ rotation
    if disjoint:
        other = np.random.default_rng(912).normal(size=(750, 3)) * [4.0, 15.0, 2.0]
        other[:140] += [3.0, -2.0, 6.0]
        moving = other
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project, "test", 5, utc()),
        )
        for index, (asset_id, cloud) in enumerate(zip(ids, (points[:760], moving))):
            relative = f"raw/{asset_id}.ply"
            staged = root / f"{asset_id}.ply"
            scale = first_scale if index == 0 else second_scale
            source_cloud = cloud / scale if scale is not None else cloud
            if index == 1:
                source_cloud = source_cloud * second_geometry_scale
            write_binary_ply(staged, source_cloud.astype(np.float32))
            digest = store.publish(project, relative, staged)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project,
                    "ply",
                    relative,
                    digest,
                    f"scan-{index}.ply",
                    utc(),
                ),
            )
            if scale is not None:
                _insert_confirmed_calibration(c, project, asset_id, scale)
    return store, project, ids


def test_multiscan_source_records_bind_transform_to_calibration_identity() -> None:
    row = {
        "asset_id": "asset-source",
        "sha256": "a" * 64,
        "original_name": "scan.ply",
        "scale": 0.25,
        "calibration_created_at": "2026-11-14T10:00:00Z",
        "calibration_provenance": {"reference_id": "physical-ruler"},
    }

    source = _source_record(row)

    assert source["calibration_binding"] == {
        "scale_mm_per_source_unit": 0.25,
        "calibration_reference": "physical-ruler",
        "calibration_created_at": "2026-11-14T10:00:00Z",
    }
    assert _source_record_matches(row, source)
    assert not _source_record_matches({**row, "scale": 0.5}, source)


def test_multiscan_rejects_mesh_normalization_without_calibrated_scale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, project, ids = _project(tmp_path)
    monkeypatch.setattr(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh",
        lambda *_: {"vertices": np.eye(3), "faces": np.array([[0, 1, 2]])},
    )
    monkeypatch.setattr(
        "scan2cad_recovery.multiscan_workflow.normalize_scan_points",
        lambda points, **_: NormalizedScan(
            source_coordinate_unit="mm",
            calibrated_scale=None,
            canonical_mm_points=np.asarray(points, dtype=np.float64),
            calibration_provenance=None,
            calibration_uncertainty_mm=None,
            calibration_uncertainty=None,
            status="CALIBRATED",
        ),
    )

    with pytest.raises(Corrupt, match="MULTISCAN_CALIBRATED_SCALE_MISSING"):
        _assets(store, project, ids)


def test_multiscan_normalizes_each_confirmed_scale_to_mm_before_registration_and_merge(
    tmp_path: Path,
) -> None:
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        store, project, ids = _project(tmp_path, first_scale=0.8, second_scale=0.8032)
        proposal = propose_multiscan(store, project, 5, ids)

        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["preview"]["units"] == "mm"
        expected_moving = (
            load_scan(store.path(project, f"raw/{ids[1]}.ply"), "ply") * 0.8032
        )
        rows, blocked = _assets(store, project, ids)
        assert blocked is None
        np.testing.assert_allclose(
            rows[1]["points"], expected_moving, rtol=1e-6, atol=1e-6
        )
        assert (
            proposal["pairwise"][0]["rms_mm_estimate"]
            == proposal["pairwise"][0]["rms_source_units_estimate"]
        )

        confirmed = confirm_multiscan(
            store, project, proposal["workflow_id"], proposal["revision"], True
        )

    with store.connect() as connection:
        calibration = connection.execute(
            "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
            (confirmed["derived_asset_id"], project),
        ).fetchone()
    assert calibration is not None
    assert calibration["scale"] == 1.0


def test_adaptive_sources_require_confirmed_multiscan_and_keep_per_source_transforms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        store, project, ids = _project(tmp_path, first_scale=0.8, second_scale=10.0)
        proposal = propose_multiscan(store, project, 5, ids)
        assert confirmed_registration_for_asset(store, project, ids[0]) is None

        confirmed = confirm_multiscan(
            store,
            project,
            proposal["workflow_id"],
            proposal["revision"],
            True,
        )
        registration = confirmed_registration_for_asset(store, project, ids[0])
        assert registration is not None
        assert registration["workflow_id"] == proposal["workflow_id"]
        assert registration["source_ids"] == ids
        assert len(registration["sources"]) == len(registration["transforms"]) == 2
        assert registration.get("already_merged") is not True

        merged = confirmed_registration_for_asset(
            store,
            project,
            confirmed["derived_asset_id"],
        )
        assert merged == {
            "workflow_id": proposal["workflow_id"],
            "already_merged": True,
            "source_ids": ids,
        }

        from scan2cad_recovery.adaptive import workflow_service
        from scan2cad_recovery.adaptive import pipeline as adaptive_pipeline
        from scan2cad_recovery.adaptive.pipeline import AdaptivePipelineResult

        captured = {}

        class CapturePipeline:
            def __init__(self, **_kwargs: Any) -> None:
                pass

            def run(self, **kwargs: Any) -> AdaptivePipelineResult:
                captured.update(kwargs)
                return AdaptivePipelineResult(
                    status="COMPLETED",
                    action_trace=["STEP_1:STOP"],
                )

        monkeypatch.setattr(
            adaptive_pipeline,
            "AdaptiveReconstructionPipeline",
            CapturePipeline,
        )
        workflow_service.start_adaptive_workflow(
            store,
            project,
            {"asset_id": ids[0], "max_steps": 1},
            run_async=False,
        )
        np.testing.assert_allclose(
            captured["primary_transform_to_part"],
            registration["transforms"][0],
        )
        assert len(captured["extra_scan_clouds"]) == 1
        np.testing.assert_allclose(
            captured["extra_scan_transforms"][0],
            registration["transforms"][1],
        )
        assert captured["extra_scan_source_hashes"] == [
            registration["sources"][1]["sha256"]
        ]


def test_different_source_unit_scales_are_compatible_after_conversion_to_mm(
    tmp_path: Path,
) -> None:
    store, project, ids = _project(tmp_path, first_scale=1.0, second_scale=10.0)
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        rows, blocked = _assets(store, project, ids)
        proposal = propose_multiscan(store, project, 5, ids)

    assert blocked is None
    assert rows[0]["scale"] == 1.0
    assert rows[1]["scale"] == 10.0
    assert all(row["canonical_coordinate_unit"] == "mm" for row in rows)
    assert all(
        row["calibration_provenance"]["method"] == "USER_DIRECT_SCALE" for row in rows
    )
    assert all(np.isfinite(row["points"]).all() for row in rows)
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["preview"]["units"] == "mm"
    assert proposal["pairwise"][0]["status"] == "ALIGNED"
    assert proposal["pairwise"][0]["scale_applied"] is False
    assert proposal["candidate_created"] is False


def test_multiscan_requires_physical_scale_before_alignment(tmp_path: Path) -> None:
    store, project, ids = _project(tmp_path, first_scale=None, second_scale=None)

    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        result = propose_multiscan(store, project, 5, ids)

    assert result["status"] == "NEEDS_REVIEW"
    assert result["reason"] == "CALIBRATION_MISSING"
    assert result["next_action"] == "PROVIDE_PHYSICAL_SCALE"
    assert "fyzický rozměr" in result["next_question"].lower()
    assert result["candidate_created"] is False
    with store.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM workflows WHERE project_id=?", (project,)
            ).fetchone()[0]
            == 0
        )


def _chain_project(
    root: Path, *, dense: bool = False
) -> tuple[Store, str, list[str]]:
    store = Store(root)
    project = ident("project")
    ids = [ident("asset") for _ in range(3)]
    rng = np.random.default_rng(48)
    points = rng.normal(size=(4800 if dense else 1200, 3)) * [11.0, 4.0, 1.5]
    points[:100] += [6.0, -3.0, 2.0]
    if dense:
        points[1300:1450] += [6.0, -3.0, 2.0]
        points[2500:2650] += [-7.0, 4.0, -1.0]
    clouds = (
        (points[:2400], points[1200:3600], points[2400:])
        if dense
        else (points[:500], points[350:850], points[650:])
    )
    poses = [np.eye(4)]
    for angle, shift in (
        (0.7, np.array([23.0, -8.0, 5.0])),
        (-0.4, np.array([-12.0, 17.0, -4.0])),
    ):
        rotation = np.array(
            [
                [np.cos(angle), -np.sin(angle), 0.0],
                [np.sin(angle), np.cos(angle), 0.0],
                [0.0, 0.0, 1.0],
            ]
        )
        matrix = np.eye(4)
        matrix[:3, :3] = rotation
        matrix[:3, 3] = shift
        poses.append(matrix)
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project, "chain", 2, utc()),
        )
        for index, (asset_id, cloud, pose) in enumerate(zip(ids, clouds, poses)):
            local = (cloud - pose[:3, 3]) @ pose[:3, :3]
            relative = f"raw/{asset_id}.ply"
            staged = root / f"{asset_id}.ply"
            write_binary_ply(staged, local.astype(np.float32))
            digest = store.publish(project, relative, staged)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project,
                    "ply",
                    relative,
                    digest,
                    f"view-{index}.ply",
                    utc(),
                ),
            )
            _insert_confirmed_calibration(c, project, asset_id)
    return store, project, ids


def _append_duplicate_chain_scan(
    root: Path, store: Store, project: str, asset_id: str
) -> str:
    with store.connect() as c:
        source = store.row(c, "assets", asset_id, project)
    staged = root / "late-overlap.ply"
    staged.write_bytes(store.path(project, source["relative_path"]).read_bytes())
    added_id = ident("asset")
    relative = f"raw/{added_id}.ply"
    digest = store.publish(project, relative, staged)
    with store.transaction() as c:
        current = store.project(c, project)
        c.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (added_id, project, "ply", relative, digest, "late-overlap.ply", utc()),
        )
        _insert_confirmed_calibration(c, project, added_id)
        store.bump(c, project, current["revision"])
    return added_id


def test_partial_multiscan_adds_bridge_after_restart_and_confirms_original_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )
    store, project, (scan_a, scan_b, scan_c) = _chain_project(tmp_path)

    def align(_reference: Any, _moving: Any) -> dict[str, Any]:
        return {
            "status": "UNRESOLVED",
            "reason": "LOW_OVERLAP",
            "matrix": None,
            "confidence": 0.1,
        }

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", align)
    first = propose_multiscan(store, project, 2, [scan_a, scan_b, scan_c])
    assert first["unresolved_asset_ids"] == [scan_b, scan_c]

    adjusted = multiscan_adjust(
        store,
        project,
        first["workflow_id"],
        first["revision"],
        scan_c,
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
    )
    assert adjusted["unresolved_asset_ids"] == [scan_b]
    with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
        confirm_multiscan(
            store, project, first["workflow_id"], adjusted["revision"], True
        )

    reopened = Store(tmp_path)
    persisted = multiscan_status(reopened, project, first["workflow_id"])
    assert persisted["unresolved_asset_ids"] == [scan_b]
    assert persisted["alignment_views"][2]["status"] == "USER_ADJUSTED"
    np.testing.assert_allclose(persisted["transforms"][2], np.eye(4))

    scan_d = _append_duplicate_chain_scan(tmp_path, reopened, project, scan_c)
    late_status = multiscan_status(reopened, project, first["workflow_id"])
    assert late_status["unresolved_asset_ids"] == [scan_b]
    assert late_status["alignment_views"][2]["status"] == "USER_ADJUSTED"
    pairwise_start = 0

    def align_via_bridge(reference: Any, moving: Any) -> dict[str, Any]:
        nonlocal pairwise_start
        pairwise_start += 1
        if pairwise_start in {4, 5}:
            return {
                "status": "UNRESOLVED",
                "reason": "LOW_OVERLAP",
                "matrix": None,
                "confidence": 0.1,
            }
        return {
            "status": "ALIGNED",
            "reason": None,
            "matrix": np.eye(4).tolist(),
            "confidence": 0.95,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.0,
        }

    monkeypatch.setattr(
        multiscan_workflow, "propose_pairwise_alignment", align_via_bridge
    )
    with reopened.connect() as connection:
        current_revision = reopened.project(connection, project)["revision"]
    recovered = propose_multiscan(
        reopened, project, current_revision, [scan_a, scan_c, scan_d, scan_b]
    )
    assert recovered["status"] == "REVIEW_REQUIRED"
    assert recovered["alignment_state"] == "ALIGNED"
    assert any(
        edge["reference_asset_id"] == scan_d
        and edge["moving_asset_id"] == scan_b
        and edge["status"] == "ALIGNED"
        for edge in recovered["pairwise"]
    )

    confirmed = confirm_multiscan(
        reopened, project, recovered["workflow_id"], recovered["revision"], True
    )
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["source_asset_ids"] == [scan_a, scan_c, scan_d, scan_b]
    assert (
        multiscan_status(reopened, project, first["workflow_id"])["status"]
        == "REVIEW_REQUIRED"
    )


def test_eight_scan_workflow_confirms_and_preserves_every_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )
    store, project, ids = _chain_project(tmp_path)
    for _ in range(5):
        ids.append(_append_duplicate_chain_scan(tmp_path, store, project, ids[-1]))

    with store.connect() as connection:
        original_hashes = {
            asset_id: store.row(connection, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }

    def aligned(_reference: Any, _moving: Any) -> dict[str, Any]:
        return {
            "status": "ALIGNED",
            "matrix": np.eye(4).tolist(),
            "confidence": 0.95,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.0,
        }

    with patch(
        "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
        side_effect=aligned,
    ):
        proposal = propose_multiscan(store, project, 7, ids)

    assert proposal["status"] == "REVIEW_REQUIRED"
    assert [source["asset_id"] for source in proposal["sources"]] == ids
    assert len(proposal["pairwise"]) == 28
    cycle_states = [
        edge["cycle_consistency"]["status"] for edge in proposal["pairwise"]
    ]
    assert "CONSISTENT" in cycle_states and "NOT_APPLICABLE" in cycle_states
    assert proposal["preview"]["aligned_asset_ids"] == ids

    result = confirm_multiscan(
        store, project, proposal["workflow_id"], proposal["revision"], True
    )
    assert result["status"] == "CONFIRMED"
    assert result["source_asset_ids"] == ids
    with store.connect() as connection:
        merged = store.row(connection, "assets", result["derived_asset_id"], project)
    merged_points = load_scan(store.path(project, merged["relative_path"]), "ply")
    assert len(merged_points) == result["merged_point_count"]
    assert np.isfinite(merged_points).all()

    with store.connect() as connection:
        assert all(
            store.row(connection, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )


def test_multiscan_confirmation_refuses_a_changed_raw_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow
    from scan2cad_recovery.store import Corrupt

    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )
    store, project, ids = _chain_project(tmp_path)

    def aligned(_reference: Any, _moving: Any) -> dict[str, Any]:
        return {
            "status": "ALIGNED",
            "matrix": np.eye(4).tolist(),
            "confidence": 0.95,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.0,
        }

    with patch(
        "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
        side_effect=aligned,
    ):
        proposal = propose_multiscan(store, project, 2, ids)

    with store.connect() as connection:
        first = store.row(connection, "assets", ids[0], project)
    source_path = store.path(project, first["relative_path"])
    source_path.write_bytes(source_path.read_bytes() + b"\n")

    with pytest.raises(Corrupt, match="REFERENCED_FILE_HASH_MISMATCH"):
        confirm_multiscan(
            store, project, proposal["workflow_id"], proposal["revision"], True
        )

    with store.connect() as connection:
        assert store.project(connection, project)["revision"] == proposal["revision"]
        assert (
            store.row(connection, "workflows", proposal["workflow_id"], project)[
                "status"
            ]
            == "REVIEW_REQUIRED"
        )


def test_multiscan_confirmation_discards_output_when_revision_changes_mid_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow as workflow

    monkeypatch.setattr(workflow, "_load_surface_mesh", lambda *_: None)
    store, project, ids = _project(tmp_path)
    proposal = propose_multiscan(store, project, 5, ids)
    original_sample = workflow._balanced_multiscan_points

    def adjust_during_build(rows: Any, transforms: Any, **kwargs: Any) -> Any:
        workflow.multiscan_adjust(
            store,
            project,
            proposal["workflow_id"],
            proposal["revision"],
            ids[1],
            rotation_delta_deg=[0.0, 0.0, 0.0],
            translation_delta=[0.0, 0.0, 0.0],
        )
        return original_sample(rows, transforms, **kwargs)

    monkeypatch.setattr(workflow, "_balanced_multiscan_points", adjust_during_build)
    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        workflow.confirm_multiscan(
            store, project, proposal["workflow_id"], proposal["revision"], True
        )

    with store.connect() as connection:
        assert connection.execute(
            "SELECT count(*) FROM assets WHERE project_id=?", (project,)
        ).fetchone()[0] == len(ids)
        assert store.row(connection, "workflows", proposal["workflow_id"], project)[
            "status"
        ] == "REVIEW_REQUIRED"


def test_eight_scan_mcp_cancel_survives_server_restart(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    data_dir = tmp_path / "mcp-store"
    store, project, ids = _chain_project(data_dir)
    for _ in range(5):
        ids.append(_append_duplicate_chain_scan(data_dir, store, project, ids[-1]))

    async def call_tool(session: Any, name: Any, arguments: Any) -> Any:
        response = await session.call_tool(name, arguments)
        assert not response.isError
        return json.loads(_mcp_text(response))

    async def propose_and_cancel() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "scan2cad_recovery.mcp_server",
                "--data-dir",
                str(data_dir),
            ],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposal = await call_tool(
                    session,
                    "multiscan_propose",
                    {
                        "project_id": project,
                        "asset_ids": ids,
                        "expected_revision": 7,
                    },
                )
                assert proposal["status"] == "REVIEW_REQUIRED", proposal
                assert [source["asset_id"] for source in proposal["sources"]] == ids
                cancelled = await call_tool(
                    session,
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": proposal["revision"],
                        "confirmed": False,
                    },
                )
                assert cancelled["status"] == "CANCELLED", cancelled
                return proposal["workflow_id"]

    async def reopen_and_check(workflow_id: str) -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "scan2cad_recovery.mcp_server",
                "--data-dir",
                str(data_dir),
            ],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                status = await call_tool(
                    session,
                    "multiscan_status",
                    {
                        "project_id": project,
                        "workflow_id": workflow_id,
                    },
                )
                assert status["status"] == "CANCELLED", status
                expected_sources = _source_hashes(store, project, ids)
                assert [
                    (source["asset_id"], source["sha256"], source["original_name"])
                    for source in status["sources"]
                ] == expected_sources
                assert all(
                    source["calibration_binding"]["scale_mm_per_source_unit"] == 1.0
                    and source["calibration_binding"]["calibration_reference"]
                    == "measured"
                    for source in status["sources"]
                )

    workflow_id = anyio.run(propose_and_cancel)
    anyio.run(reopen_and_check, workflow_id)


def _source_hashes(store: Store, project: str, ids: list[str]) -> Any:
    with store.connect() as connection:
        return [
            (
                asset_id,
                store.row(connection, "assets", asset_id, project)["sha256"],
                store.row(connection, "assets", asset_id, project)["original_name"],
            )
            for asset_id in ids
        ]


def test_mcp_ready_review_confirm_builds_immutable_observed_point_cloud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )
    store, project, ids = _project(tmp_path)
    before = {}
    with store.connect() as c:
        for aid in ids:
            row = store.row(c, "assets", aid, project)
            before[aid] = row["sha256"]
    proposal = propose_multiscan(store, project, 5, ids)
    assert proposal["status"] == "REVIEW_REQUIRED"
    assert proposal["candidate_created"] is False
    assert proposal["preview"]["display_point_count"] <= 5000
    assert len(proposal["preview"]["bounds"]["min"]) == 3
    assert len(proposal["preview"]["bounds"]["max"]) == 3
    assert "neznámé" in proposal["unknown_regions"]
    current = multiscan_status(store, project, proposal["workflow_id"])
    assert current["status"] == "REVIEW_REQUIRED"

    result = confirm_multiscan(
        store, project, proposal["workflow_id"], proposal["revision"], True
    )
    assert result["status"] == "CONFIRMED"
    assert result["candidate_created"] is False
    assert result["source_asset_ids"] == ids
    assert result["asset"]["asset_id"] == result["derived_asset_id"]
    assert result["asset"]["original_name"] == "Sloučený náhled skenů.ply"
    assert result["asset"]["kind"] == "ply"
    assert result["asset"]["source_kind"] == "SCAN"
    with store.connect() as c:
        for aid in ids:
            assert store.row(c, "assets", aid, project)["sha256"] == before[aid]
        merged = store.row(c, "assets", result["derived_asset_id"], project)
    merged_points = load_scan(store.path(project, merged["relative_path"]), "ply")
    assert len(merged_points) == result["merged_point_count"]
    assert np.isfinite(merged_points).all()
    assert result["surface_mesh"]["status"] == "POINTS_ONLY"


def test_partial_alignment_keeps_unresolved_view_explicit_until_manual_adjustment(
    tmp_path: Path,
) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    calls = 0

    def fail_third_view(reference: Any, moving: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "status": "ALIGNED",
                "matrix": np.eye(4).tolist(),
                "confidence": 0.9,
                "overlap_fraction": 0.8,
                "rms_source_units_estimate": 0.0,
            }
        return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "confidence": 0.0}

    with (
        patch(
            "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
            side_effect=fail_third_view,
        ),
    ):
        proposal = propose_multiscan(store, project, 2, ids)
        status = multiscan_status(store, project, proposal["workflow_id"])
        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["preview"]["aligned_asset_ids"] == ids[:2]
        assert proposal["preview"]["unresolved_asset_ids"] == [ids[2]]
        assert status["alignment_views"][2]["status"] == "UNRESOLVED"
        assert status["alignment_views"][2]["transform_4x4"] is None
        reopened_store = Store(tmp_path)
        reopened = multiscan_status(reopened_store, project, proposal["workflow_id"])
        reopened_preview = multiscan_preview(
            reopened_store, project, proposal["workflow_id"]
        )
        assert reopened["alignment_views"] == status["alignment_views"]
        assert reopened_preview["preview"]["unresolved_asset_ids"] == [ids[2]]
        with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
            confirm_multiscan(
                store, project, proposal["workflow_id"], proposal["revision"], True
            )

        adjusted = multiscan_adjust(
            store,
            project,
            proposal["workflow_id"],
            proposal["revision"],
            ids[2],
            rotation_delta_deg=[0.0, 0.0, 0.0],
            translation_delta=[0.0, 0.0, 0.0],
        )
        assert adjusted["unresolved_asset_ids"] == []
        assert (
            multiscan_status(store, project, proposal["workflow_id"])[
                "alignment_views"
            ][2]["status"]
            == "USER_ADJUSTED"
        )
        assert (
            confirm_multiscan(
                store, project, proposal["workflow_id"], adjusted["revision"], True
            )["status"]
            == "CONFIRMED"
        )


@pytest.mark.parametrize(("scan_count", "successful_prefix"), [(3, 0), (4, 1)])
def test_multiscan_partial_failure_preserves_all_unresolved_views_across_repair(
    tmp_path: Path,
    scan_count: Any,
    successful_prefix: Any,
) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    expected_revision = 2
    if scan_count == 4:
        ids.append(_append_duplicate_chain_scan(tmp_path, store, project, ids[-1]))
        expected_revision += 1

    calls = 0

    def fail_at_middle(reference: Any, moving: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls <= successful_prefix:
            return {
                "status": "ALIGNED",
                "matrix": np.eye(4).tolist(),
                "confidence": 0.9,
                "overlap_fraction": 0.8,
                "rms_source_units_estimate": 0.0,
            }
        return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "confidence": 0.0}

    with (
        patch(
            "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
            side_effect=fail_at_middle,
        ),
    ):
        proposal = propose_multiscan(store, project, expected_revision, ids)
        unresolved = ids[1:] if successful_prefix == 0 else ids[2:]
        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["candidate_created"] is False
        assert proposal["unresolved_asset_ids"] == unresolved
        status = multiscan_status(store, project, proposal["workflow_id"])
        assert [view["status"] for view in status["alignment_views"]] == (
            ["ALIGNED", *(["UNRESOLVED"] * (len(ids) - 1))]
            if successful_prefix == 0
            else ["ALIGNED", "ALIGNED", *(["UNRESOLVED"] * (len(ids) - 2))]
        )
        with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
            confirm_multiscan(
                store, project, proposal["workflow_id"], proposal["revision"], True
            )

        first_repair = multiscan_adjust(
            store,
            project,
            proposal["workflow_id"],
            proposal["revision"],
            unresolved[0],
            rotation_delta_deg=[0.0, 0.0, 0.0],
            translation_delta=[0.0, 0.0, 0.0],
        )
        assert first_repair["unresolved_asset_ids"] == unresolved[1:]
        if len(unresolved) > 1:
            with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
                confirm_multiscan(
                    store,
                    project,
                    proposal["workflow_id"],
                    first_repair["revision"],
                    True,
                )
            reopened = multiscan_status(
                Store(tmp_path), project, proposal["workflow_id"]
            )
            assert reopened["unresolved_asset_ids"] == unresolved[1:]
            assert reopened["alignment_views"][-1]["status"] == "UNRESOLVED"
            remaining = multiscan_adjust(
                Store(tmp_path),
                project,
                proposal["workflow_id"],
                first_repair["revision"],
                unresolved[1],
                rotation_delta_deg=[0.0, 0.0, 0.0],
                translation_delta=[0.0, 0.0, 0.0],
            )
        else:
            remaining = first_repair
        assert remaining["unresolved_asset_ids"] == []
        assert (
            multiscan_status(store, project, proposal["workflow_id"])[
                "needs_user_input"
            ]
            is False
        )
        confirmed = confirm_multiscan(
            store, project, proposal["workflow_id"], remaining["revision"], True
        )
        assert confirmed["status"] == "CONFIRMED"
        assert confirmed["candidate_created"] is False


def test_reproposal_includes_late_overlapping_scan_without_rewriting_pending_review(
    tmp_path: Path,
) -> None:
    store, project, ids = _chain_project(tmp_path)

    def unresolved_alignment(*_: Any) -> Any:
        return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "confidence": 0.0}

    with (
        patch(
            "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
            side_effect=unresolved_alignment,
        ),
    ):
        pending = propose_multiscan(store, project, 2, ids)
    assert pending["unresolved_asset_ids"] == ids[1:]

    late_id = _append_duplicate_chain_scan(tmp_path, store, project, ids[-1])
    still_pending = multiscan_status(Store(tmp_path), project, pending["workflow_id"])
    assert still_pending["status"] == "REVIEW_REQUIRED"
    assert still_pending["source_asset_ids"] == ids

    def known_overlap(*_: Any) -> Any:
        return {
            "status": "ALIGNED",
            "matrix": np.eye(4).tolist(),
            "confidence": 0.9,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.0,
        }

    with (
        patch(
            "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
            side_effect=known_overlap,
        ),
    ):
        updated = propose_multiscan(store, project, 4, [*ids, late_id])
    assert updated["status"] == "REVIEW_REQUIRED"
    assert [source["asset_id"] for source in updated["sources"]] == [*ids, late_id]
    assert updated["alignment_state"] == "ALIGNED"
    assert updated["candidate_created"] is False
    assert (
        multiscan_status(Store(tmp_path), project, pending["workflow_id"])["status"]
        == "REVIEW_REQUIRED"
    )


def test_multiscan_cancel_is_persisted_idempotent_and_blocks_confirm(tmp_path: Path) -> None:
    store, project, ids = _project(tmp_path)
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        proposal = propose_multiscan(store, project, 5, ids)
    cancelled = confirm_multiscan(
        store, project, proposal["workflow_id"], proposal["revision"], False
    )
    assert cancelled["status"] == "CANCELLED"
    assert (
        multiscan_status(store, project, proposal["workflow_id"])["status"]
        == "CANCELLED"
    )
    repeated = confirm_multiscan(
        store, project, proposal["workflow_id"], cancelled["revision"], False
    )
    assert repeated["revision"] == cancelled["revision"]
    with pytest.raises(Conflict, match="MULTISCAN_WORKFLOW_NOT_REVIEWABLE"):
        confirm_multiscan(
            store, project, proposal["workflow_id"], cancelled["revision"], True
        )


def test_multiscan_cancel_persists_across_store_reopen_over_http(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app

    store, project, ids = _project(tmp_path)
    token = "multiscan-cancel-api-" + "c" * 40
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(
        create_app(tmp_path, token=token), base_url="http://127.0.0.1"
    ) as client:
        proposed = client.post(
            f"/api/v1/projects/{project}/multiscan/propose",
            headers=headers,
            json={"expected_revision": 5, "asset_ids": ids},
        )
        assert proposed.status_code == 200, proposed.text
        proposal = proposed.json()
        cancel_url = (
            f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/confirm"
        )
        cancelled = client.post(
            cancel_url,
            headers=headers,
            json={
                "expected_revision": proposal["revision"],
                "confirmed": False,
            },
        )
        assert cancelled.status_code == 200, cancelled.text
        cancellation = cancelled.json()
        assert cancellation["status"] == "CANCELLED"
        assert (
            multiscan_status(Store(tmp_path), project, proposal["workflow_id"])[
                "status"
            ]
            == "CANCELLED"
        )
        repeated = client.post(
            cancel_url,
            headers=headers,
            json={
                "expected_revision": cancellation["revision"],
                "confirmed": False,
            },
        )
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["revision"] == cancellation["revision"]
        rejected = client.post(
            cancel_url,
            headers=headers,
            json={
                "expected_revision": cancellation["revision"],
                "confirmed": True,
            },
        )
        assert rejected.status_code == 409
        assert "MULTISCAN_WORKFLOW_NOT_REVIEWABLE" in rejected.text


@pytest.mark.parametrize(
    ("different_surface", "face_limit"),
    [(False, None), (True, None), (True, 50)],
)
def test_confirmed_multiscan_preserves_faces_for_mesh_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    different_surface: Any,
    face_limit: Any,
) -> None:
    import trimesh
    from fastapi.testclient import TestClient
    from scan2cad_recovery import multiscan_workflow
    from scan2cad_recovery.api import create_app

    store = Store(tmp_path)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    shape = trimesh.creation.box(extents=[13.0, 7.0, 3.0])
    shape.apply_translation([2.0, -1.0, 4.0])
    subdivide = cast(
        Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]],
        trimesh.remesh.subdivide,
    )
    fine_vertices, fine_faces = subdivide(shape.vertices, shape.faces)
    center = np.flatnonzero(
        (np.abs(fine_vertices[:, 0] - 2.0) < 1e-8)
        & (np.abs(fine_vertices[:, 1] + 1.0) < 1e-8)
        & (np.abs(fine_vertices[:, 2] - 5.5) < 1e-8)
    )
    assert len(center) == 1
    fine_vertices[center[0], 2] -= 0.01
    second_surface = trimesh.Trimesh(
        vertices=fine_vertices, faces=fine_faces, process=False
    )
    surfaces = [shape, second_surface if different_surface else shape]
    if different_surface:
        from scan2cad_recovery.multiscan_workflow import (
            _SurfaceEquivalence,
            _equivalent_tessellated_surface,
        )

        assert (
            _equivalent_tessellated_surface(
                shape.vertices,
                shape.faces,
                second_surface.vertices,
                second_surface.faces,
                1e-6,
            )
            is not _SurfaceEquivalence.EQUIVALENT
        )
    if face_limit is not None:
        monkeypatch.setattr(multiscan_workflow, "MAX_MULTISCAN_FACES", face_limit)
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project, "mesh inputs", 1, utc()),
        )
        for index, asset_id in enumerate(ids):
            mesh = surfaces[index].copy()
            if index:
                mesh.apply_translation([18.0, 2.0, -3.0])
            staged = tmp_path / f"mesh-{index}.ply"
            staged.write_bytes(
                trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian")
            )
            relative = f"raw/{asset_id}.ply"
            digest = store.publish(project, relative, staged)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project,
                    "ply",
                    relative,
                    digest,
                    f"mesh-{index}.ply",
                    utc(),
                ),
            )
            _insert_confirmed_calibration(c, project, asset_id)
    with store.connect() as c:
        original_hashes = {
            asset_id: store.row(c, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }

    def fixed_alignment(reference: Any, moving: Any) -> Any:
        matrix = np.eye(4)
        matrix[0, 3] = -18.0
        matrix[1, 3] = -2.0
        matrix[2, 3] = 3.0
        return {"status": "ALIGNED", "matrix": matrix.tolist(), "confidence": 0.95}

    monkeypatch.setattr(
        multiscan_workflow, "propose_pairwise_alignment", fixed_alignment
    )
    token = "multiscan-mesh-api-" + "m" * 40
    client = TestClient(create_app(tmp_path, token=token), base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    proposal_response = client.post(
        f"/api/v1/projects/{project}/multiscan/propose",
        headers=headers,
        json={"expected_revision": 1, "asset_ids": ids},
    )
    assert proposal_response.status_code == 200, proposal_response.text
    proposal = proposal_response.json()
    assert proposal["surface_mesh"] == {
        "status": "READY",
        "source_mesh_count": 2,
        "source_scan_count": 2,
        "source_face_count": len(shape.faces) + len(surfaces[1].faces),
    }
    confirm_response = client.post(
        f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/confirm",
        headers=headers,
        json={"expected_revision": proposal["revision"], "confirmed": True},
    )
    assert confirm_response.status_code == 200, confirm_response.text
    result = confirm_response.json()
    with store.connect() as c:
        merged = store.row(c, "assets", result["derived_asset_id"], project)
    merged_path = store.path(project, merged["relative_path"])
    if face_limit is not None:
        assert result["mesh_representation"] == "SAMPLED_POINT_CLOUD"
        assert result["mesh_fallback_reason"] == "MULTISCAN_FACE_COUNT_LIMIT"
        assert result["merged_face_count"] == 0
        assert len(load_scan(merged_path, "ply")) == result["merged_point_count"]
        assert result["point_sampling"]["source_asset_ids"] == ids
    else:
        assert result["mesh_representation"] == "OBSERVED_MESH"
        loaded = cast(
            trimesh.Trimesh,
            trimesh.load(merged_path, file_type="ply", force="mesh", process=False),
        )
        expected_faces = (
            len(shape.faces) + len(surfaces[1].faces)
            if different_surface
            else len(shape.faces)
        )
        assert len(loaded.faces) == expected_faces
        assert np.allclose(
            np.sort(loaded.bounds, axis=0), np.sort(shape.bounds, axis=0), atol=1e-5
        )
        assert loaded.is_watertight
    with store.connect() as c:
        assert all(
            store.row(c, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )


def test_mesh_multiscan_confirmation_over_real_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    data_dir = tmp_path / "mesh-mcp-store"
    store = Store(data_dir)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    base_mesh = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    vertices = base_mesh.vertices.astype(np.float64)
    vertices[:, 0] *= 13.0
    vertices[:, 1] *= 7.0
    vertices[:, 2] *= 3.0
    vertices[:, 2] += 0.18 * np.sin(vertices[:, 0] * 0.5) * np.cos(vertices[:, 1] * 0.7)
    base_mesh = trimesh.Trimesh(vertices=vertices, faces=base_mesh.faces, process=False)

    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project, "MCP mesh merge", 1, utc()),
        )
        for index, asset_id in enumerate(ids):
            mesh = base_mesh.copy()
            if index:
                mesh.apply_translation([18.0, 2.0, -3.0])
            staged = tmp_path / f"mesh-mcp-{index}.ply"
            staged.write_bytes(
                trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian")
            )
            relative = f"raw/{asset_id}.ply"
            digest = store.publish(project, relative, staged)
            connection.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project,
                    "ply",
                    relative,
                    digest,
                    f"mesh-mcp-{index}.ply",
                    utc(),
                ),
            )
            _insert_confirmed_calibration(connection, project, asset_id)

    with store.connect() as connection:
        original_hashes = {
            asset_id: store.row(connection, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }

    async def run() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "scan2cad_recovery.mcp_server",
                "--data-dir",
                str(data_dir),
            ],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposed = await session.call_tool(
                    "multiscan_propose",
                    {
                        "project_id": project,
                        "asset_ids": ids,
                        "expected_revision": 1,
                    },
                )
                assert not proposed.isError
                proposal = json.loads(_mcp_text(proposed))
                assert proposal["status"] == "REVIEW_REQUIRED", proposal
                assert proposal["surface_mesh"]["status"] == "READY"
                assert [source["asset_id"] for source in proposal["sources"]] == ids
                expected_revision = proposal["revision"]
                if proposal.get("unresolved_asset_ids"):
                    assert proposal["unresolved_asset_ids"] == [ids[1]], proposal
                    adjusted = await session.call_tool(
                        "multiscan_adjust",
                        {
                            "project_id": project,
                            "workflow_id": proposal["workflow_id"],
                            "expected_revision": expected_revision,
                            "asset_id": ids[1],
                            "rotation_delta_deg": [0.0, 0.0, 0.0],
                            "translation_delta": [-18.0, -2.0, 3.0],
                        },
                    )
                    assert not adjusted.isError
                    adjustment = json.loads(_mcp_text(adjusted))
                    assert adjustment["unresolved_asset_ids"] == [], adjustment
                    expected_revision = adjustment["revision"]

                confirmed = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": expected_revision,
                        "confirmed": True,
                    },
                )
                assert not confirmed.isError
                result = json.loads(_mcp_text(confirmed))
                assert result["status"] == "CONFIRMED", result
                assert result["mesh_representation"] == "OBSERVED_MESH"
                assert result["source_asset_ids"] == ids
                return result["derived_asset_id"]

    derived_id = anyio.run(run)
    with store.connect() as connection:
        derived = store.row(connection, "assets", derived_id, project)
        assert all(
            store.row(connection, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )
    merged_path = store.path(project, derived["relative_path"])
    merged = cast(
        trimesh.Trimesh,
        trimesh.load(merged_path, file_type="ply", force="mesh", process=False),
    )
    assert len(merged.faces) >= len(base_mesh.faces)
    assert merged.is_watertight


def test_different_unit_scales_with_same_physical_geometry_are_accepted(tmp_path: Path) -> None:
    store, project, ids = _project(tmp_path, first_scale=1.0, second_scale=10.0)
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        result = propose_multiscan(store, project, 5, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result.get("reason") != "SCALE_CONFLICT"
    assert result["preview"]["units"] == "mm"
    assert result["candidate_created"] is False


def test_one_percent_physical_size_mismatch_remains_unresolved(tmp_path: Path) -> None:
    store, project, ids = _project(
        tmp_path,
        first_scale=1.0,
        second_scale=10.0,
        second_geometry_scale=1.01,
    )
    with patch(
        "scan2cad_recovery.multiscan_workflow._load_surface_mesh", return_value=None
    ):
        result = propose_multiscan(store, project, 5, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    assert result["preview"]["units"] == "mm"
    assert result["pairwise"][0]["status"] == "NEEDS_REVIEW"
    assert result["pairwise"][0]["reason"] == "SCALE_CONFLICT"
    assert result["pairwise"][0]["scale_applied"] is False
    assert abs(result["pairwise"][0]["estimated_similarity_scale"] - 1.0) > 0.005


def test_high_alignment_residual_asks_about_scale_and_keeps_candidate_uncreated(
    tmp_path: Path,
) -> None:
    store, project, ids = _project(tmp_path)
    rng = np.random.default_rng(1)
    points = rng.normal(size=(300, 3))
    rows = [
        {
            "asset_id": aid,
            "points": points.copy(),
            "scale": 1.0,
            "sha256": str(index),
            "original_name": f"scan-{index}.ply",
            "kind": "ply",
        }
        for index, aid in enumerate(ids)
    ]
    failed_alignment = {
        "status": "NEEDS_REVIEW",
        "reason": "ALIGNMENT_RESIDUAL_HIGH",
        "matrix": None,
        "scale_applied": False,
        "confidence": 0.0,
        "possible_causes": ["SCALE_CONFLICT", "WEAK_OVERLAP", "INCOMPATIBLE_GEOMETRY"],
    }

    with (
        patch(
            "scan2cad_recovery.multiscan_workflow._assets", return_value=(rows, None)
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow.propose_pairwise_alignment",
            return_value=failed_alignment,
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow._multiscan_preview",
            return_value={"display_point_count": 0},
        ),
        patch(
            "scan2cad_recovery.multiscan_workflow._surface_summary",
            return_value={"status": "UNKNOWN"},
        ),
    ):
        result = propose_multiscan(store, project, 5, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "ALIGNMENT_RESIDUAL_HIGH"
    assert "stejném měřítku" in result["next_question"]
    assert result["candidate_created"] is False


def test_cycle_inconsistent_pairwise_poses_are_reported_and_require_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )
    calls = 0

    def pairwise(_reference: Any, _moving: Any) -> Any:
        nonlocal calls
        calls += 1
        matrix = np.eye(4)
        matrix[0, 3] = {1: 1.0, 2: 3.0, 3: 1.0}[calls]
        return {
            "status": "ALIGNED",
            "matrix": matrix.tolist(),
            "confidence": 0.9,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.1,
        }

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", pairwise)
    result = propose_multiscan(store, project, 2, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    third_view_edges = [
        edge for edge in result["pairwise"] if edge["moving_asset_id"] == ids[2]
    ]
    assert len(third_view_edges) == 2
    assert all(
        edge["cycle_consistency"]["status"] == "CONFLICT" for edge in third_view_edges
    )
    assert all(
        edge["cycle_consistency"]["worst_translation_error_coordinate_units"]
        > edge["cycle_consistency"]["translation_tolerance_coordinate_units"]
        for edge in third_view_edges
    )


def test_registration_graph_uses_transitive_overlap_when_last_view_misses_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )

    calls = []

    def pairwise(reference: Any, moving: Any) -> Any:
        # The third scan overlaps scan 2, but not scan 1. Verify graph
        # composition independently from the rigid registration solver.
        calls.append((len(reference), len(moving)))
        if len(calls) in (1, 3):
            matrix = np.eye(4)
            matrix[0, 3] = 1.0
            if len(calls) == 3:
                matrix = np.eye(4)
                matrix[1, 3] = 2.0
            return {"status": "ALIGNED", "matrix": matrix.tolist(), "confidence": 0.8}
        if len(calls) == 2:
            return {
                "status": "NEEDS_REVIEW",
                "reason": "LOW_OVERLAP",
                "matrix": None,
                "confidence": 0.0,
            }

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", pairwise)
    result = propose_multiscan(store, project, 2, ids)
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    edge = result["pairwise"][0]
    assert edge["method"] == "PCA_INITIALIZED_MUTUAL_NEAREST_NEIGHBOR_ICP"
    assert edge["limits"]["minimum_overlap_fraction"] == 0.20
    assert edge["limits"]["maximum_rms_fraction_of_pair_diagonal"] == 0.008
    assert any(
        item["moving_asset_id"] == ids[2]
        and item["reference_asset_id"] == ids[1]
        and item["status"] == "ALIGNED"
        for item in result["pairwise"]
    )
    stored = multiscan_status(store, project, result["workflow_id"])
    assert np.allclose(np.asarray(stored["transforms"][2])[:3, 3], [1.0, 2.0, 0.0])


def test_real_pairwise_icp_composes_transitive_overlap_chain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path, dense=True)
    monkeypatch.setattr(
        multiscan_workflow, "_load_surface_mesh", lambda _path, _kind: None
    )

    result = propose_multiscan(store, project, 2, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["candidate_created"] is False
    by_pair = {
        (edge["reference_asset_id"], edge["moving_asset_id"]): edge
        for edge in result["pairwise"]
    }
    assert by_pair[(ids[0], ids[1])]["status"] == "ALIGNED", by_pair[(ids[0], ids[1])]
    assert by_pair[(ids[1], ids[2])]["status"] == "ALIGNED"
    assert by_pair[(ids[0], ids[2])]["status"] != "ALIGNED"

    stored = multiscan_status(store, project, result["workflow_id"])
    transform = np.asarray(stored["transforms"][2], dtype=float)
    angle = -0.4
    expected_rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    assert np.allclose(transform[:3, :3], expected_rotation, atol=0.06)
    assert np.allclose(transform[:3, 3], [-12.0, 17.0, -4.0], atol=2.0)


def test_multiscan_optimizes_consistent_loop_closure_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    relative_x = (10.0, 20.4, 10.0)
    calls = 0

    def noisy_consistent_pairwise(_reference: Any, _moving: Any) -> Any:
        nonlocal calls
        matrix = np.eye(4)
        matrix[0, 3] = relative_x[calls]
        calls += 1
        return {
            "status": "ALIGNED",
            "matrix": matrix.tolist(),
            "confidence": 0.9,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.1,
        }

    monkeypatch.setattr(
        multiscan_workflow, "propose_pairwise_alignment", noisy_consistent_pairwise
    )
    result = propose_multiscan(store, project, 2, ids)
    transform = np.asarray(
        multiscan_status(store, project, result["workflow_id"])["transforms"][2]
    )

    assert result["alignment_state"] == "ALIGNED"
    assert result["pose_graph_optimization"]["applied"] is True
    assert result["pose_graph_optimization"]["translation_coordinate_unit"] == "mm"
    assert "initial_rms_mm" not in result["pose_graph_optimization"]
    assert (
        result["pose_graph_optimization"]["initial_translation_rms_coordinate_units"]
        >= 0.0
    )
    assert abs(transform[0, 3] - 20.0) < 0.3


def test_multiscan_rejects_optimized_poses_that_break_pairwise_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    store, project, ids = _chain_project(tmp_path)
    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    relative_x = (10.0, 20.4, 10.0)
    calls = 0

    def noisy_consistent_pairwise(_reference: Any, _moving: Any) -> Any:
        nonlocal calls
        matrix = np.eye(4)
        matrix[0, 3] = relative_x[calls]
        calls += 1
        return {
            "status": "ALIGNED",
            "matrix": matrix.tolist(),
            "confidence": 0.9,
            "overlap_fraction": 0.8,
            "rms_source_units_estimate": 0.1,
        }

    def harmful_optimization(poses: Any, _edges: Any) -> Any:
        optimized = [pose.copy() for pose in poses]
        optimized[1][0, 3] -= 0.6
        optimized[2][0, 3] += 0.6
        return {
            "status": "OPTIMIZED",
            "optimized_poses": [p.tolist() for p in optimized],
            "iterations": 1,
            "initial_translation_rms_coordinate_units": 1.0,
            "final_translation_rms_coordinate_units": 0.1,
            "initial_rotation_rms_degrees": 0.0,
            "final_rotation_rms_degrees": 0.0,
        }

    monkeypatch.setattr(
        multiscan_workflow, "propose_pairwise_alignment", noisy_consistent_pairwise
    )
    monkeypatch.setattr(multiscan_workflow, "optimize_pose_graph", harmful_optimization)
    result = propose_multiscan(store, project, 2, ids)

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "AMBIGUOUS_ALIGNMENT"
    assert result["candidate_created"] is False
    saved = multiscan_status(store, project, result["workflow_id"])
    assert saved["unresolved_asset_ids"] == ids[1:]
    assert saved["transforms"][1:] == [None, None]
    assert all(view["status"] == "UNRESOLVED" for view in saved["alignment_views"][1:])


def test_unconfirmed_alignment_never_creates_merged_asset(tmp_path: Path) -> None:
    store, project, ids = _project(tmp_path)
    proposal = propose_multiscan(store, project, 5, ids)
    result = confirm_multiscan(
        store, project, proposal["workflow_id"], proposal["revision"], False
    )
    assert result["status"] == "CANCELLED"
    with store.connect() as c:
        count = c.execute(
            "SELECT count(*) FROM assets WHERE project_id=?", (project,)
        ).fetchone()[0]
    assert count == 2


def test_weak_overlap_returns_question_state_and_preserves_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    store, project, ids = _project(tmp_path, disjoint=True)
    result = propose_multiscan(store, project, 5, ids)
    initial_transforms = multiscan_status(store, project, result["workflow_id"])[
        "transforms"
    ]
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] in {
        "LOW_OVERLAP",
        "SCALE_CONFLICT",
        "AMBIGUOUS_ALIGNMENT",
        "ALIGNMENT_RESIDUAL_HIGH",
    }
    if result["reason"] == "ALIGNMENT_RESIDUAL_HIGH":
        assert "stejném měřítku" in result["next_question"]
    assert result["candidate_created"] is False
    assert result["needs_user_input"] is True
    assert result["workflow_id"]
    saved = multiscan_status(store, project, result["workflow_id"])
    assert saved["status"] == "REVIEW_REQUIRED"
    assert saved["alignment_state"] == "NEEDS_USER_INPUT"
    assert saved["next_question"]
    assert saved["source_asset_ids"] == ids
    with store.connect() as c:
        original_hashes = {
            asset_id: store.row(c, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }
    with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
        confirm_multiscan(
            store, project, result["workflow_id"], result["revision"], True
        )
    with pytest.raises(ValueError, match="MULTISCAN_ADJUSTMENT_LIMIT"):
        multiscan_adjust(
            store,
            project,
            result["workflow_id"],
            result["revision"],
            ids[1],
            rotation_delta_deg=[0.0, 0.0, 0.0],
            translation_delta=[100_001.0, 0.0, 0.0],
        )

    adjusted = multiscan_adjust(
        store,
        project,
        result["workflow_id"],
        result["revision"],
        ids[1],
        rotation_delta_deg=[0.0, 0.0, 0.0],
        translation_delta=[-24.0, 11.0, -6.0],
    )
    assert adjusted["status"] == "REVIEW_REQUIRED"
    assert adjusted["alignment_state"] == "USER_ADJUSTED"
    assert adjusted["needs_user_input"] is False
    assert adjusted["candidate_created"] is False
    updated = multiscan_status(store, project, result["workflow_id"])
    assert updated["alignment_state"] == "USER_ADJUSTED"
    assert not np.allclose(
        adjusted["preview"]["bounds"]["center"], result["preview"]["bounds"]["center"]
    )
    rotation = np.asarray(updated["transforms"][1])[:3, :3]
    assert np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-8)
    assert np.isclose(np.linalg.det(rotation), 1.0, atol=1e-8)
    initial_preview = multiscan_preview(
        store, project, result["workflow_id"], mode="initial"
    )["preview"]
    assert np.allclose(
        initial_preview["bounds"]["center"], result["preview"]["bounds"]["center"]
    )
    reset = multiscan_adjust(
        store,
        project,
        result["workflow_id"],
        adjusted["revision"],
        ids[1],
        reset_to_proposal=True,
    )
    assert reset["status"] == "REVIEW_REQUIRED"
    status = multiscan_status(store, project, result["workflow_id"])
    assert status["transforms"][0] == initial_transforms[0]
    assert status["transforms"][1] is None
    assert status["alignment_views"][1]["status"] == "UNRESOLVED"
    adjusted = multiscan_adjust(
        store,
        project,
        result["workflow_id"],
        reset["revision"],
        ids[1],
        rotation_delta_deg=[0.0, 0.0, 0.0],
        translation_delta=[-24.0, 11.0, -6.0],
    )
    with store.connect() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM workflows WHERE project_id=?", (project,)
            ).fetchone()[0]
            == 1
        )
        assert (
            c.execute(
                "SELECT count(*) FROM assets WHERE project_id=?", (project,)
            ).fetchone()[0]
            == 2
        )
        assert all(
            store.row(c, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )
    confirmed = confirm_multiscan(
        store, project, result["workflow_id"], adjusted["revision"], True
    )
    assert confirmed["status"] == "CONFIRMED"
    assert confirmed["candidate_created"] is False
    assert confirmed["derived_asset_id"]
    with store.connect() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM assets WHERE project_id=?", (project,)
            ).fetchone()[0]
            == 3
        )
        assert all(
            store.row(c, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )


def test_low_confidence_rigid_matrix_is_saved_as_unconfirmed_suggestion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import multiscan_workflow

    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    store, project, ids = _project(tmp_path)
    suggested = np.eye(4)
    suggested[:3, 3] = [2.0, -1.0, 0.5]

    def uncertain_alignment(*_: Any) -> Any:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "LOW_CONFIDENCE",
            "matrix": suggested.tolist(),
            "confidence": 0.208,
            "overlap_fraction": 0.52,
            "rms_source_units_estimate": 0.39,
        }

    monkeypatch.setattr(
        multiscan_workflow, "propose_pairwise_alignment", uncertain_alignment
    )
    result = propose_multiscan(store, project, 5, ids)
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason"] == "LOW_CONFIDENCE"
    assert result["workflow_id"]
    assert result["needs_user_input"] is True
    assert result["candidate_created"] is False
    saved = multiscan_status(store, project, result["workflow_id"])
    assert saved["alignment_state"] == "NEEDS_USER_INPUT"
    assert saved["transforms"][1] is None
    assert saved["alignment_views"][1]["status"] == "UNRESOLVED"
    assert saved["alignment_views"][1]["suggested_transform_4x4"] == suggested.tolist()
    with pytest.raises(Conflict, match="MULTISCAN_NEEDS_USER_INPUT"):
        confirm_multiscan(
            store, project, result["workflow_id"], result["revision"], True
        )


def test_mcp_multiscan_status_exposes_bounded_preview_without_transform_matrices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import sys
    import types

    monkeypatch.setitem(sys.modules, "cadquery", types.ModuleType("cadquery"))
    from scan2cad_recovery import mcp_server

    points = [[float(i), 0.0, 0.0] for i in range(1200)]
    monkeypatch.setattr(mcp_server, "get_store", lambda: object())
    monkeypatch.setattr(
        mcp_server,
        "_multiscan_status",
        lambda *_: {
            "status": "REVIEW_REQUIRED",
            "workflow_id": "workflow-review",
            "revision": 4,
            "transforms": [[[1.0, 0.0, 0.0, 0.0]]],
            "candidate_created": False,
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "_multiscan_preview",
        lambda *_: {
            "status": "REVIEW_REQUIRED",
            "revision": 4,
            "preview": {
                "status": "PREVIEW_ONLY",
                "display_points": points,
                "display_point_count": len(points),
                "bounds": {"min": [0.0, 0.0, 0.0], "max": [1199.0, 0.0, 0.0]},
            },
        },
    )

    result = mcp_server.multiscan_status("project-test", "workflow-review")
    preview = result["preview"]
    assert result["status"] == "REVIEW_REQUIRED"
    assert "transforms" not in result
    assert result["candidate_created"] is False
    assert len(preview["display_points"]) == 128
    assert preview["display_point_count"] == 128
    assert preview["display_point_count_before_compaction"] == 1200
    assert preview["bounds"]["max"] == [1199.0, 0.0, 0.0]
    assert len(json.dumps(result, separators=(",", ":"))) < 20_000


def test_mcp_multiscan_status_refuses_preview_from_newer_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    monkeypatch.setitem(sys.modules, "cadquery", types.ModuleType("cadquery"))
    from scan2cad_recovery import mcp_server

    monkeypatch.setattr(mcp_server, "get_store", lambda: object())
    monkeypatch.setattr(
        mcp_server,
        "_multiscan_status",
        lambda *_: {"status": "REVIEW_REQUIRED", "revision": 7},
    )
    monkeypatch.setattr(
        mcp_server,
        "_multiscan_preview",
        lambda *_: {"revision": 8, "preview": {"status": "PREVIEW_ONLY"}},
    )

    assert mcp_server.multiscan_status("project-test", "workflow-review") == {
        "status": "REFUSED",
        "error": "PROJECT_REVISION_CONFLICT",
    }


def test_multiscan_propose_status_confirm_over_real_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store, project, ids = _project(workspace, first_scale=0.8, second_scale=0.8032)

    async def flow() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(workspace)],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposal_call = await session.call_tool(
                    "multiscan_propose",
                    {"project_id": project, "asset_ids": ids, "expected_revision": 5},
                )
                assert not proposal_call.isError
                proposal = json.loads(_mcp_text(proposal_call))
                assert proposal["status"] == "REVIEW_REQUIRED"
                assert proposal["preview"]["units"] == "mm"
                status_call = await session.call_tool(
                    "multiscan_status",
                    {"project_id": project, "workflow_id": proposal["workflow_id"]},
                )
                status = json.loads(_mcp_text(status_call))
                assert status["status"] == "REVIEW_REQUIRED"
                assert "transforms" not in status
                assert status["preview"]["status"] == "PREVIEW_ONLY"
                assert len(status["preview"]["display_points"]) <= 128
                assert status["preview"]["display_point_count"] == len(
                    status["preview"]["display_points"]
                )
                preview_call = await session.call_tool(
                    "multiscan_preview",
                    {"project_id": project, "workflow_id": proposal["workflow_id"]},
                )
                assert not preview_call.isError
                saved_preview = json.loads(_mcp_text(preview_call))
                assert saved_preview["status"] == "REVIEW_REQUIRED"
                assert saved_preview["revision"] == proposal["revision"]
                assert saved_preview["preview"]["status"] == "PREVIEW_ONLY"
                assert saved_preview["preview"]["display_point_count"] > 0
                confirm_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": proposal["revision"],
                        "confirmed": True,
                    },
                )
                confirmed = json.loads(_mcp_text(confirm_call))
                assert confirmed["status"] == "CONFIRMED"
                assert Path(confirmed["source_path"]).is_file()

    anyio.run(flow)


def test_multiscan_cancel_persists_across_mcp_restart(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store, project, ids = _project(workspace)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(workspace)],
    )

    async def flow() -> Any:
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposed_call = await session.call_tool(
                    "multiscan_propose",
                    {"project_id": project, "asset_ids": ids, "expected_revision": 5},
                )
                proposal = json.loads(_mcp_text(proposed_call))
                assert proposal["status"] == "REVIEW_REQUIRED"

        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                cancelled_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": proposal["revision"],
                        "confirmed": False,
                    },
                )
                cancelled = json.loads(_mcp_text(cancelled_call))
                assert cancelled["status"] == "CANCELLED"
                status_call = await session.call_tool(
                    "multiscan_status",
                    {"project_id": project, "workflow_id": proposal["workflow_id"]},
                )
                assert json.loads(_mcp_text(status_call))["status"] == "CANCELLED"
                repeated_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": cancelled["revision"],
                        "confirmed": False,
                    },
                )
                repeated = json.loads(_mcp_text(repeated_call))
                assert repeated["status"] == "CANCELLED"
                assert repeated["revision"] == cancelled["revision"]
                rejected_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": cancelled["revision"],
                        "confirmed": True,
                    },
                )
                rejected = json.loads(_mcp_text(rejected_call))
                assert rejected["status"] == "REFUSED"
                assert "MULTISCAN_WORKFLOW_NOT_REVIEWABLE" in rejected["error"]
        assert (
            multiscan_status(Store(workspace), project, proposal["workflow_id"])[
                "status"
            ]
            == "CANCELLED"
        )

    anyio.run(flow)


def test_multiscan_mesh_merge_over_real_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import json
    import sys
    import trimesh
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store = Store(workspace)
    project = ident("project")
    ids = [ident("asset"), ident("asset")]
    shape = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    shape.apply_scale([8.0, 5.0, 2.0])
    shape.apply_translation([4.0, -3.0, 7.0])
    with store.transaction() as c:
        c.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project, "MCP mesh merge", 1, utc()),
        )
        for index, asset_id in enumerate(ids):
            staged = tmp_path / f"mcp-mesh-{index}.ply"
            staged.write_bytes(
                trimesh.exchange.ply.export_ply(shape, encoding="binary_little_endian")
            )
            digest = store.publish(project, f"raw/{asset_id}.ply", staged)
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project,
                    "ply",
                    f"raw/{asset_id}.ply",
                    digest,
                    f"view-{index}.ply",
                    utc(),
                ),
            )
            _insert_confirmed_calibration(c, project, asset_id)
    with store.connect() as c:
        original_hashes = {
            asset_id: store.row(c, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }

    async def flow() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(workspace)],
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposed_call = await session.call_tool(
                    "multiscan_propose",
                    {"project_id": project, "asset_ids": ids, "expected_revision": 1},
                )
                assert not proposed_call.isError
                proposal = json.loads(_mcp_text(proposed_call))
                assert proposal["status"] == "REVIEW_REQUIRED"
                assert proposal["surface_mesh"]["status"] == "READY"
                assert (
                    proposal["surface_mesh"]["source_face_count"]
                    == len(shape.faces) * 2
                )
                current_revision = proposal["revision"]
                if proposal.get("needs_user_input"):
                    unresolved = proposal["unresolved_asset_ids"]
                    assert unresolved == [ids[1]]
                    adjust_call = await session.call_tool(
                        "multiscan_adjust",
                        {
                            "project_id": project,
                            "workflow_id": proposal["workflow_id"],
                            "expected_revision": current_revision,
                            "asset_id": ids[1],
                            "rotation_delta_deg": [0.0, 0.0, 0.0],
                            "translation_delta": [0.0, 0.0, 0.0],
                        },
                    )
                    adjusted = json.loads(_mcp_text(adjust_call))
                    assert adjusted["status"] == "REVIEW_REQUIRED"
                    assert adjusted["unresolved_asset_ids"] == []
                    current_revision = adjusted["revision"]
                confirm_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposal["workflow_id"],
                        "expected_revision": current_revision,
                        "confirmed": True,
                    },
                )
                confirmed = json.loads(_mcp_text(confirm_call))
                assert confirmed["status"] == "CONFIRMED", confirmed
                assert Path(confirmed["source_path"]).is_file()
                merged = cast(
                    trimesh.Trimesh,
                    trimesh.load(
                        confirmed["source_path"],
                        file_type="ply",
                        force="mesh",
                        process=False,
                    ),
                )
                assert len(merged.faces) > 0
                assert merged.is_watertight

    anyio.run(flow)
    with store.connect() as c:
        assert all(
            store.row(c, "assets", asset_id, project)["sha256"] == digest
            for asset_id, digest in original_hashes.items()
        )


def test_multiscan_candidate_lineage_over_real_mcp_stdio(tmp_path: Path) -> None:
    import anyio
    import json
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    workspace = tmp_path / "workspace"
    store, project, ids = _project(workspace)
    with store.connect() as connection:
        source_hashes = {
            asset_id: store.row(connection, "assets", asset_id, project)["sha256"]
            for asset_id in ids
        }
    script = tmp_path / "mcp_candidate_server.py"
    script.write_text(
        "import json, sys, types\n"
        "from pathlib import Path\n"
        "engine = types.ModuleType('scan2cad_recovery.smart_cad_engine')\n"
        "class CandidateEngine:\n"
        " def process_and_reconstruct(self, source_path, stage, *, scale_mm, enable_design_intent):\n"
        "  stage.mkdir(parents=True, exist_ok=True)\n"
        "  (stage / 'model.step').write_text('ISO-10303-21;\\nEND-ISO-10303-21;\\n', encoding='ascii')\n"
        "  (stage / 'model.cad.json').write_text('{\"family\":\"GENERAL_ARBITRARY_BREP\",\"parameters\":{}}', encoding='utf-8')\n"
        '  (stage / \'validation.json\').write_text(\'{\\"status\\":\\"VALID\\",\\"step_roundtrip_valid\\":true,\\"solid_count\\":1,\\"brep_valid\\":true,\\"volume_mm3\\":1.0}\', encoding=\'utf-8\')\n'
        "  return {'status':'BUILT','unknown_regions':[],'metrology':{}}\n"
        "engine.SmartGPUEngine = CandidateEngine\n"
        "sys.modules[engine.__name__] = engine\n"
        "from scan2cad_recovery import mcp_server\n"
        "mcp_server.cad_validate = lambda project_id, candidate_id: {'status':'VALID'}\n"
        "mcp_server.main()\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    repository_root = str(Path(__file__).resolve().parents[1])
    environment["PYTHONPATH"] = (
        repository_root + os.pathsep + environment.get("PYTHONPATH", "")
    )

    async def flow() -> Any:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(script), "--data-dir", str(workspace)],
            env=environment,
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                proposed_call = await session.call_tool(
                    "multiscan_propose",
                    {"project_id": project, "asset_ids": ids, "expected_revision": 5},
                )
                proposed = json.loads(_mcp_text(proposed_call))
                assert proposed["status"] == "REVIEW_REQUIRED"
                confirmed_call = await session.call_tool(
                    "multiscan_confirm",
                    {
                        "project_id": project,
                        "workflow_id": proposed["workflow_id"],
                        "expected_revision": proposed["revision"],
                        "confirmed": True,
                    },
                )
                confirmed = json.loads(_mcp_text(confirmed_call))
                assert confirmed["status"] == "CONFIRMED"
                candidate_call = await session.call_tool(
                    "scan_to_cad",
                    {
                        "project_id": project,
                        "asset_id": confirmed["derived_asset_id"],
                        "expected_revision": confirmed["revision"],
                        "confirm_reconstruction": True,
                    },
                )
                assert not candidate_call.isError
                candidate = json.loads(_mcp_text(candidate_call))
                assert candidate["status"] == "REVIEW_REQUIRED", candidate
                assert (
                    candidate["multiscan_provenance"]["workflow_id"]
                    == proposed["workflow_id"]
                )
                assert candidate["multiscan_provenance"]["source_asset_ids"] == ids
                assert candidate["multiscan_provenance"]["source_sha256s"] == [
                    source_hashes[asset_id] for asset_id in ids
                ]
                assert [
                    source["sha256"]
                    for source in candidate["multiscan_provenance"]["source_scans"]
                ] == [source_hashes[asset_id] for asset_id in ids]
                assert candidate["unknown_region_notes"] == proposed["unknown_regions"]
                lineage = json.loads(
                    Path(candidate["artifacts"]["lineage.json"]["path"]).read_text(
                        encoding="utf-8"
                    )
                )
                assert (
                    lineage["multiscan_provenance"]["derived_sha256"]
                    == confirmed["derived_sha256"]
                )

    anyio.run(flow)


def test_multiscan_http_propose_preview_confirm(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import SMART_GPU_RECONSTRUCTION_AVAILABLE, create_app

    store, project, ids = _project(tmp_path, first_scale=0.8, second_scale=0.8032)
    token = "multiscan-test-" + "t" * 40
    headers = {"Authorization": f"Bearer {token}"}
    app = create_app(tmp_path, token=token)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        version_response = client.get("/api/v1/version", headers=headers)
        assert version_response.status_code == 200
        version = version_response.json()
        assert version["capabilities"]["multiscan_registration"] is True
        from scan2cad_recovery.general_reconstruction import HAS_OCP

        assert version["capabilities"]["cad_reconstruction"] is HAS_OCP
        assert version["capabilities"]["smart_gpu_reconstruction"] is (
            SMART_GPU_RECONSTRUCTION_AVAILABLE
        )
        response = client.post(
            f"/api/v1/projects/{project}/multiscan/propose",
            headers=headers,
            json={"expected_revision": 5, "asset_ids": ids},
        )
        assert response.status_code == 200, response.text
        proposal = response.json()
        assert proposal["status"] == "REVIEW_REQUIRED"
        assert proposal["preview"]["units"] == "mm"
        assert proposal["preview"]["status"] == "PREVIEW_ONLY"
        status = client.get(
            f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}",
            headers=headers,
        )
        assert status.json()["status"] == "REVIEW_REQUIRED"
        saved_preview = client.get(
            f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/preview",
            headers=headers,
        )
        assert saved_preview.status_code == 200, saved_preview.text
        saved_review = saved_preview.json()
        assert saved_review["status"] == "REVIEW_REQUIRED"
        assert saved_review["revision"] == proposal["revision"]
        assert saved_review["preview"]["status"] == "PREVIEW_ONLY"
        assert saved_review["preview"]["display_point_count"] > 0
        confirmed = client.post(
            f"/api/v1/projects/{project}/multiscan/{proposal['workflow_id']}/confirm",
            headers=headers,
            json={"expected_revision": proposal["revision"], "confirmed": True},
        )
        assert confirmed.status_code == 200, confirmed.text
        result = confirmed.json()
        assert result["candidate_created"] is False
        assert result["preview_url"].endswith(
            f"/assets/{result['derived_asset_id']}/preview?max_points=5000"
        )


def test_multiscan_candidate_keeps_source_registration_and_unknown_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import sys
    from types import SimpleNamespace
    from scan2cad_recovery import mcp_server

    store, project, ids = _project(tmp_path)
    proposal = propose_multiscan(store, project, 5, ids)
    confirmed = confirm_multiscan(
        store, project, proposal["workflow_id"], proposal["revision"], True
    )
    workflow = multiscan_status(store, project, proposal["workflow_id"])

    class CandidateEngine:
        def process_and_reconstruct(
            self,
            source_path: Any,
            stage: Any,
            *,
            scale_mm: float | None,
            enable_design_intent: bool,
        ) -> Any:
            stage.mkdir(parents=True, exist_ok=True)
            (stage / "model.step").write_text(
                "ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="ascii"
            )
            (stage / "model.cad.json").write_text(
                json.dumps({"family": "GENERAL_ARBITRARY_BREP", "parameters": {}}),
                encoding="utf-8",
            )
            (stage / "validation.json").write_text(
                json.dumps(
                    {
                        "status": "VALID",
                        "step_roundtrip_valid": True,
                        "solid_count": 1,
                        "brep_valid": True,
                        "volume_mm3": 1.0,
                    }
                ),
                encoding="utf-8",
            )
            return {"status": "BUILT", "unknown_regions": [], "metrology": {}}

    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    monkeypatch.setattr(
        mcp_server, "cad_validate", lambda project_id, candidate_id: {"status": "VALID"}
    )
    monkeypatch.setitem(
        sys.modules,
        "scan2cad_recovery.smart_cad_engine",
        SimpleNamespace(SmartGPUEngine=CandidateEngine),
    )
    result = mcp_server.scan_to_cad(
        project_id=project,
        asset_id=confirmed["derived_asset_id"],
        expected_revision=confirmed["revision"],
    )

    assert result["status"] == "REVIEW_REQUIRED"
    lineage_path = Path(result["artifacts"]["lineage.json"]["path"])
    lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
    assert lineage["multiscan_provenance"]["workflow_id"] == proposal["workflow_id"]
    assert lineage["multiscan_provenance"]["source_asset_ids"] == ids
    assert len(lineage["multiscan_provenance"]["source_scans"]) == len(ids)
    assert lineage["multiscan_provenance"]["transforms"] == workflow["transforms"]
    assert lineage["unknown_region_notes"] == proposal["unknown_regions"]
    assert (
        lineage["multiscan_provenance"]["derived_sha256"] == confirmed["derived_sha256"]
    )


def test_multiscan_weld_does_not_collapse_same_scan_vertices_through_another_scan() -> None:
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import _merge_observed_meshes

    reference_vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [3.0e-6, 0.0, 0.0],
            [0.0, 10.0, 0.0],
        ]
    )
    moving_vertices = np.array(
        [
            [1.5e-6, 0.0, 0.0],
            [10.0, 0.0, 0.0],
            [10.0, 10.0, 0.0],
        ]
    )
    rows = [
        {
            "surface_mesh": {
                "vertices": reference_vertices,
                "faces": np.array([[0, 1, 2]]),
            }
        },
        {"surface_mesh": {"vertices": moving_vertices, "faces": np.array([[0, 1, 2]])}},
    ]
    identity = np.eye(4).tolist()

    merged = cast(
        trimesh.Trimesh,
        trimesh.load(
            io.BytesIO(_merge_observed_meshes(rows, [identity, identity])),
            file_type="ply",
            process=False,
        ),
    )

    assert len(merged.faces) == 2


def test_multiscan_weld_does_not_join_a_transitive_chain_wider_than_tolerance() -> None:
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import _merge_observed_meshes

    offsets = (0.0, 1.5e-6, 3.0e-6)
    far_vertices = (
        [[0.0, 10.0, 0.0], [0.0, 0.0, 10.0]],
        [[10.0, 10.0, 10.0], [10.0, 10.0, 0.0]],
        [[10.0, 0.0, 10.0], [10.0, 0.0, 0.0]],
    )
    rows = []
    for offset, far in zip(offsets, far_vertices):
        rows.append(
            {
                "surface_mesh": {
                    "vertices": np.array([[offset, 0.0, 0.0], *far]),
                    "faces": np.array([[0, 1, 2]]),
                }
            }
        )
    identity = np.eye(4).tolist()

    merged = cast(
        trimesh.Trimesh,
        trimesh.load(
            io.BytesIO(_merge_observed_meshes(rows, [identity] * len(rows))),
            file_type="ply",
            process=False,
        ),
    )
    near_origin = np.all(np.abs(merged.vertices) < 1e-5, axis=1)

    assert np.count_nonzero(near_origin) == 2


def test_multiscan_mesh_merge_keeps_only_finest_equivalent_surface() -> None:
    import io
    import trimesh
    from scan2cad_recovery.multiscan_workflow import (
        _SurfaceEquivalence,
        _equivalent_tessellated_surface,
        _merge_observed_meshes,
    )

    coarse = trimesh.creation.box(extents=[13.0, 7.0, 3.0])
    subdivide = cast(
        Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]],
        trimesh.remesh.subdivide,
    )
    fine_vertices, fine_faces = subdivide(coarse.vertices, coarse.faces)
    fine = trimesh.Trimesh(vertices=fine_vertices, faces=fine_faces, process=False)
    assert (
        _equivalent_tessellated_surface(
            coarse.vertices,
            coarse.faces,
            fine.vertices,
            fine.faces,
            1e-6,
        )
        is _SurfaceEquivalence.EQUIVALENT
    )
    rows = [
        {"surface_mesh": {"vertices": coarse.vertices, "faces": coarse.faces}},
        {"surface_mesh": {"vertices": fine.vertices, "faces": fine.faces}},
    ]
    identity = np.eye(4).tolist()

    merged = cast(
        trimesh.Trimesh,
        trimesh.load(
            io.BytesIO(_merge_observed_meshes(rows, [identity, identity])),
            file_type="ply",
            process=False,
        ),
    )

    assert len(merged.faces) == len(fine.faces)
    assert len(merged.split(only_watertight=False)) == 1
    assert merged.is_watertight
    assert np.isclose(abs(merged.volume), abs(fine.volume))


def test_mesh_equivalence_rejects_a_local_surface_change_with_same_bounds() -> None:
    import trimesh
    from scan2cad_recovery.multiscan_workflow import (
        _SurfaceEquivalence,
        _equivalent_tessellated_surface,
    )

    coarse = trimesh.creation.box(extents=[13.0, 7.0, 3.0])
    subdivide = cast(
        Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]],
        trimesh.remesh.subdivide,
    )
    fine_vertices, fine_faces = subdivide(coarse.vertices, coarse.faces)
    center = np.flatnonzero(
        (np.abs(fine_vertices[:, 0]) < 1e-8)
        & (np.abs(fine_vertices[:, 1]) < 1e-8)
        & (np.abs(fine_vertices[:, 2] - 1.5) < 1e-8)
    )
    assert len(center) == 1
    fine_vertices[center[0], 2] -= 0.01

    result = _equivalent_tessellated_surface(
        coarse.vertices,
        coarse.faces,
        fine_vertices,
        fine_faces,
        1e-6,
    )

    assert result is not _SurfaceEquivalence.EQUIVALENT


def test_multiscan_point_limit_preserves_small_views_and_is_deterministic() -> None:
    from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points

    dense = np.column_stack(
        (
            np.linspace(0.0, 100.0, 10_000),
            np.sin(np.linspace(0.0, 30.0, 10_000)),
            np.zeros(10_000),
        )
    )
    sparse = np.column_stack((np.full(10, 200.0), np.arange(10.0), np.zeros(10)))
    rows = [{"points": dense}, {"points": sparse}]
    identity = np.eye(4).tolist()

    points, report = _balanced_multiscan_points(
        rows, [identity, identity], max_points=100
    )
    repeated, repeated_report = _balanced_multiscan_points(
        rows, [identity, identity], max_points=100
    )

    assert len(points) == 100
    assert report["input_point_counts"] == [10_000, 10]
    assert report["sampled_point_counts"] == [90, 10]
    assert np.count_nonzero(points[:, 0] >= 200.0) == 10
    assert report == repeated_report
    assert np.array_equal(points, repeated)


def test_confirm_three_scans_enforces_sampling_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.multiscan_workflow as workflow

    store, project, ids = _project(tmp_path)
    third_id = ident("asset")
    source = load_scan(store.path(project, f"raw/{ids[0]}.ply"), "ply")
    staged = tmp_path / "third.ply"
    write_binary_ply(staged, source.astype(np.float32))
    relative = f"raw/{third_id}.ply"
    digest = store.publish(project, relative, staged)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (third_id, project, "ply", relative, digest, "third.ply", utc()),
        )
        _insert_confirmed_calibration(connection, project, third_id)
    ids.append(third_id)
    source_bytes = [store.path(project, f"raw/{asset_id}.ply").read_bytes() for asset_id in ids]

    original = workflow._balanced_multiscan_points
    monkeypatch.setattr(workflow, "_load_surface_mesh", lambda *_: None)

    def limited_and_repeatable(rows: Any, transforms: Any) -> Any:
        points, metadata = original(rows, transforms, max_points=101)
        repeated, repeated_metadata = original(rows, transforms, max_points=101)
        np.testing.assert_array_equal(points, repeated)
        assert metadata == repeated_metadata
        return points, metadata

    monkeypatch.setattr(workflow, "_balanced_multiscan_points", limited_and_repeatable)
    proposal = propose_multiscan(store, project, 5, ids)
    confirmed = confirm_multiscan(store, project, proposal["workflow_id"], proposal["revision"], True)

    assert confirmed["merged_point_count"] == 101
    assert confirmed["point_sampling"]["sampled_point_counts"] == [34, 34, 33]
    assert confirmed["source_asset_ids"] == ids
    assert [store.path(project, f"raw/{asset_id}.ply").read_bytes() for asset_id in ids] == source_bytes
    merged = load_scan(store.path(project, f"raw/{confirmed['derived_asset_id']}.ply"), "ply")
    assert len(merged) == 101


def test_multiscan_voxel_averages_match_scalar_accumulation(monkeypatch: pytest.MonkeyPatch) -> None:
    import inspect
    import scan2cad_recovery.multiscan_workflow as workflow

    monkeypatch.setattr(workflow, "voxel_downsample_rust", lambda *_: None)

    code = inspect.getsource(workflow._balanced_multiscan_points)
    start = code.index("            reduced_points = np.column_stack(")
    end = code.index("            reduced_points /= counts[:, None]", start)
    old = "            reduced_points = np.zeros((len(counts), 3), dtype=np.float64)\n            np.add.at(reduced_points, inverse, cloud)\n"
    namespace = dict(vars(workflow))
    exec(compile(code[:start] + old + code[end:], workflow.__file__, "exec"), namespace)
    baseline = namespace["_balanced_multiscan_points"]
    rng = np.random.default_rng(20261202)
    for offset in (np.zeros(3), np.array([1e8, -1e8, 5e7])):
        points = rng.normal(size=(5000, 3)) * [20.0, 8.0, 3.0] + offset
        points[:100] = points[100:200]
        rows = [{"points": points}, {"points": points + [40.0, 0.0, 0.0]}]
        transforms = [np.eye(4)] * 2
        expected, expected_meta = baseline(rows, transforms, max_points=3000)
        actual, actual_meta = workflow._balanced_multiscan_points(rows, transforms, max_points=3000)
        np.testing.assert_array_equal(actual, expected)
        assert actual_meta == expected_meta


def test_multiscan_small_voxels_do_not_cold_load_rust(monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.multiscan_workflow as workflow

    points = np.random.default_rng(42).normal(size=(30, 3))
    calls = []
    monkeypatch.setattr(workflow, "rust_library_loaded", lambda: False)
    monkeypatch.setattr(workflow, "voxel_downsample_rust", lambda *_: calls.append(1))
    workflow._balanced_multiscan_points([{"points": points}], [np.eye(4)], max_points=15)
    assert calls == []
    monkeypatch.setattr(workflow, "rust_library_loaded", lambda: True)
    workflow._balanced_multiscan_points([{"points": points}], [np.eye(4)], max_points=15)
    assert calls


def test_multiscan_native_voxels_match_numpy_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.multiscan_workflow as workflow

    native = getattr(workflow, "voxel_downsample_rust")
    if native(np.zeros((1, 3)), 1.0) is None:
        pytest.skip("native voxel ABI unavailable")
    rng = np.random.default_rng(20261202)
    for offset in (np.zeros(3), np.array([1e8, -1e8, 5e7])):
        points = rng.normal(size=(5000, 3)) * [20.0, 8.0, 3.0] + offset
        points[:100] = points[100:200]
        rows = [{"points": points}, {"points": points + [40.0, 0.0, 0.0]}]
        transforms = [np.eye(4)] * 2
        monkeypatch.setattr(workflow, "voxel_downsample_rust", lambda *_: None)
        expected, expected_meta = workflow._balanced_multiscan_points(rows, transforms, max_points=3000)
        monkeypatch.setattr(workflow, "voxel_downsample_rust", native)
        actual, actual_meta = workflow._balanced_multiscan_points(rows, transforms, max_points=3000)
        np.testing.assert_array_equal(actual, expected)
        assert actual_meta == expected_meta


@pytest.mark.parametrize("name", ["bunny.ply", "fandisk.ply"])
def test_multiscan_native_voxels_match_numpy_on_scan_fixture(monkeypatch: pytest.MonkeyPatch, name: Any) -> None:
    import trimesh
    import scan2cad_recovery.multiscan_workflow as workflow

    native = getattr(workflow, "voxel_downsample_rust")
    if native(np.zeros((1, 3)), 1.0) is None:
        pytest.skip("native voxel ABI unavailable")
    source = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / name
    points = np.asarray(cast(trimesh.Trimesh, trimesh.load(source, process=False)).vertices, dtype=np.float64)
    rows = [{"points": points}, {"points": points}]
    matrix = np.eye(4)
    matrix[:3, 3] = [0.1, -0.2, 0.3]
    transforms = [np.eye(4), matrix]
    monkeypatch.setattr(workflow, "voxel_downsample_rust", lambda *_: None)
    expected, expected_meta = workflow._balanced_multiscan_points(rows, transforms, max_points=4000)
    monkeypatch.setattr(workflow, "voxel_downsample_rust", native)
    actual, actual_meta = workflow._balanced_multiscan_points(rows, transforms, max_points=4000)
    np.testing.assert_array_equal(actual, expected)
    assert actual_meta == expected_meta


def test_multiscan_point_limit_uses_world_voxels_at_large_offsets() -> None:
    from scan2cad_recovery.multiscan_workflow import _balanced_multiscan_points

    axis = np.linspace(0.0, 100.0, 400)
    xx, yy = np.meshgrid(axis, axis)
    origin = np.array([100_000_000.0, -100_000_000.0, 50_000_000.0])
    first = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(xx.size))) + origin
    second = first + np.array([150.0, 0.0, 0.0])
    identity = np.eye(4).tolist()

    points, report = _balanced_multiscan_points(
        [{"points": first}, {"points": second}],
        [identity, identity],
        max_points=100_000,
    )

    assert report["backend"] == "cpu"
    assert report["sampled_point_counts"] == [50_000, 50_000]
    assert len(points) == 100_000
    assert np.isfinite(points).all()
    assert float(points[:, 0].min() - origin[0]) < 1.0
    assert float(points[:, 0].max() - origin[0]) > 249.0


def test_registration_graph_resolves_earlier_view_through_later_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scan2cad_recovery import multiscan_workflow
    store, project, ids = _chain_project(tmp_path)
    monkeypatch.setattr(multiscan_workflow, "_load_surface_mesh", lambda *_: None)
    calls = []

    def align(_reference: Any, _moving: Any) -> Any:
        calls.append(True)
        if len(calls) == 1:
            return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "confidence": 0.0,
                    "rms_source_units_estimate": float("inf"), "matrix": None}
        matrix = np.eye(4)
        matrix[0, 3] = 4.0 if len(calls) == 2 else 1.0
        return {"status": "ALIGNED", "matrix": matrix.tolist(), "confidence": 0.9}

    monkeypatch.setattr(multiscan_workflow, "propose_pairwise_alignment", align)
    result = propose_multiscan(store, project, 2, ids)
    assert len(calls) == 3
    assert result["alignment_state"] == "ALIGNED"
    assert result["candidate_created"] is False
    saved = multiscan_status(store, project, result["workflow_id"])
    np.testing.assert_allclose(np.asarray(saved["transforms"][1])[:3, 3], [3.0, 0.0, 0.0])
    np.testing.assert_allclose(np.asarray(saved["transforms"][2])[:3, 3], [4.0, 0.0, 0.0])
    assert result["pairwise"][0]["rms_source_units_estimate"] is None
