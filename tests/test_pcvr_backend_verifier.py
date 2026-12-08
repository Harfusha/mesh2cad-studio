"""Unit and integration tests for scripts/verify_pcvr_backend.py."""
from __future__ import annotations

import os
import sys
from unittest.mock import patch
import pytest

from scripts import verify_pcvr_backend

pytestmark = pytest.mark.unit


def test_json_object_rejects_non_object_response():
    with pytest.raises(RuntimeError, match="Unexpected JSON response shape"):
        verify_pcvr_backend._json_object(["not", "an", "object"], "JSON")


def test_identifier_list_rejects_malformed_items():
    with pytest.raises(RuntimeError, match="Unexpected project list item"):
        verify_pcvr_backend._first_string_field([None], "id", "project list")


def test_verify_pcvr_backend_missing_token(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_PCVR_SERVER", "http://127.0.0.1:8765")
    monkeypatch.delenv("SCAN2CAD_SESSION_TOKEN", raising=False)
    assert verify_pcvr_backend.main() == 2


def test_verify_pcvr_backend_invalid_server_url(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_PCVR_SERVER", "http://example.com:8765")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "T" * 48)
    assert verify_pcvr_backend.main() == 2


def test_verify_pcvr_backend_server_scheme_invalid(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_PCVR_SERVER", "ftp://127.0.0.1:8765")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "T" * 48)
    assert verify_pcvr_backend.main() == 2


def test_verify_pcvr_backend_empty_projects(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_PCVR_SERVER", "http://127.0.0.1:8765")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "T" * 48)

    class MockResponse:
        def __init__(self, data, status=200):
            self._data = data
            self.status = status
            self.headers = self

        def get_content_type(self):
            return "application/json"

        def read(self, max_len=None):
            import json
            return json.dumps(self._data).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class MockOpener:
        def open(self, request, timeout=None):
            if request.full_url.endswith("/api/v1/quest/projects"):
                return MockResponse({"schema": "scan2cad.vr.projects.v1", "projects": []})
            raise RuntimeError(f"Unexpected url: {request.full_url}")

    monkeypatch.setattr(verify_pcvr_backend.urllib.request, "build_opener", lambda *a: MockOpener())
    assert verify_pcvr_backend.main() == 0


def test_verify_pcvr_backend_full_flow(monkeypatch):
    monkeypatch.setenv("SCAN2CAD_PCVR_SERVER", "http://127.0.0.1:8765")
    monkeypatch.setenv("SCAN2CAD_SESSION_TOKEN", "T" * 48)

    class MockResponse:
        def __init__(self, data, status=200):
            self._data = data
            self.status = status
            self.headers = self

        def get_content_type(self):
            return "application/json"

        def read(self, max_len=None):
            import json
            return json.dumps(self._data).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class MockOpener:
        def open(self, request, timeout=None):
            url = request.full_url
            if url.endswith("/api/v1/quest/projects"):
                return MockResponse({
                    "schema": "scan2cad.vr.projects.v1",
                    "projects": [{"id": "project-1234567890abcdef12345678", "name": "Test Project"}],
                })
            elif "workspace/catalog" in url:
                return MockResponse({
                    "schema": "scan2cad.vr.catalog.v1",
                    "project_id": "project-1234567890abcdef12345678",
                    "revision": 1,
                    "assets": [{"asset_id": "asset-1234567890abcdef12345678", "kind": "SCAN"}],
                })
            elif "workspace/models/source" in url:
                return MockResponse({
                    "schema": "scan2cad.vr.model.v1",
                    "model_type": "SOURCE_SCAN",
                    "model_id": "asset-1234567890abcdef12345678",
                    "geometry_changed": False,
                    "point_count": 2,
                    "vertex_count": 0,
                    "triangle_count": 0,
                    "xyz_points": [0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
                    "xyz_vertices": [],
                    "triangle_indices": [],
                })
            raise RuntimeError(f"Unexpected url: {url}")

    monkeypatch.setattr(verify_pcvr_backend.urllib.request, "build_opener", lambda *a: MockOpener())
    assert verify_pcvr_backend.main() == 0
