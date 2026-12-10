"""Unit tests for WebGL viewer front-face raycast picking and thin-wall ambiguity resolution."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]
PICKING_JS = REPO_ROOT / "web" / "dist" / "viewer-picking.js"


def test_viewer_picking_prefers_front_facing_triangle() -> None:
    """Verify that when front and back faces overlap along the view ray, front face is selected."""
    script = """
    const fs = require('node:fs'); const vm = require('node:vm'); const scope = {};
    vm.runInNewContext(fs.readFileSync('./web/dist/viewer-picking.js', 'utf8'), scope);
    const picking = scope.Scan2CADViewerPicking;
    const project = p => [p[0], p[1], p[2]];
    // Back-facing triangle (CW in screen space, denominator < 0), depth = 10.0
    const backFace = [[0, 0, 10], [0, 100, 10], [100, 0, 10]];
    // Front-facing triangle (CCW in screen space, denominator > 0), depth = 10.5
    const frontFace = [[0, 0, 10.5], [100, 0, 10.5], [0, 100, 10.5]];
    const res = picking.pickProjectedTriangles([backFace, frontFace], project, 20, 20);
    if (!res || res.face_index !== 1 || !res.is_front_facing) {
        console.error('Failed front face priority:', res);
        process.exit(1);
    }
    console.log(JSON.stringify(res));
    """
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    result = json.loads(proc.stdout)
    assert result["face_index"] == 1
    assert result["is_front_facing"] is True


def test_viewer_picking_front_facing_only_option() -> None:
    """Verify that options.frontFacingOnly rejects back-facing triangles entirely."""
    script = """
    const fs = require('node:fs'); const vm = require('node:vm'); const scope = {};
    vm.runInNewContext(fs.readFileSync('./web/dist/viewer-picking.js', 'utf8'), scope);
    const picking = scope.Scan2CADViewerPicking;
    const project = p => [p[0], p[1], p[2]];
    const backFace = [[0, 0, 10], [0, 100, 10], [100, 0, 10]];
    const res = picking.pickProjectedTriangles([backFace], project, 20, 20, {frontFacingOnly: true});
    if (res !== null) {
        console.error('Expected null but got:', res);
        process.exit(1);
    }
    console.log('OK');
    """
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "OK" in proc.stdout
