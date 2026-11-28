# Scan2CAD Studio — Design Around Scan, omezená DA-001 implementace [D]

Datum: 6. 11. 2026. Verze Recovery Module **0.3.0**. Podklad: `archive/specifikace.md` v10.0, zvláště §2.2, scénář DA-001 (§4) a §35. Původní specifikace ani implementační plán nejsou upraveny.

**[S] Požadavek:** import referenční geometrie, kalibrace, kontaktní oblasti, zakázané oblasti, vůle, montážní body, konstrukční šablona, CAD generování, kolize a lineární montážní dráha, export. Při neúplném skenu rozlišit `VERIFIED_CLEARANCE`, `POSSIBLE_COLLISION`, `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`. Kolize se musejí ověřovat podél **celé** montážní dráhy, nikoliv jen v koncové poloze.

## Rozsah nové implementace [D]

Záměrně omezená šablona `NON_CONTACT_RECTANGULAR_GUARD_V1` tvoří pravoúhlý nekontaktní ochranný rám kolem **AABB kalibrovaného skenu** v explicitně uživatelem potvrzeném rámci `PART_LOCAL`. Nerekonstruuje celý referenční objekt. Rám má čtyři skrz provrtané rohové montážní body; jejich předvyplněné souřadnice jsou **pouze návrhy**, uživatel je může změnit v povolených ligamentech a musí je výslovně potvrdit.

Doložené vstupy: `ReferenceGeometry` jako PLY/OBJ/STL, potvrzené mm měřítko a orientace, `ClearanceConstraint`, `ForbiddenVolume[]` jako AABB v mm, čtyři `MountingPoint`, `AssemblyDirection=APPROACH_NEG_Z`, rámové `wall`, `height`, `hole_diameter`, délka montážní dráhy. `ContactRegion` je **záměrně prázdný** — tato šablona není kontaktní fixační držák.

### Geometrie a kontrola celé dráhy

Pro referenční AABB `min/max` (PLY: všechny původní body; OBJ/STL: plošné vzorky **i přesné extrémy všech vrcholů meshe**, aby se nepodhodnotila obálka) a vůli `c` je vnitřní XY otvor o `2c` větší než referenční půdorys. Vnější půdorys přidává stěnu `t` na každé straně. Čtyři neprůnikové hranoly tvoří přesnou pravoúhlou prstencovou obálku. Montáž probíhá po přímce **z +Z do finální polohy, podél −Z**.

Pro každý z hranolů se vypočítá **celé swept AABB**, které je pro čistý posun po ose Z přesné. Minimální vzdálenost tohoto swept boxu ke každému uživatelem definovanému zakázanému objemu se porovná s požadovanou vůlí. Pokud je menší, výsledkem je `POSSIBLE_COLLISION` a CAD se **nepostaví**. Nezáleží na tom, zda v počáteční a koncové poloze kolize není: test zahrnuje i všechny mezilehlé polohy.

**Nepovažuje se za certifikovanou kontrolu clearance:** neznáme úplné povrchy skenu ani nezávislou mapu pozorovatelnosti. Bez zachycené kolize je výsledkem vždy `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`, nikdy `VERIFIED_CLEARANCE`. U prázdného seznamu zakázaných oblastí výslovně platí, že jde o *nezadané* oblasti, ne důkaz jejich neexistence.

### API a perzistence

- `POST /api/v1/projects/{pid}/design-around/propose` — aktuální revize, asset, explicitní kalibrace a potvrzení rámce, vůle, výška, šířka stěny, montážní dráha a zakázané objemy. Worker `design_geometry_worker` v izolovaném procesu s timeoutem 35 s vrátí pouze `REVIEW_REQUIRED`.
- `GET /api/v1/projects/{pid}/design-around/proposals?asset_id=...` — hashově ověřené neměnné návrhy.
- `POST /api/v1/projects/{pid}/design-around/build` — **oddělená potvrzovací brána**, 4 explicitní montážní body, `user_confirmed=true`, `acknowledge_incomplete_scan=true`, current revision CAS; kolize na trajektorii sestavení blokuje.
- `GET /api/v1/projects/{pid}/design-around/candidates` — přehled neměnných modelů, STEP/STL/editovatelný Python/CAD IR/kolizní report/lineage; stažení přes existující autorizovaný `/artifacts/...` endpoint.

Nové tabulky/artefakty: `design_proposals` a šest hashovaných souborů na kandidáta v `project_files/<project>/designs/<id>/`. Audit ověřuje všechny nové hashované cesty i po restartu projektu, bez přepisování starších CAD generací. SQLite revizní CAS a event log zachovány.

Native CAD se vykonává výhradně přes izolovaný `scan2cad_recovery.design_worker`. Uvnitř vzniká CadQuery obdélníkový prstenec se čtyřmi skrz vrtanými otvory. Po exportu se STEP znovu importuje a kontroluje se 1 solid, B-Rep a analytický objem:

`V = [(outer_L × outer_W) − (inner_L × inner_W) − 4π(hole_D/2)^2] × height`.

## Omezení a otevřené body [O]

- Neexistuje skutečně doložená **kompletní reference**, mapa viditelnosti ani `VERIFIED_CLEARANCE`.
- Rám není plnohodnotný fixační držák: nejsou kontaktní oblasti, komplexní kotevní povrchy, materiálový profil, pevnost ani výrobní technologie.
- Jsou podporovány pouze axis-aligned pravoúhlá geometrie a lineární dráha podél −Z. Jiné montážní dráhy, CSG libovolných zákazových regionů a obecná proximity analýza zatím nejsou implementovány.
- Numerické prahy (minimální ligament 0,5 mm, rozsah vůlí 0,05–20 mm, rozměrové limity) jsou **[D] doporučené a neodsouhlasené**; nesmějí se vydávat za konstrukční normu.
- Všechny demonstrační souhlasy ve skriptech jsou pouze `SIMULATED_BY_TEST_HARNESS`, nejsou skutečným uživatelským potvrzením.
- Windows/Tauri installer, AI/OpenCode/MCP, 15 fyzických skenů, plný Feature Graph a v10.0 produktový release nadále `NOT_DONE`.

## Reprodukce

```bash
cd scan2cad_recovery_module
python -m pytest -q tests/test_design_around.py tests/test_design_live_http.py tests/test_design_browser_gui.py
python demo_design_around.py
python -m scan2cad_recovery.audit --data-dir ./.local-workspace
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
```

GUI na `/studio/` má sekci **7 · Design Around Scan**. Zvolte importovaný sken, kalibrujte, potvrďte orientaci, nastavte vůli a zakázané AABB, spusťte návrh, zkontrolujte montážní body a až potom potvrďte CAD. I při úspěšném STEP zůstává výsledkem `BUILT_UNVERIFIED` a clearance `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`.
