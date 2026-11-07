# Scan2CAD Studio — ověřený stav tohoto předávacího modulu

**Datum:** 6. listopadu 2026. **Autoritativní zadání:** `MASTER_SPEC_v10_UNCHANGED.md` a `IMPLEMENTATION_PLAN_UNCHANGED.md` (doslovné kopie přiložených podkladů). **Stav:** `SOURCE_MODE_PROTOTYPE`, nikoli V1.0 RELEASED.

## Zásadní omezení kontinuity

Z předchozí konverzace je doloženo, že existoval ZIP `Scan2CAD_Studio_Axial_PCA_Desktop_Build_Candidate_Integrated.zip` s větším zdrojovým projektem. **Jeho obsah v tomto pracovním běhu nebyl fyzicky dostupný**: soubor se nenacházel v aktuálním `/mnt/data`, nebyl přiložen k současnému Project kontextu ani v dostupné Library. Proto tento balíček **není novou verzí původního 703souborového repozitáře**. Jde o samostatně ověřený, deterministický vertikální řez a dokumentovaný doplněk. Nemůžeme přiřadit status VERIFIED neviděnému staršímu kódu.

## Matice pokrytí v10.0

| Oblast specifikace | Konkrétní výstup | Ověření | Zbývá |
|---|---|---|---|
| §10 Jednotky a původ | Explicitní scale, 3–12 fyzických referencí + vážený fit, outlier diagnostika a podmíněná sigma | API pozitivní/negativní, CAS a SQL reopen | Nezávislá spatial calibration uncertainty, fyzické reference a rigid frame registration |
| §13 Import | ASCII PLY a základní OBJ/STL, limit vstupu; deterministický barycentrický plošný sampling mesh | `test_mesh_cli.py`, bad input | Binární PLY, pokročilé OBJ a další metadata |
| §15–18 Geometrie | Změřené extenty, stěny 4 otvorů, kružnice, pitch | `test_geometry.py`; reálný PLY/OBJ/STL syntetický fixture | Obecné plochy, šum/outliery, neúplné skeny, rotace a jiné díly |
| §19 Pozorovatelnost | `INSUFFICIENT_DATA`, odmítnutí jistoty bez důkazu | API/CAD test | Nezávislé visibility regiony a mapy |
| §21–23 Konstrukce | Potvrzená hypotéza čtyř průchozích otvorů a editovatelný CAD IR v omezeném rozsahu | API+CLI | Úplný constraint engine a CAD IR ostatních operací |
| §24 CAD | CadQuery worker, skutečné `model.step`, `model.stl`, `model.py`, `model.cad.json`, parametrický rebuild s neměnnou historií a locked override | STEP round-trip, dvougenerační rebuild, 4 zachované otvory | Obecný compiler, constraint engine, pokročilé prvky a optimalizace |
| §26 Validace | Validita solidu, analytický objem a nezávislý STEP reimport | Native OCCT test | Coverage-aware surface vzdálenosti a tolerance reálných skenů |
| §27–28 Persist | SQLite WAL, revision CAS, event log, SHA-256, source evidence JSON migration, atomické fsync+hardlink publish | concurrent CAS, tamper, simulated failure, reopen | Úplné schema v10, checkpoint recovery a ověření NTFS |
| §29 Workery | Omezený subprocess CadQuery s timeoutem, bez API/model tokenu v env | HTTP+mocked subprocess test | Job worker JSONL, cancellation, Windows Job Objects |
| §31 API | Lokální FastAPI projekty/import/kalibrace/analyze/build/download/reopen | TestClient + TCP + OpenAPI JSON | Kompletní smlouva a SSE |
| §32–33 AI/OpenCode | Neimplementováno | Release gate BLOCKED | Celá offline AI/OpenCode/ConPTY/MCP integrace |
| §34 GUI | Offline HTML/JS flow, obnovení projektu a exportu po restartu DOM | Chromium klikání s **externím HTTP bridge** | Tauri/React/Three.js, nativní Chromium loopback, viewer |
| §35 Design Around | Neimplementováno | Release gate BLOCKED | Celá větev DA-001 |
| §37 Windows distribuce | Reprodukovatelný požadovaný seznam gate kontrol, nikoli instalátor | `release_gate.py` BLOCKED | Rust/MSVC, Tauri/NSIS, závislosti a clean Windows |
| §38–41 Testy | 42 dokončených testů v samostatných procesech, syntetické PLY + STEP + rebuild a bezpečnost | `evidence/testing/SHARD_REPORT.json`, 42/42, Chromium bridge | Nepřerušená CI regrese, 15 fyzických skenů, GPU a Windows CI |

## Co lze provést hned

```bash
python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
python -m scan2cad_recovery.cli fixtures/synthetic_four_hole_plate.ply --output ./out-plate --scale-mm-per-source-unit 1 --reference-id independent-mm --confirm-scale --confirm-cad
python -m scan2cad_recovery.audit --data-dir ./.local-workspace
python -m scan2cad_recovery.release_gate --output ./release-gate.json  # Návratový kód 2 = BLOCKED
```

**Upozornění:** `--confirm-scale` a `--confirm-cad` jsou auditované potvrzovací volby. Automatické skripty je mohou použít pouze na syntetickém testu; nejde o skutečné měření nebo o uživatelské schválení na výrobním dílu.

## 2026-11-06 — další integrované rozšíření (0.2.0)

