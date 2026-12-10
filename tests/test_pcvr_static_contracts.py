"""Source-only PCVR contracts. Does NOT replace actual Unity compilation.

Fast dependency-free checks run with the normal Python CI and catch accidental
scene builder/UI drift, malformed C# source and security regressions. Device and
SDK symbol availability still require Unity + Quest hardware.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]
UNITY = ROOT / "pcvr" / "Assets" / "Scan2CAD"
BUILDER = UNITY / "Editor" / "QuestPcvrSceneBuilder.cs"


def _cs_source(name: str) -> str:
    return (UNITY / name).read_text(encoding="utf-8")


def test_quest_localization_catalog_has_two_nonempty_translations_per_key() -> None:
    source = _cs_source("QuestUiText.cs")
    catalog = source.split(
        "private static readonly Dictionary<string, string[]> Catalog = new Dictionary<string, string[]>",
        1,
    )[1].split("};", 1)[0]
    entries = re.findall(
        r'^\s*\{\s*"((?:\\.|[^"\\])*)"\s*,\s*new\[\]\s*\{\s*'
        r'"((?:\\.|[^"\\])*)"\s*,\s*"((?:\\.|[^"\\])*)"\s*\}\s*\}\s*,?\s*$',
        catalog,
        re.MULTILINE,
    )

    assert entries
    assert len(entries) == len(re.findall(r"new\[\]\s*\{", catalog))
    keys = [key for key, _, _ in entries]
    assert len(keys) == len(set(keys))
    assert all(english.strip() and czech.strip() for _, english, czech in entries)


def test_guidance_harness_enforces_nullable_and_analyzers() -> None:
    project_path = ROOT / "tests" / "pcvr_guidance" / "GuidanceChecks.csproj"
    project = project_path.read_text(encoding="utf-8")
    assert "<Nullable>enable</Nullable>" in project
    assert "<EnableNETAnalyzers>true</EnableNETAnalyzers>" in project
    assert "<TreatWarningsAsErrors>true</TreatWarningsAsErrors>" in project
    assert 'QuestSessionBootstrap.cs" Link="QuestSessionBootstrap.cs"' in project
    assert 'QuestAlignmentControls.cs" Link="QuestAlignmentControls.cs"' in project


def test_calibration_settings_enables_nullable_context() -> None:
    assert _cs_source("QuestCalibrationSettings.cs").startswith("#nullable enable\n")


def test_guided_workflow_enables_nullable_warnings() -> None:
    assert _cs_source("QuestGuidedWorkflow.cs").startswith("#nullable enable\n")


def test_guided_workflow_imports_system_types_used_by_route_helpers() -> None:
    source = _cs_source("QuestGuidedWorkflow.cs")
    assert re.search(r"^using System;$", source, re.MULTILINE)


def test_ui_text_enables_nullable_warnings() -> None:
    assert _cs_source("QuestUiText.cs").startswith("#nullable enable\n")


def test_workspace_state_enables_nullable_warnings() -> None:
    assert _cs_source("QuestWorkspaceState.cs").startswith("#nullable enable\n")


def test_alignment_controls_annotate_optional_unity_references() -> None:
    source = _cs_source("QuestAlignmentControls.cs")
    assert source.startswith("#nullable enable\n")
    assert "private Transform? alignedObject = null;" in source
    assert "private Transform? head = null;" in source
    assert "internal Transform? Head => head;" in source


def test_tagless_anchor_enables_nullable_context() -> None:
    assert _cs_source("QuestTaglessAnchor.cs").startswith("#nullable enable\n")


def test_meta_xr_humanoid_dependencies_enable_unity_animation_module() -> None:
    manifest_path = ROOT / "pcvr" / "Packages" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    for module in ("animation", "physics2d"):
        assert manifest["dependencies"].get(f"com.unity.modules.{module}") == "1.0.0"


def test_manual_region_brush_requires_calibrated_source_frame() -> None:
    overlay = _cs_source("QuestSourceScanOverlay.cs")
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "data.frame_id != \"SCAN_CALIBRATED\"" in overlay
    assert "public string SourceFrameId { get; private set; }" in overlay
    assert "LoadedSourceSha256 = data.source_sha256" in overlay
    assert "coordinate_frame_id = overlay.SourceFrameId" in bridge
    assert "source_sha256 = sourceSha256" in bridge
    assert "overlay.LoadedAssetId != asset" in bridge
    assert "overlay.SourceFrameId != body.coordinate_frame_id" in bridge
    api = (ROOT / "scan2cad_recovery" / "api.py").read_text(encoding="utf-8")
    assert 'body.get("coordinate_frame_id") != "SCAN_CALIBRATED"' in api


def test_pcvr_inspection_uses_real_distance_comparison_without_certifying_it() -> None:
    hud = _cs_source("QuestCaptureHud.cs")
    heatmap = _cs_source("QuestHeatmapViewer.cs")
    assert "ShowHeatmap()" in hud
    assert "heatmapViewer.FetchAndApplyMetrologyReport();" in hud
    assert "summary.calibrated || summary.certified" in heatmap
    assert '"heatmap_summary"' in heatmap
    api = (ROOT / "scan2cad_recovery" / "api.py").read_text(encoding="utf-8")
    assert '"pcvr_ready": True' in api


def test_pcvr_explains_immutable_calibration_reimport_requirement() -> None:
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED" in bridge
    assert "reimport it as a new source to recalibrate" in bridge


def test_analysis_review_consent_is_bound_to_source_selection_generation() -> None:
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "pendingAnalysisSelectionGeneration" in bridge
    assert "selectionGeneration != requestedGeneration" in bridge
    assert "pendingAnalysisSelectionGeneration != selectionGeneration" in bridge
    assert "selectionGeneration++" in bridge


def test_pcvr_initial_calibration_uses_two_picked_source_coordinates() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    viewport = _cs_source("QuestVrModelViewport.cs")
    caliper = _cs_source("QuestVirtualCaliper.cs")
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "TryPickSelectedScanPoint" in workspace
    assert 'selected.calibrated ? "mm" : "source_units"' in workspace
    assert "InverseTransformPoint(hit.point)" in viewport
    assert "calibrationCollider.Raycast(ray" in viewport
    assert "nominalReferenceMm / sourceDistance" in caliper
    assert "Read-only measurement" in caliper
    assert 'QuestUiText.T("caliper_readonly_first")' in caliper
    assert "This measurement cannot change calibration." in _cs_source("QuestUiText.cs")
    assert "TriggerInitialCalibration(string assetId, int revision" in bridge
    assert "TriggerCalibration(float measuredMm, float nominalMm)" not in bridge


def _balanced_csharp(source: str) -> None:
    """Reject dangling delimiters and unescaped newlines inside C# strings."""
    modes = ("code", "string", "character", "line", "block")
    state = "code"
    escaped = False
    stack = []
    index = 0
    while index < len(source):
        c = source[index]
        nxt = source[index + 1] if index + 1 < len(source) else ""
        if state == "line":
            if c == "\n":
                state = "code"
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                index += 1
        elif state in ("string", "character"):
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif (state == "string" and c == '"') or (
                state == "character" and c == "'"
            ):
                state = "code"
            elif c == "\n":
                raise AssertionError("Unescaped newline in C# literal")
        elif c == "/" and nxt == "/":
            state = "line"
            index += 1
        elif c == "/" and nxt == "*":
            state = "block"
            index += 1
        elif c == '"':
            state = "string"
        elif c == "'":
            state = "character"
        elif c in "([{":
            stack.append(c)
        elif c in ")]}":
            assert stack and "([{".index(stack.pop()) == ")]}".index(c), (
                f"Unbalanced C# delimiters at source offset {index}"
            )
        index += 1
    assert state in ("code", "line"), f"Unterminated C# block: {state}"
    assert not stack, f"Unclosed C# delimiters: {stack}"


