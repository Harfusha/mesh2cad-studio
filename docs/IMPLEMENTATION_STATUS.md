# Scan2CAD Studio — Historický snapshot Stage 8 (neaktuální release status)

> **Archivní stavová matice.** Historické řádky nepoužívej jako dnešní implementační status. Master spec určuje požadavky; aktuální pořadí práce je v [jednotném plánu dokončení](SCAN2CAD_COMPLETION_PLAN.md) a důkazy v [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md).

> Tento dokument zachovává historické tvrzení z 7. listopadu 2026. Audit 12. listopadu 2026 zjistil, že fyzická akceptační data i CMM hodnoty vytváří syntetický generátor; tato tvrzení proto nejsou nezávislým fyzickým důkazem.

**Datum:** 7. listopadu 2026  
**Požadavkový zdroj:** `docs/MASTER_SPEC_v10_UNCHANGED.md` (v10.0). Odkaz na W1–W8 níže je historický plán, ne aktuální backlog.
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
| **§37 Windows distribuce** | Tauri 1.x shell, sidecar a čistá instalace | **PACKAGED_UNVERIFIED** | Aktuální preflight `reports/audit2_release_gate_current.json` váže přítomný instalátor na SHA-256 `15541997a800e6ac8fef8d0557aa56689336cd2c896b8343ca48d5f53300b90c`. Zdroj implementuje token, port 0, loopback handshake a health check; aktuální Windows receipt má `status: FAIL`, bez clean-VM attestation a bez potvrzeného shutdown. |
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

## 3. Aktuální výsledky testů a verifikace — 2026-11-16

- **Python:** poslední plný běh `pytest -m "not browser" --no-testmon`: 1 607 passed, 6 skipped; `pytest -m browser --no-testmon` po konečné JS změně: 85 passed, 1 skipped. Dřívější samostatná GPU sada: 236 passed; po rekonstrukčních změnách GPU sadu znovu nespustil. Přesné rozsahy a pořadí běhů: [baseline 2026-11-16](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md).
- **Frontend a Rust:** všechny `web/*.js` prošly `node --check`; `cargo fmt --check` a `cargo check` prošly. Čistá Tauri/NSIS instalace ani nativní desktopový test tím ověřeny nebyly.
- **Fyzická akceptace:** 15 syntetických scénářů PASS; nezávislé reálné skeny a CMM data **0/15**.
- **Aktuální Release Gate:** **`NOT_RELEASED`** (návratový kód 1); zdroj `reports/audit2_release_gate_current.json`.
  - `GATE_2_WINDOWS_CAD_PACKAGING`: `PACKAGED_UNVERIFIED` — clean Windows 11 receipt chybí, současný receipt hlásí FAIL.
  - `GATE_3_DETERMINISTIC_PROTOTYPE`: `SOURCE_TESTED`.
  - `GATE_4_DETERMINISTIC_MVP`: `SOURCE_VERIFIED`.
  - `GATE_5_AI_OPENCODE`: `LOCAL_GPU_ONLINE` — jednorázová inference a RTX 5070 Ti ověřeny.
  - `GATE_6_RELEASE_V1`: `BLOCKED` — chybí clean-VM/offline shutdown receipts a nezávislá fyzická evidence.

Čísla 15/15 CMM, `RELEASED`, 252 testů a runtime CLI exporty výše v původním snapshotu pocházela z neověřených historických tvrzení; nejsou aktuálním výsledkem.
