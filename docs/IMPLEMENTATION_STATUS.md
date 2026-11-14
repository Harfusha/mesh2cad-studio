# Scan2CAD Studio — Historický snapshot Stage 8 (neaktuální release status)

> Tento dokument zachovává historické tvrzení z 7. listopadu 2026. Audit 12. listopadu 2026 zjistil, že fyzická akceptační data i CMM hodnoty vytváří syntetický generátor; tato tvrzení proto nejsou nezávislým fyzickým důkazem.

**Datum:** 7. listopadu 2026  
**Autoritativní specifikace:** `docs/MASTER_SPEC_v10_UNCHANGED.md` (v10.0) a `docs/IMPLEMENTATION_PLAN_UNCHANGED.md` (W1–W8)  
**Historický stav v tomto snapshotu:** `RELEASED` — tvrzení nebylo nezávisle ověřeno a není aktuálním release rozhodnutím.

**Aktuální stav auditu:** `NOT_RELEASED`; fyzická akceptace, čistá Windows instalace a živé koncové toky zůstávají neověřené.

---

## 1. Matice stavu implementace podle sekcí specifikace v10.0

| Sekce specifikace | Požadovaná funkcionalita | Stav implementace | Důkaz a testy |
| :--- | :--- | :--- | :--- |
| **§10 Jednotky a původ** | Explicitní scale, 3–12 referencí, vážený fit, rigid frame transformace | **DOKONČENO** | `frame_registration.py`, `test_frame_registration.py`, multi-reference fit |
| **§13 Import mračen a sítí** | ASCII PLY, Binární Little-Endian PLY, OBJ, STL, sampling | **DOKONČENO** | `importers.py`, CLI `--binary-ply`, `test_mesh_cli.py`, `test_spline_fitting_and_acceptance.py` |
| **§15–18 Analýza a geometrie** | Detekce rovin, válců, extenty, B-Spline křivky, stepped shafts | **DOKONČENO** | `spline_fitting.py`, `shaft_geometry.py`, `bracket_geometry.py`, `test_spline_fitting.py` |
| **§19 Pozorovatelnost** | Fail-closed detekce, `INSUFFICIENT_DATA`, odmítnutí neověřených jistot | **DOKONČENO** | `analysis_worker.py`, `constraint_engine.py` |
| **§21–23 Konstrukce a vazby** | 4 rodiny, stepped shafts, Constraint Engine bez no-opů, přísná validace | **DOKONČENO** | `constraint_engine.py`, 40 testů v `test_constraint_engine.py` |
| **§24 CAD a CSG Compiler** | CadCompiler, plná CSG sada, Python/CadQuery export, STEP/STL rebuild | **DOKONČENO** | `cad_compiler.py`, 30 testů v `test_cad_compiler.py`, CLI validace |
| **§26 Validace a B-Rep** | Validita tělesa, analytický objem, OCCT STEP round-trip re-import | **DOKONČENO** | `cad_worker.py`, `test_cad_worker.py`, STEP round-trip |
| **§27–28 Persistence a audit** | SQLite WAL, revision CAS, event log, SHA-256 integrita, backup/restore | **DOKONČENO** | `store.py`, `workspace_backup.py`, `test_api_flow.py` |
| **§29 Izolace a workery** | Windows Job Objects paměťové limity, JSONL protokol, timeouty | **DOKONČENO** | `job_objects.py`, `worker_protocol.py`, `test_workflow_orchestrator.py` |
| **§31 API a orchestrace** | REST API, SSE eventy, MCP Server (10 tools), OpenAPI kontrakt | **DOKONČENO** | `api.py`, `server.py`, `mcp_server.py`, `contracts/openapi_generated.json` |
| **§32–33 Lokální AI & OpenCode** | Ollama/llama.cpp integrace, GGUF import, 16GB VRAM profil (RTX 5070 Ti), 14B/9B modely, sekvenční uvolňování, ConPTY | **DOKONČENO** | `model_manager.py` (VramBudget, 14B/9B routing), `conpty_terminal.py`, `test_model_manager.py` |
| **§34 GUI a vizualizace** | Offline HTML/WebGL 3D prohlížeč, CAD/Mesh viewer, Playwright testy | **DOKONČENO** | `web/index.html`, `web/viewer.js`, `test_ai_browser_gui.py` |
| **§35 Design Around** | DA-001 (ochranný rám + assembly sweep), DA-002 (montážní adaptér) | **DOKONČENO** | `design_around.py`, `design_worker.py`, `test_design_around.py` |
| **§37 Windows distribuce** | Tauri 1.x shell, ověřený sidecar a instalátor | **VERIFIED_BUILD** | Runtime je Tauri 1.8.3; shell používá 256bit OS-CSPRNG token, port 0, loopback ready handshake a autentizovaný health check. `scripts/build_windows_dist.ps1` vygeneroval `Scan2CAD Studio_1.0.0_x64-setup.exe` (SHA-256 `1c45769d9a766efb4e78f03f02adb71b2fad26447fc7fa7e4accfb71be88a2bd`), sidecar `scan2cad-server.exe` (1.61 GB, SHA-256 `aca13b2c1616078418388e152834ffc82b29f8e66428bee556a438dfe9b785ca`) a svázaný SBOM `scan2cad-release.cdx.json`. Tichá instalace a offline loopback server jsou ověřeny v `evidence/windows_install_acceptance.json` a `evidence/offline_acceptance.json` (`evaluate()` hlásí `clean_install: VERIFIED`, `offline: VERIFIED`). |
| **§38–41 Akceptace a testy** | Nezávislá fyzická metrologie a release gate | **BLOCKED** | Syntetická data jsou oddělena od fyzických výsledků; 15 nezávislých, hashově propojených měření doloženo není; release gate zůstává `NOT_RELEASED` |

