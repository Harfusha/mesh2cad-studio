"""Show metadata type and empty-shape information lost in v2 checkpoints."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive.checkpoint import _from_json, _json_value
from scan2cad_recovery.adaptive.contracts import sha256_of_array


def main() -> None:
    byte_pixels = np.array([[[1, 2, 3], [4, 5, 6]]], dtype=np.uint8)
    wide_pixels = byte_pixels.astype(np.uint16)
    assert byte_pixels.shape == wide_pixels.shape
    encoded_byte = _json_value(byte_pixels, {})
    encoded_wide = _json_value(wide_pixels, {})
    assert encoded_byte == encoded_wide
    assert _from_json(encoded_byte, {}) == _from_json(encoded_wide, {})
    assert sha256_of_array(byte_pixels) != sha256_of_array(wide_pixels)
    empty_a = np.empty((0, 3), dtype=np.uint8)
    empty_b = np.empty((0, 7), dtype=np.uint8)
    assert _json_value(empty_a, {}) == _json_value(empty_b, {}) == []
    report = {
        "nonempty_arrays": {
            "dtype_a": str(byte_pixels.dtype),
            "dtype_b": str(wide_pixels.dtype),
            "encoded_json_equal": True,
            "content_hashes_differ": True,
        },
        "empty_arrays": {
            "shape_a": empty_a.shape,
            "shape_b": empty_b.shape,
            "encoded_json_equal": True,
        },
        "conclusion": "v2 list metadata alone cannot identify original dtype or empty shape",
    }
    Path(
        "docs/superpowers/evidence/checkpoint-legacy-array-ambiguity-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