def test_all_quest_pcvr_csharp_sources_have_balanced_literals_and_braces() -> None:
    files = sorted((ROOT / "pcvr" / "Assets").rglob("*.cs"))
    assert len(files) >= 12, "Required Unity modules missing"
    for path in files:
        _balanced_csharp(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("component", "file"),
    [
        ("bridge", "QuestCaptureBridge.cs"),
        ("realtime", "QuestRealtimeStreamer.cs"),
        ("inHand", "QuestInHandCapture.cs"),
        ("overlay", "QuestSourceScanOverlay.cs"),
        ("align", "QuestAlignmentControls.cs"),
        ("marker", "QuestMarkerConfig.cs"),
        ("bootstrap", "QuestSessionBootstrap.cs"),
        ("viewport", "QuestVrModelViewport.cs"),
        ("workspace", "QuestVrWorkspace.cs"),
        ("hud", "QuestCaptureHud.cs"),
        ("pointer", "QuestVrHudPointer.cs"),
        ("featureLines", "QuestFeatureLineOverlay.cs"),
        ("modeler", "QuestDirectModeler.cs"),
        ("tagless", "QuestTaglessAnchor.cs"),
        ("occlusion", "QuestPassthroughOcclusion.cs"),
        ("caliper", "QuestVirtualCaliper.cs"),
        ("radiusGauge", "QuestRadiusGauge.cs"),
        ("pointBrush", "QuestPointBrush.cs"),
        ("heatmap", "QuestHeatmapViewer.cs"),
        ("wristMenu", "QuestWristMenu.cs"),
        ("undo", "QuestUndoManager.cs"),
        ("orchestrator", "QuestStudioOrchestrator.cs"),
    ],
)
def test_scene_builder_assigns_only_existing_serialized_fields(
    component: str, file: str
) -> None:
    source = BUILDER.read_text(encoding="utf-8")
    fields = re.findall(
        r"Assign\(\s*" + re.escape(component) + r'\s*,\s*"([a-zA-Z_]\w*)"',
        source,
    )
    assert fields, f"No scene builder wiring found for {component}"
    target = _cs_source(file)
    for field in fields:
        assert re.search(
            r"\b" + re.escape(field) + r"\s*[;=]",
            target,
        ), f"{component}.{field} missing in {file}"


def test_runtime_actions_are_bound_to_existing_methods() -> None:
    source = _cs_source("QuestCaptureHud.cs")
    callbacks = re.findall(r"\b(workspace|capture)\?\.([A-Z]\w+)\s*\(", source)
    assert len(callbacks) >= 15
    for component, method in callbacks:
        target = _cs_source("QuestCaptureBridge.cs" if component == "capture" else "QuestVrWorkspace.cs")
        assert re.search(r"\bpublic\s+\w+(?:<[^>]+>)?\s+" + re.escape(method) + r"\s*\(", target), (
            f"Missing runtime button callback: {component}.{method}"
        )


def test_workspace_has_independent_inspection_and_capture_transforms() -> None:
    viewport = _cs_source("QuestVrModelViewport.cs")
    workspace = _cs_source("QuestVrWorkspace.cs")
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "Independent VR inspection model (NOT scanning pose)" in viewport
    assert "SelectCaptureSource" in workspace
    assert "SetInspectMode" in viewport
    assert "SelectProject" in bridge
    assert "QUEST_OBSERVATION" in workspace
    assert "risk_acknowledged" in workspace
    assert "StereoPairCaptured" in bridge
    assert "lastCapturedLeftTimestampUs" in bridge
    assert "lastCapturedRightTimestampUs" in bridge


def test_adaptive_workflow_controls_use_project_scoped_routes() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    assert "public bool adaptive;" in workspace
    assert re.search(
        r"CanControlJob\(\s*SelectedWorkflow\.type,\s*SelectedWorkflow\.status,\s*"
        r"action,\s*SelectedWorkflow\.adaptive\s*\)",
        workspace,
    )
    assert re.search(
        r"WorkflowActionPath\(\s*bridge\.ProjectId,\s*selected\.workflow_id,\s*"
        r"selected\.type,\s*action,\s*selected\.adaptive\s*\)",
        workspace,
    )
    assert re.search(
        r"JobIdentityLabel\(\s*workflow\.type,\s*workflow\.status,\s*sourceName,\s*workflow\.workflow_id\s*\)",
        workspace,
    )


