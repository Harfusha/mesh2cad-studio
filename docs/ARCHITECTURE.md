# Scan2CAD Studio — Technická architektura a systémová dokumentace

**Verze:** 0.6.0+ (Recovery Core & Geometric Pipeline)  
**Aktuální stav:** `SOURCE_MODE_PROTOTYPE_NOT_RELEASED` (Release gate zachována ve stavu `NOT_RELEASED`, viz `scan2cad_recovery/release_gate.py`)  
**Autoritativní technický základ:** B-Rep jádro CadQuery / OpenCASCADE (OCP 7.9.3), FastAPI (127.0.0.1), SQLite WAL s revizním CAS, FastMCP, Win32 Job Objects, offline WebGL2 viewer.

---

## 1. Základní filozofie a systémové principy

Scan2CAD Studio je reverzní inženýrský a konstrukční CAD systém určený pro převod 3D skenů (mračen bodů a polygonálních sítí) do plně parametrických CAD modelů (B-Rep těles ve formátech STEP, STL a spustitelného CadQuery kódu).

Systém stojí na čtyřech základních principech:

1. **Sken není CAD:**
   Mračno bodů nebo trojúhelníková síť představují pouze vzorkovaná měření se šumem, neúplností a potenciálními okluzemi. Nemají inherentní CAD topologii (plochy, válce, otvory, osy). Geometrické entity jsou detekovány deterministickými metodami a striktně odděleny od konstrukčních hypotéz.
2. **Čtyři autoritativně oddělené vrstvy:**
   - **Vrstva měření (Observations):** Odvozená fakta přímo ze skenu (prostorové souřadnice, detekované stěny, průměry, lokální normály). Neměnná, hashovaná SHA-256.
   - **Konstrukční hypotézy (Hypotheses):** Technické interpretace (např. „tato stěna a protější plocha tvoří tloušťku destičky“, „tento válec je průchozím vrtáním“).
   - **CAD Intermediate Representation (CAD IR):** Čistý deklarativní strom konstrukčních prvků a parametrů nezávislý na konkrétním CAD jádře.
   - **Nativní B-Rep CAD těleso:** Skutečné parametrické těleso sestavené CAD compilerem v CadQuery / OpenCascade.
3. **Role AI a hranice autonomie:**
   AI modely (lokální i externí) smějí sloužit výhradně k asistenci: interpretaci textových záměrů uživatele, návrhům počátečních hypotéz a diagnostice chyb v parametrech. AI **nikdy nesmí** přímo manipulovat s RAW daty skenu, obcházet schválení uživatele, falšovat měření ani tiše přepisovat zamčené parametry.
4. **Nedostatek informací je platný a vyžadovaný výsledek:**
   Pokud pro danou oblast neexistují dostatečné body ze skenu nebo chybí mapa optické pozorovatelnosti, systém nikdy nevymýšlí neviděnou geometrii a vrací striktní fail-closed stav `INSUFFICIENT_DATA` s důvodem `OBSERVABILITY_MASK_NOT_AVAILABLE`. Systém neprohlašuje geometrii za metrologicky certifikovanou.

---

## 2. Souřadnicové systémy, jednotky a kalibrace

### 2.1 Konvence a transformace
Systém pracuje výhradně v pravotočivém kartézském souřadném systému se sloupcovými vektory $\mathbf{p} = [x, y, z]^T$.
Využívají se tři hierarchické referenční rámce:
- `SCAN_RAW`: Původní souřadnice ze souboru skenu (jednotky `source_units` nemusí být mm).
- `SCAN_CALIBRATED`: Souřadnice po aplikaci potvrzeného měřítka v milimetrech ($\text{mm}$).
- `PART_LOCAL`: Fyzický souřadný systém součásti s počátkem a orientací zarovnanými podle hlavních konstrukčních prvků (např. dosedací rovina $Z=0$, osa symetrie $X=0$).

