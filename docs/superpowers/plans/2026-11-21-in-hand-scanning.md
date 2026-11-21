# In-Hand 3D Scanning & Rotation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable seamless in-hand 360-degree object capture and rotation in Meta Quest PCVR across three unified modes (Bare Hand with skin segmentation + auto-snap, Multi-Tag AprilTag Puck, and Controller Anchor) without corrupting CAD geometry or introducing false hand artifacts.

**Architecture:** 
1. `scan2cad_recovery/hand_segmentation.py` identifies human skin pixels via combined HSV and YCrCb chrominance modeling, applies morphological dilation, and strips hand points from stereo correspondence and 3D point clouds.
2. `scan2cad_recovery/quest_marker_tracking.py` adds multi-marker AprilTag array tracking so rotating a handheld puck seamlessly tracks whichever tag is visible.
3. `scan2cad_recovery/quest_live.py` validates new motion modes (`BARE_HAND_KEYFRAME`, `FIDUCIAL_PUCK`, `CONTROLLER_ANCHOR`), applies real-time hand filtering, runs shape auto-snap for bare-hand keyframes, and routes controller poses.
4. Unity PCVR scripts (`QuestInHandCapture.cs`, `QuestRealtimeStreamer.cs`) provide runtime mode selection, stillness dwell detection for auto-trigger, and controller transform anchoring.

