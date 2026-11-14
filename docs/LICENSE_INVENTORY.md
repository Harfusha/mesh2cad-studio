# Scan2CAD Studio — License Inventory (§37.5)

Comprehensive third-party software license inventory and compliance audit per Master Spec v10.0 §37.5.

| Component | Category | Version | License | URL | Permitted Commercial Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Scan2CAD Studio Core** | application | `bundled` | Proprietary / Scan2CAD Team | [scan2cad_recovery](https://github.com/Scan2Cad/Scan2Cad) | YES |
| **CadQuery** | cad_kernel | `2.8.0` | Apache-2.0 | [cadquery](https://github.com/CadQuery/cadquery) | YES |
| **OCP (OpenCASCADE Python)** | cad_kernel | `bundled` | LGPL-2.1-only with OCCT exception | [ocp](https://github.com/CadQuery/OCP) | YES |
| **NumPy** | math_runtime | `2.4.6` | BSD-3-Clause | [numpy](https://numpy.org) | YES |
| **SciPy** | math_runtime | `1.18.1` | BSD-3-Clause | [scipy](https://scipy.org) | YES |
| **Trimesh** | geometry_runtime | `5.1.0` | MIT | [trimesh](https://github.com/mikedh/trimesh) | YES |
| **FastAPI** | api_runtime | `0.162.0` | MIT | [fastapi](https://fastapi.tiangolo.com) | YES |
| **Uvicorn** | api_runtime | `0.52.4` | BSD-3-Clause | [uvicorn](https://uvicorn.org) | YES |
| **Pydantic** | validation_runtime | `2.13.4` | MIT | [pydantic](https://docs.pydantic.dev) | YES |
| **llama.cpp / Ollama** | ai_runtime | `bundled` | MIT / Apache-2.0 | [ollama](https://github.com/ollama/ollama) | YES |
| **Qwen2.5-Coder-7B-Instruct** | model_weights | `bundled` | Apache-2.0 | [qwen2.5-coder](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct) | YES |
| **Tauri** | desktop_shell | `1.8.3` (Cargo.lock; build unverified) | Apache-2.0 / MIT | [tauri](https://tauri.app) | UNVERIFIED |

## Compliance Attestation
- **CadQuery / OpenCASCADE (OCP):** Distributed under Apache 2.0 / LGPL 2.1 with OpenCASCADE Exception. Dynamic linking preserves proprietary application separation.
- **SciPy / NumPy / Uvicorn:** Permissive BSD 3-Clause licenses. Copyright notices included.
- **FastAPI / Pydantic / Trimesh / Pytest:** Permissive MIT licenses.
- **Qwen2.5-Coder:** Apache 2.0 open weights permitted for commercial offline deployment.
- **Offline Isolation:** All packages execute in zero-network air-gapped environments without external licensing telemetry.