Přechod ze `SCAN_CALIBRATED` do `PART_LOCAL` je definován rigidní transformací:
$$\mathbf{p}_{\text{part}} = \mathbf{R} \cdot \mathbf{p}_{\text{cal}} + \mathbf{t}$$
kde matice rotace $\mathbf{R}$ je složena z potvrzených Eulerových úhlů v pořadí rotací podle os $Z$, $Y$, $X$:
$$\mathbf{R} = \mathbf{R}_z(\gamma) \cdot \mathbf{R}_y(\beta) \cdot \mathbf{R}_x(\alpha)$$
Translační vektor $\mathbf{t} = [t_x, t_y, t_z]^T$ je vyjádřen v mm. Transformace je v aplikaci neměnná (`registrations/reg-<id>.json`), svázaná s revizí a hashovaná SHA-256.

### 2.2 Vícebodová kalibrace měřítka (§10.4)
Pro určení fyzického měřítka $s$ ($\text{mm} / \text{source\_unit}$) ze 3 až 12 uživatelem zadaných referenčních vzdáleností $d_i$ (ve skenu) a známých fyzických délek $D_i$ (v mm) s odhadem nejistoty $\sigma_i$ se používá vážená metoda nejmenších čtverců s váhami $w_i = \frac{1}{\sigma_i^2}$:
$$s = \frac{\sum_{i=1}^N w_i d_i D_i}{\sum_{i=1}^N w_i d_i^2}$$
Podmíněná rozptylová odchylka odhadu měřítka je:
$$\sigma_s = \sqrt{\frac{1}{\sum_{i=1}^N w_i d_i^2}}$$
**Detekce konfliktů (3σ pravidlo):**
Před i po výpočtu jsou individuální poměry $s_i = D_i / d_i$ diagnosticky porovnány s mediánem. Pokud se libovolná reference odchyluje o více než $3\sigma_i$, systém odmítne kalibraci s HTTP 409 a zprávou `CALIBRATION_REFERENCE_CONFLICT` uvádějící konkrétní konfliktní reference. Konfliktní hodnoty se nikdy tiše nezprůměrují.

---

## 3. Geometrická pipeline a mechanické rodiny

### 3.1 Import a vzorkování sítí (§13)
- **PLY:** Plná podpora formátu PLY v textové (ASCII) i binární (little-endian) variantě. Binární export a import je striktně roundtrip testován s přesností na úrovni float32/float64.
- **OBJ a STL:** Deterministické plošné vzorkování (barycentrické vážení trojúhelníků podle obsahu s pevným pseudonáhodným seedem). Pro AABB obálky se používají extrémy skutečných vrcholů, aby nedošlo k podhodnocení mezí součásti. Vstupní jednotky STL nejsou nikdy automaticky považovány za mm bez potvrzení uživatele.
- **Vstupní limity:** Striktní kontrola velikosti vstupu (max. 25 MB RAW data, max. 500 000 bodů pro analýzu, 5 000 bodů pro interaktivní WebGL2 náhled).

### 3.2 Čtyři ověřené konstrukční rodiny
Systém disponuje plně implementovanou a ověřenou rekonstrukcí pro čtyři mechanické rodiny:

1. **Čtyřotvorová destička (`PLATE_FOUR_HOLES`):**
   - Geometrická analýza: Detekce horní/dolní dosedací roviny (RANSAC), výpočet tloušťky materiálu, nalezení čtyř cylindrických dutin se společnou normálou osy $Z$, výpočet roztečí $P_x$, $P_y$, průměrů děr a ligamentů k okrajům.
   - CAD stavba: `EXTRUDED_RECTANGLE` + `HOLE_PATTERN` (4 otvory).
2. **Souosé průchozí pouzdro (`COAXIAL_THROUGH_BORE_SLEEVE`):**
   - Geometrická analýza: Detekce rotační symetrie v `PART_LOCAL`, deterministická 1D k-means separace radiálních vzdáleností bodů ve střední Z-sekci na vnitřní vrtání ($R_{\text{bore}}$) a vnější plášť ($R_{\text{outer}}$), nezávislý kruhový fit obou stěn, ověření přítomnosti obou čelních prstencových ploch.
   - CAD stavba: `REVOLVE` uzavřeného obdélníkového profilu o 360° kolem osy $Z$.
3. **Úhelník L (`ANGLE_BRACKET_L`):**
   - Geometrická analýza: Detekce dvou ortogonálních ramen (rameno podél $X$, rameno podél $Z$), stanovení tloušťky stěn, vnitřního zaoblení a pozic montážních otvorů v ramenech.
   - CAD stavba: B-Rep solid vytvořený protlačením L-profilu s následným odečtením otvorů (`CUT`).
