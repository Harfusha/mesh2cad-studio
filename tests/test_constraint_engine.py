"""Targeted tests for General Constraint Engine conforming to Master Spec v10.0 §21."""
from __future__ import annotations
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.constraint_engine import (
    Constraint,
    ConstraintSolver,
    ConstraintConflictError,
    ParameterSpec,
)
from scan2cad_recovery.api import create_app
pytestmark = pytest.mark.integration


def test_hard_constraints_equality_and_locking():
    solver = ConstraintSolver(
        parameters={"length": 100.0, "width": 50.0},
        constraints=[Constraint(id="c1", type="HARD", target="length", operator="==", value=120.0)],
    )
    result = solver.solve()
    assert result["status"] == "CONSTRAINTS_SATISFIED"
    assert result["parameters"]["length"] == 120.0
    assert result["specs"]["length"]["locked"] is True
    assert result["specs"]["length"]["source"] == "USER_CONFIRMED"


def test_hard_constraints_conflict_fail_closed():
    # §21.5: Contradictory hard constraints MUST NOT be averaged; solver must fail closed
    solver = ConstraintSolver(
        parameters={"length": 100.0},
        constraints=[
            Constraint(id="c1", type="HARD", target="length", operator="==", value=100.0),
            Constraint(id="c2", type="HARD", target="length", operator="==", value=105.0),
        ],
    )
    with pytest.raises(ConstraintConflictError, match="CONTRADICTORY_HARD_CONSTRAINTS"):
        solver.solve()