def test_desktop_studio_handoff_uses_the_selected_project() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    handoff = workspace.split("public void OpenFullStudioOnDesktop()", 1)[1].split(
        "public void ResetView()", 1
    )[0]
    assert "matchingProject = catalog?.project_id == bridge.ProjectId" in handoff
    assert "matchingProject ? SelectedSourceId" in handoff
    assert "matchingProject ? SelectedCandidateId" in handoff
    assert "Application.OpenURL(root + QuestGuidedWorkflow.DesktopStudioPath(" in handoff


def test_unity_manifest_and_generated_scene_path_are_consistent() -> None:
    manifest = json.loads(
        (ROOT / "pcvr" / "Packages" / "manifest.json").read_text("utf-8")
    )
    assert manifest["dependencies"]["com.meta.xr.mrutilitykit"] == "209.0.0"
    assert manifest["dependencies"]["com.unity.xr.openxr"]
    assert manifest["dependencies"]["com.unity.modules.assetbundle"] == "1.0.0"
    assert manifest["dependencies"]["com.unity.modules.particlesystem"] == "1.0.0"
    builder = BUILDER.read_text("utf-8")
    build = (UNITY / "Editor" / "QuestPcvrBuild.cs").read_text("utf-8")
    assert "Assets/Scenes/Scan2CADQuestPCVR.unity" in builder
    assert "Assets/Scenes/Scan2CADQuestPCVR.unity" in build
    assert "BuildTarget.StandaloneWindows64" in build
    assert "OVRPassthroughLayer" in builder
    assert "PassthroughCameraAccess.CameraPositionType.Left" in builder
    assert "PassthroughCameraAccess.CameraPositionType.Right" in builder


def test_pcvr_preflight_names_each_missing_scene_component() -> None:
    build = _cs_source("Editor/QuestPcvrBuild.cs")

    assert 'missing.Add("OVRManager")' in build
    assert 'missing.Add("OVRPassthroughLayer")' in build
    assert 'missing.Add("left PassthroughCameraAccess")' in build
    assert 'missing.Add("right PassthroughCameraAccess")' in build
    assert 'missing.Add("QuestVrWorkspace")' in build
    assert 'missing.Add("QuestVrModelViewport")' in build
    assert 'missing.Add("QuestCaptureHud")' in build
    assert 'missing.Add("QuestVrHudPointer")' in build
    assert 'string.Join(", ", missing)' in build


def test_two_cameras_are_snapshotted_before_jpeg_encoding() -> None:
    bridge = _cs_source("QuestCaptureBridge.cs")
    left = bridge.index("var leftSnapshot = leftPixels.ToArray();")
    right = bridge.index("var rightSnapshot = rightPixels.ToArray();")
    encode_first = bridge.index('CaptureEye(left, "left", objectMatrix')
    encode_second = bridge.index('CaptureEye(right, "right", objectMatrix')
    assert left < right < encode_first < encode_second
    assert "leftReadTs != leftTs || rightReadTs != rightTs" in bridge
    assert "texture.SetPixels32(pixelSnapshot)" in bridge
    assert (
        "camera.GetColors()" not in bridge[bridge.index("private Frame CaptureEye(") :]
    )


def test_overlay_discards_stale_asynchronous_project_results() -> None:
    overlay = _cs_source("QuestSourceScanOverlay.cs")
    assert "requestGeneration++" in overlay
    assert "generation != requestGeneration" in overlay
    assert "project != bridge.ProjectId || asset != bridge.ScanAssetId" in overlay
    assert "ClearOverlay();" in overlay


def test_live_server_checks_replayed_camera_timestamps() -> None:
    server = (ROOT / "scan2cad_recovery" / "quest_live.py").read_text(encoding="utf-8")
    assert 'last_accepted_timestamp_us: dict[str, int] = {"left": 0, "right": 0}' in server
    assert "QUEST_STEREO_FRAME_REPLAYED" in server
    assert 'last_accepted_timestamp_us[frame["eye"]] = frame["timestamp_us"]' in server


def test_live_revision_recovery_and_rig_diagnostic_guards() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    stream = _cs_source("QuestRealtimeStreamer.cs")
    bridge = _cs_source("QuestCaptureBridge.cs")
    hud = _cs_source("QuestCaptureHud.cs")
    assert "parsed.revision > bridge.CurrentRevision" in workspace
    assert "!bridge.IsOfflineUploading && bridge.FrameCount == 0" in workspace
    assert "bridge.SetRealtimeRevision(parsed.revision)" in workspace
    assert "SafeBackendCode" in stream
    assert "rig_quality" in stream
    assert "CameraStatus" in bridge
    assert "hudPointer.enabled = true;" in hud  # wrist ray remains available with the panel hidden
    assert "panel.SetActive(!hidden && !compact)" in hud


def test_rig_quality_is_advisory_and_untrusted_points_are_gated() -> None:
    server = (ROOT / "scan2cad_recovery" / "quest_live.py").read_text(encoding="utf-8")
    assert '"geometry_verified": False' in server
    assert "def _stereo_rig_quality(" in server
    assert 'rig_quality["status"] == "CAMERA_RIG_SUSPECT"' in server
    assert '"reason": "CAMERA_RIG_SUSPECT"' in server