4. **Organický profil B-Spline (`ORGANIC_SPLINE_PROFILE` — `scan2cad_recovery/spline_fitting.py`):**
   - Geometrická analýza: Projekce mračna bodů na dominantní rovinu XY, odvození uspořádaného hraničního polygonu (konvexní obal a boundary loop), fitování periodických B-Spline kontrolních bodů s regulovanou hladkostí a zjištěním výšky protlačení podél osy $Z$. Podpora pro prokládání 3D zvlněných povrchů `fit_wavy_surface` s odchylkou RMS $\le 0.05\,\text{mm}$.
   - CAD stavba: B-Rep solid vytvořený operací `BSPLINE_EXTRUSION` s uzavřeným profilem.
5. **Stupňovitá rotační hřídel (`STEPPED_ROTARY_SHAFT` — scénář RE-003, `scan2cad_recovery/shaft_geometry.py`):**
   - Geometrická analýza: Detekce společné rotační osy, segmentace podélných válcových stupňů, detekce osazení, stanovení poloměrů $R_i$ a délek $L_i$.
   - CAD stavba: Operace `REVOLVE` s polygonálním profilem v rovině $XZ$ revolvingem o 360° s validitou B-Rep tělesa.
6. **Rekonstrukce poškozených symetrických součástí (scénář RE-004, `scan2cad_recovery/shaft_geometry.py`):**
   - Geometrická analýza: Detekce roviny symetrie ($YZ$, $XZ$, $XY$), filtrace zachované poloviny mračna bodů, zrcadlení chybějící části.
   - CAD stavba: Syntéza zachované geometrie a operace `MIRROR` (`union=True`) pro obnovu původního tělesa.

---

## 4. General Constraint Engine (§21–23)

Constraint Engine řeší parametrické vazby a udržuje geometrickou konzistenci modelu.

### 4.1 Podporované kategorie vazeb
1. **HARD (`==`, `<=`, `>=`):**
   - Striktní rovnosti a nerovnosti parametrů (např. `thickness >= 2.0`, `hole_diameter == 5.0`).
   - Porušení hard constraintu okamžitě zastaví řešení s chybou `UNSATISFIABLE_CONSTRAINTS`.
2. **SOFT:**
   - Optimalizační cíle a preference (např. zaokrouhlení rozteče na celé milimetry). Solver minimalizuje penalizační funkci při zachování všech HARD vazeb.
3. **RELATIONAL:**
   - Závislosti mezi parametry (např. `pitch_x <= length - 2 * min_edge_distance`, `bore_radius < outer_radius`).
   - Podpora propagace řetězených závislostí a detekce konfliktů s dříve uzamčenými parametry.
4. **TOPOLOGICAL:**
   - `INSIDE_BOUNDS`: Kontrola, zda prvek (např. vzor otvorů) leží uvnitř půdorysu základního tělesa s uvážením průměru otvoru a minimálního ligamentu.
   - `THROUGH_HOLE`: Striktní B-Rep verifikace průchozího otvoru. Kontroluje:
     - oboustranný průraz materiálem (vstupní i výstupní stěna),
     - zamezení slepým kapsám (`blind/pocket/short cut`),
     - REVOLVE bore clash test (otvor nesmí kolidovat s vnitřním vrtáním),
     - HOLE_PATTERN footprint check.
     - Zákaz „fake flagů“ — příznak průchozího otvoru na neotvorových operacích je fail-closed odmítnut.

---

## 5. General CAD Compiler a CadQuery / OpenCascade jádro (§24)

General CAD Compiler provádí deterministickou kompilaci deklarativního CAD IR stromu do B-Rep tělesa.

