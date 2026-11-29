# Scan2CAD Studio 0.6.0 — souosé pouzdro, skutečný REVOLVE a parametrický rebuild [D]

Datum: 2026-11-07. Stav modulu: `SOURCE_MODE_PROTOTYPE_NOT_RELEASED`.

## Vztah ke specifikaci v10.0

- **[S]** Specifikace kapitoly 1, 10, 16–19 a 23–26: bodový sken nemá automaticky topologii CAD. Přímo měřené stěny, čela a měřítko se oddělují od konstrukční hypotézy; z neznámých dat se nevymýšlí průchozí otvor. `SCAN_CALIBRATED → PART_LOCAL` musí být potvrzen, PCA jej nepotvrzuje.
- **[D]** Tato etapa rozšiřuje malý „Recovery Module“ 0.5.0 o druhou podporovanou konstrukční rodinu, nikoli celý původní velký repozitář. Zvlášť byla přidána rodina `COAXIAL_THROUGH_BORE_SLEEVE` (souosé válcové pouzdro bez osazení) s omezeným fitováním a explicitní revizí.
- **[O]** Obecné příruby, stupňovité hřídele, nekompletní vrtání, nízké úhlové pokrytí, několik souosých pouzder, data s výraznými outliery a metrologický spatial bootstrap nejsou v Recovery Module 0.6.0 autonomně rekonstruovány.

## Geometrická metoda

`scan2cad_recovery/sleeve_geometry.py` čte pouze explicitně kalibrovaný a uživatelem potvrzený `PART_LOCAL` bodový sken. Běží ve stejném izolovaném procesu jako dosavadní analýza destičky, s 35sekundovým timeoutem a omezenými počty bodů. Bez rozdílných vnitřních a vnějších válcových stěn návrh odmítne.

- Prostorově omezené vzorky ve střední části Z se rozdělují na dva souosé poloměry deterministickou 1D k-means bez náhodného seedu.
- Nezávislým kruhovým fitováním každé skupiny se kontroluje RMS, P95, úhlové pokrytí, osové pokrytí, společný střed i blízkost osy ke zvolenému datum.
- Musí být skutečně pozorované **obě prstencové koncové plochy** v oblasti materiálu; samotná topologická mezera mesh/PLY nikdy neprokazuje vrtání.
- Explicitně vyžaduje spodní datum Z=0 a XY osu ve středu. Na libovolně otočený sken musíte nejprve potvrdit vlastní rigidní transformaci (API tuto transformaci nikdy nehádá).
- Vrací `REVIEW_REQUIRED`, `parameter_origin=MEASURED`, `uncertainty=UNKNOWN`, varování k nedoložené úplné viditelnosti a číselné kontroly evidence. Přítomnost válcových stěn sama o sobě nezaručuje metrologickou přesnost ani výrobní záměr.

Numerické limity z geometrické implementace jsou experimentální [D], nejsou schválené toleranční profily. Při nereálných, nekompletních nebo nekonzistentních datech se vrací HTTP 422 / konzervativní odmítnutí, nikoli vymyšlené rozměry.

## API a persistentní kontrakt

- `POST /api/v1/projects/{pid}/analyze`: volitelná `family`: `PLATE_FOUR_HOLES` (dosavadní default) nebo `COAXIAL_THROUGH_BORE_SLEEVE`. Pro pouzdro se vyžaduje dříve potvrzený `PART_LOCAL`; bez něj HTTP 409.
- `POST /api/v1/projects/{pid}/cad/build/sleeve`: `expected_revision`, `asset_id`, `proposal_id`, `user_confirmed=true`, `outer_radius`, `bore_radius`, `height`. API odmítá cizí rodinu, chybějící potvrzení, záporné/neplatné hodnoty a `bore_radius >= outer_radius`.
- `POST /api/v1/projects/{pid}/cad/candidates/{candidate_id}/rebuild`: již existující endpoint nyní obsluhuje obě rodiny, ale nikdy nemíchá parametry destičky a pouzdra. Výslovné odemčení a potvrzení změněných uzamčených parametrů zůstává povinné.
- `GET /api/v1/projects/{pid}/cad/candidates/{candidate_id}` a `GET /artifacts/{aid}` zachovávají `CAD IR`/`model.py`/`STEP`/`STL`/`validation.json`/`lineage.json` a SHA-256.

API nevykonává CadQuery přímo; `scan2cad_recovery.cad_worker` je samostatný proces s timeoutem. Rodina se vyžaduje i na hranici workeru a vracené výsledky prochází kontrolou parametrů a geometrické rodiny. Před finální publikací se znovu kontrolují projektová revize (CAS), source hash a neměnná registrace. Výstupy mají vlastní SHA-256; staré modely zůstávají zachované.

## Nativní CAD a hranice validace

CadQuery skutečně provede `Workplane('XZ').polyline([...]).close().revolve(360,...)`, s průchozí souosou dutinou. Model lze rekonstruovat z exportovaného `model.py`. OCP validuje přesně **jeden solid** a geometricky ekvivalentní STEP round-trip.

Pro syntetické rozměry vnější poloměr 15 mm, vrtání 6 mm, výška 16 mm:

`V = π × (15² − 6²) × 16 = 9500.176184... mm³`.

Změna vnějšího poloměru na 15,75 mm je nová nezávislá CAD generace. Konečný validační stav **zůstává `INSUFFICIENT_DATA`**, protože chybí mapa pozorovatelnosti a nezávislá měřicí nejistota. STEP round-trip nepovyšuje výsledek na metrologicky ověřený díl.

## GUI [D]

Offline HTML přidává přepínač konstrukční rodiny. Na základě návrhu zobrazuje buď šest parametrů destičky, nebo tři parametry pouzdra; nikdy se nepoužije chybný endpoint. Při přechodu mezi rodinami se ruší starý neodsouhlasený návrh. Explicitní potvrzení topologie i změněných parametrů zůstává povinné.

Klikací Chromium test používá HTTP bridge do skutečného Uvicorn backendu, protože v testovacím prostředí jsou přímé loopback požadavky browseru omezené. **Nejde o Windows/Tauri native e2e.**

## Reprodukování

```bash
cd scan2cad_recovery_module
PYTHONPATH=. python -m pytest -q tests/test_sleeve_reconstruction.py
PYTHONPATH=. python -m pytest -q tests/test_sleeve_browser_gui.py
PYTHONPATH=. python demo_sleeve_stage6.py --output evidence/sleeve_stage6
```

Historický Stage 6 runner je uložen v `docs/archive/historical-test-runners/`; současný sharded runner je `scripts_run_test_shards.py` v kořeni. Důkazy: `evidence/sleeve_stage6/first_model.step`, `rebuilt_model.step`, `model.cad.json`, `model.py`, hashovaný záložní archiv, `demo_report.json`, `evidence/testing_stage6_final/SHARD_REPORT.json` a `docs/TEST_REPORT_STAGE6.md`. Jde o historické výsledky, nikoli validaci současného checkoutu.

### Otevřené release gates [O]

Windows 11 x64/Tauri instalátor (NOT_BUILT), integrovaný OpenCode/ConPTY/MCP/llama.cpp GPU (NOT_DONE), obecná geometrická rekonstrukce všech typů dílů (NOT_DONE), 15 fyzických referenčních skenů (0/15) a nezávislá observability/metrologie (NOT_DONE). Nelze vydat kompletní v1.0.
