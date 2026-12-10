import json
from pathlib import Path

import pytest

from scan2cad_recovery import upload_guard
from scan2cad_recovery.upload_guard import UploadRejected, validate_scan_media_type, validate_scan_signature
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("payload", [
    b"PK\x03\x04archive",
    b"PK\x05\x06archive",
    b"PK\x07\x08archive",
    b"\x1f\x8bgzip",
    b"BZhcompressed",
    b"\xfd7zXZ\x00compressed",
    b"\x28\xb5\x2f\xfdcompressed",
    b"7z\xbc\xaf'\x1carchive",
    b"Rar!\x1a\x07archive",
])
def test_rejects_compressed_or_archived_scan_payloads(
    tmp_path: Path, payload: bytes
) -> None:
    source = tmp_path / "scan.ply"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match="COMPRESSED_OR_ARCHIVE_INPUT"):
        validate_scan_signature(source, "ply")


def test_scan_media_type_must_match_extension_or_be_neutral() -> None:
    validate_scan_media_type("ply", "application/octet-stream")
    validate_scan_media_type("obj", "text/plain; charset=utf-8")

    with pytest.raises(UploadRejected, match="MIME_EXTENSION_MISMATCH"):
        validate_scan_media_type("ply", "image/jpeg")


def test_rejects_non_identity_content_encoding() -> None:
    with pytest.raises(UploadRejected, match="UNSUPPORTED_CONTENT_ENCODING"):
        validate_scan_media_type("ply", "application/octet-stream", content_encoding="gzip")


def test_obj_preflight_rejects_oversized_line_before_parser(tmp_path: Path) -> None:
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
def test_obj_preflight_requires_mesh_geometry_before_parser(
    tmp_path: Path, payload: bytes, error: str
) -> None:
    source = tmp_path / "incomplete.obj"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match=error):
        validate_scan_signature(source, "obj")


def test_ascii_stl_preflight_rejects_oversized_line_before_parser(
    tmp_path: Path,
) -> None:
    source = tmp_path / "long-line.stl"
    source.write_bytes(b"solid " + b"x" * 4090 + b"\n")

    with pytest.raises(UploadRejected, match="STL_LINE_LIMIT"):
        validate_scan_signature(source, "stl")


def test_ply_declared_vertex_and_face_counts_are_bounded_before_parser_allocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload_guard, "MAX_SCAN_VERTICES", 3)
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 2)
    source = tmp_path / "oversized.ply"

    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\nend_header\n")
    with pytest.raises(UploadRejected, match="VERTEX_COUNT_LIMIT"):
        validate_scan_signature(source, "ply")

    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nelement face 3\nproperty list uchar int vertex_indices\nend_header\n")
    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        validate_scan_signature(source, "ply")


def test_binary_stl_declared_triangle_count_is_bounded_before_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 1)
    source = tmp_path / "oversized-binary.stl"
    source.write_bytes(b"binary STL".ljust(80, b" ") + (2).to_bytes(4, "little") + bytes(100))

    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        validate_scan_signature(source, "stl")


def test_ascii_stl_facet_count_is_bounded_before_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
def test_stl_preflight_rejects_short_or_truncated_binary_records(
    tmp_path: Path, payload: bytes, error: str
) -> None:
    source = tmp_path / "truncated.stl"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match=error):
        validate_scan_signature(source, "stl")


def test_analysis_worker_refuses_archived_payload_before_parsing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scan2cad_recovery.analysis_worker import main

    source = tmp_path / "payload.ply"
    source.write_bytes(bytes.fromhex("504b0304") + b"zip payload")
    output = tmp_path / "proposal.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY", "--output", str(output),
                 "--workspace-root", str(tmp_path)]) == 2
    assert 'COMPRESSED_OR_ARCHIVE_INPUT' in capsys.readouterr().out
    assert not output.exists()


def test_analysis_worker_refuses_source_outside_approved_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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


def test_analysis_worker_reads_and_writes_inside_approved_workspace(
    tmp_path: Path,
) -> None:
    from scan2cad_recovery.analysis_worker import main

    source = tmp_path / "scan.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 1\n")
    output = tmp_path / "proposal.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--family", "GENERAL_ARBITRARY",
                 "--output", str(output), "--workspace-root", str(tmp_path)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "REVIEW_REQUIRED"


def test_analysis_worker_refuses_output_outside_approved_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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


