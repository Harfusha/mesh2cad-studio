# Manifest lokálních offline modelů — Mesh2CAD Studio

Tento manifest dokumentuje 100% lokální, self-hosted modely dostupné v runtime bez nutnosti internetového připojení (§0.1, §0.3).

## Cílový hardware a síťová politika

- **Primární GPU:** `NVIDIA GeForce RTX 5070 Ti` (16303 MB VRAM, CUDA 13.0)
- **Síťová politika:** `STRICT_OFFLINE_LOOPBACK_ONLY` (veškeré odchozí spojení mimo loopback 127.0.0.1 je zakázáno)

## Lokálně ověřené modely (Ollama)

| Název modelu | Velikost | Rodina | Schopnosti | SHA-256 Digest |
|---|---|---|---|---|
| `qwen2.5-coder-prep-v3:1.5b` | 0.92 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `c15326cca4f4815f...` |
| `qwen2.5-coder-prep-v3:0.5b` | 0.37 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `ebcaf6d7444bddc8...` |
| `qwen2.5-coder:3b-instruct-q4_K_M` | 1.8 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `f72c60cabf6237b0...` |
| `qwen2.5-coder:7b-instruct-q4_K_M` | 4.36 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `dae161e27b0e90dd...` |
| `qwen2.5-coder-prep-v4:3b` | 1.8 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `5ccdb6d5e7645935...` |
| `qwen3-vl:4b` | 3.11 GB | VISION_MULTIMODAL | IMAGE_UNDERSTANDING, FEATURE_CLASSIFICATION, NBV_ASSIST | `a1b29c246319cdcb...` |
| `qwen2.5-coder:0.5b` | 0.37 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `4ff64a7f502a08b7...` |
| `qwen3.5:9b-q4_K_M` | 6.1 GB | GENERAL_REASONING | DECISION_MAKING, STEP_RANKING | `56671c2ab9385f9c...` |
| `qwen2.5-coder-prep:3b` | 1.8 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `e63c4a65792fb6e8...` |
| `qwen2.5-coder:1.5b` | 0.92 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `d7372fd828518a4d...` |
| `qwen2.5-coder:7b` | 4.36 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `dae161e27b0e90dd...` |
| `minicpm-v:8b` | 5.1 GB | VISION_MULTIMODAL | IMAGE_UNDERSTANDING, FEATURE_CLASSIFICATION, NBV_ASSIST | `c92bfad0120556ed...` |
| `qwen2.5-coder:14b` | 8.37 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `9ec8897f747e246e...` |
| `qwen3.5:9b-nvfp4` | 4.95 GB | GENERAL_REASONING | DECISION_MAKING, STEP_RANKING | `646b3c2dbeba6607...` |
| `qwen2.5-coder:3b` | 1.8 GB | CODE_REASONING | CAD_IR_SYNTHESIS, PARAMETRIC_EXTRACTION, REPAIR_REASONING | `f72c60cabf6237b0...` |

## Nenainstalované / externí modely a jejich poctivý fallback (§4, F-013, F-014)

V souladu se zákazem falešných implementací (§4) systém **nikdy nepředstírá** existenci modelů, které nejsou fyzicky nainstalovány:

| Model | Stav | Důvod | Poctivý fallback |
|---|---|---|---|
| **Neural Kernel Surface Reconstruction** | `UNAVAILABLE` | PyTorch CUDA extension not built/installed locally in environment | DualContouringSurfaceBackend (watertight QEF) + RbfDensitySurfaceBackend (VTK) |
| **AdaPoinTr Neural Point Completion** | `UNAVAILABLE` | Weights/codebase not packaged in offline distribution | Reflectional/rotational symmetry search + geometric iterative closest point completion |
| **LightGBM Gradient Boosted Trees** | `OPTIONAL_FALLBACK` | LightGBM binary wheel optional; tabular predictor uses scipy Ridge/Polynomial fallback | Ridge regression with adaptive regularization and feature standardization in TabularLossPredictor |