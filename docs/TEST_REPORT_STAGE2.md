# Test report — Scan2CAD recovery stage 2, 2026-11-06

> **Historický stage snapshot.** Čísla platí jen pro uvedené Linux/Python běhy, ne pro aktuální checkout ani release. Aktuální stav: [release evidence](RELEASE_EVIDENCE.md), [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

**Platforma:** Linux, Python 3.13.5; FastAPI, SQLite, NumPy/SciPy, CadQuery/OCP, Chromium/Playwright HTTP bridge. Ne Windows. Výsledek je zdrojově otestovaný prototyp, nikoli V1.0.

## Hotové testovací běhy

| Testovací soubor | PASS | FAIL | SKIPPED |
|---|---:|---:|---:|
| `test_api_flow.py` | 8 | 0 | 0 |
| `test_atomic_store.py` | 3 | 0 | 0 |
| `test_audit_recovery.py` | 7 | 0 | 0 |
| `test_browser_gui.py` | 1 | 0 | 0 |
| `test_geometry.py` | 5 | 0 | 0 |
| `test_live_http.py` | 1 | 0 | 0 |
| `test_mesh_cli.py` | 4 | 0 | 0 |
| `test_multi_reference_calibration.py` | 6 | 0 | 0 |
| `test_parametric_rebuild.py` | 5 | 0 | 0 |
| `test_release_gate.py` | 1 | 0 | 0 |
| `test_server_handshake.py` | 1 | 0 | 0 |
| **Celkem — 11 dokončených separátních procesů** | **42** | **0** | **0** |

`evidence/testing/SHARD_REPORT.json` a `evidence/testing/test_*.log` obsahují skutečné výpisy, návratové kódy a časy. **Pokusu o jeden souvislý běh `pytest -q` se nepodařilo získat konečný souhrn** (časový limit / zadrhnutí testovacího prostředí). Proto není záměrně označen jako PASS; 42/42 je agregace samostatně dokončených souborů.

## Skutečné výsledky

- [Syntetický PLY] → API import → fyzické měřítko z 3 zadávaných referencí → změřený CAD IR → uživatelské potvrzení simulované testem → skutečný CadQuery STEP → nezávislý STEP import.
- Rebuild `thickness: 5.0 → 5.5 mm`, později i druhá generace změny `hole_diameter: 5.0 → 4.8 mm`; původní CAD parametry a hash zůstaly zachovány.
- B-Rep a STEP byly validní; model má 1 solid a 4 válcové stěny otvorů. Původní objem 15 607,300918 mm³, po zvýšení tloušťky 17 168,031010 mm³.
- `INSUFFICIENT_DATA` zůstává výsledkem nezávislé observability — žádná falešná metrologická jistota.
- Negativní testy zahrnují chybnou referenci, duplicitní reference, NaN, stale revizi, chybějící unlock/approval, změnu mimo CAD rozsah, porušený hash lineage a nedokončený file publication.
- Chromium click-through prováděl skutečné DOM klikání a uplatnil rebuild i multi-calibration, ale používal explicitní HTTP bridge do reálného Uvicorn serveru kvůli omezení přístupu browser sandboxu na loopback. Není to certifikace Windows/Tauri GUI.

## Otevřená release kritéria

- **Windows 11 x64 clean-machine NSIS/Tauri:** NOT_RUN.
- **Produkční offline AI/OpenCode/ConPTY/MCP a GPU:** NOT_RUN.
- **Fyzické skeny:** 0/15.
- **Obecný CAD IR / Feature Graph / Design Around / full orchestrator:** NOT_COMPLETE.
- **Kalibrace a nezávislá geometrie na reálných datech:** NOT_QUALIFIED.
- **Jeden nepřerušený plný CI běh:** INCONCLUSIVE.

**Release gate:** `NOT_RELEASED`, neexistuje podepsaný ani otestovaný produkční Windows instalátor.