def test_rotating_target_overlay_does_not_freeze_on_last_tracked_pose() -> None:
    stream = _cs_source("QuestRealtimeStreamer.cs")
    assert 'response.tracking?.status is "STEREO_MARKER_TRACKED_REVIEW"' in stream
    assert '"STEREO_FEATURES_TRACKED_REVIEW" or "STEREO_FEATURES_PREVIEW_ONLY"' in stream
    assert 'tracking.status != "STEREO_FEATURES_PREVIEW_ONLY"' in stream
    assert "overlaySuspendedByTracker = true;" in stream
    assert "alignedObject.gameObject.SetActive(false);" in stream
    assert "guidanceMarker.gameObject.SetActive(false);" in stream
    assert "alignedObject.gameObject.SetActive(true);" in stream
    assert "ApplyObservedObjectPose(response.tracking)" in stream
    assert "track_object_features = trackFeatures" in stream


def test_passthrough_hud_defaults_to_compact_and_expands_on_demand() -> None:
    hud = _cs_source("QuestCaptureHud.cs")
    builder = BUILDER.read_text(encoding="utf-8")
    assert "private bool startCompact = true;" in hud
    assert "public void ToggleCompact()" in hud
    assert "compactPanel.SetActive(!hidden && compact);" in hud
    assert "panel.SetActive(!hidden && !compact);" in hud
    assert 'Assign(hud, "hudPointer", pointer);' in builder
    assert "BuildPresentation();" in hud
    assert 'Action(compactPanel.transform, "show_workspace"' in hud
    assert '"minimize_hud", ToggleCompact' in hud
    assert 'new GameObject("Cockpit panel"' not in builder


def test_exactly_one_capture_controller_input_owner_and_offline_save_button() -> None:
    alignment = _cs_source("QuestAlignmentControls.cs")
    hud = _cs_source("QuestCaptureHud.cs")
    builder = BUILDER.read_text(encoding="utf-8")
    assert "OVRInput.GetDown(OVRInput.Button.One)" not in alignment
    assert "OVRInput.GetDown(OVRInput.Button.Two)" not in alignment
    assert "OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch)" in hud
    assert "OVRInput.GetDown(OVRInput.RawButton.B, OVRInput.Controller.RTouch)" in hud
    assert "public void UploadOffline()" in hud
    assert "capture?.UploadCapturedSession();" in hud
    assert "capture?.CaptureStereoPair();" in hud
    assert 'Assign(align, "capture"' not in builder
    assert 'QuestUiText.T("upload_photos", capture.FrameCount / 2)' in hud
    action = hud.split("public void PrimaryAction()", 1)[1].split("private void RefreshPresentation()", 1)[0]
    assert action.index("FinishLive(); return;") < action.index("!workspace.HasModels")
    assert "if (capture != null && capture.FrameCount > 0) UploadOffline();" in action


def test_compact_hud_exposes_offline_pair_count_and_upload_state() -> None:
    hud = _cs_source("QuestCaptureHud.cs")
    assert "capture.FrameCount / 2" in hud
    assert "capture.IsOfflineUploading" in hud
    assert 'QuestUiText.T("upload_photos", capture.FrameCount / 2)' in hud
    assert "B uploads queued photos" in _cs_source("QuestUiText.cs")
    assert "public void UploadOffline()" in hud


def test_evidence_point_budgets_agree_across_server_unity_and_immutable_ply() -> None:
    backend = (ROOT / "scan2cad_recovery" / "quest_live.py").read_text(encoding="utf-8")
    fusion = (ROOT / "scan2cad_recovery" / "quest_fusion.py").read_text(
        encoding="utf-8"
    )
    observations = (ROOT / "scan2cad_recovery" / "quest_observations.py").read_text(
        encoding="utf-8"
    )
    streamer = _cs_source("QuestRealtimeStreamer.cs")
    assert "limit: int = 1800" in backend
    assert "fusion = BoundedReviewFusion(max_points=25_000" in backend
    assert "MAX_REVIEW_POINTS = 25_000" in observations
    assert "max_points: int = 25_000" in fusion
    assert "values.Length > 3 * 2000" in streamer
    assert "fusion.snapshot()" in backend
    assert "fusion.add(preview[" in backend


def test_native_model_preview_rejects_untrusted_or_missing_geometry_arrays() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    assert "preview.xyz_vertices != null && preview.xyz_points != null" in workspace
    assert "preview.triangle_indices != null" in workspace
    assert "preview.model_type == expectedModelType" in workspace
    assert "viewport.ClearPreview();" in workspace
    assert "preview.vertex_count * 3 == preview.xyz_vertices.Length" in workspace
    assert "preview.point_count * 3 == preview.xyz_points.Length" in workspace


def test_headless_pcvr_builder_has_nonblocking_unity_and_windows_build_gates() -> None:
    builder = BUILDER.read_text(encoding="utf-8")
    script = (ROOT / "scripts" / "build_pcvr_windows.ps1").read_text(encoding="utf-8")
    build = (UNITY / "Editor" / "QuestPcvrBuild.cs").read_text(encoding="utf-8")
    assert "Application.isBatchMode" in builder
    assert "if (!EditorSceneManager.SaveScene(scene, ScenePath))" in builder
    assert "XRGeneralSettingsPerBuildTarget" in build
    assert "OpenXR" in build
    assert "QuestPcvrSceneBuilder.Generate" not in script
    assert "QuestPcvrBuild.BuildWindows" in script
    assert script.index("$scene = Join-Path $project 'Assets/Scenes/Scan2CADQuestPCVR.unity'") < script.index(
        "$buildLog = Invoke-UnityMethod"
    )
    assert "PlayerSettings.bundleVersion = previousVersion" in build
    assert "Get-FileHash" in script
    assert "SCAN2CAD_SESSION_TOKEN" in script


def test_offline_capture_keeps_queued_images_until_import_is_confirmed() -> None:
    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "Choose a project and calibrated source before capturing" in bridge
    assert 'response.status != "REVIEW_REQUIRED"' in bridge
    assert "response.revision != expectedRevision + 1" in bridge
    assert "response.frame_count != frames.Count" in bridge
    assert "Server response inconsistent: retain offline images" in bridge
    success = bridge.index('LastStatus = "Imported " + response.frame_count')
    assert bridge.index("frames.Clear();", success) > success
    assert bridge.index("images.Clear();", success) > success


