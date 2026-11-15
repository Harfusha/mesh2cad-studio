from pathlib import Path

import pytest

from scan2cad_recovery import upload_guard
from scan2cad_recovery.upload_guard import UploadRejected, validate_scan_media_type, validate_scan_signature
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("payload", [
    b"PK\x03\x04archive", b"PK\x05\x06archive", b"\x1f\x8bgzip", b"7z\xbc\xaf'\x1carchive",
])
def test_rejects_compressed_or_archived_scan_payloads(tmp_path, payload):
    source = tmp_path / "scan.ply"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match="COMPRESSED_OR_ARCHIVE_INPUT"):
        validate_scan_signature(source, "ply")


def test_scan_media_type_must_match_extension_or_be_neutral():
    validate_scan_media_type("ply", "application/octet-stream")
    validate_scan_media_type("obj", "text/plain; charset=utf-8")

    with pytest.raises(UploadRejected, match="MIME_EXTENSION_MISMATCH"):
        validate_scan_media_type("ply", "image/jpeg")


def test_rejects_non_identity_content_encoding():
    with pytest.raises(UploadRejected, match="UNSUPPORTED_CONTENT_ENCODING"):
        validate_scan_media_type("ply", "application/octet-stream", content_encoding="gzip")


def test_obj_preflight_rejects_oversized_line_before_parser(tmp_path):
    source = tmp_path / "long-comment.obj"
    source.write_bytes(b"#" + b"x" * 4096 + b"\n")

    with pytest.raises(UploadRejected, match="OBJ_LINE_LIMIT"):
        validate_scan_signature(source, "obj")


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"# comment only\n", "MISSING_VERTEX_ELEMENT"),
        (b"v 0 0 0\nv 1 0 0\nf 1 2 2\n", "POINT_COUNT_LIMIT"),
        (b"v 0 0 0\nv 1 0 0\nv 0 1 0\n", "MISSING_FACE_ELEMENT"),
    ],
)
def test_obj_preflight_requires_mesh_geometry_before_parser(tmp_path, payload, error):
    source = tmp_path / "incomplete.obj"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match=error):
        validate_scan_signature(source, "obj")


def test_ascii_stl_preflight_rejects_oversized_line_before_parser(tmp_path):
    source = tmp_path / "long-line.stl"
    source.write_bytes(b"solid " + b"x" * 4090 + b"\n")

    with pytest.raises(UploadRejected, match="STL_LINE_LIMIT"):
        validate_scan_signature(source, "stl")


def test_ply_declared_vertex_and_face_counts_are_bounded_before_parser_allocation(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_guard, "MAX_SCAN_VERTICES", 3)
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 2)
    source = tmp_path / "oversized.ply"

    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\nend_header\n")
    with pytest.raises(UploadRejected, match="VERTEX_COUNT_LIMIT"):
        validate_scan_signature(source, "ply")

    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nelement face 3\nproperty list uchar int vertex_indices\nend_header\n")
    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        validate_scan_signature(source, "ply")


def test_binary_stl_declared_triangle_count_is_bounded_before_parser(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 1)
    source = tmp_path / "oversized-binary.stl"
    source.write_bytes(b"binary STL".ljust(80, b" ") + (2).to_bytes(4, "little") + bytes(100))

    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        validate_scan_signature(source, "stl")


def test_ascii_stl_facet_count_is_bounded_before_parser(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 1)
    source = tmp_path / "oversized-ascii.stl"
    facet = (
        b"facet normal 0 0 1\nouter loop\n"
        b"vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
        b"endloop\nendfacet\n"
    )
    source.write_bytes(b"solid mesh\n" + facet * 2 + b"endsolid mesh\n")

    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        validate_scan_signature(source, "stl")


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        (b"not an STL", "INVALID_STL_HEADER"),
        (b"binary STL".ljust(80, b" ") + (0).to_bytes(4, "little"), "DEGENERATE_MESH"),
        (b"binary STL".ljust(80, b" ") + (1).to_bytes(4, "little") + bytes(25), "INVALID_STL_SIZE"),
    ],
)
def test_stl_preflight_rejects_short_or_truncated_binary_records(tmp_path, payload, error):
    source = tmp_path / "truncated.stl"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match=error):
        validate_scan_signature(source, "stl")


def test_analysis_worker_refuses_archived_payload_before_parsing(tmp_path, capsys):
    from scan2cad_recovery.analysis_worker import main

    source = tmp_path / "payload.ply"
    source.write_bytes(bytes.fromhex("504b0304") + b"zip payload")
    output = tmp_path / "proposal.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY", "--output", str(output),
                 "--workspace-root", str(tmp_path)]) == 2
    assert 'COMPRESSED_OR_ARCHIVE_INPUT' in capsys.readouterr().out
    assert not output.exists()


def test_analysis_worker_refuses_source_outside_approved_workspace(tmp_path, capsys):
    from scan2cad_recovery.analysis_worker import main

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "outside.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nend_header\n")
    output = workspace / "proposal.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY", "--output", str(output),
                 "--workspace-root", str(workspace)]) == 2
    assert 'UNAPPROVED_WORKER_SOURCE' in capsys.readouterr().out
    assert not output.exists()


def test_analysis_worker_reads_and_writes_inside_approved_workspace(tmp_path):
    import json
    from scan2cad_recovery.analysis_worker import main

    source = tmp_path / "scan.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 1\n")
    output = tmp_path / "proposal.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY",
                 "--output", str(output), "--workspace-root", str(tmp_path)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "REVIEW_REQUIRED"


def test_analysis_worker_refuses_output_outside_approved_workspace(tmp_path, capsys):
    from scan2cad_recovery.analysis_worker import main

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = workspace / "scan.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 1\n")
    output = tmp_path / "outside.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY", "--output", str(output),
                 "--workspace-root", str(workspace)]) == 2
    assert 'UNAPPROVED_WORKER_OUTPUT' in capsys.readouterr().out
    assert not output.exists()


def test_preview_worker_requires_approved_workspace_and_writes_within_it(tmp_path):
    import json
    from scan2cad_recovery.preview_worker import main

    source = tmp_path / "scan.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 1\n")
    output = tmp_path / "preview.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--max-points", "100",
                 "--output", str(output), "--workspace-root", str(tmp_path)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PREVIEW_ONLY"
