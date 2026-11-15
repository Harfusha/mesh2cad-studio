from pathlib import Path

from conftest import ROOT
import pytest
pytestmark = pytest.mark.unit


def test_photo_pose_action_is_explained_as_a_review_only_estimate():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    javascript = (ROOT / "web" / "app.js").read_text(encoding="utf-8")

    assert 'id="photo-camera-pose-estimate"' in html
    assert "Odhad je orientační" in html
    assert 'id="photo-camera-pose-result"' in html
    assert "estimatePhotoCameraPose" in javascript
    assert "/camera-pose" in javascript
    assert "Měřítko ani sken se nezměnily" in javascript