- `[D/LINUX_SOURCE_TESTED]` Nová multi-reference scale kalibrace a konflikt report; nejistota je pouze podmíněná na uživatelem dodaných `sigma_mm` a není to certifikace scanneru.
- `[D/LINUX_SOURCE_TESTED]` Parametrický rebuild včetně re-lock, potomkového `lineage.json`, SHA-256, zachování původního CAD a STEP round-trip.
- `[D/LINUX_SOURCE_TESTED]` Atomický hardlink publish, omezené čtení RAW/derived souborů a audit po restartu.
- `[TESTED_BY_SHARDS]` 42 PASS, 0 FAIL, 0 SKIPPED v 11 oddělených dokončených pytest procesech; monolitický běh neuzavřen.
- `[O]` Větší původní 703souborový repozitář není dostupný a nemohl být integrován. Windows 11, AI/OpenCode, MCP, Design Around, více obecných rodin a 15 fyzických skenů zůstávají otevřené.

## 2026-11-06 — omezený Design Around Scan [D] 0.3.0

- `[D/LINUX_TESTED]` DA-001 nekontaktní ochranný rám nad AABB kalibrovaného skenu: explicitní vůle, 4 potvrzené montážní body, zakázané AABB a přesné swept-volume ověření celé dráhy po −Z.
- `[D/LINUX_TESTED]` Oddělené design geometry a CadQuery workery, bounded timeout, SQLite revision CAS, hashovaný návrh, STEP/STL/Python/CAD IR a konzervativní B-Rep reimport.
- `[D/SAFETY]` Kolize se zakázanou oblastí v libovolném mezistavu blokuje build. Bez nezávislé complete observability vždy `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`, nikoli `VERIFIED_CLEARANCE`.
- `[O]` Tato funkce **není** plný W7: chybí kontaktní oblasti, obecný bracket/adapter design, neosové dráhy a fyzické přejímací důkazy.
- `[O]` Původní větší repozitář nadále nedostupný; nelze prohlásit kumulativní integraci všech modulů.

- `[TESTED_BY_SHARDS]` Konečná Stage3 sada **55 PASS / 0 FAIL / 0 SKIPPED**, 14 separátních dokončených testovacích procesů. Monolitický testovací běh nadále `NOT_VERIFIED`.

## 2026-11-06 — přenos workspace a interaktivní offline 3D náhled (0.4.0) [D]

- `[D/LINUX_TESTED]` SQLite backup API, bounded ZIP formát, SHA-256 referenčních CAD/DA/RAW souborů, odmítnutí symlinků, path traversal, existující cílové složky a poškozených dat. Obnova jen mimo běžící server.
- `[D/WEB_TESTED]` Autorizovaný download `POST /api/v1/workspace/backup` s výslovným upozorněním na nešifrovaný obsah; bez online restore API.
- `[D/WEBGL2/CHROMIUM_TESTED]` 3D point-cloud preview (max 5 000), přesný obal STL/OBJ, interaktivní orbit/zoom, pravdivý kalibrační status a žádná metrologická certifikace.
- `[O]` Vícegiga/souběžné projekty, šifrování/podpisy záloh, nezávislá observability, produkční Three.js viewer, nativní Windows testy a 15 fyzických skenů stále chybí.

## 2026-11-06 — verze 0.5.0: potvrzený rámec + procesní hranice měření [D]

- `[D/LINUX_TESTED]` `SCAN_CALIBRATED -> PART_LOCAL` pomocí explicitní uživatelsky potvrzené rigidní matice (Rz@Ry@Rx, t v mm), neměnný SHA-256 report a CAS. Bez automatického ICP/PCA; RAW zůstává nezměněn.
- `[D/LINUX_TESTED]` 3D náhled, analýza čtyřotvorové destičky, CAD STEP/rebuild i DA-001 používají správný registrovaný rámec a ukládají hash provenience. Nezávislá observability stále chybí.
- `[D/LINUX_TESTED]` Geometrická analýza přesunuta z API transakce do izolovaného subprocess workeru, timeout 35 s, bez dědění tajných tokenů; před zápisem nový CAS a SHA check. Ostatní projekt může zapisovat i za trvání výpočtu.
- `[D/WEB_TESTED]` GUI formulář explicitní registrace a reálný Chromium click-through přes testovací HTTP bridge; není to Windows/Tauri test.
- `[D/LINUX_TESTED]` Audit a přenosná záloha/obnova zahrnují registrace; pro fyzickou kalibraci a metrologickou validaci nejsou testovací syntetické souhlasy platným důkazem.
- `[O/NOT_RELEASED]` Cílová Windows distribuce, offline AI/OpenCode/MCP/GPU, obecné konstrukce, automatická registrace, 15 skutečných skenů i plná integrace s původním repozitářem zůstávají otevřené.

- `[TESTED_BY_SHARDS]` Stage5: **93 PASS / 0 FAIL / 0 SKIPPED** ve 21 samostatně dokončených procesech. Podrobný report: `docs/TEST_REPORT_STAGE5.md`.


## 2026-11-07 — [D] Recovery Module 0.6.0

- [x] Konzervativní měřený návrh souosého pouzdra s prokazatelnými dvěma válcovými stěnami a oběma čely; nejistota/pozorovatelnost UNKNOWN.
- [x] Oddělený geometrický a native CAD worker, skutečná `REVOLVE` konstrukce, STEP/STL/Python, explicitní approval, immutable SHA-256/CAS, parametrický rebuild a backup.
- [x] Dynamický výběr konstrukční rodiny v offline GUI; automaticky nic neschvaluje.
- [ ] Původní velký repozitář, plná V1.0, Windows/Tauri, OpenCode/ConPTY/MCP/GPU a nezávislá akceptace 15 fyzických skenů.

Detail: `docs/SLEEVE_RECONSTRUCTION_STAGE6.md`.
