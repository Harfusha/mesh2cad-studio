# Scan2CAD Studio — samostatný obnovovací modul 0.6.0, nikoli kompletní v1.0

Tento **nově vytvořený zdrojový modul** vznikl podle přiložené specifikace v10.0 a implementačního plánu. Poslední dříve vytvořený ZIP s celým projektem nebyl v tomto běhu dostupný. **Nejde proto o kumulativní aktualizaci 703 předchozích souborů** a nesmí se za ni vydávat. Je připraven pro začlenění a další ověření.

## Co skutečně obsahuje

- Offline FastAPI webové rozhraní s řízeným importem, kalibrací, měřeným návrhem čtyřotvorové destičky a odděleným schválením CAD.
- Neměnné RAW soubory, SHA-256, SQLite WAL, paralelní revizní CAS a event log, audit integrity a znovuotevření projektů v GUI.
- PLY ASCII vstup se striktními limity a OBJ/STL plošné triangulační vzorkování (deterministický seed/hash); STL jednotky nikdy nejsou automaticky považovány za mm.
- Přímo z geometrických dat vypočtené rozměry, polohy a poloměry skutečně vzorkovaných stěn čtyř otvorů; při chybějící evidenci `REVIEW_REQUIRED` ani CAD nelze vytvořit.
- Vícebodová kalibrace ze 3–12 nezávislých uživatelsky zadaných referencí s 3σ kontrolou konfliktů a podmíněnou nejistotou (experimentální [D] politika).
- Parametrický CAD rebuild s explicitním odemčením upravovaných hodnot, neměnnými generacemi a `lineage.json`.
- **Omezený Design Around Scan [D]**: kalibrovaná reference, neprůnikový ochranný rám se 4 explicitně potvrzenými montážními body, zakázané AABB, požadovaná vůle a přesný průchod celé lineární montážní dráhy po Z. Izolovaný pracovní proces, skutečný STEP/STL, immutable SQLite artifacty a stav `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`.
- Atomické publish pomocí fsync + hardlink bez přepsání a bounded SHA-256 reads (Windows NTFS neověřeno).
- Samostatný CadQuery subprocess s omezeným prostředím a timeoutem, `model.cad.json`, `model.py`, `model.step`, `model.stl`, `validation.json` a nezávislým STEP round-trip.
- Výsledný validační stav **`INSUFFICIENT_DATA`**, neboť nebyla doložena mapa pozorovatelnosti ani měřicí nejistota. Žádná certifikace přesnosti.

## Spuštění v dostupném Python prostředí

```bash
cd scan2cad_recovery_module
python -m pip install -e '.[test]'
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
# otevřít http://127.0.0.1:8765/studio/
```

Token vypsaný v terminálu vložte do pole webového GUI. Server běží pouze na `127.0.0.1` a neobsahuje externí síťové volání.

```bash
# Při monolitickém běhu v tomto prostředí došlo k timeoutu.
# Složková regrese v samostatných procesech:
PYTHONPATH=. pytest -q tests/test_parametric_rebuild.py
PYTHONPATH=. pytest -q tests/test_multi_reference_calibration.py
PYTHONPATH=. pytest -q tests/test_atomic_store.py
```

## Přesné nedokončené požadavky

Tento modul **není** kompletní v10.0: nenahrazuje původní Feature Graph, pokročilé Hypotheses/Constraints, W5 workflow, W6 AI/OpenCode/MCP, úplný W7 Design Around (dodaná je pouze úzká podmnožina DA-001), Windows/Tauri instalátor, pokročilý mesh sampling a observability ani testy na nejméně 15 fyzických skenech. Reálné Windows sestavení, GPU test a offline distribuce nejsou ověřeny.

Viz `docs/IMPLEMENTATION_STATUS.md`, `docs/PARAMETRIC_REBUILD_MULTI_REFERENCE_CALIBRATION.md` a `docs/TEST_REPORT_STAGE2.md`.

## Ověřené výstupy a release gate

- `evidence/example_build/model.step` — skutečný OpenCascade/CadQuery výstup ze syntetických dat.
- `evidence/gui_offline_chromium.png` — skutečná GUI obrazovka z headless Chromium (pro HTTP požadavky použit testovací bridge).
- `evidence/testing/SHARD_REPORT.json` — 42 PASS ve 11 samostatně dokončených pytest procesech; monolitický běh INCONCLUSIVE.
- `evidence/release_gate.json` — BLOCKED (návratový kód 2), nikoli vydání.
- `contracts/openapi_generated.json` — API schéma vytvořené přímo z běžícího FastAPI zdroje, nikoli úplné v10.0 OpenAPI.