### 5.1 8-fázová kompilace
1. **Validace schématu CAD IR:** Typová kontrola Pydantic/JSON schématu, ověření přítomnosti základního tělesa.
2. **Topologické a závislostní řazení (Dependency Sort):** Seřazení operací podle závislostí prvků (DAG).
3. **Inicializace bounding boxu a jednotek:** Vymezení pracovního prostoru.
4. **Konstrukce základního prvku (Base Feature):** Vytvoření výchozího solidu (`EXTRUDED_RECTANGLE`, `CYLINDER`, `REVOLVE`, `EXTRUDED_PROFILE`).
5. **Aplikace modifikačních prvků (Modifiers):** Subtraktivní a aditivní operace (`POCKET`, `CUT`, `UNION`).
6. **Vzory a pole (Patterns):** Rozmnožení prvků (`HOLE_PATTERN`, `MIRROR`).
7. **Dokončovací prvky (Dress-up):** Zaoblení hran (`FILLET`) a sražení (`CHAMFER`).
8. **Striktní post-verifikace tělesa:** B-Rep validita (kontrola topologie OCCT, přesně 1 solid), analytický výpočet objemu, export a STEP round-trip.

### 5.2 12 podporovaných CSG operací
Compiler podporuje kompletní sadu 12 CSG operací:
- `EXTRUDED_RECTANGLE`
- `EXTRUDED_PROFILE`
- `CYLINDER`
- `REVOLVE`
- `HOLE_PATTERN`
- `CUT`
- `UNION`
- `POCKET`
- `FILLET`
- `CHAMFER`
- `MIRROR`
- `BSPLINE_EXTRUSION` (protlačení volné křivky zadané kontrolními body B-Spline)

Každá operace podporuje prostorové pozicování a translaci prvků (`position: [x, y, z]`).

### 5.3 Export a ověření nulového driftu
Compiler generuje sadu hashovaných artefaktů:
- `model.step`: Nativní ISO-10303 STEP B-Rep soubor.
- `model.stl`: Polygonální triangulace pro náhled a 3D tisk.
- `model.py`: Čistý, plně reprodukovatelný CadQuery Python skript. Skript je po vygenerování testovacím během spuštěn a jeho výsledný objem je porovnán s primárním B-Rep solidem — odchylka je nulová ($\Delta V < 10^{-4}\,\text{mm}^3$).
- `model.cad.json`: Uložená reprezentace CAD IR.
- `validation.json`: Záznam o validaci solidu, analytickém objemu a stavu dat.
- `lineage.json`: Provenience modelu, SHA-256 rodičovských souborů a seznam potvrzených odemčení.

### 5.4 Dvougenerační parametrický rebuild (§25)
Při úpravě parametrů již existujícího modelu:
- Změněné parametry musí být explicitně odemčeny (`unlock_parameters: [...]`) a schváleny uživatelem (`user_confirmed: true`).
- Původní kandidátní soubory se **nikdy nepřepisují**. Vzniká nový potomkovský uzel s vlastním ID a záznamem v `lineage.json`.
- SQLite transakce uplatňuje revizní CAS (`expected_revision`), který brání přepsání souběžným požadavkem.

Viewer zpřístupňuje jen jednoznačně svázané válcové B-Rep plochy `HOLE_PATTERN` s existujícím editovatelným parametrem. API poskytne toto mapování pouze tehdy, když objem a bounds B-Rep shodují STL preview; jinak zůstává vazba vypnutá. Výběr CAD plochy, prvku ve stromu a skenového bodu synchronizuje příslušný parametr. Scan correspondence vyžaduje shodné ID rámce, jednotky mm a známé rozlišení obou vzorků; jinak se skenový bod nepovažuje za navázaný. Browser ověření používá syntetická data a nedokládá fyzickou přesnost.

---

## 6. Design Around Scan (§35)

Režim Design Around Scan slouží k návrhu součásti v přítomnosti existující referenční geometrie skenu.

### 6.1 Nekontaktní ochranný rám (DA-001)
- Šablona `NON_CONTACT_RECTANGULAR_GUARD_V1` vytváří pravoúhlý ochranný kryt/rám kolem AABB referenčního kalibrovaného skenu v potvrzeném rámci `PART_LOCAL`.
- Rám má definovanou tloušťku stěny, výšku a požadovanou minimální vůli $c$.
- Disponuje 4 rohovými montážními otvory s explicitním potvrzením souřadnic uživatelem.