def test_preview_worker_requires_approved_workspace_and_writes_within_it(
    tmp_path: Path,
) -> None:
    from scan2cad_recovery.preview_worker import main

    source = tmp_path / "scan.ply"
    source.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 1\n")
    output = tmp_path / "preview.json"

    assert main(["--source", str(source), "--kind", "ply", "--scale", "1", "--max-points", "100",
                 "--output", str(output), "--workspace-root", str(tmp_path)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PREVIEW_ONLY"


@pytest.mark.parametrize(("payload", "error"), [
    (b"x" * 1025, "INVALID_PLY_HEADER"),
    (b"\xff\nend_header\n", "INVALID_PLY_HEADER"),
    (b"element vertex no\nend_header\n", "INVALID_PLY_ELEMENT_COUNT"),
    (b"element vertex -1\nend_header\n", "INVALID_PLY_ELEMENT_COUNT"),
    (b"element vertex 3\nelement face 1\nelement face 0\nend_header\n", "INVALID_PLY_HEADER"),
    (b"end_header\n", "MISSING_VERTEX_ELEMENT"),
])
def test_ply_preflight_rejects_malformed_headers(
    tmp_path: Path, payload: bytes, error: str
) -> None:
    source = tmp_path / "bad-header.ply"
    source.write_bytes(b"ply\n" + payload)

    with pytest.raises(UploadRejected, match=error):
        upload_guard.preflight_ply_face_count(source)


def test_ply_preflight_rejects_header_limit_without_end_header(
    tmp_path: Path,
) -> None:
    source = tmp_path / "header-without-end.ply"
    source.write_bytes(b"ply\n" + b"\n" * 16_384)

    with pytest.raises(UploadRejected, match="INVALID_PLY_HEADER"):
        upload_guard.preflight_ply_face_count(source)


@pytest.mark.parametrize(("payload", "error"), [
    (b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2\n", "INVALID_FACE"),
    (b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n\xff", "INVALID_OBJ_ENCODING"),
])
def test_obj_preflight_rejects_invalid_records(
    tmp_path: Path, payload: bytes, error: str
) -> None:
    source = tmp_path / "bad-record.obj"
    source.write_bytes(payload)

    with pytest.raises(UploadRejected, match=error):
        upload_guard._preflight_obj_counts(source)


def test_obj_preflight_enforces_vertex_and_triangle_budgets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "over-budget.obj"
    monkeypatch.setattr(upload_guard, "MAX_SCAN_VERTICES", 3)
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nv 1 1 0\n", encoding="ascii")
    with pytest.raises(UploadRejected, match="VERTEX_COUNT_LIMIT"):
        upload_guard._preflight_obj_counts(source)

    monkeypatch.setattr(upload_guard, "MAX_SCAN_VERTICES", 10)
    monkeypatch.setattr(upload_guard, "MAX_SCAN_TRIANGLES", 1)
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nv 1 1 0\nf 1 2 3 4\n", encoding="ascii")
    with pytest.raises(UploadRejected, match="TRIANGLE_COUNT_LIMIT"):
        upload_guard._preflight_obj_counts(source)


def test_obj_preflight_accepts_other_records_and_a_valid_face(tmp_path: Path) -> None:
    source = tmp_path / "valid.obj"
    source.write_text(
        "o part\n# scan\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        encoding="ascii",
    )
    upload_guard._preflight_obj_counts(source)


def test_scan_signature_rejects_empty_oversized_bad_magic_and_unsupported(
    tmp_path: Path,
) -> None:
    source = tmp_path / "scan.ply"
    source.write_bytes(b"")
    with pytest.raises(UploadRejected, match="EMPTY_SCAN"):
        validate_scan_signature(source, "ply")

    source.write_bytes(b"not ply")
    with pytest.raises(UploadRejected, match="FILE_SIZE_LIMIT"):
        validate_scan_signature(source, "ply", max_bytes=1)
    with pytest.raises(UploadRejected, match="INVALID_PLY_MAGIC"):
        validate_scan_signature(source, "ply")
    validate_scan_media_type("ply", "model/ply")
    with pytest.raises(UploadRejected, match="UNSUPPORTED_SCAN_TYPE"):
        validate_scan_signature(source, "step")
    with pytest.raises(UploadRejected, match="UNSUPPORTED_SCAN_TYPE"):
        validate_scan_media_type("step", "application/octet-stream")


def test_stl_preflight_accepts_one_binary_facet_and_rejects_empty_ascii(
    tmp_path: Path,
) -> None:
    source = tmp_path / "one-triangle.stl"
    source.write_bytes(b"binary STL".ljust(80, b" ") + (1).to_bytes(4, "little") + bytes(50))
    validate_scan_signature(source, "stl")

    source.write_bytes(b"solid empty\n" + b"#" * 80 + b"\nendsolid empty\n")
    with pytest.raises(UploadRejected, match="INVALID_STL_HEADER"):
        upload_guard._preflight_stl_count(source, source.stat().st_size)

    source.write_bytes(b"solid mesh\n" + b"#" * 80 + b"\nfacet normal 0 0 1\nendsolid mesh\n")
    upload_guard._preflight_stl_count(source, source.stat().st_size)


def test_preflight_reports_missing_sources(tmp_path: Path) -> None:
    missing = tmp_path / "missing.scan"
    with pytest.raises(UploadRejected, match="INVALID_SCAN_FILE"):
        validate_scan_signature(missing, "ply")
    with pytest.raises(UploadRejected, match="INVALID_SCAN_FILE"):
        upload_guard.preflight_ply_face_count(missing)
    with pytest.raises(UploadRejected, match="INVALID_SCAN_FILE"):
        upload_guard._preflight_obj_counts(missing)
    with pytest.raises(UploadRejected, match="INVALID_SCAN_FILE"):
        upload_guard._preflight_stl_count(missing, 0)