Připojení ke staršímu projektu je popsáno v `docs/INTEGRATION_GUIDE.md`. Bez skutečného předchozího ZIP nelze soubory korektně sloučit ani nahradit.

## Pokračování 0.3.0 — omezené DA-001

Viz `docs/DESIGN_AROUND_STAGE3.md` a `docs/TEST_REPORT_STAGE3.md`. Výsledná kontrola reference nikdy automaticky neříká `VERIFIED_CLEARANCE`; chybí nezávislá observability. Vzniká pouze nekontaktní rám, nikoli univerzální montážní držák. Vydání Windows/Tauri nadále `NOT_DONE`.

## Pokračování 0.4.0 — offline backup/recovery a interaktivní 3D preview [D]

- Nový `scan2cad_recovery.workspace_backup` umí `create`, `verify` a `restore` samostatného lokálního workspace přes SQLite Backup API, s kontrolou SHA-256 vůči databázi, ochranou proti ZIP path traversal, symlinkům, duplikátům, výměně dat a přepsání existující destinace. **Není šifrován ani podepsán**. Obnovovat výhradně při zastaveném serveru.
- Nový autorizovaný `POST /api/v1/workspace/backup` po výslovném upozornění umožňuje stažení backupu z GUI. Žádné online `restore` API neexistuje.
- Nový autentizovaný preview endpoint a izolovaný `preview_worker` poskytují maximálně 5 000 bodů, přesný AABB obal meshe a pravdivé jednotky (`source_units` před kalibrací, mm po ní). Offline WebGL2 viewer má rotaci/přiblížení a software fallback. **Není to metrologie ani mapa pozorovatelnosti**.
- Dva syntetické projekty (parametrická destička a Design Around) byly skutečně zazálohovány a obnoveny s platnými STEP. Testováno v Linuxu.

Podrobnosti v `docs/OFFLINE_BACKUP_AND_3D_PREVIEW_STAGE4.md`, `docs/TEST_REPORT_STAGE4.md`, evidence `evidence/workspace_backup_stage4/`. Přesné Windows/Tauri/OpenCode/AI/15 fyzických skenů podmínky zůstávají **NOT_RELEASED**.

## Aktualizace 0.5.0 — explicitní rigidní registrace skenu

Po importu a potvrzení měřítka lze v offline GUI zadat a potvrdit rigidní transformaci `SCAN_CALIBRATED → PART_LOCAL` pomocí X/Y/Z rotací ve stupních a posunu v mm. Rámec je jednorázově neměnný, hashovaný a svázaný s projektovou revizí. Náhled, měření a Design Around používají stejný registrovaný rámec; CAD stále vyžaduje další výslovné potvrzení. Měření čtyřotvorové destičky nyní běží v samostatném procesním workeru mimo SQLite writer lock.

Zkouška: `python demo_frame_registration.py --output evidence/frame_registration_stage5`. Podrobnosti: `docs/FRAME_REGISTRATION_AND_ANALYSIS_STAGE5.md`, `docs/TEST_REPORT_STAGE5.md`. **Status: SOURCE_MODE_PROTOTYPE_NOT_RELEASED**.


## Aktualizace 0.6.0 — průchozí pouzdro a skutečná REVOLVE CAD rodina [D]

Druhá konstrukční rodina `COAXIAL_THROUGH_BORE_SLEEVE`: geometricky doložené dva souosé válce a obě čela ze skenu v potvrzeném rámci `PART_LOCAL`. Je-li důkazů málo nebo není potvrzené měřítko/registrace, algoritmus návrh odmítne. Po výslovném potvrzení vzniká nativní OpenCascade STEP/STL a editovatelná `REVOLVE` konstrukce v CadQuery Python/CAD IR. Parametrický rebuild zachovává neměnnou historii a původní STEP. Stav nezávislé validace je konzervativně `INSUFFICIENT_DATA`.

GUI nyní umí vybrat destičku nebo pouzdro a zobrazuje vždy skutečnou množinu parametrů dané rodiny. Součástí zdrojového archivu je syntetický PLY, referenční STEP, report, obnovitelná záloha a negativní/klikací testy.

Podrobnosti: `docs/SLEEVE_RECONSTRUCTION_STAGE6.md`, `docs/TEST_REPORT_STAGE6.md`, `evidence/sleeve_stage6/`.

**Celá v1.0 není dokončena.** Původní velký integrovaný 703-souborový repozitář nebyl v tomto pracovním běhu dostupný; tento kumulativní ZIP zahrnuje pouze Recovery Module v0.1–0.6 (plus původní specifikaci a plán) a není přímou náhradou velkého projektu. Windows/Tauri, OpenCode/MCP/GPU, obecná rekonstrukce a 15 fyzických skenů zůstávají otevřené.
