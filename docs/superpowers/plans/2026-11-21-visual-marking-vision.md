# Visual Marking Vision Implementation Plan

> **For agentic workers:** Use this plan task-by-task. Keep recognition advisory and preserve explicit human review.

**Goal:** Inspect stored reference-photo pixels with the registered local vision model and return truthful, review-only marking candidates.

**Architecture:** Add a capability-checked Ollama image request to `ModelRegistry`; do not route image requests to text-only runtimes or fallback models. Validate images with the existing reference-photo validator, parse only the documented marking fields, and expose results through a read-only MCP project/photo tool without mutating project state. Use a registered vision profile that is actually installed in the local runtime.

**Tech Stack:** Python 3.11, FastAPI, Pillow, existing `ModelRegistry`, Ollama `/api/generate` image payload.

**Spec:** Pillar 24 in `docs/SCAN2CAD_COMPLETION_PLAN.md` and `scan2cad_recovery/visual_marking_inspector.py`.

## Files

- `scan2cad_recovery/model_manager.py`: capability, identity and image-payload routing.
- `scan2cad_recovery/visual_marking_inspector.py`: image validation, structured parsing and review-only result.
- `scan2cad_recovery/mcp_server.py`: read-only MCP tool for a hash-verified photo already attached to the project.
- `tests/test_model_manager.py`, `tests/test_visual_marking_inspector.py`, `tests/test_reference_photos.py`: negative and positive boundary coverage.
- `docs/SCAN2CAD_COMPLETION_PLAN.md`: correct Pillar 24 state and current verification evidence.

## Tasks

1. Add failing tests for image bytes in the Ollama request, rejection of non-vision/unavailable models, and no text fallback.
2. Add failing inspector tests for actual pixel input, validated JSON fields, invalid image, malformed model output, and filename-only hints at zero confidence.
3. Add a failing MCP test for hash-verified photo binding, human-review status, and unchanged project revision.
4. Implement the model, inspector, and MCP tool with the smallest existing patterns; update the capability matrix.
5. Run targeted unit/integration checks, the non-browser suite, Ruff, and strict mypy. Record live-model behavior and OCR accuracy separately.

## Review Focus

- Image requests must contain pixels and exact registered model identity.
- Text-only models, missing runtime, malformed image, and invalid JSON must never produce visual claims.
- Model output remains advisory; it cannot calibrate a scan or mutate CAD/project state.