**Tech Stack:** Python 3.11, OpenCV (cv2), NumPy, FastAPI, Unity 6000 (C#).

**Spec:** [in_hand_scanning_design.md](file:///C:/Users/Adam/Desktop/Multigravity/profiles/Harfusha/home/.gemini/antigravity/brain/3107b9ba-21fc-4b5f-a3e8-e0d7e22ac726/in_hand_scanning_design.md).

## Global Constraints

- Python 3.11+; `from __future__ import annotations` in all source files.
- Single-owner PCVR on loopback `127.0.0.1`; no multi-tenant fields.
- Immutable reference store: newly captured observations emit review-only artifacts (`observed_points.ply`), never mutating the original scan or CAD B-Rep directly.
- OpenCV dependency remains fail-closed; if `cv2` is missing, appropriate error statuses (`TRACKER_UNAVAILABLE`, `PREVIEW_UNAVAILABLE`) are returned without crashing.
- Test runner: `pytest` with `pytestmark = pytest.mark.unit` or `pytestmark = pytest.mark.integration`.

## Review Focus

1. **False-positive skin filtering**: Metallic or dark parts with flesh-like reflection tones must not be completely deleted; envelope radius and saturation bounds must safeguard object geometry.
2. **ICP local-minima slip**: Rotational symmetry or planar parts in `BARE_HAND_KEYFRAME` must report `ALIGNMENT_UNCERTAIN` instead of silently fusing at the wrong angle.
3. **Multi-tag occlusions**: When rotating a puck, transitions between tag A and tag B must verify stereo consistency in both cameras before updating the transform.
4. **Motion blur rejection**: Rapid hand movement during capture must be rejected via reprojection error gates rather than accepting warped stereo matches.
5. **Unity contract synchronization**: C# JSON serialization must exactly match backend expected payload keys for all new modes.

---

### Task 1: Hand / Skin Segmentation and 3D Hand Filter Module

**Files:**
- Create: `scan2cad_recovery/hand_segmentation.py`
- Test: `tests/test_hand_segmentation.py`

**Interfaces:**
- Produces:
  - `create_skin_mask(image_bgr: np.ndarray, dilate_px: int = 5) -> np.ndarray` (uint8 mask 0/255)
  - `filter_hand_points(xyz_mm: np.ndarray, rgb: np.ndarray | None = None, skin_mask: np.ndarray | None = None, uv_pixels: np.ndarray | None = None, envelope_radius_mm: float = 300.0) -> tuple[np.ndarray, np.ndarray | None]`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_hand_segmentation.py
from __future__ import annotations
import numpy as np
import pytest

pytestmark = pytest.mark.unit

def test_skin_mask_detects_skin_and_rejects_metal():
    from scan2cad_recovery.hand_segmentation import create_skin_mask
    # Synthetic skin pixel (BGR): B=100, G=130, R=190
    skin_img = np.full((50, 50, 3), (100, 130, 190), dtype=np.uint8)
    mask = create_skin_mask(skin_img)
    assert np.all(mask == 255)

    # Synthetic grey metal pixel (BGR): B=150, G=150, R=150
    metal_img = np.full((50, 50, 3), (150, 150, 150), dtype=np.uint8)
    mask_metal = create_skin_mask(metal_img)
    assert np.all(mask_metal == 0)

def test_filter_hand_points_strips_skin_and_far_points():
    from scan2cad_recovery.hand_segmentation import filter_hand_points
    xyz = np.array([
        [0.0, 0.0, 0.0],      # object center
        [10.0, 10.0, 10.0],   # object point
        [50.0, 50.0, 50.0],   # skin point
        [500.0, 0.0, 0.0],    # far background point (>300mm)
    ], dtype=np.float64)
    # Mask where index 2 is skin
    skin_mask = np.zeros((100, 100), dtype=np.uint8)
    skin_mask[50, 50] = 255
    uv = np.array([[10, 10], [20, 20], [50, 50], [90, 90]], dtype=np.int32)
    clean_xyz, _ = filter_hand_points(xyz, uv_pixels=uv, skin_mask=skin_mask, envelope_radius_mm=300.0)
    assert clean_xyz.shape[0] == 2
    assert np.allclose(clean_xyz[0], [0, 0, 0])
    assert np.allclose(clean_xyz[1], [10, 10, 10])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_hand_segmentation.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'scan2cad_recovery.hand_segmentation'`

- [ ] **Step 3: Implement `scan2cad_recovery/hand_segmentation.py`**

Implement `create_skin_mask` using HSV ($H \in [0, 25] \cup [170, 180]$, $S \in [30, 250]$, $V \in [50, 255]$) and YCrCb ($Cr \in [133, 173]$, $Cb \in [77, 127]$) color masking with cv2 dilation. Implement `filter_hand_points` clipping points hitting the skin mask or outside `envelope_radius_mm`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_hand_segmentation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scan2cad_recovery/hand_segmentation.py tests/test_hand_segmentation.py
git commit -m "feat(pcvr): add hand skin segmentation and 3D envelope filtering"
```

---

### Task 2: Multi-Marker AprilTag Tracking (Rotating Puck Support)

**Files:**
- Modify: `scan2cad_recovery/quest_marker_tracking.py`
- Test: `tests/test_quest_geometry.py`

**Interfaces:**
- Consumes: `parse_marker_settings`, `track_stereo_marker`
- Produces:
  - Extended `parse_marker_settings(value)` accepting either a single marker dict or `{"markers": [marker1, marker2, ...]}`
  - Extended `track_stereo_marker(frames, blobs, settings)` evaluating all configured markers and choosing the highest-confidence stereo match.

- [ ] **Step 1: Write the failing test**

```python
# in tests/test_quest_geometry.py
def test_multi_marker_tracking_selects_visible_tag():
    from scan2cad_recovery.quest_marker_tracking import parse_marker_settings, track_stereo_marker
    multi_cfg = {
        "markers": [
            {"id": 0, "size_mm": 50.0, "object_to_marker": np.eye(4).tolist()},
            {"id": 1, "size_mm": 50.0, "object_to_marker": np.eye(4).tolist()},
        ]
    }
    parsed = parse_marker_settings(multi_cfg)
    assert parsed is not None
    assert "markers" in parsed
    assert len(parsed["markers"]) == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_quest_geometry.py -k test_multi_marker_tracking_selects_visible_tag -v`
Expected: FAIL with `CaptureError: INVALID_MARKER_SETTINGS`

- [ ] **Step 3: Implement multi-marker support in `scan2cad_recovery/quest_marker_tracking.py`**

Update `parse_marker_settings` to validate `markers: list[dict]`. In `track_stereo_marker`, iterate over markers, track both eyes, calculate stereo discrepancy, and return the candidate with the lowest reprojection and baseline discrepancy.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_quest_geometry.py -k test_multi_marker_tracking_selects_visible_tag -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scan2cad_recovery/quest_marker_tracking.py tests/test_quest_geometry.py
git commit -m "feat(pcvr): add multi-marker AprilTag tracking for handheld pucks"
```

---

### Task 3: In-Hand Motion Modes and Integration in `quest_live.py`

**Files:**
- Modify: `scan2cad_recovery/quest_live.py`
- Modify: `scan2cad_recovery/quest_calibration.py`
- Test: `tests/test_quest_live.py`
- Test: `tests/test_quest_calibration.py`

**Interfaces:**
- Consumes: `create_skin_mask`, `filter_hand_points`, `compute_rigid_auto_snap`
- Produces:
  - Supported motion modes: `("STATIC", "MANUAL_KEYFRAME", "OBJECT_POSE_PER_FRAME", "BARE_HAND_KEYFRAME", "FIDUCIAL_PUCK", "CONTROLLER_ANCHOR")`
  - In `BARE_HAND_KEYFRAME`:
    - Apply skin masking to stereo images.
    - If reference points or prior fusion exists, automatically estimate rigid alignment via `compute_rigid_auto_snap`.
  - In `CONTROLLER_ANCHOR`:
    - Accept per-frame `object_to_stage` without static position check.

- [ ] **Step 1: Write the failing test**

```python
# in tests/test_quest_live.py
def test_valid_start_accepts_in_hand_modes():
    from scan2cad_recovery.quest_live import _valid_start
    asset = "asset-0123456789abcdef012345"
    for mode in ("BARE_HAND_KEYFRAME", "FIDUCIAL_PUCK", "CONTROLLER_ANCHOR"):
        a, rev, m, src = _valid_start({
            "type": "start",
            "scan_asset_id": asset,
            "expected_revision": 1,
            "motion_mode": mode,
            "timestamp_source": "SENSOR"
        })
        assert m == mode
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_quest_live.py -k test_valid_start_accepts_in_hand_modes -v`
Expected: FAIL with `CaptureError: UNSUPPORTED_OBJECT_MOTION_MODE`

- [ ] **Step 3: Update `quest_live.py`, `quest_capture.py`, and `quest_calibration.py`**

1. Add `"BARE_HAND_KEYFRAME"`, `"FIDUCIAL_PUCK"`, `"CONTROLLER_ANCHOR"` to allowed motion modes in `quest_capture.py` and `quest_live.py`.
2. In `quest_live.py`, integrate `hand_segmentation` when `mode == "BARE_HAND_KEYFRAME"`.
3. In `quest_calibration.py`, add `filter_skin: bool = True` to `EnvironmentFilter`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_quest_live.py tests/test_quest_calibration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scan2cad_recovery/quest_live.py scan2cad_recovery/quest_capture.py scan2cad_recovery/quest_calibration.py tests/test_quest_live.py tests/test_quest_calibration.py
git commit -m "feat(pcvr): integrate in-hand motion modes and auto-snap fusion in live server"
```

---

### Task 4: Unity PCVR C# In-Hand Controller & Streamer Extensions

**Files:**
- Create: `pcvr/Assets/Scan2CAD/QuestInHandCapture.cs`
- Modify: `pcvr/Assets/Scan2CAD/QuestRealtimeStreamer.cs`
- Modify: `pcvr/Assets/Scan2CAD/QuestAlignmentControls.cs`
- Test: `tests/test_pcvr_static_contracts.py`

**Interfaces:**
- Produces:
  - `QuestInHandCapture.cs`: InHandMode enum (`Static`, `BareHandKeyframe`, `FiducialPuck`, `ControllerAnchor`), Dwell detection timer, Controller anchor transform assignment.
  - Updates to `QuestRealtimeStreamer.cs` sending the selected `motion_mode` in the `Start` payload.

- [ ] **Step 1: Write the failing static contract test**

```python
# in tests/test_pcvr_static_contracts.py
def test_quest_in_hand_capture_component_contract():
    path = Path("pcvr/Assets/Scan2CAD/QuestInHandCapture.cs")
    assert path.is_file()
    content = path.read_text(encoding="utf-8")
    assert "public enum InHandMode" in content
    assert "BareHandKeyframe" in content
    assert "FiducialPuck" in content
    assert "ControllerAnchor" in content
    assert "dwellTimeThresholdSeconds" in content
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_pcvr_static_contracts.py -k test_quest_in_hand_capture_component_contract -v`
Expected: FAIL (`AssertionError: assert path.is_file()`)

- [ ] **Step 3: Implement `QuestInHandCapture.cs` and update `QuestRealtimeStreamer.cs`**

Write `QuestInHandCapture.cs` implementing mode management, stillness monitoring ($\Delta pos < 2\text{ mm}$ for 0.4 s), and controller binding. Update `QuestRealtimeStreamer.cs` to query `QuestInHandCapture` when formatting the `Start` message.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_pcvr_static_contracts.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pcvr/Assets/Scan2CAD/QuestInHandCapture.cs pcvr/Assets/Scan2CAD/QuestRealtimeStreamer.cs pcvr/Assets/Scan2CAD/QuestAlignmentControls.cs tests/test_pcvr_static_contracts.py
git commit -m "feat(pcvr): add Unity C# In-Hand capture controller, dwell detector and anchor binding"
```

---

### Task 5: End-to-End In-Hand Capture Verification Suite

**Files:**
- Create: `tests/test_quest_in_hand.py`

- [ ] **Step 1: Write integration tests covering all 3 in-hand modes**

Test simulated sequences for:
1. `BARE_HAND_KEYFRAME` with synthetic hand pixels and rotating cube geometry.
2. `FIDUCIAL_PUCK` with multi-marker array switching.
3. `CONTROLLER_ANCHOR` with moving controller poses.

- [ ] **Step 2: Run tests and verify 100% pass**

Run: `pytest tests/test_quest_in_hand.py -v`
Expected: PASS

- [ ] **Step 3: Run full PCVR test suite**

Run: `pytest -m "unit or integration" tests/test_quest_*.py tests/test_pcvr_*.py --no-testmon`
Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/test_quest_in_hand.py
git commit -m "test(pcvr): add end-to-end integration tests for in-hand 3D scanning modes"
```
