"""Unit tests for automated GD&T engine and autonomous parameter auto-tuner."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.autotune import autotune_parameters
from scan2cad_recovery.gdt_engine import (
    evaluate_cylindricity,
    evaluate_flatness,
    evaluate_full_gdt,
    evaluate_perpendicularity,
    evaluate_true_position,
    generate_gdt_html_report,
)

pytestmark = pytest.mark.unit


def test_evaluate_flatness_conforming() -> None:
    rng = np.random.default_rng(42)
    x = rng.uniform(-50, 50, 100)
    y = rng.uniform(-50, 50, 100)
    z = rng.uniform(-0.015, 0.015, 100)  # Total spread ~ 0.03 mm
    pts = np.column_stack([x, y, z])

    res = evaluate_flatness(pts, np.array([0.0, 0.0, 1.0]), 0.0, tolerance_mm=0.05)
    assert res["conforming"] is True
    assert res["status"] == "PASS"
    assert res["measured_zone_mm"] <= 0.05
    assert res["symbol"] == "⏥"


def test_evaluate_flatness_exceeded() -> None:
    rng = np.random.default_rng(42)
    x = rng.uniform(-50, 50, 100)
    y = rng.uniform(-50, 50, 100)
    z = rng.uniform(-0.1, 0.1, 100)  # Total spread ~ 0.20 mm
    pts = np.column_stack([x, y, z])

    res = evaluate_flatness(pts, np.array([0.0, 0.0, 1.0]), 0.0, tolerance_mm=0.05)
    assert res["conforming"] is False
    assert res["status"] == "EXCEEDED"


def test_evaluate_perpendicularity() -> None:
    axis = np.array([0.001, 0.0, 1.0])  # Nearly vertical
    normal = np.array([0.0, 0.0, 1.0])
    res = evaluate_perpendicularity(axis, normal, feature_length_mm=25.0, tolerance_mm=0.08)
    assert res["conforming"] is True
    assert res["symbol"] == "⟂"
    assert res["measured_deviation_mm"] <= 0.08


def test_evaluate_true_position_with_mmc() -> None:
    nom_centers = [[20.0, 20.0], [-20.0, 20.0]]
    # Actual centers with 0.04 mm radial offset
    act_centers = [[20.03, 20.02], [-20.01, 20.04]]

    results = evaluate_true_position(
        nominal_centers=nom_centers,
        actual_centers=act_centers,
        nominal_diameter=10.0,
        actual_diameters=[10.05, 10.02],  # Bonus tolerance at MMC!
        position_tolerance_mm=0.10,
        mmc_enabled=True,
    )
    assert len(results) == 2
    assert results[0]["conforming"] is True
    assert results[0]["mmc_bonus_mm"] == 0.05
    assert results[0]["total_allowed_tolerance_mm"] == 0.15
    assert results[0]["symbol"] == "⌖"


def test_evaluate_cylindricity() -> None:
    pts_list = []
    center = np.array([0.0, 0.0, 0.0])
    axis = np.array([0.0, 0.0, 1.0])
    r = 15.0
    for z in [0.0, 10.0, 20.0]:
        for deg in np.linspace(0, 360, 20, endpoint=False):
            rad = np.radians(deg)
            pts_list.append([r * np.cos(rad) + 0.01, r * np.sin(rad) - 0.01, z])
    pts = np.array(pts_list, dtype=np.float64)

    res = evaluate_cylindricity(pts, axis, center, r, tolerance_mm=0.05)
    assert res["conforming"] is True
    assert res["symbol"] == "⌭"
    assert res["measured_zone_mm"] <= 0.05


def test_evaluate_full_gdt_and_html_generation() -> None:
    nom = {
        "width": 100.0,
        "height": 80.0,
        "thickness": 12.0,
        "hole_1_x": 30.0,
        "hole_1_y": 20.0,
        "hole_1_r": 5.0,
        "hole_2_x": -30.0,
        "hole_2_y": 20.0,
        "hole_2_r": 5.0,
    }
    meas = {
        "hole_1_x": 30.02,
        "hole_1_y": 20.03,
        "hole_1_r": 5.01,
        "hole_2_x": -29.98,
        "hole_2_y": 20.02,
        "hole_2_r": 5.02,
    }
    pts = np.random.default_rng(42).uniform(-40, 40, (100, 3))
    pts[:, 2] = np.random.default_rng(42).uniform(0, 12, 100)

    gdt = evaluate_full_gdt(pts, nom, meas, position_tolerance_mm=0.15)
    assert "status" in gdt
    assert gdt["compliance_percent"] > 0
    assert len(gdt["checks"]) >= 3

    html_report = generate_gdt_html_report("proj-123", gdt, part_name="Test Base Plate")
    assert "GD&T PROTOKOL PŘESNOSTI" in html_report
    assert "Feature Control Frame" in html_report
    assert "proj-123" in html_report


def test_autotune_parameters_plate() -> None:
    # Synthetic plate points with slight dimensional offsets
    rng = np.random.default_rng(42)
    w_true, h_true, t_true = 100.0, 80.0, 15.0
    x = rng.uniform(-w_true / 2.0, w_true / 2.0, 300)
    y = rng.uniform(-h_true / 2.0, h_true / 2.0, 300)
    z = rng.uniform(0.0, t_true, 300)
    pts = np.column_stack([x, y, z])

    # Un-tuned noisy parameters
    initial = {
        "width": 103.87,
        "height": 77.21,
        "thickness": 17.63,
    }

    res = autotune_parameters(pts, initial, family="PLATE_FOUR_HOLES", grid_step_mm=0.5)
    assert res["status"] == "OPTIMIZATION_CONVERGED"
    assert res["optimized_rms_deviation_mm"] < res["initial_rms_deviation_mm"]
    assert res["deviation_improvement_percent"] > 0
    # Dimensions should snap close to 100.0, 80.0, 15.0 on a 0.5 grid
    params = res["parameters"]
    assert abs(params["width"] - 100.0) <= 2.0
    assert abs(params["height"] - 80.0) <= 2.0
    assert abs(params["thickness"] - 15.0) <= 2.0
    assert "cadquery as cq" in res["cadquery_script"]


def test_api_gdt_report_and_autotune_endpoints(tmp_path: pytest.TempPathFactory) -> None:
    import json
    import trimesh
    from fastapi.testclient import TestClient
    from scan2cad_recovery.api import create_app
    from scan2cad_recovery.store import Store, ident

    store = Store(tmp_path / "ws")
    tok = "a" * 32
    app = create_app(store.root, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})

    # 1. Create project
    c_res = client.post("/api/v1/projects", json={"name": "GD&T Test"})
    assert c_res.status_code == 201
    pid = c_res.json()["id"]

    # 2. Add scan asset directly in store
    aid = ident("asset")
    asset_rel = f"raw/{aid}.ply"
    mesh = trimesh.creation.box((100, 80, 15)).subdivide().subdivide()
    temp_ply = tmp_path / "temp.ply"
    mesh.export(temp_ply)
    raw_bytes = temp_ply.read_bytes()
    with store.transaction() as c:
        sha256 = store.publish(pid, asset_rel, raw_bytes)
        c.execute(
            "INSERT INTO assets (id, project_id, original_name, relative_path, sha256, kind, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (aid, pid, "scan.ply", asset_rel, sha256, "ply", "2026-01-01T00:00:00Z"),
        )

    # 3. Add proposal
    prop_id = ident("proposal")
    prop_rel = f"proposals/{prop_id}.json"
    with store.transaction() as c:
        p_path = store.path(pid, prop_rel)
        p_path.parent.mkdir(parents=True, exist_ok=True)
        prop_data = {
            "family": "PLATE_FOUR_HOLES",
            "parameters": {
                "width": 103.5,
                "height": 77.5,
                "thickness": 17.0,
                "hole_1_x": 30.0,
                "hole_1_y": 20.0,
                "hole_1_r": 5.0,
            },
        }
        p_raw = json.dumps(prop_data).encode("utf-8")
        sha256 = store.publish(pid, prop_rel, p_raw)
        c.execute(
            "INSERT INTO proposals (id, project_id, asset_id, relative_path, sha256, source_sha256, scale, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (prop_id, pid, aid, prop_rel, sha256, sha256, 1.0, "2026-01-01T00:00:00Z"),
        )

    # 4. Request GD&T Report
    gdt_res = client.get(f"/api/v1/projects/{pid}/metrology/gdt-report")
    assert gdt_res.status_code == 200
    assert "GD&T PROTOKOL PŘESNOSTI" in gdt_res.text
    assert "ISO 1101" in gdt_res.text

    # 5. Call Autotune
    tune_res = client.post(
        f"/api/v1/projects/{pid}/cad/autotune",
        json={"expected_revision": 0, "grid_step_mm": 0.5},
    )
    assert tune_res.status_code == 200
    tune_data = tune_res.json()
    assert tune_data["status"] == "OPTIMIZATION_CONVERGED"
    assert "cadquery_script" in tune_data
    assert "deviation_improvement_percent" in tune_data
