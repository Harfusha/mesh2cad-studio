# Scan2CAD Studio Recovery 0.5.0 — potvrzená registrace a izolovaná geometrie [D]

Datum: 6. 11. 2026. Autoritativní podklady zůstávají `docs/MASTER_SPEC_v10_UNCHANGED.md` a archivní `docs/archive/plans/IMPLEMENTATION_PLAN_UNCHANGED.md`, byteově nezměněné. **[S]** = doložený požadavek v10, **[D]** = zatím neschválené rozhodnutí prototypu, **[O]** = neověřeno.

## 1. Registrace rámce po kalibraci

**[S]** Specifikace §10.1–10.6 používá `SCAN_RAW`, `SCAN_CALIBRATED`, `PART_LOCAL`, pravotočivé souřadnice a sloupcové vektory. PCA nesmí automaticky potvrdit orientaci. Nejistota a observability nesmějí být přikrášleny.

**[D]** Nové `POST /api/v1/projects/{pid}/frame/register` ukládá výslovně potvrzenou, uživatelem **zadanou** rigidní transformaci ze `SCAN_CALIBRATED` do `PART_LOCAL`. Její parametry jsou `rotation_deg: [rx,ry,rz]`, `translation_mm: [tx,ty,tz]`, `reference_id`, `expected_revision`, `asset_id` a `user_confirmed: true`. Kompozice je `R = Rz @ Ry @ Rx`, následuje posun `p_part = R @ p_calibrated + t` v mm. UI používá úhly ve stupních; interní výpočet matice převádí úhly na radiány.

Povinné ochrany:

- RAW musí být neměnný a hashově platný. Měřítko se **nikdy neodhaduje** z rotace a musí být samostatně potvrzené předem.
- Matice musí být konečná, pravotočivá, ortonormální a reprodukovatelná z potvrzených Eulerových úhlů; numerická politika je omezená na `abs(rotation_deg) <= 360` a `abs(translation_mm) <= 100 000` [D]. Není zde ICP ani automatické odvozování os.
- Artefakt `registrations/reg-<id>.json` je SHA-256 neměnný; jeho vazba na RAW hash, měřítko, projekt a `reference_id` se kontroluje při každém čtení. SQLite revize se zvyšuje prostřednictvím `BEGIN IMMEDIATE` + CAS. Registrovat lze jen jednou na importovaný asset; oprava vyžaduje nový import.
- `GET /api/v1/projects/{pid}/frame/{aid}` vrací `USER_CONFIRMED` report nebo `NOT_REGISTERED`. GUI má ruční formulář a kontrolu stavů.
- Náhled `GET /assets/{aid}/preview` vrací `frame_id=PART_LOCAL` jen po úspěšném potvrzení a validaci SHA. Při OBJ/STL se přesné body vrcholů transformují před zjištěním obalu; rotace pouze 2 rohů AABB by byla nesprávná.
- `POST /analyze` zachovává `registration_sha256`, odmítá zastaralé návrhy po změně rámce. Následné `CAD build` i parametrický rebuild přenášejí SHA registrace v neměnné lineage.
- Design Around používá stejnou potvrzenou transformaci (včetně mesh vrcholů), stejnou provenienci a po změně rámce odmítne starý návrh. Stav vůle zůstává `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`.
- Audit, záloha a obnova workspace zahrnují nový `registrations` DB table + soubory a ověřují jejich SHA-256. Obnova probíhá pouze při zastaveném serveru.

**[O]** Návrh matrice je deklarací uživatele, nikoli nezávislou scan registration ani metrologickou certifikací. Bez nezávislé mapy observability zůstává CAD `INSUFFICIENT_DATA`. Tuto registraci nelze považovat za spolehlivou pro libovolné skeny ani nahrazovat fyzické reference.

### Použití v UI

V `http://127.0.0.1:<port>/studio/` otevřete projekt, importujte PLY/OBJ/STL, potvrďte měřítko, poté v sekci **Potvrzená rigidní registrace [D]** zadejte známé Eulerovy rotace (X/Y/Z ve stupních), translaci v mm a ID reference. Potvrďte orientaci. V 3D náhledu zkontrolujte `PART_LOCAL`. Teprve poté zvolte měření CAD a zvlášť potvrďte CAD build. Před výběrem modelu se nikdy nepředpokládá, že sken má sám správně zarovnané osy.

## 2. Samostatný geometrický worker

Dosavadní `/analyze` měřil stěny otvorů přímo v API během SQLite write transakce. To je riziko dlouhého zámku i blokujícího vstupu. Nový `scan2cad_recovery.analysis_worker`:

1. Obdrží jen kontrolované lokální kopie hashově ověřeného originálu, kalibraci, případnou potvrzenou registraci a dočasnou výstupní cestu; podproces nedostane bearer token nebo klíče AI providerů.
2. Načte omezené PLY/OBJ/STL, transformuje kalibrované body do známého rámce a provede dosavadní konzervativní čtyřotvorovou detekci.
3. Produkuje pouze `REVIEW_REQUIRED`, geometrická měření a sampling evidence; **nikdy nevytváří CAD**. Výstupní JSON musí vyhovovat explicitním status/family/parameter checkům.
4. API uplatní timeout 35 s, limit velikosti JSON 100 kB a izolovaný CWD/environment. Před publikováním znovu v rámci `BEGIN IMMEDIATE` kontroluje revizi, RAW SHA, kalibraci i registraci. Neudržuje SQLite writer lock po dobu geometrického výpočtu.

**[D]** Tento worker je na Linuxu izolovaný proces s časovým limitem, nikoli sandbox garantující limit RAM, všechna systémová oprávnění nebo Windows Job Objects. Tyto brány zůstávají otevřené.

## 3. Testy a důkazy

- `tests/test_frame_registration.py`: umělý známý +30° Z a posun `(11,−7,3)`, explicitní inverzní rámec, předčasné odmítnutí nezarovnané rekonstrukce, oprávnění a CAS, záchyt změněného hashe/matice, souběh, stale návrhy RE/DA, rebuild lineage, obnovení zálohy a auditu.
- `tests/test_analysis_worker_isolation.py`: 504 timeout bez změny revize, 502 pro falešně úspěšný worker bez výstupu, zápis jiného projektu během dlouhého výpočtu.
- `tests/test_frame_browser_gui.py`: klikací Chromium s testovacím HTTP bridge proti skutečnému Uvicornu; autorizace, import, kalibrace, odmítnutí nepotvrzené registrace, potvrzení, náhled, CAD a validace.
- `demo_frame_registration.py`: syntetický PLY, hashovaný report, skutečný STEP a DA STEP, `workspace_audit.json`, ověřený a obnovený `.s2cbak`. **Všechna potvrzení v demonstraci provedl testovací harness, nikoli člověk.**

Doložená syntetická geometrie: destička 80 × 40 × 5 mm se 4 otvory Ø5 mm; STEP B-Rep objem **15 607,300918 mm³**. Ochranný rám má objem **8 168,269035 mm³**, výsledný stav `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`.

### Zůstávající release brány [O]

Plný původní 703souborový repozitář nebyl v tomto kontextu k dispozici; modul 0.5.0 není jeho přímou kumulativní aktualizací. Windows/Tauri/NSIS, skutečná GPU inferenční AI/OpenCode/ConPTY/MCP integrace, obecná geometrická rekonstrukce, automatická registrace, bezpečný velký datový tok a fyzická akceptace 15 reálných skenů (**0/15**) jsou stále otevřené. **Nejde o v1.0 RELEASED.**
