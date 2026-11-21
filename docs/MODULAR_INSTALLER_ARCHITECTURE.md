# Scan2CAD Modular Two-Tier Installer Architecture

## Overview

Scan2CAD addresses the distribution footprint and startup latency bottlenecks through a decoupled **Two-Tier Architecture**:

```
+-------------------------------------------------------------+
|                 Tier 1: Core Offline Studio                 |
|                   (~180 MB Compressed NSIS)                 |
|                                                             |
|  - Tauri v1/v2 Desktop Frontend (Rust + WebGL2 UI)         |
|  - Python 3.11 Embedded Runtime                             |
|  - CadQuery & OpenCASCADE CPU B-Rep Kernel                 |
|  - FastAPI Localhost REST & WebSocket Service               |
|  - Model-Context Protocol (MCP) Stdio Server                |
|  - Persistent Warm Daemon Worker Pool (<50ms task latency)  |
+-------------------------------------------------------------+
                              |
                              | Optional / On-Demand Install
                              v
+-------------------------------------------------------------+
|               Tier 2: GPU Acceleration Extension           |
|                       (~3.5 GB Dynamic)                     |
|                                                             |
|  - PyTorch CUDA 12/13 Pre-compiled Binaries                 |
|  - GPU Tensor RANSAC & KNN Engines                         |
|  - Atomic Shared VRAM Scheduler with External Ollama        |
|  - Curvature-adaptive PyTorch Downsampling                  |
+-------------------------------------------------------------+
```

## Key Architectural Decisions

1. **Zero Cold-Start Warm Daemon Worker (`scan2cad_recovery/daemon_worker.py`)**:
   - Rather than spawning independent Python processes for every CAD reconstruction or feature extraction, the Tauri desktop connects to a long-running, supervised Python daemon.
   - Dynamic OCC and numpy libraries remain pre-warmed in memory. Task execution latency drops from ~2.5s down to <50ms.

2. **On-Demand GPU Package Acquisition (`model_manager.py`)**:
   - Systems lacking discrete NVIDIA hardware run 100% of pipeline features via optimized CPU fallbacks (numpy KNN, CPU RANSAC, OpenCASCADE B-Rep).
   - Core installer remains compact and installs within 30 seconds.
   - GPU runtime is verified via SHA256 model digests before enabling GPU acceleration gates.
