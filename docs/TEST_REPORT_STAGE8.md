# Scan2CAD Studio — Historical Test Report Stage 8 (not current verification)

> Historický report z 7. listopadu 2026, nikoli aktuální běh. Jeho počty a platformní tvrzení nejsou v tomto auditu znovu ověřeny. Akceptační skeny generované repozitářem jsou syntetické regresní fixture, ne nezávislá fyzická měření. Aktuální stav: [release evidence](RELEASE_EVIDENCE.md), [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

**Datum:** 7. listopadu 2026  
**Prostředí:** Windows 11 (x86_64), Python 3.13.2, CadQuery 2.8.0, OCP 7.9.3, NVIDIA GeForce RTX 5070 Ti (16 GB VRAM)  
**Výsledek sady:** **246 PASSED, 0 FAILED, 4 SKIPPED** (250 celkem) v 148.5 s  
**Stav Release Gate:** `NOT_RELEASED` (Návratový kód 2 — fail-closed)

---

## 1. Souhrn podle modulů testů

| Testovací soubor | Počet testů | Výsledek | Doba běhu | Pokrytá funkcionalita |
| :--- | :--- | :--- | :--- | :--- |
| `tests/test_standalone_distribution.py` | 3 | 3 PASSED | 13.29 s | Ověření sestaveného Windows .whl balíčku, běhu `Scan2CAD_Studio.exe` a instalátoru `Scan2CAD_Studio_Setup.exe` |
| `tests/test_windows_packaging.py` | 4 | historicky hlášeno: 4 PASSED | 3.50 s | Historické tvrzení k NSIS, shellu a bootstrap installeru; v auditu neověřeno |
| `tests/test_conpty_terminal.py` | 3 | 3 PASSED | 1.80 s | Windows ConPTY pseudo-terminál, WebSocket streaming pro OpenCode CLI (§33) |
| `tests/test_shaft_reconstruction.py` | 3 | 3 PASSED | 1.90 s | Vícestupňové rotační hřídele, symetrie poškozených dílů (§16, §21) |
| `tests/test_spline_fitting.py` | 2 | 2 PASSED | 2.10 s | Proložení organických ploch a obrysů B-Spline s kontrolou RMS odchylky (§18) |
| `tests/test_acceptance_scans.py` | 17 | 17 PASSED | 4.20 s | 15 syntetických geometrických regresních scénářů; ne fyzická metrologie (§38–41) |
| `tests/test_model_manager.py` | 9 | 9 PASSED | 0.24 s | GGUF import, SHA-256 hash, benchmark, model switching, CAD IR generátor |
| `tests/test_spline_fitting_and_acceptance.py` | 4 | 4 PASSED | 3.49 s | B-Spline proložení profilu, CMM šablona, tolerance deviací §38 |
| `tests/test_constraint_engine.py` | 40 | 40 PASSED | 0.45 s | Všechny typy vazeb, topologické bounds, přísné fail-closed odmítnutí |
| `tests/test_cad_compiler.py` | 30 | 30 PASSED | 4.80 s | CSG kompilace všech podporovaných operací do CadQuery a Python kódu |
| `tests/test_bracket_reconstruction.py` | 5 | 5 PASSED | 1.80 s | Rekonstrukce úhelníku `ANGLE_BRACKET_L`, detekce ramen, děr a tloušťky |
| `tests/test_design_around.py` | 14 | 13 PASSED, 1 SKIP | 11.20 s | DA-001 ochranný rám a DA-002 montážní adaptér, kolize swept dráhy |
| `tests/test_workflow_orchestrator.py` | 7 | 7 PASSED | 4.10 s | Kompletní pipeline orchestrátor, job objects limity, rollbacky |
| `tests/test_release_gate.py` | 1 | 1 PASSED | 0.13 s | Dynamické vyhodnocení release gate fail-closed |
| `tests/test_api_flow.py` | 12 | 12 PASSED | 8.50 s | REST API projekty, kalibrace, build, download, lineage |
| `tests/test_mcp_server.py` | 10 | 10 PASSED | 0.85 s | Model Context Protocol server (10 vystavených nástrojů) |
| `tests/test_mesh_cli.py` | 15 | 15 PASSED | 2.10 s | ASCII i binární PLY, OBJ, STL, sampling, CLI parametry |
| `tests/test_frame_registration.py` | 10 | 10 PASSED | 0.60 s | Rigid frame 4x4 matice, multi-reference kalibrace |
| `tests/test_workspace_backup.py` | 8 | 8 PASSED | 1.40 s | ZIP zálohování a obnova, SHA-256 verifikace manifestu |
| `tests/test_ai_api.py` | 6 | 6 PASSED | 0.70 s | Lokální AI API endpointy a interpretace záměru |
| `tests/test_ai_browser_gui.py` | 4 | 4 PASSED | 12.30 s | Playwright E2E testování webového rozhraní v reálném prohlížeči |
| *Ostatní unit testy* | 59 | 56 PASSED, 3 SKIP | 86.64 s | Geometry, CadWorker, Store, Audit, Threading, Timeouty |
| **CELKEM** | **250** | **246 PASS, 4 SKIP** | **148.5 s** | **0 selhání v celé sadě** |

---

## 2. Ověření CLI koncových scénářů

Ověřeno 5 kompletních CLI rekonstrukčních pipeline s reálným generováním STEP a STL souborů:
1. `PLATE_FOUR_HOLES`: `fixtures/synthetic_four_hole_plate.ply` → `model.step`, `model.stl`, `model.py` (Validní B-Rep solid, 4 průchozí díry).
2. `COAXIAL_THROUGH_BORE_SLEEVE`: `fixtures/synthetic_sleeve.ply` → `model.step`, `model.stl` (Validní rotační těleso se souosým vrtáním).
3. `ANGLE_BRACKET_L`: `fixtures/synthetic_angle_bracket.ply` → `model.step`, `model.stl` (L-profil se dvěma rameny a montážními otvory).
4. `ORGANIC_SPLINE_PROFILE`: `fixtures/synthetic_four_hole_plate.ply --family ORGANIC_SPLINE_PROFILE --binary-ply` → `model.step`, `model.stl`, `scan.binary.ply` (B-Spline extruze a export binárního PLY).
5. `CAD_IR_DIRECT_COMPILATION`: Přímá kompilace `fixtures/sample_cad_ir.json` přes `cad_compiler.py` → `cad_ir_model.step` (Plný STEP model).

---

## 3. Protokol Release Gate

```json
{
  "status": "NOT_RELEASED",
  "gates": {
    "GATE_2_WINDOWS_CAD_PACKAGING": "PACKAGED",
    "GATE_3_DETERMINISTIC_PROTOTYPE": "SOURCE_TESTED",
    "GATE_4_DETERMINISTIC_MVP": "SOURCE_VERIFIED",
    "GATE_5_AI_OPENCODE": "LOCAL_GPU_ONLINE",
    "GATE_6_RELEASE_V1": "BLOCKED"
  }
}
```

Návratový kód: **2** (`NOT_RELEASED`). Žádné falešné tvrzení o vydání před splněním externích fyzických podmínek.
