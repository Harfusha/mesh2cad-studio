# Scan2CAD PCVR companion — realtime prototype

Unity 6 source for a **Meta Quest 3 + Horizon Link** capture companion. Reuses the existing private Scan2CAD FastAPI server over local `127.0.0.1`, with bearer authentication and a WebSocket for bounded stereopairs and immediate feedback.

See [the full setup, wire contract, safety limits and remaining hardware work](../docs/QUEST_PCVR_REALTIME.md).

## Current status

- `QuestCaptureBridge.cs`: left/right passthrough JPEG frames and sensor pose/intrinsics
- `QuestRealtimeStreamer.cs`: live WS, Next Best View and provisional point overlays
- `QuestSourceScanOverlay.cs`: original scan overlay for manual alignment
- `QuestAlignmentControls.cs`: thumbsticks adjust alignment, A captures a keyframe
- `QuestSessionBootstrap.cs`: local environment settings, no token stored in the scene

**Not a built executable.** The XR camera rig, permissions, input bindings, headset-specific camera support and Unity compile need to be exercised in Unity + Meta Link. Moving-object tracking and reliable automatic fusion are *not* implemented. Auto-capture defaults off; for an untracked rotating object, manually align before each keyframe.
