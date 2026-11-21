# Scan2CAD Studio Recovery 0.5.0 — testovací protokol

> **Historický stage snapshot z 6. 11. 2026.** Linux/Chromium výsledky nedokládají Windows ani fyzickou metrologii. Aktuální stav: [release evidence](RELEASE_EVIDENCE.md), [jednotný plán](SCAN2CAD_COMPLETION_PLAN.md).

Datum: **6. listopadu 2026**. Prostředí: Linux, Python 3.13.5, FastAPI, SQLite WAL, CadQuery/OpenCascade, Chromium s testovacím HTTP bridge. **Nejde o Windows ani o skutečnou metrologii.**

## Závěrečná regrese

| Ukazatel | Hodnota |
|---|---:|
| PASS | **93** |
| FAIL | **0** |
| SKIPPED | **0** |
| Samostatně dokončené testovací procesy | **21** |
| Předchozí modul 0.4.0 | 75 PASS |
| Nové integrační a bezpečnostní testy 0.5.0 | 18 PASS |

Veškeré testovací soubory v `tests/test_*.py` byly vykonány v jednotlivých pytest procesech. Každý měl vlastní návratový kód a omezený čas. **Jeden nepřerušený monolitický CI běh není doložen**; agregovaný výsledek se neprezentuje jako certifikace CI. Zdroj: `evidence/testing_stage5_final/SHARD_REPORT.json` a související `test_*.log`.

### Nové testy

- `test_frame_registration.py`: **13 PASS**. Rigidní transformace otočeného syntetického PLY o +30° Z, potvrzení inverzní matice, nepodvrhnutelná pravotočivost, PLY → geometrický návrh → STEP s objemem 15 607,300918 mm³, ochranný DA rám, přenos hashované lineage, backup/reopen, nepřípustný starý návrh po registraci, manipulace s maticí/hashem/RAW, symlinky a souběh revizí.
- `test_analysis_worker_isolation.py`: **3 PASS**. Umělý timeout 504 bez databázového zápisu, falešný worker výstup 502 bez návrhu, další projekt se dá založit během zablokovaného geometrického subprocessu bez SQLite writer lock.
- `test_frame_browser_gui.py`: **1 PASS**. Skutečný Chromium click-through s HTTP bridge do běžícího Uvicornu; potvrzení orientace, 3D náhled `PART_LOCAL`, zobrazení `REVIEW_REQUIRED`, STEP a `INSUFFICIENT_DATA`.
- `test_workspace_backup.py`: **1 nový PASS** pro obnovení a migraci starší zálohy 0.4.0 bez tabulky `registrations`. Celkem v tomto souboru 13 PASS.
- Stávající testy z verze 0.4.0 zůstaly zelené (75/75). Zahrnují skutečné CadQuery B-Rep/STEP, nezávislý objem, uložené RAW hashe, rozdílové CAS, montážní dráhu a WebGL2.

### Reálný demonstrační artefakt

`demo_frame_registration.py` úspěšně vykonal celý syntetický scénář, uložil `evidence/frame_registration_stage5/` a znovu otevřel obnovený workspace. Konkrétní výsledky:

| Položka | Ověřeno |
|---|---|
| Vstupní cloud | 3 986 **syntetických** bodů, +30° kolem Z, translace (11,−7,3) |
| Rámec | `SCAN_CALIBRATED → PART_LOCAL`, výslovné **testovací** potvrzení, hashovaný artefakt |
| STEP destička | 1 platný solid, **15 607,300918 mm³**, 4 průchozí otvory Ø5 mm |
| STEP ochranný rám | 1 platný solid, **8 168,269035 mm³**, neznámá observability |
| Nezávislá CAD validace | `INSUFFICIENT_DATA` (nikoli VERIFIED) |
| Montážní vůle | `UNKNOWN_DUE_TO_INCOMPLETE_SCAN` |
| SQLite audit | PASS |
| Přenosná záloha | `registered_workspace.s2cbak`, vytvořena, ověřena a obnovena do nového workspace |
| Chrome GUI | Screenshot `gui_registration_chromium.png`, klikací test PASS |

**Výslovné upozornění:** všechna potvrzení v těchto automatických testech jsou simulovaná testovacím harnessu. Nejde o lidské potvrzení skutečného skenovaného dílu. Není dostupná nezávislá observability mapa ani standardizovaný scanner calibration trace.

## Bezpečnostní omezení a neprovedené release brány

- [O] Běh Windows 11, Tauri/Rust/MSVC, samostatný instalátor bez Pythonu, clean-machine smoke: **NOT_RUN**.
- [O] Obecné automatické odvození rámce (ICP/PCA), multi-family rekonstrukce, produkční Three.js/React a OpenCode/MCP/ConPTY/GPU inference: **NOT_IMPLEMENTED/NOT_VERIFIED**.
- [O] Přejímka na **15 reálných skenech = 0/15**; bez fyzických dat nelze přiznat L4/L5 validaci.
- [O] Archiv záloh je nešifrovaný a nepodepsaný; doporučeno používat jen důvěryhodné lokální soubory a server při obnově zastavit.
- [O] Procesní workery mají časové limity, ale **nemají** dokázané RAM/Windows Job Object omezení. Geometrické limity jsou provizorní.
- [O] Původní 703souborový integrovaný repozitář se nedostal do tohoto pracovního prostředí, takže balíček 0.5.0 je nadále **samostatný Recovery Module**, nikoli jeho přímá pokračující verze.

**Výsledný release status:** `SOURCE_MODE_PROTOTYPE_NOT_RELEASED`.
