from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _method_body(source: str, signature: str) -> str:
    start = source.index(signature)
    opening = source.index("{", start)
    depth = 1
    for index in range(opening + 1, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[opening + 1 : index]
    raise AssertionError(f"Unclosed method body: {signature}")


def test_crop_box_frame_update_reuses_line_renderer_buffers():
    source = (ROOT / "pcvr/Assets/Scan2CAD/Quest3DCropBox.cs").read_text()
    update = _method_body(source, "private void UpdateWireframeLines()")
    handles = _method_body(source, "public void UpdateHandlePositions()")
    assert "private readonly Vector3[] cornerPositions = new Vector3[8];" in source
    assert "private readonly Vector3[] wireframePoints = new Vector3[16];" in source
    assert "new Vector3[8]" not in handles
    assert "wireframeRenderer.SetPositions(wireframePoints);" in update
    assert "new Vector3[16]" not in update