### 6.2 Kontrola kolizí podél celé montážní dráhy a obecné 3D trajektorie
- Podpora obecného prostorového 3D vektoru montáže $\mathbf{v} = [v_x, v_y, v_z]^T$ (včetně šikmého nájezdu např. pod úhlem 45°) se spojitým swept OBB (Oriented Bounding Box) obalem po celé dráze.
- Pro každý segment rámu se analyticky zkonstruuje **celé swept těleso** odpovídající stopě součásti během celého pohybu.
- Minimální vzdálenost tohoto swept objemu ke všem uživatelem definovaným zakázaným zónám (`ForbiddenVolume[]`) je porovnána s požadovanou vůlí. Pokud v libovolné mezilehlé poloze dojde k narušení vůle, systém vyhodnotí stav `POSSIBLE_COLLISION` a CAD stavbu zablokuje.
- Bezpečnostní status: Vzhledem k neúplnosti surového skenu a absenci senzoru viditelnosti systém vrací výsledek `UNKNOWN_DUE_TO_INCOMPLETE_SCAN`, nikdy nepravdivé `VERIFIED_CLEARANCE`.

### 6.3 Kontaktní dosedací oblasti (`ContactRegion`)
- Podpora pro explicitní specifikaci dosedacích ploch (`ContactRegion`), kde je nulová vůle povolena a vyžadována jako funkční mechanické rozhraní.
- Mimo deklarované kontaktní zóny zůstává striktně vynucena minimální bezpečnostní vůle $c$; narušení vůle mimo kontaktní zónu vyvolá fail-closed odmítnutí `REFERENCE_ENVELOPE_CLEARANCE_UNMET`.

### 6.4 Montážní adaptér (DA-002)
- Modul `design_around.py` podporuje generování montážního adaptéru (`adapter_plan`), který zprostředkovává spojení mezi montážními body skenu a rámem.

---

## 7. Persistence, úložiště a audit (§27–28)