def test_realtime_preview_voxel_index_respects_display_memory_budget() -> None:
    streamer = _cs_source("QuestRealtimeStreamer.cs")
    assert "i < values.Length && points.Count < maxDisplayedPoints" in streamer
    assert "Mathf.FloorToInt(p.x / 0.002f)" in streamer
    assert "Mathf.FloorToInt(p.y / 0.002f)" in streamer
    assert "Mathf.FloorToInt(p.z / 0.002f)" in streamer
    assert "if (occupiedCells.Add(cell))" in streamer
    assert "occupiedCells.Clear();" in streamer


def test_workspace_catalog_rejects_malformed_or_cross_project_json() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    assert "catch (ArgumentException) { }" in workspace
    assert "parsed.project_id == bridge.ProjectId" in workspace
    assert "parsed.observations != null && parsed.workflows != null" in workspace
    assert "parsed.proposals != null" in workspace
    assert "parsed.assets != null && parsed.candidates != null" in workspace
    assert "runningCatalog = false;" in workspace


def test_tracked_object_cannot_reappear_by_mode_toggle_without_new_marker_lock() -> None:
    workspace = _cs_source("QuestVrWorkspace.cs")
    stream = _cs_source("QuestRealtimeStreamer.cs")
    assert "realtime.IsTrackingSuspended" in workspace
    assert "public bool IsTrackingSuspended => overlaySuspendedByTracker;" in stream
    assert "overlaySuspendedByTracker = true;" in stream


def test_physical_capture_freezes_manual_alignment_before_saving_frames() -> None:
    alignment = _cs_source("QuestAlignmentControls.cs")
    workspace = _cs_source("QuestVrWorkspace.cs")
    bridge = _cs_source("QuestCaptureBridge.cs")
    stream = _cs_source("QuestRealtimeStreamer.cs")
    assert "ApplyGripPose" in alignment
    assert "QuestVrModelViewport.ReadGripPose" in alignment
    assert "localScale =" not in alignment
    assert "if (IsLocked" in alignment
    assert "physicalSource.LoadedAssetId == bridge.ScanAssetId" in workspace
    assert "physicalAlignment.LockPlacement();" in workspace
    assert bridge.index("if (!LockPhysicalPlacement()) return;") < bridge.index("Matrix4x4 objectMatrix =")
    assert stream.index("!bridge.LockPhysicalPlacement()") < stream.index("new ClientWebSocket()")


def test_optical_calibration_and_auto_snap_static_contracts() -> None:
    align = _cs_source("QuestAlignmentControls.cs")
    assert "SnapRotationToNearest" in align
    assert "DropToTablePlane" in align
    assert "ApplyRigidTransform" in align

    calib = _cs_source("QuestCalibrationSettings.cs")
    assert "stereoBaselineMm" in calib
    assert "minDepthMeters" in calib
    assert "maxDepthMeters" in calib
    assert "clipTablePlane" in calib
    assert "greenToleranceMm" in calib

    shader = (
        ROOT / "pcvr" / "Assets" / "Scan2CAD" / "Shaders" / "PointCloud.shader"
    ).read_text(encoding="utf-8")
    assert "float4 color : COLOR;" in shader
    assert "o.color = hasColor > 0.01 ? v.color : _Color;" in shader


def test_quest_in_hand_capture_component_contract() -> None:
    inhand = _cs_source("QuestInHandCapture.cs")
    assert "public enum InHandMode" in inhand
    assert "BareHandKeyframe" in inhand
    assert "FiducialPuck" in inhand
    assert "ControllerAnchor" in inhand
    assert "dwellTimeThresholdSeconds" in inhand
    assert "IsStillEnoughForCapture" in inhand
    assert "triggerHapticFeedback" in inhand
    assert "hapticAmplitude" in inhand
    assert "Time.unscaledTime + hapticDurationSeconds" in inhand
    assert "Time.unscaledTime >= hapticUntil" in inhand
    assert "SetControllerVibration(0, 0, OVRInput.Controller.RTouch)" in inhand
    assert "TriggerDwellCues" in inhand

    streamer = _cs_source("QuestRealtimeStreamer.cs")
    assert "inHandCapture != null" in streamer
    assert "BARE_HAND_KEYFRAME" in streamer


def test_quest_direct_modeler_and_passthrough_contracts() -> None:
    modeler = _cs_source("QuestDirectModeler.cs")
    assert "class QuestDirectModeler" in modeler
    assert "snapStepMm" in modeler
    assert "currentDeltaMm" in modeler
    assert "TriggerHapticTick" in modeler
    assert "CommitInteraction" in modeler

    occlusion = _cs_source("QuestPassthroughOcclusion.cs")
    assert "class QuestPassthroughOcclusion" in occlusion
    assert "enableOcclusion" in occlusion
    assert "passthroughLayer.textureOpacity = occlusionStrength;" in occlusion
    assert "SetOcclusionEnabled" in occlusion
    assert "FindAnyObjectByType<OVRPassthroughLayer>()" in occlusion
    assert "FindFirstObjectByType<OVRPassthroughLayer>()" not in occlusion

    anchor = _cs_source("QuestTaglessAnchor.cs")
    assert "class QuestTaglessAnchor" in anchor
    assert "isAnchorLocked" in anchor
    assert "LockCurrentPoseAsAnchor" in anchor
    assert "SnapToSurfaceRay" in anchor


