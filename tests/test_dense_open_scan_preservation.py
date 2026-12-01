from pathlib import Path

import numpy as np
import pytest
import trimesh

import scan2cad_recovery.general_reconstruction as reconstruction
from scan2cad_recovery.reconstruction import mesh_conditioning
pytestmark = pytest.mark.unit


def test_dense_open_scan_routes_to_lossless_tessellated_step(tmp_path, monkeypatch):
    source_mesh = trimesh.Trimesh(
        vertices=np.asarray(
            [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.0], [0.0, 1.0, 0.0]]
        ),
        faces=np.asarray([[0, 1, 2], [0, 2, 3]]),
        process=False,
    )
    source = tmp_path / "open_scan.stl"
    source_mesh.export(source)
    seen = {}

    monkeypatch.setattr(reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)

    def tessellated_writer(vertices, faces, output_dir, **kwargs):
        seen["vertices"] = vertices.copy()
        seen["faces"] = faces.copy()
        seen["boundaries"] = kwargs["observed_open_boundaries"]
        seen["budget"] = kwargs["simplification_face_budget"]
        return {
            "status": "SUCCESS",
            "candidate_kind": "OPEN_SURFACE",
            "surface_representation": "TESSELLATED_AP242",
        }

    def reduction_must_not_run(*_args, **_kwargs):
        raise AssertionError("dense open scans must not be reduced before STEP export")

    monkeypatch.setattr(reconstruction, "_write_tessellated_open_surface_draft", tessellated_writer)
    monkeypatch.setattr(mesh_conditioning, "reduce_triangle_mesh", reduction_must_not_run)

    result = reconstruction.reconstruct_arbitrary_scan(
        source,
        tmp_path / "candidate",
        max_faces=1,
        planar_patch_tolerance_mm=0.0,
        cylindrical_patch_tolerance_mm=0.0,
    )

    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["surface_representation"] == "TESSELLATED_AP242"
    assert len(seen["faces"]) == len(source_mesh.faces)
    assert np.allclose(seen["vertices"], source_mesh.vertices)
    assert len(seen["boundaries"]) == 1
    assert seen["budget"]["used"] == len(source_mesh.faces)
    assert seen["budget"]["reduction_applied"] is False


def test_dense_open_scan_auto_fit_keeps_unknown_boundary_over_real_mcp_stdio(tmp_path):
    pytest.importorskip("OCP")
    pytest.importorskip("mcp")
    import anyio
    import json
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    side = 167
    grid = np.arange(side * side, dtype=np.int64).reshape(side, side)
    cells = grid[:-1, :-1]
    a = cells.ravel()
    b = grid[:-1, 1:].ravel()
    c = grid[1:, 1:].ravel()
    d = (grid[1:, :-1]).ravel()
    faces = np.column_stack((np.concatenate((a, a)), np.concatenate((b, c)), np.concatenate((c, d))))
    xx, yy = np.meshgrid(np.arange(side, dtype=np.float64), np.arange(side, dtype=np.float64))
    vertices = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(side * side)))
    source_mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    source = tmp_path / "dense_open.stl"
    source_mesh.export(source)
    output_dir = tmp_path / "mcp_candidate"

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "scan2cad_recovery.mcp_server", "--data-dir", str(tmp_path / "store")],
            env={**os.environ, "SCAN2CAD_ALLOWED_FILE_ROOTS": str(tmp_path)},
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                response = await session.call_tool(
                    "reconstruct_arbitrary_object",
                    {"input_path": str(source), "output_dir": str(output_dir), "scale_mm": 1.0},
                )
                assert not response.isError
                result = json.loads(response.content[0].text)
                assert result["status"] == "SUCCESS", result
                assert result["candidate_kind"] == "OPEN_SURFACE"
                validation = json.loads(Path(result["files"]["validation"]).read_text())
                assert validation["step_roundtrip_valid"] is True
                assert validation["surface_representation"] == "HYBRID_ANALYTIC_PLANAR_PATCHES"
                assert validation["planar_patch_aggregation"]["patch_count"] > 0
                assert validation["step_geometry_match"]["matches"] is True
                assert validation["solid_count"] == 0
                assert any(
                    region.get("status") == "UNKNOWN"
                    for region in validation["unknown_regions"]
                )
                assert Path(result["files"]["step"]).is_file()

    anyio.run(run)
