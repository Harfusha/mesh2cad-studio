# Scan2CAD — Příručka pro pokročilé a experty (Expert Guide)

Tento dokument detailně popisuje expertní nástroje Scan2CAD: registraci více pohledů, čištění s ochranou tenkých stěn, parametrické vazby, GPU akceleraci a integraci přes MCP stdio (§S2C-131).

---

## 1. Registrace více pohledů (Multi-scan Intake & Registration)

Pro složité součásti, které nelze nasnímat jedním skenem:
- **Rozsah**: 2 až 8 nezávislých skenů (PLY/STL/OBJ).
- **Overlap Graph & Cycle Consistency**:
  - Pairwise zarovnání využívá rigidní ICP transformace bez změny měřítka.
  - Cyklická konzistence porovnává alternativní cesty v grafu (např. $A \to B \to C$ vs. $A \to C$).
  - Při rozporu překračujícím toleranci je stav označen jako `AMBIGUOUS_ALIGNMENT` / `NEEDS_REVIEW`.
- **Zachování integrity**: Originální zdrojové soubory v `raw/` jsou neměnné (hash-bound SHA-256). Spojený mrak bodů vzniká jako nový odvozený asset až po výslovném potvrzení.

---

## 2. Čištění skenu, odstranění stojanu a symetrie

V sekci **Advanced / Cleaning**:
- **Výběr oblastí**: Click brush, obdélníkový výběr (rectangle), lasso.
- **Ochrana tenkých prvků (Thin Feature Preservation)**:
  - Lokální analýza PCA detekuje tenké stěny, hrany a žebra a chrání je před nechtěným smazáním outlier filtrem.
- **Odstranění stojanu (Fixture Removal)**:
  - Možnost definovat až 32 chráněných zón (`excluded_regions`) s centrem a poloměrem v mm.
- **Zrcadlení a rotační doplnění (Symmetry & Rotational Completion)**:
  - Interaktivní 3D manipulátor (gizmo line/cross) pro nastavení osy souměrnosti.
  - Vždy generuje pouze návrh (`PROPOSAL`), který vyžaduje potvrzení revize a hashe.

---

## 3. Parametrický strom prvků (Feature Graph & CAD IR)

Scan2CAD podporuje editovatelný strom operací:
- `EXTRUDED_RECTANGLE` / `EXTRUDED_PROFILE`: Základní prizmatická tělesa.
- `CYLINDER` / `REVOLVE`: Rotační tělesa a hřídele.
- `HOLE_PATTERN`: Pole otvorů na rovině.
- `POCKET`: Kapsy a vybrání.
- `FILLET` / `CHAMFER`: Přechodová zaoblení a sražení s doloženou kovariancí a reziduem.
- `CUT` / `UNION`: Booleovské operace.

---

## 4. Správa VRAM a GPU Scheduler

- **Hardware**: Automatická detekce CUDA (NVIDIA RTX) a MPS (Apple Silicon), fallback na optimalizovaný CPU kNN/RANSAC.
- **Sdílená rezervace**:
  - Meziprocesní atomická rezervace přes SQLite (`gpu_admission.sqlite3`) zabraňuje přetečení VRAM při souběhu s lokálními LLM (Ollama, llama.cpp).
  - Při nedostatku VRAM headroom přechází geometry pipeline deterministicky na CPU bez selhání úlohy.

---

## 5. Integrace s LLM agenty (Model Context Protocol — MCP)

Scan2CAD obsahuje vestavěný standardizovaný MCP server běžící přes `stdio`:
- **Příkaz**: `scan2cad-server.exe --mcp --data-dir "C:\Path\To\Data"`
- **Klíčové nástroje**:
  - `scan_import`: Import a založení projektu.
  - `scan_to_cad`: End-to-end rekonstrukce s interaktivními otázkami.
  - `multiscan_*`: Návrh, stav a potvrzení multi-scan zarovnání.
  - `cad_validate` / `cad_confirm`: Geometrická verifikace a podpis kandidáta.
- Podrobný přehled schopností je k dispozici v [MCP_CAPABILITY_MATRIX.md](MCP_CAPABILITY_MATRIX.md).