def test_quest_wrist_menu_and_virtual_caliper_contracts() -> None:
    menu = _cs_source("QuestWristMenu.cs")
    assert "class QuestWristMenu" in menu
    assert "enum StudioMode" not in menu
    assert "gazeRequested" in menu
    assert "dismissedUntilLowered" in menu
    assert "hud.RunWristAction()" in menu
    assert "hud.CanRunRecommendedAction" in menu

    caliper = _cs_source("QuestVirtualCaliper.cs")
    assert "class QuestVirtualCaliper" in caliper
    assert "nominalReferenceMm" in caliper
    assert "SubmitCalibrationMeasurement" in caliper
    assert "mainCamera" in caliper

    gauge = _cs_source("QuestRadiusGauge.cs")
    assert "class QuestRadiusGauge" in gauge
    assert "circleRingRenderer" in gauge
    assert "axisRenderer" in gauge
    assert "nominalDiameterMm" in gauge
    assert "RecordPoint" in gauge
    assert "ComputeCircumcircle" in gauge
    assert "ResetGauge" in gauge

    bridge = _cs_source("QuestCaptureBridge.cs")
    assert "TriggerInitialCalibration(string assetId, int revision" in bridge
    assert "TriggerCrop(string cropBoundingBoxJson)" in bridge
    assert "TriggerExport(string format, string candidateId)" in bridge


def test_virtual_caliper_only_reformats_label_when_its_state_changes() -> None:
    caliper = _cs_source("QuestVirtualCaliper.cs")
    updater = caliper.split("public void UpdateMeasurement()", 1)[1].split(
        "public void SubmitCalibrationMeasurement()", 1
    )[0]
    assert "lastDisplayState" in updater
    assert "displayChanged" in updater
    assert updater.count("measurementText.text =") == 1


def test_quest_crop_box_and_point_brush_contracts() -> None:
    assert not (ROOT / "pcvr/Assets/Scan2CAD/Quest3DCropBox.cs").exists()
    for path in (
        ROOT / "pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs",
        ROOT / "pcvr/Assets/Scan2CAD/QuestStudioOrchestrator.cs",
        ROOT / "pcvr/Assets/Scenes/Scan2CADQuestPCVR.unity",
    ):
        assert "Quest3DCropBox" not in path.read_text(encoding="utf-8")
        assert "cropBox:" not in path.read_text(encoding="utf-8")

    brush = _cs_source("QuestPointBrush.cs")
    assert "class QuestPointBrush" in brush
    assert "brushRadiusMm" in brush
    assert "ExecuteBrushAction" in brush
    assert "erasedPointsCount" in brush
    assert "ResetErasedPoints" in brush
    assert "nextHapticTime" in brush

    overlay = _cs_source("QuestSourceScanOverlay.cs")
    assert "ErasePointsInSphere" in overlay
    assert "RestoreAllErasedPoints" in overlay
    assert "visibleIndices" in overlay


def test_quest_heatmap_viewer_and_shader_contracts() -> None:
    heatmap = _cs_source("QuestHeatmapViewer.cs")
    assert "class QuestHeatmapViewer" in heatmap
    assert "toleranceMm" in heatmap
    assert "FetchHeatmapRoutine" in heatmap
    assert "QuestHeatmapPly.Parse(plyText, summary.point_count)" in heatmap
    assert "candidate_sha256" in heatmap
    assert 'SetStatus("heatmap_summary"' in heatmap
    assert "Unsigned distance estimate" in _cs_source("QuestUiText.cs")

    viewport = _cs_source("QuestVrModelViewport.cs")
    assert "ApplyHeatmapPoints" in viewport
    assert "ClearHeatmapPoints" in viewport
    assert "MeshTopology.Points" in viewport


def test_quest_heatmap_uses_candidate_bound_unsigned_ply_points() -> None:
    heatmap = _cs_source("QuestHeatmapViewer.cs")
    viewport = _cs_source("QuestVrModelViewport.cs")
    assert "metrology/heatmap.ply" in heatmap
    assert 'GetResponseHeader("X-Heatmap-Summary")' in heatmap
    assert '"/metrology/heatmap?candidate_id="' not in heatmap
    assert "candidate_sha256" in heatmap
    assert "distance_kind" in heatmap
    assert "ApplyHeatmapPoints" in viewport
    assert "MeshTopology.Points" in viewport
    assert 'SetStatus("heatmap_summary"' in heatmap
    assert "Unsigned distance estimate" in _cs_source("QuestUiText.cs")
    assert "ProbeCurrentPoint" in heatmap
    assert 'SetProbe("heatmap_probe")' in heatmap
    assert "Y: inspect nearest scan sample" in _cs_source("QuestUiText.cs")
    assert "TryPickHeatmapSample" in viewport
    assert "OVRInput.GetDown(OVRInput.RawButton.Y, OVRInput.Controller.LTouch)" in _cs_source("QuestCaptureHud.cs")
    assert '"pcvr_ready": True' in (ROOT / "scan2cad_recovery" / "api.py").read_text(encoding="utf-8")


def test_quest_undo_manager_and_feature_lines_contracts() -> None:
    undo = _cs_source("QuestUndoManager.cs")
    assert "class QuestUndoManager" in undo
    assert "maxUndoSteps" in undo
    assert "RecordAction" in undo
    assert "Undo()" in undo
    assert "Redo()" in undo
    assert "ClearHistory" in undo

    lines = _cs_source("QuestFeatureLineOverlay.cs")
    assert "class QuestFeatureLineOverlay" in lines
    assert "featureLineMaterial" in lines
    assert "RenderPolyline" in lines
    assert "SetOverlayVisible" in lines
    assert "ClearLines" in lines


