"""Tests for visual_marking_inspector (Pillar 24)."""
from __future__ import annotations

from pathlib import Path
import json
import pytest
from PIL import Image

from scan2cad_recovery.visual_marking_inspector import (
    parse_markings_from_text,
    inspect_visual_markings,
)

pytestmark = pytest.mark.unit


def test_parse_markings_threads_and_standards():
    text = "Flange bolt DIN 912 M10x1.5 strength 8.8 with Ra 1.6 finish Part S2C-4091"
    specs = parse_markings_from_text(text)
    assert "M10x1.5" in specs["threads"]
    assert "8.8" in specs["strength_classes"]
    assert "DIN 912" in specs["standards"]
    assert 1.6 in specs["surface_roughness_ra"]
    assert "S2C-4091" in specs["part_numbers"]


def test_inspect_visual_markings_uses_pixels_and_requires_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    img = tmp_path / "flange_M12_DIN933_8.8.png"
    Image.new("RGB", (32, 24), "white").save(img)
    captured = {}

    def query(_registry, image, prompt, **kwargs):
        captured["image"] = image
        captured["model_id"] = kwargs["model_id"]
        return {
            "response": json.dumps({
                "threads": ["M6", "M8"],
                "strength_classes": ["8.8"],
                "standards": ["DIN 912"],
                "surface_roughness_ra": [1.6],
                "part_numbers": ["A-123"],
            }),
            "model_id": "qwen3.5-9b-smart-local",
            "model_digest": "d" * 64,
            "error": None,
        }

    monkeypatch.setattr(
        "scan2cad_recovery.visual_marking_inspector.ModelRegistry.query_vision_with_metadata",
        query,
    )
    res = inspect_visual_markings(img)

    assert captured["image"] == img.read_bytes()
    assert captured["model_id"] == "minicpm-v-8b-vision-local"
    assert res["method"] == "local_vision_model"
    assert res["status"] == "REVIEW_REQUIRED"
    assert res["requires_human_confirmation"] is True
    assert res["confidence"] is None
    assert res["markings"]["threads"] == ["M6", "M8"]
    assert res["image_sha256"]


def test_filename_only_fallback_is_an_untrusted_hint(tmp_path: Path, monkeypatch):
    img = tmp_path / "flange_M12_DIN933_8.8.png"
    Image.new("RGB", (32, 24), "white").save(img)
    monkeypatch.setattr(
        "scan2cad_recovery.visual_marking_inspector.ModelRegistry.query_vision_with_metadata",
        lambda *args, **kwargs: {"response": "", "error": "OLLAMA_UNAVAILABLE"},
    )

    result = inspect_visual_markings(img)

    assert result["status"] == "VISION_UNAVAILABLE"
    assert result["method"] == "filename_hint_only"
    assert result["confidence"] == 0.0
    assert "M12" in result["hints"]["threads"]
    assert "threads" not in result


def test_malformed_vision_output_never_becomes_a_marking(tmp_path: Path, monkeypatch):
    img = tmp_path / "M12.png"
    Image.new("RGB", (16, 12), "white").save(img)
    monkeypatch.setattr(
        "scan2cad_recovery.visual_marking_inspector.ModelRegistry.query_vision_with_metadata",
        lambda *args, **kwargs: {"response": "probably M12", "model_id": "qwen3.5", "model_digest": "d"},
    )

    result = inspect_visual_markings(img)

    assert result["status"] == "VISION_OUTPUT_INVALID"
    assert "markings" not in result


def test_inspect_visual_markings_nonexistent():
    with pytest.raises(FileNotFoundError):
        inspect_visual_markings("nonexistent_path_xyz.jpg")