def test_hard_inequalities_less_than_or_equal():
    # 1. Unlocked parameter adjusted downwards
    solver = ConstraintSolver(
        parameters={"length": 100.0},
        constraints=[Constraint(id="c_le", type="HARD", target="length", operator="<=", value=85.0)],
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"
    assert res["parameters"]["length"] == 85.0

    # 2. Locked parameter violating <= fails closed
    solver_locked = ConstraintSolver(
        parameters={"length": ParameterSpec(value=100.0, locked=True)},
        constraints=[Constraint(id="c_le", type="HARD", target="length", operator="<=", value=85.0)],
    )
    with pytest.raises(ConstraintConflictError, match="HARD_CONSTRAINT_VIOLATION_LOCKED"):
        solver_locked.solve()


def test_hard_inequalities_greater_than_or_equal():
    # 1. Unlocked parameter adjusted upwards
    solver = ConstraintSolver(
        parameters={"thickness": 5.0},
        constraints=[Constraint(id="c_ge", type="HARD", target="thickness", operator=">=", value=8.0)],
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"
    assert res["parameters"]["thickness"] == 8.0

    # 2. Locked parameter violating >= fails closed
    solver_locked = ConstraintSolver(
        parameters={"thickness": ParameterSpec(value=5.0, locked=True)},
        constraints=[Constraint(id="c_ge", type="HARD", target="thickness", operator=">=", value=8.0)],
    )
    with pytest.raises(ConstraintConflictError, match="HARD_CONSTRAINT_VIOLATION_LOCKED"):
        solver_locked.solve()


def test_hard_contradictory_bounds_fail_closed():
    # Conflicting <= 20 and >= 30 fails closed
    solver = ConstraintSolver(
        parameters={"depth": 25.0},
        constraints=[
            Constraint(id="c_le", type="HARD", target="depth", operator="<=", value=20.0),
            Constraint(id="c_ge", type="HARD", target="depth", operator=">=", value=30.0),
        ],
    )
    with pytest.raises(ConstraintConflictError, match="HARD_CONSTRAINT_VIOLATION_BOUNDS|CONTRADICTORY_BOUNDS"):
        solver.solve()


def test_unknown_target_fails_closed():
    # Unknown target parameter must NOT be silently skipped or created without error
    solver = ConstraintSolver(
        parameters={"length": 100.0},
        constraints=[Constraint(id="c_unk", type="HARD", target="nonexistent_param", operator="==", value=50.0)],
    )
    with pytest.raises(ConstraintConflictError, match="UNKNOWN_CONSTRAINT_TARGET"):
        solver.solve()


def test_unknown_reference_fails_closed():
    # Relational constraint referencing non-existent parameter
    solver_rel = ConstraintSolver(
        parameters={"pitch_x": 50.0},
        constraints=[Constraint(id="c_rel", type="RELATIONAL", target="pitch_x", operator="EQUALS", value="unknown_pitch")],
    )
    with pytest.raises(ConstraintConflictError, match="UNKNOWN_CONSTRAINT_REFERENCE"):
        solver_rel.solve()

    # Topological constraint referencing non-existent bound
    solver_topo = ConstraintSolver(
        parameters={"pitch_x": 50.0},
        constraints=[Constraint(id="c_topo", type="TOPOLOGICAL", target="pitch_x", operator="INSIDE_BOUNDS", value="unknown_bound")],
    )
    with pytest.raises(ConstraintConflictError, match="UNKNOWN_CONSTRAINT_REFERENCE"):
        solver_topo.solve()


def test_unsupported_operators_and_types_fail_closed():
    # Unsupported constraint type
    solver_bad_type = ConstraintSolver(
        parameters={"length": 100.0},
        constraints=[Constraint(id="c_bad", type="SUPER_HARD", target="length", operator="==", value=100.0)],
    )
    with pytest.raises(ConstraintConflictError, match="UNSUPPORTED_CONSTRAINT_TYPE"):
        solver_bad_type.solve()

    # Unsupported operator on HARD constraint
    solver_bad_op = ConstraintSolver(
        parameters={"length": 100.0},
        constraints=[Constraint(id="c_bad_op", type="HARD", target="length", operator="LIKE", value=100.0)],
    )
    with pytest.raises(ConstraintConflictError, match="UNSUPPORTED_OPERATOR"):
        solver_bad_op.solve()


def test_topological_inside_bounds_with_hole_diameter():
    # 1. Total extent (pitch_x + hole_diameter) >= length -> FAILS CLOSED
    solver_violation = ConstraintSolver(
        parameters={"pitch_x": 75.0, "hole_diameter": 10.0, "length": 80.0},
        constraints=[Constraint(id="t1", type="TOPOLOGICAL", target="pitch_x", operator="INSIDE_BOUNDS", value="length")],
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_OUTSIDE_BOUNDS"):
        solver_violation.solve()

    # 2. Total extent (pitch_x + hole_diameter = 70.0) < length (80.0) -> PASSES
    solver_ok = ConstraintSolver(
        parameters={"pitch_x": 60.0, "hole_diameter": 10.0, "length": 80.0},
        constraints=[Constraint(id="t1", type="TOPOLOGICAL", target="pitch_x", operator="INSIDE_BOUNDS", value="length")],
    )
    res = solver_ok.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"

    # 3. Explicit dict configuration with feature_size and safety margin
    solver_margin_viol = ConstraintSolver(
        parameters={"pitch_x": 65.0, "hole_diameter": 10.0, "length": 80.0},
        constraints=[
            Constraint(
                id="t2",
                type="TOPOLOGICAL",
                target="pitch_x",
                operator="INSIDE_BOUNDS",
                value={"bound": "length", "feature_size": "hole_diameter", "margin": 6.0},
            )
        ],
    )
    # 65 + 10 + 6 = 81 >= 80 -> fails
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_OUTSIDE_BOUNDS"):
        solver_margin_viol.solve()


def test_locked_parameter_override_conflict():
    solver = ConstraintSolver(
        parameters={"thickness": ParameterSpec(value=10.0, locked=True, source="USER_LOCKED")},
        constraints=[Constraint(id="c1", type="HARD", target="thickness", operator="==", value=15.0)],
    )
    with pytest.raises(ConstraintConflictError, match="LOCKED_PARAMETER_OVERRIDE_CONFLICT"):
        solver.solve()


def test_parameter_bounds_and_inverted_bounds():
    # Inverted bounds fail closed
    solver_inv = ConstraintSolver(
        parameters={"depth": ParameterSpec(value=10.0, lower_bound=20.0, upper_bound=5.0)}
    )
    with pytest.raises(ConstraintConflictError, match="INVERTED_BOUNDS"):
        solver_inv.solve()

    # Out of bounds for locked value fails closed
    solver_locked = ConstraintSolver(
        parameters={"depth": ParameterSpec(value=30.0, locked=True, lower_bound=5.0, upper_bound=25.0)}
    )
    with pytest.raises(ConstraintConflictError, match="LOCKED_VALUE_OUT_OF_BOUNDS"):
        solver_locked.solve()

    # Unlocked value clamps to bounds
    solver_clamp = ConstraintSolver(
        parameters={"depth": ParameterSpec(value=30.0, locked=False, lower_bound=5.0, upper_bound=25.0)}
    )
    res = solver_clamp.solve()
    assert res["parameters"]["depth"] == 25.0


def test_relational_constraints_equals():
    solver = ConstraintSolver(
        parameters={
            "pitch_x": 50.0,
            "pitch_y": ParameterSpec(value=40.0, locked=True),
        },
        constraints=[Constraint(id="r1", type="RELATIONAL", target="pitch_x", operator="EQUALS", value="pitch_y")],
    )
    res = solver.solve()
    assert res["parameters"]["pitch_x"] == 40.0


def test_relational_constraints_conflict_when_both_locked():
    solver = ConstraintSolver(
        parameters={
            "bore_a": ParameterSpec(value=20.0, locked=True),
            "bore_b": ParameterSpec(value=25.0, locked=True),
        },
        constraints=[Constraint(id="r1", type="RELATIONAL", target="bore_a", operator="EQUALS", value="bore_b")],
    )
    with pytest.raises(ConstraintConflictError, match="RELATIONAL_CONFLICT_BOTH_LOCKED"):
        solver.solve()


def test_soft_constraints_bounded_guidance():
    # Soft constraint guides unlocked parameter
    solver = ConstraintSolver(
        parameters={"fillet_radius": ParameterSpec(value=1.0, lower_bound=0.5, upper_bound=3.0)},
        constraints=[Constraint(id="s1", type="SOFT", target="fillet_radius", operator="≈", value=2.5)],
    )
    res = solver.solve()
    assert res["parameters"]["fillet_radius"] == 2.5

    # Soft constraint cannot exceed parameter bounds
    solver_exceed = ConstraintSolver(
        parameters={"fillet_radius": ParameterSpec(value=1.0, lower_bound=0.5, upper_bound=3.0)},
        constraints=[Constraint(id="s1", type="SOFT", target="fillet_radius", operator="≈", value=10.0)],
    )
    res_exceed = solver_exceed.solve()
    assert res_exceed["parameters"]["fillet_radius"] == 3.0


def test_non_positive_parameter_rejection():
    solver_neg = ConstraintSolver(parameters={"length": -5.0})
    with pytest.raises(ConstraintConflictError, match="PARAMETER_NON_POSITIVE_OR_NON_FINITE"):
        solver_neg.solve()

    solver_zero = ConstraintSolver(parameters={"length": 0.0})
    with pytest.raises(ConstraintConflictError, match="PARAMETER_NON_POSITIVE_OR_NON_FINITE"):
        solver_zero.solve()


def test_api_constraint_endpoints(tmp_path):
    ws = tmp_path / "workspace"
    tok = "a" * 32
    app = create_app(ws, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})

    # 1. Create project
    r_proj = client.post("/api/v1/projects", json={"name": "Constraint Project"})
    assert r_proj.status_code == 201
    pid = r_proj.json()["id"]
    project_revision = r_proj.json()["revision"]

    # 2. Add constraint
    r_add = client.post(
        f"/api/v1/projects/{pid}/constraints",
        json={
            "expected_revision": project_revision,
            "type": "HARD",
            "target": "length",
            "operator": "==",
            "value": 110.0,
            "description": "User confirmed 110mm plate length",
        },
    )
    assert r_add.status_code == 201
    body = r_add.json()
    assert body["target"] == "length"
    assert body["value"] == 110.0
    cid = body["id"]

    # 3. List constraints
    r_list = client.get(f"/api/v1/projects/{pid}/constraints")
    assert r_list.status_code == 200
    c_list = r_list.json()
    assert len(c_list) == 1
    assert c_list[0]["id"] == cid
    assert c_list[0]["target"] == "length"

    # 4. Solve constraints
    r_solve = client.post(f"/api/v1/projects/{pid}/constraints/solve")
    assert r_solve.status_code == 200
    sol = r_solve.json()
    assert sol["parameters"]["length"] == 110.0


def test_topological_through_hole_valid_cad_ir():
    """Valid through-hole feature in CAD IR passes verification."""
    cad_ir = {
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": "length", "width": "width", "height": "thickness"},
            },
            {
                "id": "four_holes",
                "operation": "HOLE_PATTERN",
                "target": "base_plate",
                "depth_mode": "THROUGH",
                "diameter": "hole_d",
            },
        ]
    }
    solver = ConstraintSolver(
        parameters={"length": 80.0, "width": 40.0, "thickness": 10.0, "hole_d": 4.5},
        constraints=[
            Constraint(id="c_th_ok", type="TOPOLOGICAL", target="four_holes", operator="THROUGH_HOLE")
        ],
        cad_ir=cad_ir,
    )
    result = solver.solve()
    assert result["status"] == "CONSTRAINTS_SATISFIED"
    assert result["constraints_applied_count"] == 1


