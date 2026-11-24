# Scan2Cad — Agent Instructions

## Project overview

`scan2cad-recovery-module` is a Windows-only offline scan-to-parametric-CAD pipeline.
Stack: Python 3.11, FastAPI, CadQuery (OpenCASCADE), trimesh, PyMeshLab, PyTorch (CUDA 13).

```
scan2cad_recovery/   # production source
tests/               # 170+ pytest files
fixtures/            # synthetic test meshes (*.ply, *.stl)
```

## Running tests

Install test dependencies first:

```powershell
uv pip install -e ".[test]"          # unit + integration
uv pip install -e ".[test,gpu]"      # also installs torch+cu130
```

### Testmon — inteligentní cache (výchozí)

`pytest-testmon` je nyní opt-in; výchozí běh spouští všechny vybrané testy bez cache. Po první kompletní sadě testů si
zapamatuje, které zdrojové soubory každý test pokrývá. Při dalším spuštění přeskočí testy,
jejichž zdrojové závislosti se nezměnily.

```powershell
# Běžná vývojová smyčka — selektivní lokální testmon
pytest -m unit --testmon

# Vynucení spuštění všech testů a aktualizace testmon databáze
pytest -m "unit or integration" --testmon-noselect
# nebo vymazání cache: Remove-Item .testmondata* ; pytest -m "unit or integration"

# Explicitní přeskočení testmonu (např. pro CI full-run nebo coverage report)
pytest -m "unit or integration" --no-testmon

# Coverage report (testmon a --cov nelze kombinovat)
pytest -m "unit or integration" --no-testmon --cov --cov-report=html
```

> [!TIP]
> `.testmondata` je lokální soubor — je v `.gitignore`, necommituje se.
> Každý vývojář má vlastní cache odvozenou od svých lokálních změn.

### Marker-based test selection (always use `-m`)

Every test file carries a `pytestmark` module-level variable.
**V lokálním edit loopu používej `-m`; v release CI musí běžet kompletní příslušná sada bez testmon selekce.**

| Marker | What it covers | Typical command |
|---|---|---|
| `unit` | Pure logic, no I/O, no network | `pytest -m unit` |
| `integration` | FastAPI `TestClient`, real HTTP routes | `pytest -m integration` |
| `gpu` | CUDA / GPU code paths (some self-skip without GPU) | `pytest -m gpu` |
| `browser` | Playwright + Chromium end-to-end UI | `pytest -m browser` |
| `e2e` | Full pipeline (upload → reconstruct → download) | `pytest -m e2e` |
| `slow` | Tests taking > a few seconds | `pytest -m "not slow"` to skip |
| `distribution` | Tests that require explicitly built release artifacts | `pytest -m distribution` |

Recommended CI matrix:

```powershell
# Fast feedback (no browser, no slow)
pytest -m "unit or integration" --tb=short

# GPU-only machine
pytest -m gpu

# Full suite (nightly)
pytest -m "not browser and not distribution" --tb=short # browser needs Chromium; distribution needs release artifacts
pytest -m browser                           # separate Playwright job
pytest -m distribution --no-testmon         # after building release artifacts
```

### Coverage

```powershell
pytest -m "unit or integration" --cov --cov-report=html
# report in htmlcov/index.html
# source tracked: scan2cad_recovery/ (see [tool.coverage.run] in pyproject.toml)
```

> [!NOTE]
> `--testmon` a `--cov` nelze kombinovat zároveň — testmon interně používá vlastní coverage
> sběr. Pro explicitní coverage report vypněte testmon: `pytest --no-testmon --cov`.

## Adding new tests

1. **Choose the right file** — one concern per file, name it `test_<thing>.py`.
2. **Add `pytestmark`** at the top of every new test file (after imports):

   ```python
   import pytest
   pytestmark = pytest.mark.unit          # or integration / gpu / browser / e2e / slow
   # multiple markers:
   pytestmark = [pytest.mark.integration, pytest.mark.slow]
   ```

3. **GPU tests** that actually need a physical GPU device:

   ```python
   pytestmark = pytest.mark.gpu

   def test_something():
       if not torch.cuda.is_available():
           pytest.skip("CUDA not available")
       ...
   ```

   Tests that only *touch* GPU code but have a CPU fallback just get `pytest.mark.gpu`
   without an inline skip — they will run on CPU in CI.

4. **Never use an unknown marker** — `--strict-markers` is on; unregistered markers fail
   collection. All valid markers are declared in `[tool.pytest.ini_options]` in
   `pyproject.toml`.

## GPU acceleration status

| Component | Accelerated? | Fallback |
|---|---|---|
| Point-cloud KNN (`gpu_pointcloud.gpu_knn`) | ✅ CUDA tensor ops | CPU (same code path) |
| Mesh deduplication (`mesh_acceleration`) | ✅ CUDA when available | CPU numpy |
| RANSAC plane/cylinder fit (`smart_gpu_engine`) | ✅ GPU tensor RANSAC | CPU numpy |
| Metrology inspector | ✅ GPU distance matrix | CPU |
| CAD reconstruction (CadQuery/OCC) | ❌ CPU-only (OpenCASCADE) | — |
| Spline fitting | ❌ CPU-only (scipy) | — |

GPU is detected at runtime via `scan2cad_recovery.gpu_runtime.cuda_is_usable()`.
All GPU paths fall back to CPU automatically — no code change needed to run without a GPU.

## Code conventions

- Python 3.11+, `from __future__ import annotations` in all source files.
- `uv` is the package manager (`uv pip`, `uv run`); do **not** use bare `pip`.
- Format: `ruff format .` / lint: `ruff check .` (not yet enforced in CI — but preferred).
- No tenant/multi-user logic — single-owner, single-PC installation.

## Do not

- In release CI run the complete applicable suite with `--no-testmon`; install Chromium in browser jobs and report skipped GPU-only tests explicitly.
- Do not add `import pytest` inside a multiline `from X import (…)` block — always
  place it as a standalone top-level import *before* or *after* the import group.
- Do not add markers not listed in `pyproject.toml`; add them there first.
- Do not edit `.local-ai-hub/` files directly — that is Agent OS state.