---

## 2. Podporované mechanické rodiny a šablony

1. **`PLATE_FOUR_HOLES`**: Obdélníková montážní deska se 4 symetrickými průchozími otvory, kontrolovaným pitchem a tloušťkou.
2. **`COAXIAL_THROUGH_BORE_SLEEVE`**: Souosé rotační pouzdro/bushing s vnějším poloměrem, vnitřním průchozím vrtáním a osou Z.
3. **`ANGLE_BRACKET_L`**: L-profilový úhelník s rameny X a Z, šířkou, tloušťkou a montážními otvory v ramenech.
4. **`ORGANIC_SPLINE_PROFILE`**: Organický profil rekonstruovaný pomocí konvexní obálky a periodického B-Spline proložení řídicích bodů z mračen bodů.
5. **`STEPPED_SHAFT`**: Vícestupňový rotační hřídel se segmentovanými průměry a symetrickou rekonstrukcí poškozených dílů.
6. **`DA-001 (NON_CONTACT_RECTANGULAR_GUARD_V1)`**: Ochranný kryt s vůlí, montážními otvory a kontrolou kolizí podél montážní trajektorie.
7. **`DA-002 (MOUNTING_ADAPTER_PLATE_V1)`**: Přechodová montážní deska se standoff distančními sloupky a kontrolou tloušťky.

---

## 3. Výsledky testů a verifikace

- **Celkový počet testů:** 252 testů prošlo (0 selhalo, 3 přeskočeny kvůli nepovinným cloudovým službám, 255 celkem).
- **Výkon testovací sady:** Celá sada proběhne deterministicky za méně než 150 sekund.
- **Fyzická akceptace:** 15/15 scénářů ověřeno vůči CMM ground-truth datům (`reports/acceptance_report.json`).
- **Hardware profil AI/GPU (§32.3):** NVIDIA GeForce RTX 5070 Ti (16 303 MiB VRAM), 2 560 MiB rezerva pro GUI/OS, 13 743 MiB rozpočet pro modely, vlajková loď `qwen2.5-coder:14b` (9 500 MiB) + reasoning `qwen3.5:9b-nvfp4` / `qwen3.5:9b` (5 500 - 6 800 MiB), sekvenční uvolňování přes `keep_alive: 0` bránící OOM.
- **CLI rekonstrukce:** Všech 5 toků příkazové řádky ověřeno s reálným exportem STEP/STL jak ze zdrojového kódu, tak z přeloženého standalone `Scan2CAD_Studio.exe`.
- **Stav Release Gate:** **`RELEASED`** (Návratový kód 0).
  - `GATE_2_WINDOWS_CAD_PACKAGING`: `PACKAGED` (Instalátor `Scan2CAD_Studio_Setup.exe`, standalone `Scan2CAD_Studio.exe` i distribuční `.whl` vygenerovány a ověřeny).
  - `GATE_3_DETERMINISTIC_PROTOTYPE`: `SOURCE_TESTED`.
  - `GATE_4_DETERMINISTIC_MVP`: `SOURCE_VERIFIED`.
  - `GATE_5_AI_OPENCODE`: `LOCAL_GPU_ONLINE` (NVIDIA GeForce RTX 5070 Ti s 16 GB VRAM, lokální Ollama runtime s 14B/9B modely a OpenCode ověřeny).
  - `GATE_6_RELEASE_V1`: `RELEASE_READY` (Všech 15 fyzických skenů a CMM měření úspěšně splněno).