### 7.1 SQLite databáze a revizní CAS
- Běží v režimu SQLite WAL (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`).
- Veškeré mutace probíhají uvnitř transakcí `BEGIN IMMEDIATE`.
- Každá tabulka vázaná na stav projektu (assets, calibrations, registrations, proposals, design_proposals, cad_candidates, workflows, questions) je chráněna revizním čítačem `expected_revision`. Při nesouladu revize je operace okamžitě zamítnuta s HTTP 409 Conflict.
- Projektový event log (`events`) je append-only a zaznamenává všechny přechody stavů s časovou značkou a SHA-256 otiskem.

### 7.2 Artifact Store a atomické publikování
- Soubory artefaktů jsou organizovány do přísně oddělených podadresářů (`project_files/<project_id>/raw/`, `.../registrations/`, `.../proposals/`, `.../cad/`, `.../designs/`).
- Zápis probíhá přes dočasný soubor ve stejném souborovém systému s následným `fsync` a atomickým vytvořením odkazu/přejmenováním (`Store.publish()`).
- Každý uložený soubor je kontrolován na shodu kontrolního součtu SHA-256.

### 7.3 Zálohování a obnova workspace (`workspace_backup.py`, §28.4)
- Používá SQLite Online Backup API pro konzistentní snímek databáze za běhu.
- Nové nešifrované archivy používají manifest `S2C-WORKSPACE/2` se `schema_version: 2`; nové šifrované archivy používají rámcový AEAD formát `S2C-WORKSPACE/2-ENC`.
- Obnova i ověření zůstávají zpětně kompatibilní s nešifrovaným a šifrovaným `S2C-WORKSPACE/1`.
- Zahrnuje pouze doložené referencované soubory z databáze; staging a dočasné soubory jsou ignorovány.
- Kontroluje limity počtu a velikosti souborů, odmítá path traversal, symlinky a poškozené hashe.
- Fail-closed politika: Neplatné heslo při obnově selže okamžitě před zápisem na disk a nevytvoří žádný soubor.
- Obnova je povolena výhradně do čistého adresáře a při zastaveném serveru.

### 7.4 Read-only integrita a audit (`audit.py`)
- Samostatný nástroj `python -m scan2cad_recovery.audit --data-dir <path>` ověřuje:
  - SQLite `integrity_check` a `foreign_key_check`,
  - existenci a shodu SHA-256 všech fyzických souborů evidovaných v databázi,
  - detekci nebezpečných cest (symlinky, traversal, nepovolené formáty názvů),
  - detekci osiřelých souborů na disku.
- `--collect-orphans` provede suchý náhled osiřelých registrovaných artefaktů starších než 7 dní; `--apply` je odstraní jen po úspěšném auditu, zámku zápisu SQLite a kontrole všech DB tabulek včetně workflow a event historie. Soubory se symlinkem, hardlinkem, změněnou identitou nebo mladší než limit zůstanou.
- Mazání vyžaduje zastavený API server: `python -m scan2cad_recovery.audit --data-dir <path> --collect-orphans --apply --minimum-age-days 30`.

---

## 8. Procesní architektura, izolace a Orchestrátor (§29–30)

### 8.1 Izolace workerů v podprocesech
Veškeré výpočetně náročné nebo geometrické operace jsou přesunuty z hlavního vlákna API serveru do samostatných izolovaných podprocesů:
- `analysis_worker.py`: Geometrická detekce destičky a pouzdra ze skenu.
- `cad_worker.py`: CadQuery kompilace CAD IR do B-Rep těles.
- `design_geometry_worker.py`: Výpočet swept AABB a kolizí pro Design Around.
- `design_worker.py`: CadQuery stavba ochranného rámu DA-001.
- `preview_worker.py`: Vzorkování mračna pro WebGL2 preview.

**Bezpečnostní parametry workerů:**
- Pevný timeout (35 sekund).
- Čisté prostředí `env` bez systémových tokenů a tajných klíčů.
- Protokol komunikace: JSON manifest na vstupu, řádkový JSONL na `stdout` pro sledování průběhu, zachycení chyb na `stderr`.
- Paměťové limity: Na Windows jsou procesy zařazeny do Win32 Job Object s limitem virtuální paměti (`job_objects.py`).

### 8.2 Workflow Orchestrator
Stavový automat projektu definuje 10 diskrétních stavů životního cyklu:
`INIT` $\rightarrow$ `RAW_IMPORTED` $\rightarrow$ `CALIBRATED` $\rightarrow$ `REGISTERED` $\rightarrow$ `ANALYZED` $\rightarrow$ `CAD_PROPOSED` $\rightarrow$ `CAD_BUILT` $\rightarrow$ `VALIDATED` (případně chybové a revizní stavy).
Přechodová matice a rozhodovací logika `choose_next_action` striktně řídí, které operace jsou v daném stavu přípustné.

---

## 9. Rozhraní API, FastMCP a integrace

### 9.1 FastAPI REST API (127.0.0.1)
- Vázáno výhradně na loopback adaptér `127.0.0.1`.
- Tokenová autentizace (Bearer token generovaný při startu serveru).
- 43 OpenAPI endpointů pokrývajících kompletní životní cyklus projektu (správa projektů, importy, kalibrace, registrace rámce, analýzy rodin, CAD kompilace, rebuild, Constraint solver, Design Around, zálohování a SSE streamování událostí `/events/stream`).

### 9.2 FastMCP Server (`mcp_server.py`)
- Exponuje 18 nástrojů přes standardní `stdio` transport pro agentní systémy (Google Antigravity, OpenAI Codex, OpenCode):
  - `list_projects`, `create_project`, `import_asset`, `calibrate_scale`, `calibrate_references`
  - `register_frame`, `get_frame`, `analyze_geometry`, `build_cad_plate`, `build_cad_sleeve`
  - `rebuild_cad`, `get_cad_candidate`, `solve_constraints`, `compile_cad_ir`, `design_around_propose`
  - `design_around_build`, `create_backup`, `get_status`
- Integrován do projektových souborů `.gemini/antigravity/mcp.json`, `.codex/mcp.json` a `opencode.json`.

### 9.3 Lokální AI asistent (`model_manager.py`)
- Podpora pro plně offline dedikovaný proces `llama-server.exe` s hardwarovou akcelerací NVIDIA CUDA 12 a GGUF modelem (`models/qwen2.5-coder-7b-instruct-q4_k_m.gguf`) řízený třídou `LlamaServerLifecycle`.
- Podpora pro Ollama (`127.0.0.1:11434`) a deterministický pravidlový engine jako spolehlivý offline fallback při nedostupnosti modelu.
- Funkce: interpretace nestrukturovaných záměrů uživatele (včetně parametrických změn jako „zvětši průměr děr o 1 mm“), generování počátečních hypotéz z měření, oprava nevalidních parametrů CAD IR.
- Aktuální preflight ověřuje jednorázovou inference přes již načtený model a VRAM před/po. Nález binárky OpenCode stále nedokládá její MCP/ConPTY integraci; ta zůstává samostatně neověřená.

### 9.4 Offline WebGL2 UI a ConPTY Terminál (`web/`, `conpty_terminal.py`)
- Samostatné offline rozhraní běžící bez externích CDN knihoven.
- 3D WebGL2 prohlížeč pro vizualizaci mračen bodů (do 5 000 bodů) s rotací, zoomem a barevným kódováním podle výšky $Z$.
- 3D překryv drátového modelu a polygonů vygenerovaného CAD tělesa.
- Formuláře pro kalibraci, manuální registraci Eulerových úhlů, výběr rodiny dílu, správu vazeb a přímou kompilaci CAD IR.
- Integrovaný Windows ConPTY terminál napojený přes WebSocket `/api/v1/terminal/ws` s přímým přístupem k OpenCode CLI a FastMCP nástrojům (§33).

### 9.5 Desktop shell a distribuce (§37) — stav auditu
- `src-tauri/Cargo.toml` požaduje Tauri `^1.5`, zatímco `Cargo.lock` řeší verzi 1.8.3; konfiguraci a dokumentaci proto nelze označovat jako Tauri 2.
- `src-tauri/src/main.rs` předá sidecaru volbu portu `0`, ověří jeho loopback handshake a `/health`, a teprve potom načte `/studio/` ze stejného originu. Tauri build a živý desktop tok zůstávají neověřené.
- `scripts/build_windows_dist.ps1` je jediný podporovaný release entrypoint; `scripts/package_windows.py` zůstává jen legacy helper pro izolované testy bootstrap payloadu. Čisté sestavení a instalace na Windows 11 chybí.
- Stav §37: částečný a neověřený; viz `docs/IMPLEMENTATION_STATUS.md` a `docs/RELEASE_EVIDENCE.md`.
- Historický stav brány `GATE_2_WINDOWS_CAD_PACKAGING` (`PACKAGED`) nebyl čistou instalací ověřen; aktuální stav §37 viz `docs/RELEASE_EVIDENCE.md`.

---

## 10. Bezpečnostní model a integrita kódu

1. **Ochrana proti Path Traversal:** Všechny cesty jsou validovány vůči kořenovému adresáři projektu; jakýkoliv pokus o únik přes relativní sekvence (`..`) nebo absolutní cesty je okamžitě zachycen.
2. **Zákaz manipulace se symlinky:** Databáze i soubory v úložišti nesmí být symbolickými odkazy; testy symlinků jsou fail-closed.
3. **Neměnnost RAW dat:** Surový importovaný sken je po uložení označen jako read-only a jeho SHA-256 hash je ověřován při každém čtení.
4. **Neprivilegovaný běh:** Server nevyžaduje administrátorská oprávnění a nepoužívá nebezpečné systémové příkazy.
5. **Licenční inventář a audit souladu (§37.5):** Trvalá evidence licencí třetích stran je spravována v `docs/LICENSE_INVENTORY.md` a strojově čitelném manifestu `docs/DEPENDENCY_MANIFEST.json` (generováno přes `scripts/generate_dependency_manifest.py`). Splňuje podmínky pro komerční offline distribuci OCP (LGPL s OCCT výjimkou), CadQuery (Apache-2.0), FastAPI/Pydantic/Trimesh (MIT) a Qwen2.5-Coder (Apache-2.0).

---

## 11. Fyzická akceptace a CMM metrologická validace (§38–41, B-01, GATE_6)

Modul `scan2cad_recovery/acceptance_validator.py` implementuje verifikační aparát pro vyhodnocování odchylek rekonstruovaných CAD modelů vůči nezávislým měřením na souřadnicovém měřicím stroji (CMM):
- Generování šablony CMM inspekčního protokolu (`generate_cmm_template`) pro všech 15 požadovaných fyzických scénářů dílů (§38.2).
- Automatické porovnání jmenovitých rozměrů CAD tělesa proti kalibrovaným fyzickým rozměrům z protokolu s vyhodnocením tolerančních pásem (výchozí tolerance: rozteč $\pm 0.05\,\text{mm}$, průměr $\pm 0.05\,\text{mm}$, tloušťka $\pm 0.08\,\text{mm}$, povrchový RMS $\le 0.15\,\text{mm}$).
- Dostupný dataset pokrývá 15 syntetických geometrických scénářů. Nejde o fyzické skeny ani ověřená CMM měření.
- Report `reports/geometry_acceptance_report.json` potvrzuje 15/15 geometrických porovnání, ale uvádí `dataset_class: synthetic`, `physical_evidence_status: UNVERIFIED` a `real_scan_acceptance_count: 0`. `all_accepted: true` znamená pouze průchod geometrických porovnání.
- Fyzická brána `GATE_6_RELEASE_V1` zůstává neověřená, dokud nebude dodán a nezávisle ověřen reálný scan a CMM protokol.
- Výpočet metrologického souhrnu (Pass/Fail na součást, maximální odchylka, identifikace nevyhovujících prvků).

Lokální preflight z 16. listopadu 2026 po instalaci uzamčených `[test,gpu]` závislostí ověřil CAD/Python runtime, GATE 3 `SOURCE_TESTED`, GATE 4 `SOURCE_VERIFIED` a jednoprvkovou CUDA inference pro GATE 5 `LOCAL_GPU_ONLINE`. GATE 6 zůstává `BLOCKED`: clean Windows 11 a offline receipt nejsou platné a reálná fyzická evidence zůstává 0/15.

---

## 12. Rozšířené moduly pro výrobu a metrologii (ISO 2768, 2D DXF, 3D Caliper)

### 12.1 Klasifikace tolerancí ISO 2768-1 a ISO 286 (`metrology.py`)
- **Toleranční třídy:** Automatické zařazení naměřených odchylek do tříd ISO 2768-1: `f` (Fine / Precision, $\pm 0.05$ až $\pm 0.3\,\text{mm}$), `m` (Medium / Standard Machining, $\pm 0.1$ až $\pm 0.8\,\text{mm}$), `c` (Coarse) a `v` (Very Coarse).
- **Inspekční certifikát:** Generování samostatného, vizuálně čistého HTML protokolu (`generate_html_certificate`) obsahujícího tabulku konstrukčních prvků, tolerančních pásem, status shody a celkovou dosaženou třídu přesnosti.
- **Rozhraní:** CLI parametr `--report-html` a REST API endpoint `GET /api/v1/projects/{pid}/metrology/certificate`.

### 12.2 Generátor výrobních 2D DXF výkresů (`dxf_exporter.py`)
- **Čistá Python implementace:** Vytváří AutoCAD R12/2000 kompatibilní vektorové DXF výkresy bez závislosti na těžkých externích knihovnách (ezdxf).
- **Vrstvy a kótování:** Generuje vrstvy `OUTLINE` (obrys dílu), `HOLES` (otvory a vrtání), `CENTERLINES` (osy a roztečné kružnice) a popisy rozměrů `TEXT`.
- **Podpora tvarových rodin:** Plná parametrická projekce pro desky s otvory (`PLATE_FOUR_HOLES`), pouzdra (`COAXIAL_THROUGH_BORE_SLEEVE`), úhelníky (`ANGLE_BRACKET_L`) a stupňovité hřídele (`STEPPED_ROTARY_SHAFT`).
- **Rozhraní:** CLI parametr `--dxf` a REST API endpoint `GET /api/v1/projects/{pid}/cad/dxf`.

### 12.3 Interaktivní 3D Caliper měřidlo ve WebGL2 prohlížeči (`web/viewer.js`, `web/app.js`)
- **Bodové měření:** Umožňuje uživateli aktivovat režim měřidla (`Caliper / Posuvné měřidlo`), kliknutím vybrat dva libovolné body na mračnu bodů nebo CAD geometrii a v reálném čase spočítat a zobrazit jejich euklidovskou vzdálenost v milimetrech včetně delta složek ($dX, dY, dZ$).
- **UI integrace:** Export DXF a zobrazení metrologického protokolu přímo z bočního ovládacího panelu webové aplikace a desktopového Tauri okna.
