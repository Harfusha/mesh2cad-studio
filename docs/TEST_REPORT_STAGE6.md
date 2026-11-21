# Ověřovací protokol — Recovery Module 0.6.0 / souosé pouzdro [D]

> **Historický stage snapshot z 7. 11. 2026.** Agregované testovací procesy patří k prototypu 0.6.0, ne aktuálnímu release. Aktuální stav: [release evidence](RELEASE_EVIDENCE.md), [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

Datum: 2026-11-07. Linux, Python 3.13.5, native CadQuery/OpenCascade, FastAPI/HTTPX, Chromium s explicitním testovacím HTTP bridge.

## Celý dostupný modul

| Testovací výsledky | Počet |
|---|---:|
| PASS | **107** |
| FAIL | **0** |
| SKIPPED | **0** |
| Odděleně dokončené pytest procesy | **23** |

Všechny jednotlivé testovací soubory doběhly s exit code 0. Machine-readable report a jednotlivé logy jsou v `evidence/testing_stage6_final/SHARD_REPORT.json` a `.log`. **Nebylo prokázáno úspěšné jedno monolitické spuštění celé sady**; historicky v tomto prostředí docházelo k časovým limitům při společných bězích. Výsledky jsou agregací dokončených samostatných testovacích souborů, nikoli vydanou CI pipeline.

## Nová funkce 0.6.0

- `tests/test_sleeve_reconstruction.py`: **13 PASS**, včetně datové evidence dvou cylindrických stěn a koncových ploch, odmítnutí neúplného vrtání, skutečné `REVOLVE` konstrukce, nového API a schématu, orientovaného skenu s explicitně potvrzenou inverzní registrací, souběhu revizí, immutable STEP rebuildu a poškozené hash evidence.
- `tests/test_sleeve_browser_gui.py`: **1 PASS**; skutečné klikací Chromium přes testovací HTTP bridge do Uvicorn serveru, od importu a potvrzené kalibrace/rámce až po návrh pouzdra, schválení CAD, STEP export a druhý parametrický model. Snímek `evidence/sleeve_stage6/gui_sleeve_chromium.png`.
- `tests/test_backup_browser_gui.py` a `tests/test_scan_preview.py`: PASS; po opravě nesprávně předaného `--family` argumentu do staršího náhledového workeru. 3D náhled zůstal nezávislý na nové konstrukční rodině.
- `demo_sleeve_stage6.py`: PASS; skutečný STEP pro poloměry 15 a 6 mm / výšku 16 mm, nový STEP po změně vnějšího poloměru na 15,75 mm; SQLite audit; archivace, verifikace a obnova na jiném workspace s novým otevřením projektu.
- Regrese původního API, kalibrace, registrace, parametrické destičky, Design Around, backup a security/immutable SHA-256: PASS ve sharded kompletní sadě.

## Naměřená geometrie na syntetické fixture

- Vnější poloměr 15 mm, poloměr vrtání 6 mm, výška 16 mm.
- První STEP: jeden platný solid, **9500,176184455142 mm³**.
- Přestavěný STEP s vnějším poloměrem 15,75 mm: jeden platný solid, **10659,423873635833 mm³**.
- Generovaný `model.py` používá reálnou operaci `revolve`, nikoli pouze nesprávně pojmenované vysunutí.
- Obě geometrie byly skutečně znovu importovány do CadQuery/OCCT a porovnány s analytickým objemem.
- Koncový validační stav je **`INSUFFICIENT_DATA`**. Testovací potvrzení provádí skript, ne skutečný operátor. Nejistota reálného měření a observability nejsou prokázány.

## Otevřené brány

| Brána | Stav |
|---|---|
| Samostatný native Windows/Tauri instalátor | NOT_BUILT |
| OpenCode/ConPTY/MCP/llama.cpp offline GPU | NOT_DONE |
| Úplná konstrukční geometrie, hypotézy, Constraints a AI | NOT_DONE |
| Nezávislá visibility/observability a fyzická metrologie | NOT_VERIFIED |
| Minimálně 15 reálných nezávisle změřených skenů | 0/15 |
| Původní velký integrovaný repozitář | NOT_AVAILABLE_IN_THIS_MODULE |

Produkt zůstává `SOURCE_MODE_PROTOTYPE_NOT_RELEASED`. Kumulativní ZIP 0.6.0 obsahuje celý předchozí **Recovery Module 0.5.0**, nikoli nezískaný velký repozitář.
