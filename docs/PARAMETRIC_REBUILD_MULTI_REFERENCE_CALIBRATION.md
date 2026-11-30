# Scan2CAD Studio — Parametrický rebuild a vícebodová kalibrace [D]

**Datum:** 2026-11-06. **Provedení:** offline Linux/zdrojový Python, verze modulu 0.2.0; není kompletní v10.0 ani Windows RELEASED. `MASTER_SPEC_v10_UNCHANGED.md` a archivní `archive/plans/IMPLEMENTATION_PLAN_UNCHANGED.md` zůstávají autentickým zadáním.

## Proč byly funkce přidány

**[S]** Spec v10.0 §4 RE-001 požaduje úpravu rozměrů, parametrický rebuild, nové validování a opětovné načtení STEP. §21 vyžaduje zamčené parametry; §27 revize; §28 neměnné artefakty a atomické publikování. §10.4 a T-CAL-01 požadují více referenčních délek s rezidui a detekcí konfliktů.

**[D]** Tento doplňkový modul implementuje uvedené kroky pouze v úzkém rozsahu čtyřotvorové destičky. Nejde o obecný Feature Graph, vícetypový CAD compiler, pokročilou optimalizaci ani certifikaci skutečných měřidel.

## Rebuild s kontrolou zamčených parametrů

`GET /api/v1/projects/{pid}/cad/candidates/{candidate_id}` načte šest hashovaných artefaktů aktuálního kandidáta a zobrazí parametry, validační výsledek a `lineage.json`. Jestliže některý z šesti souborů chybí či má jiný SHA-256, operace odmítne kandidáta.

`POST /api/v1/projects/{pid}/cad/candidates/{candidate_id}/rebuild` přijímá:

```json
{
  "expected_revision": 4,
  "user_confirmed": true,
  "changes": {"thickness": 5.5},
  "unlock_parameters": ["thickness"]
}
```

- `changes` může obsahovat pouze `length`, `width`, `thickness`, `hole_diameter`, `pitch_x`, `pitch_y` a musí se skutečně lišit od rodičovských hodnot.
- Pokud je upravovaný parametr zamčený, je nutný přesný souhlas `unlock_parameters` a `user_confirmed=true`; po rebuildu jsou nové hodnoty znovu uzamčené. Je to implementační politika [D].
- Následný model vzniká pomocí **nového** odděleného CadQuery subprocess, skutečného STEP/STL exportu a nezávislého reimportu STEP; žádný starší artefakt se nepřepisuje.
- `lineage.json` obsahuje původní proposal a source SHA-256, rodičovský candidate ID a jeho lineage SHA-256, změněné parametry a stav potvrzení.
- SQLite transaction `BEGIN IMMEDIATE` a `expected_revision` zabraňují tichému přepsání novějšího stavu. `CAD_REBUILT` je uložená událost; nově vytvořená validace zůstává `INSUFFICIENT_DATA` bez dat pozorovatelnosti.
- **[O]** Neexistuje obecné odemykání/vazby mezi parametry napříč CAD operacemi, selektivní invalidace celého DAG, undo/redo, performance na velkých projektech ani Windows worker izolace.

## Kalibrace z 3–12 fyzických vzdáleností

`POST /api/v1/projects/{pid}/calibrate/references` přijímá `expected_revision`, `asset_id`, skupinovou `reference_id`, `user_confirmed=true` a `references` s každou nezávisle dodanou vzdáleností v jednotkách skenu, vzdáleností v mm a **uživatelem zadaným `sigma_mm`**.

```json
{
  "expected_revision": 1,
  "asset_id": "asset-<valid-id>",
  "reference_id": "reference-measurement-set",
  "user_confirmed": true,
  "references": [
    {"reference_id":"ruler-A", "scan_distance":10.0, "physical_distance_mm":20.0, "sigma_mm":0.05},
    {"reference_id":"ruler-B", "scan_distance":20.0, "physical_distance_mm":40.0, "sigma_mm":0.05},
    {"reference_id":"ruler-C", "scan_distance":30.0, "physical_distance_mm":60.0, "sigma_mm":0.05}
  ]
}
```

**[S]** Vážený odhad `scale = Σ(w·d·D)/Σ(w·d²)`. **[D]** Zde `w=1/sigma_mm²`. Pro záchyt hrubého outlieru se před LS diagnosticky spočítá medián individuálních měřítek `D/d`; odchylka přes 3× zadanou sigma vyvolá HTTP 409 a report `CALIBRATION_REFERENCE_CONFLICT` s konkrétními ID. Pokud po LS zbývá standardizované reziduum přes 3, je výsledek také odmítnut. **Konfliktní reference se nikdy tiše nezprůměrují.** Numerický práh 3 sigma je experimentální politika `[D]` vyžadující testy na reálných referencích.

Úspěšný report obsahuje `rms_mm`, rezidua všech referencí, podmíněnou odchylku měřítka `sqrt(1/Σ(w d²))`, reference a explicitní varování, že **systematická chyba měřidla, chyba skenu a prostorová korelace nejsou modelovány**. Nejde o certifikaci přesnosti. Kalibrace je neměnná; změna vyžaduje nový import.

`GET /api/v1/projects/{pid}/calibration/{asset_id}` vrací uložený report. SQLite schema `calibrations` získalo aditivní `evidence_json` sloupec, včetně výchozího záznamu pro starší přímé měřítko bez známé nejistoty; migrace se provádí při otevření zdrojového workspace.

## Atomické soubory a limity

**[D]** `Store.publish()` zapisuje do náhodného dočasného souboru ve stejné složce, provádí flush+fsync a publikuje pod novým názvem pomocí `os.link()` bez přepsání. Při selhání se nedokončený temp uklidí; po neočekávaném pádu mimo transakci lze případné osiřelé soubory odhalit pomocí `scan2cad-audit`. `read_checked()` omezuje načítání na 25 MB pro RAW a 10 MB pro odvozené soubory. Na Windows NTFS není tato konkrétní implementace zatím ověřena.

## Ověření

`tests/test_parametric_rebuild.py`, `tests/test_multi_reference_calibration.py`, `tests/test_atomic_store.py`, rozšířený `tests/test_browser_gui.py` a všechny původní testy. Nové HTTP/Chromium workflow obsahuje úpravu uzamčeného parametru i kalibraci ze tří fyzických referencí. Důkazy: `evidence/rebuild_multi_calibration/` a `evidence/gui_rebuild_history_chromium.png`.

U všech testů potvrzovací akce provedl **syntetický testovací harness**, nikoliv fyzický uživatel. Kompletní Windows/Tauri, OpenCode/AI/MCP, GPU, Design Around, 15 fyzických skenů a nezávislá mapa pozorovatelnosti zůstávají neověřené.
