# Scan2CAD Studio Recovery 0.4.0 — závěrečný testovací protokol

> **Historický stage snapshot z 6. 11. 2026.** Počty platí pro tehdejší Linux/Chromium prostředí, ne pro aktuální release. Aktuální stav: [release evidence](RELEASE_EVIDENCE.md), [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

Datum: **6. listopadu 2026**. Testovací prostředí: Linux, Python 3.13.5, FastAPI, SQLite WAL, CadQuery/OpenCascade, Chromium s výslovným HTTP testovacím bridge. **Výsledek není důkaz funkčnosti nativní aplikace na Windows.**

## Konečná sada

| Ukazatel | Skutečně doložený výsledek |
|---|---:|
| PASS | **75** |
| FAIL | **0** |
| SKIPPED | **0** |
| Samostatně dokončených pytest procesů | **18** |
| Původní sada 0.3.0 | **55 PASS** |
| Nové testy backup/recovery/3D preview a jejich integrace | **20 PASS** |

Testy byly spuštěny v oddělených dokončených procesech (`scripts_run_test_shards.py`), nikoli v jednom nepřerušovaném CI běhu. Každý proces vrací exit code 0 a reportér odlišuje `FAIL`, `TIMEOUT` a úspěch; výsledky jsou evidované v `evidence/testing_stage4_full/SHARD_REPORT.json` a samostatných `test_*.log`. Jeden monolitický běh **není tímto prokázán**.

## Nově ověřeno [D]

- `tests/test_workspace_backup.py` — **12 PASS**: konzistentní SQLite snapshot, přenos CAD/DA lineage, obnova obou projektových typů, SHA-256, podvržené ZIP členy/manifesty, chybějící/pozměněný RAW, symlinky, souběžná publikace stejného archive názvu, odmítnutí obnovy do existujícího adresáře, CLI a zkrácený ZIP.
- `tests/test_workspace_backup_http.py` — **2 PASS**: skutečné autentizační/Origin/consent brány, stahovaný ZIP obnovitelný a znovu otevíraný jako projekt, žádné online restore/import API.
- `tests/test_backup_browser_gui.py` — **1 PASS**: skutečný headless Chromium klikací scénář proti lokálnímu Uvicornu přes explicitní HTTP bridge; import syntetického PLY, načtení 3 000 bodů do 3D náhledu, odmítnutí zálohy bez potvrzení, stažení a `verify` skutečného ZIP souboru. Chromium bridge **není** nativní Windows GUI test.
- `tests/test_scan_preview.py` — **5 PASS**: povinné bearer/Origin, verifikace immutable RAW sha, `source_units` před kalibrací a `mm` po ní, nepovýšení frame na `PART_LOCAL`, rozpočty 100–5 000 bodů, přesné STL vertex AABB a lokální WebGL2 assets bez CDN.
- `demo_workspace_backup.py` — **PASS**: dvě samostatné syntetické projektové větve; skutečné STEP a DA STEP, konzistentní záloha 17 souborů, úspěšné obnovení a audit, znovuotevření obou projektů přes API. Ověřovací důkazy `evidence/workspace_backup_stage4/`.
- HTML/JS: `node --check web/viewer.js` a `node --check web/app.js` PASS; lokální OpenAPI z běžící aplikace, verze `0.4.0`.

## Poznámky a omezení

Archivy `.s2cbak` jsou **nešifrované, nepodepsané**. Autentizace chrání přístup k serverovému stažení, ale ne samotný soubor po uložení. Konzistence s databází je založena na hashovaných immutable souborech a snapshotu; pro bezpečnou administrativní obnovu zastavit server. Jeden STA64 ZIP vstup/člen má limity a program neřeší desítky GB skenů.

WebGL2 viewer je interaktivní **PREVIEW_ONLY**; není produkční Three.js viewer, mapa pozorovatelnosti, registrace rámce ani metrologie. Výstup Design Around zůstává `UNKNOWN_DUE_TO_INCOMPLETE_SCAN` a rekonstrukce `INSUFFICIENT_DATA`.

**Release gate není splněná:** původní celý 703souborový repozitář není dostupný; chybí Windows 11/Tauri instalátor, modelová AI/GPU, OpenCode/MCP/ConPTY, fyzické skeny (0/15), plná multi-family rekonstrukce, nezávislá observability a schválená metrologie. Status `SOURCE_MODE_PROTOTYPE / NOT_RELEASED`.
