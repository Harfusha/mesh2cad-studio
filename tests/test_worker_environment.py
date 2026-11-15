from scan2cad_recovery.worker_environment import sanitized_worker_environment
import pytest
pytestmark = pytest.mark.unit


def test_sanitized_worker_environment_preserves_user_site_without_leaking_secrets(tmp_path):
    source = {
        "PATH": "C:/Windows/System32",
        "APPDATA": str(tmp_path / "Roaming"),
        "PYTHONPATH": "attacker-controlled-module-path",
        "SCAN2CAD_API_TOKEN": "must-not-leak",
    }

    env = sanitized_worker_environment(source)

    assert env["APPDATA"] == source["APPDATA"]
    assert env["PYTHONPATH"] == "."
    assert "SCAN2CAD_API_TOKEN" not in env
    assert env["PATH"] == source["PATH"]
