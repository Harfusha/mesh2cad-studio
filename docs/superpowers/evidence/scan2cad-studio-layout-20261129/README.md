# Studio UI acceptance snapshots

Captured from Chromium during:

```powershell
uv run pytest -m browser tests/test_browser_gui.py::test_chromium_gui_with_same_origin_session -q
```

Snapshots cover the project overview and unified workspace at 1366×768 and 1920×1080 CSS pixels. The workspace keeps the import-to-export sequence in the right inspector beside a central 3D canvas and a collapsible source tree. The test checks horizontal overflow and column order, then continues the browser workflow.

The browser test bridges HTTP calls through its Playwright helper. It verifies UI interaction and local API integration; it does not prove a clean installed build, direct network policy, Quest runtime, camera calibration, or physical metrology.
