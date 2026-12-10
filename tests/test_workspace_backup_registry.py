from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import pytest

from scan2cad_recovery.store import Store, ident, utc
from scan2cad_recovery.workspace_backup import (
    BackupError, ENC_CHUNK_BYTES, MAGIC_ENC_V2, _decrypt_zip_v2_file,
    _encrypt_zip_file, create, restore, verify,
)
pytestmark = pytest.mark.unit


def test_backup_preserves_large_step_reference_photos_and_secondary_exports(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "restored"
    store = Store(source)
    project_id = ident("project")
    candidate_ids = [ident("cad") for _ in range(3)]
    asset_id = ident("asset")
    photo_ids = [ident("photo") for _ in range(2)]
    now = utc()
    payload = bytes(range(256)) * 164_063  # 42 MB scan + 42 MB STEP; 84 MB project payload.

    with store.connect() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "Backup test", 3, now),
        )

    scan_rel = f"raw/{asset_id}.ply"
    store.publish(project_id, scan_rel, payload)
    with store.connect() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "ply", scan_rel, hashlib.sha256(payload).hexdigest(), "scan.ply", now),
        )

    photo_files = []
    with store.connect() as connection:
        for index, (photo_id, photo) in enumerate(zip(photo_ids, (b"photo bytes A", b"photo bytes B"))):
            photo_rel = f"reference_photos/{photo_id}.png"
            photo_hash = store.publish(project_id, photo_rel, photo)
            photo_files.append((photo_rel, photo))
            connection.execute(
                "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (photo_id, project_id, photo_rel, photo_hash, f"part-{index}.png", "image/png", 1, 1, now),
            )
            connection.execute(
                "INSERT INTO photo_annotations(id,project_id,photo_id,revision,document,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (ident("annotation"), project_id, photo_id, 1, "{}", now),
            )

    candidate_files = []
    for index, candidate_id in enumerate(candidate_ids):
        assets = [("model.step", payload if index == 0 else f"STEP-{index}".encode())]
        assets.extend((("model.dxf", f"DXF-{index}".encode()), ("candidate.zip", f"ZIP-{index}".encode())))
        if index == 0:
            assets.append(("deviation_heatmap.ply", b"heatmap-ply"))
        for kind, content in assets:
            relative = f"cad/{candidate_id}/{kind}"
            digest = store.publish(project_id, relative, content)
            candidate_files.append((relative, content))
            with store.connect() as connection:
                connection.execute(
                    "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (ident("artifact"), project_id, candidate_id, kind, relative, digest, now),
                )
    with store.connect() as connection:
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (ident("workflow"), project_id, "MULTISCAN_REGISTRATION", "REVIEW_REQUIRED",
             "MULTISCAN_REVIEW", json.dumps({"candidate_created": False}), now, now),
        )

    archive = tmp_path / "full.s2cbak"
    create(source, archive)
    assert verify(archive)["status"] == "VERIFIED"
    assert restore(archive, destination)["status"] == "RESTORED"

    restored_store = Store(destination)
    with restored_store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM reference_photos").fetchone()[0] == 2
        assert connection.execute("SELECT count(*) FROM photo_annotations").fetchone()[0] == 2
        assert connection.execute("SELECT count(DISTINCT candidate_id) FROM artifacts").fetchone()[0] == 3
        assert connection.execute("SELECT count(*) FROM workflows WHERE status='REVIEW_REQUIRED'").fetchone()[0] == 1
    for relative, content in [(scan_rel, payload), *photo_files, *candidate_files]:
        assert restored_store.path(project_id, relative).read_bytes() == content

    encrypted = tmp_path / "full.s2cenc"
    encrypted_destination = tmp_path / "encrypted-restored"
    result = create(source, encrypted, passphrase="correct horse battery staple")
    assert result["format"] == "S2C-WORKSPACE/2-ENC"
    assert verify(encrypted, passphrase="correct horse battery staple")["status"] == "VERIFIED"
    assert restore(encrypted, encrypted_destination, passphrase="correct horse battery staple")["status"] == "RESTORED"
    assert Store(encrypted_destination).path(project_id, f"cad/{candidate_ids[0]}/model.step").read_bytes() == payload

    # The removed v1 encrypted format must not be accepted as a current archive.
    legacy = tmp_path / "legacy.s2cenc"
    legacy.write_bytes(b"S2C-WORKSPACE/1-ENC\nretired format")
    with pytest.raises(BackupError):
        verify(legacy, passphrase="correct horse battery staple")

    truncated = tmp_path / "truncated.s2cenc"
    truncated.write_bytes(encrypted.read_bytes()[:-1])
    with pytest.raises(BackupError):
        verify(truncated, passphrase="correct horse battery staple")


def test_streaming_encryption_authenticates_chunks_order_and_eof(
    tmp_path: Path,
) -> None:
    source = tmp_path / "payload.bin"
    payload = os.urandom(ENC_CHUNK_BYTES * 2 + 17)
    source.write_bytes(payload)
    encrypted = tmp_path / "payload.s2cenc"
    _encrypt_zip_file(source, encrypted, "correct horse battery staple")
    restored = tmp_path / "restored.bin"
    _decrypt_zip_v2_file(encrypted, restored, "correct horse battery staple")
    assert restored.read_bytes() == payload

    raw = encrypted.read_bytes()
    header_size = int.from_bytes(raw[len(MAGIC_ENC_V2):len(MAGIC_ENC_V2) + 4], "big")
    cursor = len(MAGIC_ENC_V2) + 4 + header_size
    first_length = int.from_bytes(raw[cursor:cursor + 4], "big")
    first_end = cursor + 4 + first_length + 16
    second_length = int.from_bytes(raw[first_end:first_end + 4], "big")
    second_end = first_end + 4 + second_length + 16
    reordered = tmp_path / "reordered.s2cenc"
    reordered.write_bytes(raw[:cursor] + raw[first_end:second_end] + raw[cursor:first_end] + raw[second_end:])
    with pytest.raises(BackupError):
        _decrypt_zip_v2_file(reordered, tmp_path / "reordered.bin", "correct horse battery staple")

    truncated = tmp_path / "payload-truncated.s2cenc"
    truncated.write_bytes(raw[:-3])
    with pytest.raises(BackupError):
        _decrypt_zip_v2_file(truncated, tmp_path / "truncated.bin", "correct horse battery staple")