def test_studio_stage_vocabulary_matches_api_desktop_and_pcvr() -> None:
    api = (ROOT / "scan2cad_recovery" / "api.py").read_text(encoding="utf-8")
    desktop = (ROOT / "web" / "app" / "studio-stage-sync.mts").read_text(encoding="utf-8")
    orchestrator = _cs_source("QuestStudioOrchestrator.cs")
    guidance = _cs_source("QuestGuidedWorkflow.cs")
    expected = [("Scan", "scan"), ("Clean", "clean"), ("Cad", "cad"), ("InspectExport", "inspect_export")]

    api_match = re.search(r"valid_stages\s*=\s*\(([^)]*)\)", api)
    desktop_match = re.search(r"const stages\s*=\s*\[([^\]]*)\]\s*as const", desktop)
    enum_match = re.search(r"public enum StudioStage\s*\{([^}]*)\}", orchestrator)
    stage_map_match = re.search(r"StageApiName\(int stage\) => stage switch\s*\{([^}]*)\}", guidance)
    assert api_match is not None
    assert desktop_match is not None
    assert enum_match is not None
    assert stage_map_match is not None

    api_stages = re.findall(r'"([^"\n]+)"', api_match.group(1))
    desktop_stages = re.findall(r'"([^"\n]+)"', desktop_match.group(1))
    pcvr_indices = [
        (name, int(index))
        for name, index in re.findall(r"^\s*(\w+)\s*=\s*(\d+)", enum_match.group(1), re.MULTILINE)
    ]
    pcvr_stages = [
        (int(index), name)
        for index, name in re.findall(r'(\d+)\s*=>\s*"([^"\n]+)"', stage_map_match.group(1))
    ]
    expected_names = [name for _, name in expected]
    assert api_stages == expected_names
    assert desktop_stages == expected_names
    assert pcvr_indices == [(name, index) for index, (name, _) in enumerate(expected)]
    assert pcvr_stages == list(enumerate(expected_names))
    assert "QuestGuidedWorkflow.StageApiName((int)stage)" in orchestrator
    assert "QuestGuidedWorkflow.IsSavedApiStage(snapshot.stage, snapshot.stage_index, snapshot.source)" in orchestrator


def test_pending_stage_write_blocks_overlapping_pcvr_stage_changes() -> None:
    orchestrator = _cs_source("QuestStudioOrchestrator.cs")
    stage_blocked = orchestrator.split("public string? StageBlockedReason", 1)[1].split(
        "public StudioStage CurrentStage", 1
    )[0]
    assert re.search(r"stageWritePending:\s*pendingStageWrites\s*>\s*0", stage_blocked)
    assert "LastBlockedReason = StageBlockedReason(newStage);" in orchestrator


def test_quest_studio_orchestrator_and_stepper_ribbon_contracts() -> None:
    orch = _cs_source("QuestStudioOrchestrator.cs")
    assert "class QuestStudioOrchestrator" in orch
    assert "enum StudioStage" in orch
    assert "Scan = 0" in orch
    assert "Clean = 1" in orch
    assert "Cad = 2" in orch
    assert "InspectExport = 3" in orch
    assert "SetStage(" in orch
    assert "NextStage()" in orch
    assert "PrevStage()" in orch
    assert "ApplyStageSubsystems" in orch
    assert "PostStageToBackend" in orch
    assert "PollStageFromBackend" in orch
    assert "UnityWebRequest.Get(url)" in orch
    assert "notifyBackend: false" in orch

    hud = _cs_source("QuestCaptureHud.cs")
    assert "orchestrator" in hud
    assert "QuestGuidedWorkflow.StageKey(Stage)" in hud
    assert "SetStageScan()" in hud
    assert "SetStageClean()" in hud
    assert "SetStageCad()" in hud
    assert "SetStageInspect()" in hud
    assert "NextStage()" in hud
    assert "PrevStage()" in hud

    wrist = _cs_source("QuestWristMenu.cs")
    assert "orchestrator" in wrist

    builder = BUILDER.read_text(encoding="utf-8")
    assert "host.AddComponent<QuestVrWorkspace>()" in builder
    assert "stepButtons[i] = DynamicAction" in hud
    assert "StageBlockedReason" in hud
    assert '"back", PrevStage' in hud
    assert '"next", NextStage' in hud
    assert "QuestGuidedWorkflow.Next" in orch
    assert "QuestGuidedWorkflow.Previous" in orch
    assert "% 4" not in orch


def test_passthrough_empty_and_black_frames_show_link_setup_advice() -> None:
    bridge = _cs_source("QuestCaptureBridge.cs")
    hud = _cs_source("QuestCaptureHud.cs")

    assert "leftPixels.Length == 0" in bridge
    assert "rightPixels.Length == 0" in bridge
    assert "IsBlackFrame(leftSnapshot)" in bridge
    assert "IsBlackFrame(rightSnapshot)" in bridge
    assert '"PASSTHROUGH_LEFT_FRAME_EMPTY"' in bridge
    assert '"PASSTHROUGH_RIGHT_FRAME_EMPTY"' in bridge
    assert '"PASSTHROUGH_LEFT_FRAME_BLACK"' in bridge
    assert '"PASSTHROUGH_RIGHT_FRAME_BLACK"' in bridge
    assert "exc.Message" in bridge
    assert 'QuestUiText.T("passthrough_help")' in hud
    assert "Passthrough over Link" in _cs_source("QuestUiText.cs")
    assert "Meta Quest Link PC" in _cs_source("QuestUiText.cs")


def test_quest_capture_hud_serialized_fields_are_unique() -> None:
    hud = _cs_source("QuestCaptureHud.cs")
    assert hud.count("private QuestCalibrationSettings calibrationSettings;") == 1
    assert hud.count("private QuestJigCalibrationGuide jigGuide;") == 1


def test_quest_wrist_menu_routes_operations_through_the_guided_hud() -> None:
    wrist = _cs_source("QuestWristMenu.cs")
    assert "using Scan2CAD.PCVR;" in wrist
    assert "hud.RunWristAction()" in wrist
    assert "hud.OpenWorkspace()" in wrist
    assert "QuestUiText.ToggleLanguage" in wrist
    assert "TriggerExportInVr" not in wrist
    assert "SetStudioMode" not in wrist
    assert "AvailableFamilies" not in wrist


def test_scan2cad_adapters_import_pcvr_namespace() -> None:
    for file in (
        "QuestVirtualCaliper.cs",
        "QuestDirectModeler.cs",
        "QuestStudioOrchestrator.cs",
        "QuestWristMenu.cs",
    ):
        assert "using Scan2CAD.PCVR;" in _cs_source(file)
    assert "public void RefreshWorkspace() => RefreshCatalog();" in _cs_source(
        "QuestVrWorkspace.cs"
    )
    assert "System.IO.Compression.CompressionLevel.Fastest" in _cs_source(
        "QuestCaptureBridge.cs"
    )


