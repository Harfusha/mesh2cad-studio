"""Multimodal Visual Inspection & OCR Markings Extractor (Pillar 24).

Extracts stamped engineering markings, fastener sizes, DIN/ISO standards,
and surface roughness symbols from reference photo images using local vision
models (Qwen2.5-VL / Qwen3.5) with graceful offline deterministic regex fallback.
"""

from __future__ import annotations

import json
import hashlib
import math
import re
from pathlib import Path
from typing import Any

from .model_manager import ModelRegistry
from .reference_photos import (
    MAX_REFERENCE_PHOTO_BYTES,
    ReferencePhotoError,
    inspect_reference_photo_bytes,
)


# ---------------------------------------------------------------------------
# Regex patterns for engineering text markings
# ---------------------------------------------------------------------------
PATTERNS = {
    "metric_threads": re.compile(
        r"\bM([3-9]|[1-3][0-9])(?:\s*[xX]\s*([0-9]+(?:\.[0-9]+)?))?\b", re.IGNORECASE
    ),
    "strength_classes": re.compile(r"\b(4\.6|5\.8|8\.8|10\.9|12\.9|A2-70|A4-80)\b"),
    "standards": re.compile(
        r"\b(DIN\s*\d+|ISO\s*\d+|EN\s*\d+|ASME\s*[A-Z0-9.]+)\b", re.IGNORECASE
    ),
    "surface_roughness": re.compile(r"\bRa\s*([0-9]+(?:\.[0-9]+)?)\b", re.IGNORECASE),
    "part_numbers": re.compile(r"\b([A-Z0-9]{2,6}[-_][0-9]{3,6})\b"),
}


def parse_markings_from_text(text: str) -> dict[str, Any]:
    """Extract structured engineering specifications from text."""
    threads = []
    for m in PATTERNS["metric_threads"].finditer(text):
        size = m.group(1)
        pitch = m.group(2)
        threads.append(f"M{size}x{pitch}" if pitch else f"M{size}")

    strengths = [m.group(1) for m in PATTERNS["strength_classes"].finditer(text)]
    standards = [m.group(1).upper() for m in PATTERNS["standards"].finditer(text)]
    roughness = [
        float(m.group(1)) for m in PATTERNS["surface_roughness"].finditer(text)
    ]
    part_numbers = [m.group(1) for m in PATTERNS["part_numbers"].finditer(text)]

    return {
        "threads": sorted(list(set(threads))),
        "strength_classes": sorted(list(set(strengths))),
        "standards": sorted(list(set(standards))),
        "surface_roughness_ra": sorted(list(set(roughness))),
        "part_numbers": sorted(list(set(part_numbers))),
    }


def inspect_visual_markings(
    image_path: Path | str | bytes,
    model_id: str = "minicpm-v-8b-vision-local",
    timeout: float = 120.0,
    *,
    image_name: str | None = None,
) -> dict[str, Any]:
    """Inspect engineering photo for stamped markings and manufacturing callouts.

    Args:
        image_path: Photo path or bytes from a hash-verified project record.
        model_id: Vision model ID to query if local vision runtime is online.
        timeout: Query timeout in seconds.

    Returns:
        Dict with detected specifications, confidence, and detection method.
    """
    if isinstance(image_path, bytes):
        raw = image_path
        filename = Path(image_name or "reference.jpg").name
    else:
        img_p = Path(image_path)
        if img_p.is_symlink() or not img_p.is_file():
            raise FileNotFoundError(f"Image not found: {img_p}")
        size = img_p.stat().st_size
        if size > MAX_REFERENCE_PHOTO_BYTES:
            raise ReferencePhotoError("PHOTO_SIZE_LIMIT")
        raw = img_p.read_bytes()
        if len(raw) != size:
            raise ReferencePhotoError("PHOTO_CHANGED_DURING_READ")
        filename = img_p.name
    inspect_reference_photo_bytes(raw, filename)
    image_hash = hashlib.sha256(raw).hexdigest()

    reg = ModelRegistry()
    prompt = (
        "Read only markings visible in the attached image. Never infer a value from the filename or usual standards. "
        "Return JSON with keys threads, strength_classes, standards, surface_roughness_ra, part_numbers; "
        "each value must be an array, and use an empty array when unreadable."
    )
    result = reg.query_vision_with_metadata(
        raw,
        prompt=prompt,
        system="You are an offline image reader. Report visible text only; output one JSON object and no explanation.",
        model_id=model_id,
        timeout=timeout,
    )
    common = {
        "image_file": filename,
        "image_sha256": image_hash,
        "requires_human_confirmation": True,
        "confidence": None,
    }
    if result.get("error"):
        hints = parse_markings_from_text(
            Path(filename).stem.replace("_", " ").replace("-", " ")
        )
        return {
            **common,
            "status": "VISION_UNAVAILABLE",
            "method": "filename_hint_only",
            "confidence": 0.0,
            "error": result["error"],
            "hints": hints,
        }

    try:
        text = result["response"].strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].removesuffix("```").strip()
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("MODEL_OUTPUT_INVALID")
        markings = _validated_markings(parsed)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return {
            **common,
            "status": "VISION_OUTPUT_INVALID",
            "method": "local_vision_model",
        }
    return {
        **common,
        "status": "REVIEW_REQUIRED",
        "method": "local_vision_model",
        "model_id": result.get("requested_model_id", model_id),
        "model_digest": result.get("model_digest"),
        "markings": markings,
    }


def _validated_markings(value: dict[str, Any]) -> dict[str, list[Any]]:
    markings: dict[str, list[Any]] = {}
    for key in (
        "threads",
        "strength_classes",
        "standards",
        "surface_roughness_ra",
        "part_numbers",
    ):
        items = value.get(key, [])
        if not isinstance(items, list):
            raise ValueError("MODEL_OUTPUT_INVALID")
        if key == "surface_roughness_ra":
            if any(
                isinstance(item, bool)
                or not isinstance(item, (int, float))
                or not math.isfinite(float(item))
                or float(item) <= 0
                for item in items
            ):
                raise ValueError("MODEL_OUTPUT_INVALID")
            markings[key] = sorted({round(float(item), 3) for item in items})
            continue
        if any(
            not isinstance(item, str) or not item.strip() or len(item) > 80
            for item in items
        ):
            raise ValueError("MODEL_OUTPUT_INVALID")
        markings[key] = sorted({item.strip() for item in items})
    return markings