def test_topological_through_hole_valid_parametric():
    """Valid through-hole with depth >= reference thickness passes verification."""
    # 1. String parameter reference
    solver = ConstraintSolver(
        parameters={"thickness": 10.0, "hole_depth": 10.0},
        constraints=[
            Constraint(id="c_th_p1", type="TOPOLOGICAL", target="hole_depth", operator="THROUGH_HOLE", value="thickness")
        ],
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"

    # 2. Dict reference with depth and reference_thickness
    solver_dict = ConstraintSolver(
        parameters={"plate_h": 12.0, "drill_d": 15.0},
        constraints=[
            Constraint(
                id="c_th_p2",
                type="TOPOLOGICAL",
                target="drill_d",
                operator="THROUGH_HOLE",
                value={"reference_thickness": "plate_h", "depth": "drill_d"},
            )
        ],
    )
    assert solver_dict.solve()["status"] == "CONSTRAINTS_SATISFIED"

    # 3. Numeric thickness reference
    solver_numeric = ConstraintSolver(
        parameters={"hole_depth": 15.0},
        constraints=[
            Constraint(id="c_th_p3", type="TOPOLOGICAL", target="hole_depth", operator="THROUGH_HOLE", value=12.0)
        ],
    )
    assert solver_numeric.solve()["status"] == "CONSTRAINTS_SATISFIED"


def test_topological_through_hole_non_through_fails_closed():
    """Non-through hole (blind hole or pocket or depth < thickness) fails closed."""
    # 1. CAD IR with depth_mode == 'BLIND'
    cad_ir_blind = {
        "features": [
            {"id": "base_box", "operation": "EXTRUDED_RECTANGLE"},
            {"id": "blind_hole", "operation": "HOLE_PATTERN", "target": "base_box", "depth_mode": "BLIND"},
        ]
    }
    solver_blind = ConstraintSolver(
        parameters={"thickness": 10.0},
        constraints=[Constraint(id="c_blind", type="TOPOLOGICAL", target="blind_hole", operator="THROUGH_HOLE")],
        cad_ir=cad_ir_blind,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver_blind.solve()

    # 2. Parametric hole depth < thickness
    solver_short = ConstraintSolver(
        parameters={"thickness": 10.0, "hole_depth": 6.0},
        constraints=[
            Constraint(id="c_short", type="TOPOLOGICAL", target="hole_depth", operator="THROUGH_HOLE", value="thickness")
        ],
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver_short.solve()

    # 3. Feature is a POCKET (blind by definition)
    cad_ir_pocket = {
        "features": [
            {"id": "base_box", "operation": "EXTRUDED_RECTANGLE"},
            {"id": "pocket_1", "operation": "POCKET", "target": "base_box", "depth": 5.0},
        ]
    }
    solver_pocket = ConstraintSolver(
        parameters={"thickness": 10.0},
        constraints=[Constraint(id="c_pock", type="TOPOLOGICAL", target="pocket_1", operator="THROUGH_HOLE")],
        cad_ir=cad_ir_pocket,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver_pocket.solve()


def test_topological_through_hole_missing_reference_fails_closed():
    """Missing thickness parameter or missing base body feature fails closed with UNKNOWN_CONSTRAINT_REFERENCE."""
    # 1. Parametric reference to non-existent thickness parameter
    solver_param = ConstraintSolver(
        parameters={"hole_depth": 10.0},
        constraints=[
            Constraint(id="c_m1", type="TOPOLOGICAL", target="hole_depth", operator="THROUGH_HOLE", value="nonexistent_thick")
        ],
    )
    with pytest.raises(ConstraintConflictError, match="UNKNOWN_CONSTRAINT_REFERENCE: 'nonexistent_thick'"):
        solver_param.solve()

    # 2. CAD IR with hole referencing non-existent base body
    cad_ir_missing_base = {
        "features": [
            {"id": "four_holes", "operation": "HOLE_PATTERN", "target": "missing_base_body", "depth_mode": "THROUGH"},
        ]
    }
    solver_cad = ConstraintSolver(
        parameters={"thickness": 10.0},
        constraints=[Constraint(id="c_m2", type="TOPOLOGICAL", target="four_holes", operator="THROUGH_HOLE")],
        cad_ir=cad_ir_missing_base,
    )
    with pytest.raises(ConstraintConflictError, match="UNKNOWN_CONSTRAINT_REFERENCE: target body 'missing_base_body'"):
        solver_cad.solve()


def test_topological_through_hole_insufficient_data_fails_closed():
    """Lack of thickness reference, CAD IR, or geometry data fails closed and cannot return CONSTRAINTS_SATISFIED."""
    solver = ConstraintSolver(
        parameters={"hole_diameter": 5.0},
        constraints=[Constraint(id="c_nodata", type="TOPOLOGICAL", target="hole_diameter", operator="THROUGH_HOLE")],
    )
    with pytest.raises(ConstraintConflictError, match="INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION"):
        solver.solve()


def test_step6_final_verification_topological_strictly_verified():
    """Step 6 re-verifies all topological constraints; unverified or violated constraints fail closed."""
    # Verify that INSIDE_BOUNDS and THROUGH_HOLE are strictly confirmed by Step 6
    solver = ConstraintSolver(
        parameters={"pitch_x": 40.0, "plate_l": 80.0, "hole_d": 5.0, "thickness": 10.0, "hole_depth": 10.0},
        constraints=[
            Constraint(id="c_ib", type="TOPOLOGICAL", target="pitch_x", operator="INSIDE_BOUNDS", value={"bound": "plate_l", "feature_size": "hole_d", "margin": 2.0}),
            Constraint(id="c_th", type="TOPOLOGICAL", target="hole_depth", operator="THROUGH_HOLE", value="thickness"),
        ],
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"
    assert res["constraints_applied_count"] == 2


def test_topological_through_hole_fake_flag_on_non_hole_operation_fails_closed():
    """Setting through=True or depth_mode='THROUGH' on a non-hole operation must fail closed."""
    # 1. EXTRUDED_RECTANGLE with fake through flag
    cad_ir_box = {
        "features": [
            {"id": "fake_hole_box", "operation": "EXTRUDED_RECTANGLE", "through": True, "depth_mode": "THROUGH"}
        ]
    }
    solver_box = ConstraintSolver(
        parameters={"thickness": 10.0},
        constraints=[Constraint(id="c_fake1", type="TOPOLOGICAL", target="fake_hole_box", operator="THROUGH_HOLE")],
        cad_ir=cad_ir_box,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver_box.solve()

    # 2. POCKET with fake through flag
    cad_ir_pocket = {
        "features": [
            {"id": "base_plate", "operation": "EXTRUDED_RECTANGLE"},
            {"id": "fake_hole_pocket", "operation": "POCKET", "target": "base_plate", "through": True, "depth_mode": "THROUGH"},
        ]
    }
    solver_pocket = ConstraintSolver(
        parameters={"thickness": 10.0},
        constraints=[Constraint(id="c_fake2", type="TOPOLOGICAL", target="fake_hole_pocket", operator="THROUGH_HOLE")],
        cad_ir=cad_ir_pocket,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver_pocket.solve()


def test_topological_through_hole_fake_metadata_dict_alone_fails_closed():
    """A bare dictionary with {'through': True} or {'depth_mode': 'THROUGH'} without depth/thickness fails closed."""
    solver_flag = ConstraintSolver(
        parameters={"bore": 5.0},
        constraints=[Constraint(id="c_flag", type="TOPOLOGICAL", target="bore", operator="THROUGH_HOLE", value={"through": True})],
    )
    with pytest.raises(ConstraintConflictError, match="INSUFFICIENT_DATA_FOR_TOPOLOGICAL_VERIFICATION"):
        solver_flag.solve()


def test_relational_constraints_chaining_propagation():
    """Chained relational constraints (A == B == C) propagate locked value across the whole chain."""
    solver = ConstraintSolver(
        parameters={
            "dim_a": ParameterSpec(value=42.0, locked=True),
            "dim_b": 5.0,
            "dim_c": 1.0,
        },
        constraints=[
            Constraint(id="r1", type="RELATIONAL", target="dim_b", operator="==", value="dim_a"),
            Constraint(id="r2", type="RELATIONAL", target="dim_c", operator="==", value="dim_b"),
        ],
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"
    assert res["parameters"]["dim_a"] == 42.0
    assert res["parameters"]["dim_b"] == 42.0
    assert res["parameters"]["dim_c"] == 42.0


def test_relational_constraints_chaining_conflict_when_locked():
    """Contradictory locked values at ends of relational chain fail closed."""
    solver = ConstraintSolver(
        parameters={
            "dim_a": ParameterSpec(value=10.0, locked=True),
            "dim_b": 10.0,
            "dim_c": ParameterSpec(value=20.0, locked=True),
        },
        constraints=[
            Constraint(id="r1", type="RELATIONAL", target="dim_b", operator="==", value="dim_a"),
            Constraint(id="r2", type="RELATIONAL", target="dim_c", operator="==", value="dim_b"),
        ],
    )
    with pytest.raises(ConstraintConflictError, match="RELATIONAL_CONFLICT_BOTH_LOCKED"):
        solver.solve()


def test_api_cad_ir_corrupted_fails_closed(tmp_path):
    """When a CAD IR artifact is corrupted, API fails closed with 502 CAD_IR_READ_ERROR."""
    from scan2cad_recovery.store import Store

    ws = tmp_path / "ws_corrupt"
    tok = "b" * 32
    app = create_app(ws, token=tok)
    client = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {tok}"})
    store = Store(ws)

    r_p = client.post("/api/v1/projects", json={"name": "Corrupt CAD Project"})
    assert r_p.status_code == 201
    pid = r_p.json()["id"]

    # Write physical corrupted file and register in artifacts table
    corrupt_rel = f"cad/cad-{'a' * 24}/model.cad.json"
    corrupt_path = store.path(pid, corrupt_rel)
    corrupt_path.parent.mkdir(parents=True, exist_ok=True)
    corrupt_path.write_bytes(b"{invalid_json_corrupted")
    with store.transaction() as c:
        c.execute(
            "INSERT INTO artifacts (id, project_id, candidate_id, kind, relative_path, sha256, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("art_bad", pid, f"cad-{'a' * 24}", "CAD_IR", corrupt_rel, "dummyhash", "2026-11-07T00:00:00Z"),
        )

    # Add a constraint
    client.post(
        f"/api/v1/projects/{pid}/constraints",
        json={"type": "HARD", "target": "length", "operator": "==", "value": 90.0},
    )

    # Solve should fail closed with 502 CAD_IR_READ_ERROR
    r_solve = client.post(f"/api/v1/projects/{pid}/constraints/solve")
    assert r_solve.status_code == 502
    assert r_solve.json()["detail"]["code"] == "CAD_IR_READ_ERROR"





def test_topological_through_hole_cut_valid_brep_penetration():
    """Valid CUT feature piercing full base thickness passes THROUGH_HOLE."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"plate_h": 10.0, "tool_h": 20.0, "tool_r": 5.0},
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 100.0, "width": 100.0, "height": "plate_h"},
            },
            {
                "id": "cutter",
                "operation": "CYLINDER",
                "parameters": {"radius": "tool_r", "height": "tool_h", "position": [0.0, 0.0, -5.0]},
            },
            {
                "id": "cut_feature",
                "operation": "CUT",
                "target": "base_plate",
                "tool": "cutter",
            },
        ],
    }
    solver = ConstraintSolver(
        parameters={"plate_h": 10.0, "tool_h": 20.0, "tool_r": 5.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="cut_feature", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"


def test_topological_through_hole_cut_blind_fails_closed():
    """CUT feature that does not penetrate bottom face fails closed as blind hole."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"plate_h": 10.0, "tool_h": 5.0, "tool_r": 5.0},
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 100.0, "width": 100.0, "height": "plate_h"},
            },
            {
                "id": "blind_cutter",
                "operation": "CYLINDER",
                "parameters": {"radius": "tool_r", "height": "tool_h", "position": [0.0, 0.0, 5.0]},
            },
            {
                "id": "blind_cut",
                "operation": "CUT",
                "target": "base_plate",
                "tool": "blind_cutter",
            },
        ],
    }
    solver = ConstraintSolver(
        parameters={"plate_h": 10.0, "tool_h": 5.0, "tool_r": 5.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="blind_cut", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver.solve()


def test_topological_through_hole_cut_no_intersection_fails_closed():
    """CUT feature where tool does not intersect base body fails closed."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"plate_h": 10.0, "tool_h": 20.0, "tool_r": 5.0},
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 100.0, "width": 100.0, "height": "plate_h"},
            },
            {
                "id": "far_cutter",
                "operation": "CYLINDER",
                "parameters": {"radius": "tool_r", "height": "tool_h", "position": [500.0, 500.0, -5.0]},
            },
            {
                "id": "air_cut",
                "operation": "CUT",
                "target": "base_plate",
                "tool": "far_cutter",
            },
        ],
    }
    solver = ConstraintSolver(
        parameters={"plate_h": 10.0, "tool_h": 20.0, "tool_r": 5.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="air_cut", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NO_INTERSECTION"):
        solver.solve()


def test_topological_through_hole_revolve_valid_through_bore():
    """REVOLVE feature with open profile (min_r > 0) passes THROUGH_HOLE."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"r_in": 10.0, "r_out": 25.0, "h": 40.0},
        "features": [
            {
                "id": "sleeve",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[10.0, 0.0], [25.0, 0.0], [25.0, 40.0], [10.0, 40.0]],
                    "angle_deg": 360.0,
                    "bore_radius": "r_in",
                },
            }
        ],
    }
    solver = ConstraintSolver(
        parameters={"r_in": 10.0, "r_out": 25.0, "h": 40.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="sleeve", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    res = solver.solve()
    assert res["status"] == "CONSTRAINTS_SATISFIED"


def test_topological_through_hole_revolve_axis_touching_fails_closed():
    """REVOLVE feature where profile touches rotation axis (x=0) has solid core and fails closed."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"fake_bore": 10.0},
        "features": [
            {
                "id": "solid_cylinder_rev",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[0.0, 0.0], [25.0, 0.0], [25.0, 40.0], [0.0, 40.0]],
                    "angle_deg": 360.0,
                    "bore_radius": "fake_bore",
                },
            }
        ],
    }
    solver = ConstraintSolver(
        parameters={"fake_bore": 10.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="solid_cylinder_rev", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver.solve()


def test_topological_through_hole_revolve_cup_floor_fails_closed():
    """REVOLVE feature with cup profile (bottom closed at axis) fails closed."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"fake_bore": 10.0},
        "features": [
            {
                "id": "cup_rev",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[0.0, 0.0], [25.0, 0.0], [25.0, 40.0], [10.0, 40.0], [10.0, 5.0], [0.0, 5.0]],
                    "angle_deg": 360.0,
                    "bore_radius": "fake_bore",
                },
            }
        ],
    }
    solver = ConstraintSolver(
        parameters={"fake_bore": 10.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="cup_rev", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver.solve()


def test_topological_through_hole_revolve_partial_angle_fails_closed():
    """REVOLVE feature with angle < 360° is an open shell, not a closed hole, fails closed."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"r_in": 10.0},
        "features": [
            {
                "id": "half_sleeve",
                "operation": "REVOLVE",
                "parameters": {
                    "profile": [[10.0, 0.0], [25.0, 0.0], [25.0, 40.0], [10.0, 40.0]],
                    "angle_deg": 180.0,
                    "bore_radius": "r_in",
                },
            }
        ],
    }
    solver = ConstraintSolver(
        parameters={"r_in": 10.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="half_sleeve", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NOT_THROUGH_HOLE"):
        solver.solve()


def test_topological_through_hole_hole_pattern_outside_footprint_fails_closed():
    """HOLE_PATTERN where all holes are outside base body footprint fails closed."""
    cad_ir = {
        "version": "1.0",
        "parameters": {"plate_h": 10.0},
        "features": [
            {
                "id": "base_plate",
                "operation": "EXTRUDED_RECTANGLE",
                "parameters": {"length": 50.0, "width": 50.0, "height": "plate_h"},
            },
            {
                "id": "air_holes",
                "operation": "HOLE_PATTERN",
                "target": "base_plate",
                "depth_mode": "THROUGH",
                "diameter": 4.0,
                "points": [[200.0, 200.0], [300.0, 300.0]],
            },
        ],
    }
    solver = ConstraintSolver(
        parameters={"plate_h": 10.0},
        constraints=[
            Constraint(id="th1", type="TOPOLOGICAL", target="air_holes", operator="THROUGH_HOLE", value={"cad_ir": cad_ir})
        ],
        cad_ir=cad_ir,
    )
    with pytest.raises(ConstraintConflictError, match="TOPOLOGICAL_VIOLATION_NO_INTERSECTION"):
        solver.solve()
