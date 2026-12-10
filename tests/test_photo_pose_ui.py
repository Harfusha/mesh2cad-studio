from pathlib import Path
import re

from conftest import ROOT
import pytest
pytestmark = pytest.mark.unit


def test_photo_pose_action_is_explained_as_a_review_only_estimate() -> None:
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    javascript = (ROOT / "web" / "app.ts").read_text(encoding="utf-8")
    estimator = (ROOT / "web" / "app" / "photo-pose-estimator.mts").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.ts").read_text(encoding="utf-8")

    assert 'id="photo-camera-pose-estimate"' in html
    assert 'data-i18n="ui.photo-camera-pose-help.the.estimate.uses.saved.points.it.does"' in html
    assert 'id="photo-camera-pose-result"' in html
    assert "estimatePhotoCameraPose" in javascript
    assert "/camera-pose" in estimator
    assert "Výsledek je odhad; neurčuje měřítko ani nemění sken." in messages


def test_audit6_camera_pose_requires_explicit_confirm_and_receipt_in_browser() -> None:
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    javascript = (ROOT / "web" / "app.ts").read_text(encoding="utf-8")
    confirmer = (ROOT / "web" / "app" / "photo-pose-confirmer.mts").read_text(encoding="utf-8")
    projector = (ROOT / "web" / "app" / "photo-region-projector.mts").read_text(encoding="utf-8")
    assert 'id="photo-camera-pose-confirm"' in html
    assert "confirmPhotoCameraPose" in javascript
    assert "/camera-pose/confirm" in confirmer
    assert "pose_review_sha256" in confirmer
    assert "user_confirmed: true" in confirmer
    assert "confirmedPoseWorkflowId:photoAnnotationState.confirmedPoseWorkflowId" in javascript
    assert "confirmed_pose_workflow_id" in projector
    assert "confirmedPoseWorkflowId" in javascript


def test_audit6_camera_pose_rest_and_mcp_expose_same_confirm_contract() -> None:
    api = (ROOT / "scan2cad_recovery" / "routes" / "photos.py").read_text(encoding="utf-8")
    mcp = (ROOT / "scan2cad_recovery" / "mcp_server.py").read_text(encoding="utf-8")
    assert "confirm_reference_photo_camera_pose" in api
    assert re.search(r"pose_review_sha256\s*=\s*body\[[\"']pose_review_sha256[\"']\]", api)
    assert "project_confirm_photo_camera_pose" in mcp
    assert "confirmed_pose_workflow_id=confirmed_pose_workflow_id" in mcp


def test_audit7_photo_pose_approval_restores_after_browser_reload() -> None:
    javascript = (ROOT / "web" / "app.ts").read_text(encoding="utf-8")
    editor = (ROOT / "web" / "app" / "photo-annotation-editor.mts").read_text(encoding="utf-8")
    restorer = (ROOT / "web" / "app" / "photo-pose-restorer.mts").read_text(encoding="utf-8")
    api = (ROOT / "scan2cad_recovery" / "routes" / "photos.py").read_text(encoding="utf-8")
    mcp = (ROOT / "scan2cad_recovery" / "mcp_server.py").read_text(encoding="utf-8")
    assert "createPhotoPoseRestorer" in javascript
    assert "/camera-pose/confirmed?${query}" in restorer
    assert "await deps.restoreConfirmedPhotoPose();" in editor
    assert "get_confirmed_reference_photo_camera_pose" in api
    assert "project_get_confirmed_photo_camera_pose" in mcp


def test_audit10_photo_reload_can_discover_saved_source_and_registration() -> None:
    restorer = (ROOT / "web" / "app" / "photo-pose-restorer.mts").read_text(encoding="utf-8")
    assert "const assetId = approvalAssetId ?? poseAssetId" in restorer
    assert "snapshot.assetId !== assetId" in restorer
    assert "snapshot.registrationWorkflowId !== registrationWorkflowId" in restorer
    assert "!deps.hasAsset(assetId)" in restorer
    assert "!deps.hasRegistration(registrationWorkflowId)" in restorer


def test_audit10_photo_change_clears_previous_image_and_stale_load_guard() -> None:
    editor = (ROOT / "web" / "app" / "photo-annotation-editor.mts").read_text(encoding="utf-8")
    loader = (ROOT / "web" / "app" / "photo-annotation-data-loader.mts").read_text(encoding="utf-8")
    assert "state.image = null;" in editor
    assert "canvas.getContext('2d')?.clearRect(" in editor
    assert "isCurrent: () => deps.state.photoId === photo.photo_id && deps.state.projectId === projectId" in editor
    assert "if (!isCurrent()) return;" in loader


def test_photo_pose_estimate_discards_result_after_source_change() -> None:
    module = (ROOT / "web" / "app" / "photo-pose-estimator.mts").read_text(encoding="utf-8")
    assert "registrationWorkflowId: string | null" in module
    assert "if (!isCurrent()) return;" in module
    assert "deps.isCurrent(snapshot)" in module


def test_audit12_photo_projection_ui_explains_boundary_uncertainty_and_limits() -> None:
    js = (ROOT / "web" / "app" / "photo-results.mts").read_text(encoding="utf-8")
    backend_copy = (ROOT / "web" / "app" / "backend-copy.mts").read_text(encoding="utf-8")
    assert "region['partial_roi_or_image_face_uncertain']" in js
    assert "region['roi_is_convex'] === false" in js
    assert "PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED" in backend_copy
    assert "PHOTO_MASK_RLE_LIMIT_EXCEEDED" in backend_copy
    assert "PHOTO_NEAR_PLANE_CLIPPING_REQUIRED" in backend_copy


def test_audit17_photo_ui_describes_zero_area_or_edge_on_faces_as_unknown() -> None:
    js = (ROOT / "web" / "app" / "photo-results.mts").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.ts").read_text(encoding="utf-8")
    assert "region['degenerate_projected_face_uncertain']" in js
    assert "Bez prokazatelné plochy v obraze" in messages
    assert " (nejisté)." in messages
