# Scan2CAD recovery slice — skutečný testovací protokol

> **Historický testovací běh z 6. 11. 2026.** Výsledky platí jen pro uvedené Linux/Python prostředí. Aktuální testy a release stav jsou v [release evidence](RELEASE_EVIDENCE.md) a [jednotném plánu](SCAN2CAD_COMPLETION_PLAN.md).

**Platforma:** Linux x86_64, Python 3.13. **Datum:** 6. listopadu 2026. Kontrakt: původní specifikace v10.0. Důkazy jsou v `evidence/`.

| Testovací oblast | Provedeno | Výsledek |
|---|---|---|
| Celý nový pytest | `PYTHONPATH=. pytest -q` | **28 PASS, 0 FAIL** |
| Skutečný Uvicorn TCP + bearer token + scan→STEP | `tests/test_live_http.py` | PASS |
| FastAPI/TestClient projektové transakce + CAD | `tests/test_api_flow.py` | PASS |
| Skutečný CadQuery/OCCT STEP reimport | `tests/test_api_flow.py` a CLI | 1 solid, validní B-Rep |
| PLY čtyři otvory a odmítnutí chybějící evidence | `tests/test_geometry.py` | PASS |
| OBJ/STL plošně vzorkovaný mesh | `tests/test_mesh_cli.py` | PASS; reprodukovatelný seed |
| PostgreSQL | Nezahrnuto ve specifikaci | NOT_APPLICABLE (SQLite) |
| SQLite WAL, concurrent revision CAS, SHA, symlinky, DNS rebinding | `tests/test_audit_recovery.py` | PASS |
| CLI s povinným explicitním potvrzením | `tests/test_mesh_cli.py` | PASS, reálný STEP |
| Offline HTML/JS GUI click-through | `tests/test_browser_gui.py` | PASS **s explicitním Python HTTP bridge** |
| Browser přímý TCP loopback | Chromium v testovacím sandboxu `ERR_BLOCKED_BY_ADMINISTRATOR` | **NOT_VERIFIED** |
| Tauri Windows nativní instalátor, clean Windows | Není k dispozici starší repozitář, Rust/MSVC | **NOT_RUN** |
| llama.cpp GPU/RTX 5070 Ti, OpenCode/ConPTY/MCP | Bez nainstalovaného cílového stacku | **NOT_RUN** |
| Fyzické přejímací skeny | Nejsou dodané | **0/15** |

### Význam výsledku

Nové jednotkové/integrace testy pracují se **syntetickou deskou** 80×40×5 mm se čtyřmi otvory ø5 mm v rastru 60×20 mm. CLI vytvořilo skutečné `model.step`, `model.stl`, editovatelný `model.cad.json` i `model.py`, které jsou uložené v `evidence/example_build/`. Validace srovnala očekávaný analytický objem, reimportovala STEP a ověřila jeden platný solid. Zároveň **vrátila `INSUFFICIENT_DATA`** kvůli chybějící mapě pozorovatelnosti. Výstup je funkční deterministický prototyp, **nikoli metrologicky certifikovaný CAD**.

Browser test skutečně ovládal DOM v headless Chromium, ale jeho `fetch()` požadavky byly z prostředí Playwright výslovně přesměrovány do skutečného lokálního Uvicorn serveru přes HTTPX, protože přímé Chromium spojení bylo blokované správou hostitelského prostředí. Toto omezení je důležité a **nesmí se vydávat za nativní browser/Windows network test**.

`release_gate.py` v tomto prostředí správně skončil s kódem **2 / NOT_RELEASED**: Windows instalátor, produkční AI/OpenCode a 15 reálných skenů nejsou ověřené.
