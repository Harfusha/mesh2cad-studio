from pathlib import Path
import re

from conftest import ROOT
import pytest
pytestmark = pytest.mark.unit


def test_photo_pose_action_is_explained_as_a_review_only_estimate():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.js").read_text(encoding="utf-8")

    assert 'id="photo-camera-pose-estimate"' in html
    assert 'data-i18n="ui.photo-camera-pose-help.the.estimate.uses.saved.points.it.does"' in html
    assert 'id="photo-camera-pose-result"' in html
    assert "estimatePhotoCameraPose" in javascript
    assert "/camera-pose" in javascript
    assert "Výsledek je odhad; neurčuje měřítko ani nemění sken." in messages


def test_audit6_camera_pose_requires_explicit_confirm_and_receipt_in_browser():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="photo-camera-pose-confirm"' in html
    assert "confirmPhotoCameraPose" in javascript
    assert "/camera-pose/confirm" in javascript
    assert "pose_review_sha256" in javascript
    assert "confirmed_pose_workflow_id" in javascript
    assert "confirmedPoseWorkflowId" in javascript


def test_audit6_camera_pose_rest_and_mcp_expose_same_confirm_contract():
    api = (ROOT / "scan2cad_recovery" / "routes" / "photos.py").read_text(encoding="utf-8")
    mcp = (ROOT / "scan2cad_recovery" / "mcp_server.py").read_text(encoding="utf-8")
    assert "confirm_reference_photo_camera_pose" in api
    assert re.search(r"pose_review_sha256\s*=\s*body\[[\"']pose_review_sha256[\"']\]", api)
    assert "project_confirm_photo_camera_pose" in mcp
    assert "confirmed_pose_workflow_id=confirmed_pose_workflow_id" in mcp


def test_audit7_photo_pose_approval_restores_after_browser_reload():
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    api = (ROOT / "scan2cad_recovery" / "routes" / "photos.py").read_text(encoding="utf-8")
    mcp = (ROOT / "scan2cad_recovery" / "mcp_server.py").read_text(encoding="utf-8")
    assert "async function restoreConfirmedPhotoPose()" in javascript
    assert "/camera-pose/confirmed?" in javascript
    assert "await restoreConfirmedPhotoPose();" in javascript
    assert "get_confirmed_reference_photo_camera_pose" in api
    assert "project_get_confirmed_photo_camera_pose" in mcp


def test_audit10_photo_reload_can_discover_saved_source_and_registration():
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "const approvedAssetId=approval.asset_id||approval.pose.asset_id" in javascript
    assert "const approvedRegistrationId=approval.registration_workflow_id||null" in javascript
    assert "if(assetId&&approvedAssetId!==assetId)return;" in javascript
    assert "if(registrationWorkflowId&&approvedRegistrationId!==registrationWorkflowId)return;" in javascript
    assert "assetMenu.value=approvedAssetId" in javascript
    assert "registrationMenu.value=approvedRegistrationId" in javascript


def test_audit10_photo_change_clears_previous_image_and_stale_load_guard():
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "photoAnnotationState.image=null;photoAnnotationState.points=[]" in javascript
    assert "canvas.getContext('2d')?.clearRect(" in javascript
    assert "photoAnnotationState.photoId!==photo.photo_id||photoAnnotationState.projectId!==projectId" in javascript


def test_photo_pose_estimate_discards_result_after_source_change():
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    estimate = javascript.split("async function estimatePhotoCameraPose(){", 1)[1].split(
        "async function savePhotoAnnotation()", 1
    )[0]
    assert "registrationWorkflowId=$('photo-camera-pose-registration')?.value||null" in estimate
    assert "registration_workflow_id:registrationWorkflowId" in estimate
    assert "$('photo-correspondence-asset').value!==assetId" in estimate
    assert "($('photo-camera-pose-registration')?.value||null)!==registrationWorkflowId" in estimate


def test_audit12_photo_projection_ui_explains_boundary_uncertainty_and_limits():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    backend_copy = (ROOT / "web" / "app" / "backend-copy.mjs").read_text(encoding="utf-8")
    assert "region.partial_roi_or_image_face_uncertain" in js
    assert "region.roi_is_convex===false" in js
    assert "PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED" in backend_copy
    assert "PHOTO_MASK_RLE_LIMIT_EXCEEDED" in backend_copy
    assert "PHOTO_NEAR_PLANE_CLIPPING_REQUIRED" in backend_copy


def test_audit17_photo_ui_describes_zero_area_or_edge_on_faces_as_unknown():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    messages = (ROOT / "web" / "app" / "locales" / "messages.js").read_text(encoding="utf-8")
    assert "region.degenerate_projected_face_uncertain" in js
    assert "Bez prokazatelné plochy v obraze" in messages
    assert " (nejisté)." in messages
