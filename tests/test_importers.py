from types import SimpleNamespace

import pytest

from scan2cad_recovery.importers import MAX_BYTES, ScanError, stage_scan_file


def test_oversized_scan_is_rejected_from_metadata_before_copying(tmp_path):
    class OversizedFile:
        def is_file(self):
            return True

        def is_symlink(self):
            return False

        def stat(self):
            return SimpleNamespace(st_size=MAX_BYTES + 1)

        def open(self, *_args, **_kwargs):
            raise AssertionError("oversized input must not be read")

    destination = tmp_path / "staged-scan.ply"
    with pytest.raises(ScanError, match="FILE_SIZE_LIMIT"):
        stage_scan_file(OversizedFile(), destination)

    assert not destination.exists()
