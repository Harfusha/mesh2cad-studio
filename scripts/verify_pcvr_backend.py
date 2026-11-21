"""Read-only localhost Scan2CAD PCVR preflight (no camera/device required).

Run on the Windows machine that hosts Scan2CAD and Unity:
    uv run --no-sync python scripts/verify_pcvr_backend.py
Never copies a token into a file, never opens a LAN connection, never mutates
the project. A PASS does not establish Unity/Quest camera or metrology accuracy.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def main() -> int:
    base = os.environ.get("SCAN2CAD_PCVR_SERVER", "http://127.0.0.1:8765").rstrip("/")
    token = os.environ.get("SCAN2CAD_SESSION_TOKEN", "")
    parsed = urllib.parse.urlsplit(base)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path or not parsed.port):
        print("ERROR: SCAN2CAD_PCVR_SERVER must be a local http://127.0.0.1:PORT", file=sys.stderr)
        return 2
    if len(token) < 32:
        print("ERROR: missing 32+ character SCAN2CAD_SESSION_TOKEN", file=sys.stderr)
        return 2
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path: str) -> dict:
        if not path.startswith("/") or "//" in path[:2]:
            raise RuntimeError("Unexpected API path")
        request = urllib.request.Request(
            base + path, method="GET",
            headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
        )
        with opener.open(request, timeout=75) as response:
            if response.status != 200:
                raise RuntimeError(f"Unexpected HTTP {response.status}")
            if response.headers.get_content_type() != "application/json":
                raise RuntimeError("Unexpected content type")
            payload = response.read(12_000_001)
            if len(payload) > 12_000_000:
                raise RuntimeError("Response size bound exceeded")
            return json.loads(payload)

    try:
        projects = get("/api/v1/quest/projects")
        if projects.get("schema") != "scan2cad.vr.projects.v1":
            raise RuntimeError("Unexpected project-picker schema")
        print("PASS: authenticated loopback project picker")
        selected = os.environ.get("SCAN2CAD_PCVR_PROJECT")
        if not selected:
            selected = next((p["id"] for p in projects["projects"]), None)
        if not selected:
            print("PASS: no projects yet — create one in desktop Studio")
            return 0
        project_url = urllib.parse.quote(selected, safe="")
        catalog = get(f"/api/v1/projects/{project_url}/quest/workspace/catalog")
        if (catalog.get("schema") != "scan2cad.vr.catalog.v1"
                or catalog.get("project_id") != selected):
            raise RuntimeError("Unexpected VR catalog response")
        print("PASS: project and candidate catalog, revision", catalog["revision"])
        assets = catalog.get("assets") or []
        scan = os.environ.get("SCAN2CAD_PCVR_ASSET") or (
            assets[0]["asset_id"] if assets else None
        )
        if scan:
            scan_url = urllib.parse.quote(scan, safe="")
            model = get(
                f"/api/v1/projects/{project_url}/quest/workspace/models/source/"
                f"{scan_url}?max_points=500"
            )
            if (model.get("schema") != "scan2cad.vr.model.v1"
                    or model.get("model_type") != "SOURCE_SCAN"
                    or model.get("model_id") != scan
                    or model.get("geometry_changed") is not False):
                raise RuntimeError("VR scan model identity / immutability mismatch")
            points = model.get("xyz_points", [])
            vertices = model.get("xyz_vertices", [])
            triangles = model.get("triangle_indices", [])
            if (len(points) != 3 * model["point_count"]
                    or len(vertices) != 3 * model["vertex_count"]
                    or len(triangles) != 3 * model["triangle_count"]):
                raise RuntimeError("VR geometry payload is malformed")
            print("PASS: source geometry preview and immutable scan contract")
        else:
            print("PASS: no source scans in this project")
        print("NOTE: headset camera, Passthrough Link, stereo geometry and CAD accuracy UNVERIFIED.")
        return 0
    except (urllib.error.URLError, ValueError, KeyError, RuntimeError) as exc:
        print(f"FAIL: read-only PCVR backend preflight: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
