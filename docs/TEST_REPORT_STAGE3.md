# Scan2CAD Studio — Recovery Module 0.3.0 / testování DA-001

> **Historický stage snapshot z 6. 11. 2026.** Synthetic Chromium/HTTP bridge a Linux testy nejsou Windows, fyzická ani release acceptance. Aktuální otevřené úkoly: [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

Datum: 6. listopadu 2026. Linux/Python 3.13.5, FastAPI, SQLite, CadQuery/OpenCascade, testovací Chromium s explicitním HTTP bridge. **Nejde o test Windows/Tauri, fyzickou metrologii ani úplnou aplikaci v1.0.**

## Ověřený konstrukční scénář

- Referenční sken: 3 986 bodů **syntetické** čtyřotvorové destičky, kalibrovaný na mm, `PART_LOCAL` potvrzený *pouze testovacím harnessu*.
- Výchozí rozsah reference: **80 × 40 × 5 mm**; vůle **0,30 mm**; rámová stěna **4 mm**, výška **8 mm**; montážní otvory **4 × Ø2 mm**.
- Vnější rozměry rámu **88,6 × 48,6 × 8 mm**, vnitřní **80,6 × 40,6 mm**.
- STEP: **1 validní solid**; analytický i nezávisle načtený objem přibližně **8 168,269035 mm³**.
- Přesné swept AABB každé ze čtyř obálkových příček podél **celé dráhy 25 mm** v ose −Z; uživatelský `ForbiddenVolume` v intervalu Z=14–16 mm vyvolá `POSSIBLE_COLLISION` a blokuje CAD. V počáteční ani finální poloze zakázaná oblast rám neprotíná.
- U přijatého návrhu je výsledek **`UNKNOWN_DUE_TO_INCOMPLETE_SCAN`**, nikoli `VERIFIED_CLEARANCE`; podrobnosti viditelnosti a kontaktních ploch nejsou známy.
- Výstupy: `evidence/design_around_stage3/{guard.step,guard.stl,guard.py,design.cad.json,collision_report.json,design.lineage.json,proposal.json,collision_blocked_proposal.json,audit.json,demo_report.json}`.

## Závěrečné výsledky

**55 PASS, 0 FAIL, 0 SKIPPED** ve 14 samostatně dokončených pytest procesech v Linuxu. `SHARD_REPORT.json` uvádí pro každý soubor návratový kód a jednotlivé počty; nejde o jeden monolitický CI běh. Nová DA-001 větev: **11 PASS** geometrie/API, dále **1 PASS** skutečné TCP/Uvicorn a **1 PASS** Chromium GUI přes testovací bridge.

## Ověřené testy

- `tests/test_design_around.py`: geometrie AABB / celá montážní dráha, možné kolize, smysluplné mount points, izolovaný CAD worker, STEP reimport, hashované artefakty, SQLite audit, stale CAS, falešné reference, symbolické odkazy a souběh dvou CAD approval požadavků.
- `tests/test_design_live_http.py`: skutečný lokální Uvicorn přes TCP, autorizace, import, kalibrace, preview, potvrzovací brána, skutečný CAD worker, kontrola SHA-256 čtyř a více souborů, nezávislý STEP import.
- `tests/test_design_browser_gui.py`: **skutečný Chromium DOM click-through** import → kalibrace → DA návrh → potvrzení → stažení STEP → znovunačtení perzistentního projektu. Chromium používá explicitní bridge na skutečný HTTP server, protože není povolená přímá loopback komunikace browser sandboxu. To neověřuje nativní Windows GUI.
- Původní Stage2: testy importu, multi-reference kalibrace, CAD rebuildu, převodu OBJ/STL, audit/atomic publish, TCP a Chromium znovu spuštěny.

Konečný počítačově ověřitelný výsledek je v `evidence/testing_stage3/SHARD_REPORT.json`, výpisy po souborech v `evidence/testing_stage3/test_*.log`. **Jednotlivé testovací soubory byly spuštěny samostatnými dokončenými pytest procesy**, nikoli jedním nerozbitným CI během. Timeout, chyba nebo neukončený test se počítá jako FAIL, nikoli PASS. Celý monolitický běh není touto metodou prokázaný.

## Otevřené release požadavky

| Oblast | Stav |
|---|---|
| Kompletní v10.0 projekt, původní větší repozitář | NEDOSTUPNÝ / NEINTEGROVANÝ |
| Plný Design Around DA-001 s kontaktními oblastmi a jinými konstrukcemi | NEHOTOVO |
| `VERIFIED_CLEARANCE` s nezávisle ověřeným úplným skenem | NEPROVEDENO |
| Windows 11 Tauri/NSIS a čistá instalace | NOT_RUN |
| GPU inference, AI, OpenCode, ConPTY, MCP | NOT_RUN |
| 15 fyzických skenů s referencí | 0/15 |
| Schválená konstruktérská politika tolerancí a fyzická montáž | NEOVĚŘENO |

**Release status: `SOURCE_MODE_PROTOTYPE` / `NOT_RELEASED`.**