def test_windows_pcvr_build_targets_distribution_path_and_sets_metadata() -> None:
    build = _cs_source("Editor/QuestPcvrBuild.cs")
    scene_builder = _cs_source("Editor/QuestPcvrSceneBuilder.cs")
    script = (ROOT / "scripts" / "build_pcvr_windows.ps1").read_text(encoding="utf-8")

    assert 'DistributionRelativePath = "dist/pcvr/Scan2CAD_VR.exe"' in build
    assert "PlayerSettings.companyName = CompanyName;" in build
    assert "PlayerSettings.productName = ProductName;" in build
    assert "PlayerSettings.bundleVersion = version;" in build
    assert "SCAN2CAD_PCVR_VERSION" in build
    assert "SCAN2CAD_PCVR_BUILD_ID" in build and "Guid.TryParseExact" in build
    assert "SCAN2CAD_PCVR_BUILD_ID" in script
    assert "Join-Path $distRoot 'pcvr'" in script and "Scan2CAD_VR.exe" in script
    assert "Scan2CAD_VR_Data" in script
    assert "FileVersionInfo" in script
    assert "company_name" in script and "product_name" in script
    assert "unity_project_version = $version" in script
    assert "unity_editor_version = $editorVersion" in script
    assert "Scan2CAD_VR.build-manifest.json" in script
    assert "GetVersionInfo($UnityEditorPath).ProductVersion" in script
    assert 'Join-Path $env:ProgramFiles "Unity\\Editor\\Unity.exe"' in script
    assert 'Join-Path $env:ProgramFiles "Unity$version\\Editor\\Unity.exe"' in script
    assert (
        'Join-Path $env:LOCALAPPDATA "Unity\\Editors\\$version\\Editor\\Unity.exe"'
        in script
    )
    assert "-AllowEditorVersionMismatch" not in script
    assert "ProcessStartInfo" in script and "Process]::Start(" in script
    assert "$process.ExitCode" in script
    assert "GetComponentInChildren<OVRPassthroughLayer>(true)" in build
    assert "overlayType" not in build
    assert "overlayType" not in scene_builder
    assert "EnsureWindowsOpenXR();" in build
    assert "XRPackageMetadataStore.AssignLoader" in build
    assert "OpenXRLoaderType" in build
    assert "using UnityEngine.XR.Management;" in build


def test_tauri_pcvr_launch_clears_unselected_project_environment() -> None:
    source = (ROOT / "src-tauri/src/main.rs").read_text(encoding="utf-8")
    assert "fn configure_pcvr_environment" in source
    environment = source.split("fn configure_pcvr_environment", 1)[1].split("\n}", 1)[0]
    for name in (
        "SCAN2CAD_PCVR_PROJECT",
        "SCAN2CAD_PCVR_ASSET",
        "SCAN2CAD_PCVR_REVISION",
    ):
        assert f'.env_remove("{name}")' in environment


def test_tauri_and_unity_share_project_model_revision_handoff() -> None:
    tauri = (ROOT / "src-tauri/src/main.rs").read_text(encoding="utf-8")
    environment = tauri.split("fn configure_pcvr_environment", 1)[1].split("\n}", 1)[0]
    bootstrap = _cs_source("QuestSessionBootstrap.cs")
    capture_bridge = _cs_source("QuestCaptureBridge.cs")

    assert '.env("SCAN2CAD_SESSION_TOKEN", token)' in environment
    assert 'GetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN")' in bootstrap
    assert '.env("SCAN2CAD_PCVR_SERVER", server)' in environment
    assert 'format!("http://127.0.0.1:{port}")' in tauri
    assert 'GetEnvironmentVariable("SCAN2CAD_PCVR_SERVER")' in capture_bridge
    assert 'nextBackend = uri.GetLeftPart(UriPartial.Authority)' in capture_bridge
    assert 'uri.Scheme != "http"' in capture_bridge
    assert 'uri.Host != "127.0.0.1"' in capture_bridge

    for name in (
        "SCAN2CAD_PCVR_PROJECT",
        "SCAN2CAD_PCVR_ASSET",
        "SCAN2CAD_PCVR_CANDIDATE",
        "SCAN2CAD_PCVR_REVISION",
    ):
        assert f'.env_remove("{name}")' in environment
        assert f'GetEnvironmentVariable("{name}")' in bootstrap
    assert 'PcvrModel::Asset(id) => ("SCAN2CAD_PCVR_ASSET", id)' in environment
    assert 'PcvrModel::Candidate(id) => ("SCAN2CAD_PCVR_CANDIDATE", id)' in environment

    assert 'IsPcvrIdentifier(project, "project-")' in bootstrap
    assert 'IsPcvrIdentifier(asset, "asset-")' in bootstrap
    assert "NumberStyles.None" in bootstrap
    assert "pcvr_environment_removes_unselected_project_handoff" in tauri
    assert "pcvr_environment_sets_the_validated_project_handoff" in tauri


def test_pcvr_session_pairing_never_starts_the_camera_stream() -> None:
    bootstrap = (ROOT / "pcvr/Assets/Scan2CAD/QuestSessionBootstrap.cs").read_text(encoding="utf-8")
    assert "#nullable enable" in bootstrap
    assert "bridge.ConfigureConnection(token)" in bootstrap
    assert "StartRealtime(" not in bootstrap
    capture_bridge = _cs_source("QuestCaptureBridge.cs")
    assert "#nullable enable" in capture_bridge
    assert "public void ConfigureConnection(string? token = null)" in capture_bridge
    assert "public void SelectProject(string project, int revision)" in capture_bridge
    assert "public void SelectCaptureSource(string asset, int revision)" in capture_bridge
