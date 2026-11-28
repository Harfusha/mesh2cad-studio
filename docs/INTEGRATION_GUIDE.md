# Převzetí do původního rozsáhlejšího repozitáře

**Nekopírovat tento modul přes původní zdrojový strom.** Obsah staršího kumulativního ZIP zde nebyl dostupný; není ověřena API binární kompatibilita ani DB migrace. Níže jsou pouze konkrétní doporučené integrační kroky, nikoli tvrzení o provedeném merge.

1. Otevřít starší poslední ZIP v novém pracovním prostředí a porovnat SHA-256 proti jeho původnímu manifestu. Původní zadání je zachováno v `archive/specifikace.md` a `MASTER_SPEC_v10_UNCHANGED.md`; historický `plán.md` zde není dostupný.
2. Z doménového `scan2cad_recovery.importers` převzít **deterministické barycentrické area-weighted vzorkování OBJ/STL** a negativní testy. Prověřit, zda starší import již řeší tuto záležitost lépe; neduplikovat analyzéry.
3. Ze `geometry.py` případně převzít **voxelově omezenou XY konektivitu** pro válcové stěny a bezpečné odmítnutí velkých/degenerovaných vstupů. Výměnu algoritmu provést pouze se srovnávacími regresními testy.
4. Z `store.py` převzít princip **BEGIN IMMEDIATE → expected_revision CAS** a read-only audit symlinků, referencí a SHA; migrace na již existujícím SQLite schématu vyžaduje zvláštní databázovou revizi.
5. Z `api.py` převzít kontrolu **literal loopback Host** před Origin, nenačítat hashovanou přílohu podruhé po kontrole (`Response` se stejnými daty), a negativní testy tokenů, symlinků a concurrent CAS.
6. Při spojování GUI použít existující React/Tauri UI starší aplikace; zdejší HTML slouží pouze jako samostatný funkční test, ne jako náhrada Three.js.
7. Přidat `release_gate.py` a zdrojové testy jako samostatný krok CI. Nikdy nezaměnit Linux/browser bridge PASS za Windows release PASS.

## Kontrolní požadavky na merge

- Nezměněné kontrakty `USER_CONFIRMED`, `REVIEW_REQUIRED`, `INSUFFICIENT_DATA`; žádné automatické potvrzování.
- Žádné zrušení revize projektu ani hashování artefaktů.
- Po merge povinně spustit původní celý pytest, CLI CAD smoke, SQLite migration tests, React build, cargo tests a Windows Tauri/NSIS build. **V tomto běhu nebyly spustitelné z chybějícího staršího repozitáře.**
- Reálné skeny 0/15, nikoli automaticky dokončená v1.0.

## Nové komponenty k případnému začlenění (0.2.0)

- `scan2cad_recovery/calibration.py` — §10.4 vážená vícebodová kalibrace, `ReferenceConflict` se seznamem konkrétních referencí, conditional sigma.
- `scan2cad_recovery/contracts.py` — `RebuildPlate`, `DistanceReference`, `MultiCalibrate`.
- `scan2cad_recovery/api.py` — `GET /cad/candidates/{id}`, `POST /cad/candidates/{id}/rebuild`, `POST /calibrate/references`, `GET /calibration/{asset_id}`.
- `scan2cad_recovery/store.py` — aditivní `evidence_json` migrace, atomický hardlink publish a kontrola velikosti souborů.
- `tests/test_parametric_rebuild.py`, `test_multi_reference_calibration.py`, `test_atomic_store.py` — integrační a negativní testy; navíc rozšířený Chromium flow.

Původní rozsáhlý projekt nemáme k dispozici: tyto soubory **nelze** bez srovnání API/DB a opakování jeho celých testů přepsat přes předchozí implementaci.

## Stav samostatného recovery modulu — 16. listopadu 2026

V samostatném checkoutu jsou synteticky ověřeny editace jednoznačně mapovaného parametru `HOLE_PATTERN` a synchronizace výběru CAD/feature/registrovaného bodu skenu. Změna nedokládá port do původního rozsáhlejšího projektu ani kompatibilitu jeho API, UI nebo databáze. Lokální matice prošla: 1 599 ne-browser testů (6 přeskočeno), 85 browser testů (1 přeskočen, včetně CI režimu `SCAN2CAD_REQUIRE_BROWSER_E2E=1`) a 236 dedikovaných GPU testů na RTX 5070 Ti. CI definované kontroly Node, `cargo fmt --check` a `cargo check` také prošly. Preflight ověřil GATE 3 `SOURCE_TESTED`, GATE 4 `SOURCE_VERIFIED` a GATE 5 `LOCAL_GPU_ONLINE`; clean Windows 11, offline receipt a fyzická Ferret/CMM akceptace ověřeny nejsou. Srovnejte aktuální [audit trasovatelnosti](SCAN2CAD_AUDIT_TRACEABILITY.md) před jakýmkoli portem.

## Doplnění Recovery 0.3.0 — Design Around Scan [D]

Nově integrované moduly: `scan2cad_recovery.design_around` (konzervativní geometrie + swept AABB), `design_geometry_worker` (izolované měření), `design_worker` (CadQuery a STEP reimport), `design_api` (FastAPI + SQLite revize + explicitní potvrzení). `Store` přidává tabulku `design_proposals` a schválené cesty `design_proposals/` a `designs/`. `audit` kontroluje i tyto nové hashované reference. Frontend obsahuje sekci 7.

Do většího originálního projektu je nutné tuto větev **portovat jako oddělený doménový modul**, ne nahrazovat jeho API/Feature Graph nebo CAD IR. Oba projekty mají jiné pracovní databázové schéma; bez dostupného původního kompletního repozitáře **není otestováno** jejich sloučení, migrace ani kompatibilita. V originálním projektu požadujte stejné invariants: RAW/scale provenance, approval gate, žádná předstíraná observability, kontrola *celé* lineární dráhy, SHA-256 a samostatné workery.

## Doplněk k 0.4.0

Recovery Module 0.4.0 doplňuje typově oddělené nástroje `scan2cad_recovery.workspace_backup` a `scan2cad_recovery.preview_worker`. Neimportujte úložiště ani identifikátory tohoto recovery modulu do původního v10.0 projektu bez migrace: schema a názvy referenčních souborů se mohou lišit. Záloha `S2C-WORKSPACE/1` je lokální formát tohoto modulu, ne oficiální archiv master specifikace. V nové integraci je třeba vytvořit explicitní schválený migrační kontrakt, kontrolu datových cizích klíčů a Windows bezpečnostní testy.
