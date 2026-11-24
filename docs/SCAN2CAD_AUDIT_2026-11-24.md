# Scan2CAD Studio — audit projektu

**24. 11. 2026 · stav vydání `NOT_RELEASED` · 20 nálezů a ověřovací plán**

Scan2CAD importuje skeny a fotografie, kalibruje a registruje geometrii, navrhuje vratné čištění, vytváří CAD kandidáty a zpřístupňuje je ve Studiu, přes REST, MCP a CLI. Windows desktop používá Tauri a Python sidecar, Quest PCVR má samostatný snímací tok. Audit předpokládá jednoho operátora na jednom počítači se souběžným Studiem, workerem a případně MCP, lokální AI nebo Questem.

Základ `master`, HEAD `a2c2b3e440b177e6cd64665b8c7c8e9873d2a876`. Audit zahrnuje rozpracovaný refaktor. Výchozí pracovní kopie obsahovala 41 změněných sledovaných a 60 nesledovaných souborů. SHA-256 seznamu cest a obsahu `2cfbf7ba9d0b7019b6bcf9303fe4becb6cb653dd8f33274bfe11b20e52891ac0`. Během běhu testů se mimo audit změnily dva testovací soubory a doplnil se docstring routy `register_frame`. Pozdější stav bez tohoto reportu měl otisk `7eb7a1b0cad594b7643dee2f4efa713b107581f5a1558657ca96d1c539057ac6`. Výsledky níže uvádějí použitý stav a prostředí. Položky S2C a historii přejímky spravuje stávající plán. [Plán dokončení](SCAN2CAD_COMPLETION_PLAN.md) · [Auditní stopa](SCAN2CAD_AUDIT_TRACEABILITY.md) · [Rozpracovaný refaktor](SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md)

**Verdikt.** Před vydáním opravit pravdivost metrologie a výrobních výstupů, obnovit průchod Windows buildu a doložit přejímku. Pravdivá nejistota a zachování detailu mají přednost před počtem vygenerovaných solidů. Pokračovat cíleným profilováním po zavedení kontrolovatelných výkonnostních rozpočtů.

## P0 — opravit před vydáním

### 01 · Windows release build končí už při čtení PyInstaller receptu

**Potvrzeno spuštěním.** Oficiální skript volá `packaging/scan2cad-server.spec`. Recept odvozuje web, DLL a vstupní skript z adresáře specifikace a skončí na `RuntimeError: Missing native geometry library` s cestou pod `packaging/scan2cad_recovery`. Test Windows packagingu kontroluje řetězec s chybnou cestou a může projít. [Build](../scripts/build_windows_dist.ps1#L88) · [Spec](../packaging/scan2cad-server.spec#L7) · [Test](../tests/test_windows_packaging.py#L83) · [PyInstaller](https://pyinstaller.org/en/stable/spec-files.html#globals-available-to-the-spec-file)

**Oprava a přejímka.** Odvodit absolutní kořen repozitáře od spec a použít jej jednotně pro web, DLL, entry point a `pathex`. Testovat existenci skutečně vyhodnocených vstupů a v release jobu sestavit sidecar z čistého checkoutu. Spustit frozen backend mimo zdrojový strom a ověřit Studio, načtení modulů a DLL, výstup CAD a úklid potomků. Pak sestavit instalátor a ověřit jeho hash, podpis, manifest a SBOM.

### 02 · Metrologie hlásí PASS se 100 % shodou při nule měření

**Potvrzeno přes REST.** Kandidát s CAD IR a bez měření vrátil HTTP 200, `overall_status=PASS`, `point_count=0` a 100 %. Cesta na chybějící nebo nečitelné validaci pokračuje s prázdnými odchylkami. Generátor z nich vyrobí samá nulová rezidua a úplnou shodu. Dotčený je i HTML report. [REST JSON/HTML](../scan2cad_recovery/api.py#L1370) · [Statistika](../scan2cad_recovery/metrology_report.py#L33) · [Rozhodnutí PASS](../scan2cad_recovery/metrology_report.py#L181)

**Potvrzeno také z instalovaného CLI.** `--report-html` pro syntetickou destičku uvádí třídu `ISO 2768-f`. Volá porovnání parametrů návrhu se stejnými parametry návrhu. Popisek report označuje za výpočetní porovnání skenu a CAD. Výstup CLI přitom správně přiznává stav `INSUFFICIENT_DATA` pro ověření kandidáta. [CLI](../scan2cad_recovery/cli.py#L168) · [HTML šablona](../scan2cad_recovery/metrology.py#L177)

**Oprava a přejímka.** Zavést stav chybějícího či porušeného důkazu a prázdné metriky. Vstupní tolerance musí být kladná a konečná, vzorky konečné a v doložených mm. REST, HTML a CLI musí použít skutečně nezávislý referenční vstup a shodně interpretovat stav důkazu. Otestovat chybějící, prázdná, poškozená a platná měření, včetně dat za tolerancí. Vizuální výstup musí odlišit výpočetní kontrolu a doloženou fyzickou přejímku.

### 03 · Export a metrologie mohou použít jinou revizi kandidáta

**Potvrzeno přes REST a čtením Studia.** Se dvěma kandidáty report spojil hash CAD IR kandidáta B s odchylkami kandidáta A. Dotazy vybírají nejnovější artefakt každého druhu zvlášť. DXF tlačítko ze Studia používá projektovou URL, která vybírá poslední CAD IR bez ohledu na otevřeného kandidáta. Podobnou vazbu vyžadují výkresy, heatmapy, certifikát a GD&T. ZIP už má explicitní ID kandidáta. [REST export a reporty](../scan2cad_recovery/api.py#L1265) · [Certifikát](../scan2cad_recovery/api.py#L1570) · [Tlačítka Studia](../web/app.js#L2487)

**Potvrzeno geometrickým případem.** Náhradní heatmapa používá nejbližší vrchol a znaménko odhaduje od těžiště. Tři body na ploše 20mm kvádru a 0,02 mm na obou jejích stranách dostaly přibližně −14,14 mm. Přesné vzdálenosti byly 0, 0,02 a 0,02 mm. Náhradní REST výpočet navíc bere poslední uložený sken bez načtení kalibrace a registrace. [Výpočet heatmapy](../scan2cad_recovery/heatmap_generator.py#L83) · [REST fallback](../scan2cad_recovery/api.py#L1439)

**Oprava a přejímka.** Vést `candidate_id` a identitu zdrojového skenu, kalibrace, validace a exportu celou cestou. Sdílet jeden výběr ověřených artefaktů mezi REST a MCP. Pro odchylku zobrazenou barvou použít přesnou vzdálenost bod–trojúhelník a znaménko pouze při doložené orientaci. Neznámé měřítko a pokrytí uvést jako stav bez metriky. Otestovat dva kandidáty s různými rozměry a odchylkami a analytický kvádr s různou tessellací. Ověřit obsah, hash a výběr v JSON, HTML, DXF, ZIP a PLY. Před zapnutím DXF ověřit podporovanou rodinu a parametry daného kandidáta.

### 04 · Výrobní panel ukazuje nepodložené posouzení a ukládá DXF jako G-kód

**Potvrzeno ve zdroji a na odpovědi DXF.** Tlačítko CNC/3D volá DXF endpoint, který vrací `application/dxf` a DXF hlavičku. Prohlížeč souboru vynutí název `model.gcode`. Uzavřeným kandidátům panel bez vyhodnocení nastaví `DFM: OVĚŘENO` a `Bez podpěr`. Objem je 45 % objemu obalového kvádru s minimem 0,1 cm³ a od něj se odvozuje hmotnost. Modul CAM export při vstupu z pouhých rozměrů odmítá. [Studio](../web/app.js#L2468) · [Výchozí text panelu](../web/index.html#L445) · [DXF endpoint](../scan2cad_recovery/api.py#L1284) · [CAM](../scan2cad_recovery/cam_toolpath_generator.py#L19)

**Oprava a přejímka.** Znepřístupnit nedokončený export a odstranit předvyplněné pozitivní výrobní stavy. Pro objem použít validovaný objem příslušného tělesa nebo stav nedostupnosti. Hmotnost počítat pouze s uvedenou hustotou. Výsledek DFM vázat na verzi geometrie, orientaci a skutečně provedenou kontrolu. Browser test musí kontrolovat obsah a typ staženého souboru i stavy otevřeného tělesa, tělesa bez analýzy a tělesa s vyhodnocenou překážkou.

### 05 · Release a fyzická přejímka mají otevřené brány

**Otevřená přejímka dle aktuálního plánu.** Chybí čistá Windows VM atestace pro finální instalátor, stejný objekt z více pohledů skenerem Ferret a nezávislé fyzické měření 0/15. Zdrojové testy, syntetické případy, zabalený wheel a historické smoke testy pokrývají jiné podmínky. [Brány vydání](SCAN2CAD_COMPLETION_PLAN.md#L19) · [Release gate](../scan2cad_recovery/release_gate.py#L293)

**Přejímka.** Na jediném identifikovaném kandidátu ověřit čistou instalaci bez Pythonu/Gitu/Carga, offline start a restart, import, potvrzení, STEP, zachování dat po upgradu a odinstalaci a ukončení celého procesního stromu. Udělat samostatnou reálnou sadu pro Ferret a nezávislou sadu 15 fyzicky změřených dílů s původem, kalibrací, nejistotou a podepsanými výsledky. Uvolnit produkční status až podle skutečných release podmínek.

## P1 — správnost, odolnost a výkon

### 06 · Historie událostí má dva kontrakty a falešný stream

**Potvrzeno přes REST a OpenAPI.** `GET /projects/{pid}/events` je registrován dvakrát. Živý handler vrací pole `detail`, OpenAPI inzeruje operaci `project_events`, jejíž implementace vrací `payload` a `created_at`. Stream načte celou historii do paměti, jednou ji odvysílá a skončí. Klient nemá kurzor pro pokračování. [První registrace](../scan2cad_recovery/api.py#L1773) · [Druhá registrace a stream](../scan2cad_recovery/api.py#L2226) · [OpenAPI kontrakt](../contracts/openapi_generated.json)

**Oprava a přejímka.** Zvolit jeden typovaný tvar s ohledem na současné čtenáře, testovat unikátnost dvojic metoda/cesta a porovnávat schéma se skutečnou odpovědí. Zavést stránkování podle `sequence` a explicitní snapshot nebo navazující stream s kurzorem a testem reconnectu. Verifikovat dlouhou historii a odskočení klienta při velké CAD úloze.

### 07 · Upload blokuje obsluhu paralelních požadavků

**Potvrzeno ve zdroji a izolovaným ASGI testem.** Asynchronní upload zapisuje bloky synchronně. Následně na event loopu provádí kontroly souboru, načtení geometrie, metadata, databázovou transakci a publikaci. Při záměrně zpomaleném parseru čekal neškodný paralelní dotaz na dokončení práce uploadu. Výsledek simulace nedává produkční latenci. Quest import má vlastní async cestu se souvisejícím rizikem a potřebuje stejný test. [Scan upload](../scan2cad_recovery/routes/scans.py#L437) · [Quest upload](../scan2cad_recovery/quest_capture_api.py#L35)

**Oprava a přejímka.** Oddělit bounded příjem dat od blokujícího zpracování a při dražší práci použít stávající model izolovaného workeru nebo fronty. Kontrolu revize ponechat při atomickém zápisu. Změřit odezvu zdravotního dotazu, progressu a cancel při velkých souborech, souběhu dvou operací a obsazeném SQLite. Kontrolovat také uklizení stagingu po odpojení.

### 08 · Restart a zrušení úlohy vyžadují jednoznačného vlastníka

**Potvrzeno dvěma instancemi aplikace nad izolovaným Store.** Startup druhé aplikace převedl vložené stavy `RUNNING` a `CANCEL_REQUESTED` na `INTERRUPTED` a smazal příznak zrušení. Obnova dovolí přerušenou úlohu znovu spustit. SQLite přijímá změnu stavu před založením daemon threadu, jehož identita existuje jen v daném procesu. Zkouška použila stavové záznamy bez aktivních workerů. [Startup](../scan2cad_recovery/api.py#L68) · [Start workeru](../scan2cad_recovery/api.py#L2057) · [Resume a cancel](../scan2cad_recovery/api.py#L2293)

**Oprava a přejímka.** Vynutit jedinou serverovou instanci na workspace nebo persistentní vlastnictví úlohy s identitou pokusu a kontrolou v transakcích. Zachovat již potvrzený záměr zrušení. Jednoznačně označit stav po selhání startu workeru. Prověřit restart po každé hranici, opakovaný start, pád procesu před publikací, dva procesy s jedním úložištěm a pozdní výsledek z původního pokusu.

### 09 · Obecná CAD rekonstrukce může dokončit topologicky platný, geometricky chybný model

**Potvrzeno výpočtem na jednom párovaném případu.** Limulus s 2 000 body vytvořil `PRISMATIC_EXTRUSION`, jeden solid a stav `SUCCESS`. Shoda v toleranci 0,2 mm byla 1,25 %, symetrické RMS 14,36 mm. Univerzální engine v některých prvních větvích měří věrnost, v náhradních větvích exportuje po odlišných kontrolách. Cesta je v tomto rozsahu prokazatelně dostupná přes benchmark. Produkční Studio používá další rekonstrukční cesty. [Univerzální engine](../scan2cad_recovery/universal_cad_reconstruction.py#L628) · [Benchmark runner](../scripts/run_strict_large_benchmark.py#L397)

**Oprava a přejímka.** Sjednotit validaci všech strategií po reimportu STEP. Evidovat skutečný počet solidů, objem, topologii, odchylky v obou směrech, chybějící pokrytí, zdrojová data a důvod fallbacku. Pokud odpovídá jen povrch nebo je vstup neúplný, ponechat odpovídající revizní stav. Odděleně testovat přenos historie prvků do editovatelného CAD, booleany, tenké stěny, drážky, kapsy, díry a volné tvary. Pilot na nezávislém referenčním modelu a skutečném holduoutu.

### 10 · Benchmark měří dokončení, ale nedokládá kvalitu produkční cesty

**Potvrzeno reportem a opakováním případu.** Historický JSON s SHA-256 `8e9915872f4a3afa9fa2171b858f9478e27caf48bc35a7d4564ecd69500ec948` uvádí 24 výstupů s jedním solidem. Z 15 skórovaných případů je průměrná shoda 0,32 % a medián 0,15 %, dalších 9 případů má pouze reálný vstup bez párované reference. Všech 24 strategií v reportu je prázdných. Runner čte `reconstruction_strategy`, univerzální engine vrací `strategy`. Souhrn počítá „platné solidy“ z kladného `solid_count` a exit code kontroluje dokončení a chyby. [Vyhodnocení CAD](../scripts/run_strict_large_benchmark.py#L423) · [Souhrn](../scripts/run_strict_large_benchmark.py#L492) · [CLI brána](../scripts/run_strict_large_benchmark.py#L1039) · [Omezení referencí](../fixtures/large_scale_benchmark/organic/README.md)

**Oprava a přejímka.** Ukládat konkrétní strategii a fallback, hash exportu, nezávislý validační výsledek, míru subsamplingu, jednotky, kvalitu a čas jednotlivých fází. Oddělit benchmark engine a end-to-end produkčního importu. Stanovit schválené prahy podle rodiny a přesnosti referencí, zavést malou stabilní CI sadu a větší opakovanou matici mimo rychlý CI. Nedokončený případ, neodpovídající reference či neplatná geometrie musí být ve výsledku dohledatelné. Report zapisovat pod jedinečným ID s parametry a revizí, současný CLI přepisuje jednu pevnou cestu. [Zápis reportu](../scripts/run_strict_large_benchmark.py#L879)

### 11 · Velké reálné skeny končí před současným importem

**Potvrzeno validačním guardem.** `platanus_occidentalis_large_stress.ply` má 206 966 373 bajtů a vrací `FILE_SIZE_LIMIT`. Běžný import je omezen na 128 MiB, 500 000 vrcholů a 2 000 000 trojúhelníků. Benchmark má vlastní loader a explicitní subsampling, takže průchod velké fixture sám nedokládá průchod produkčním importem. V multi-scan merge vznikají sloučená pole před některými limity výstupu. [Intake limity](../scan2cad_recovery/upload_guard.py#L7) · [Benchmark loader](../scripts/run_strict_large_benchmark.py#L363) · [Multi-scan merge](../scan2cad_recovery/multiscan_workflow.py#L431)

**Oprava a přejímka.** Zachovat bezpečný limit běžné cesty a dát uživateli přesný důvod a cestu pro velký sken. Pokud je profil velkých skenů produktový požadavek, přijímat vstup do izolovaného úložiště s odděleným diskovým limitem, streamovat přípravu LOD a zachovat originál a jeho hash. Před alokací řídit celkový rozpočet dat více pohledů. Změřit 60k, 500k a 5M bodů a 2, 4 a 8 pohledů. Při redukci porovnat pokrytí, malé otvory a tenké detaily.

### 12 · Exportní a úložné cesty potřebují rozpočet paměti a zkoušky přerušení

**Staticky potvrzeno.** API drží celý ověřený artefakt v paměti. ZIP čte jednotlivé artefakty a současně skládá celý komprimovaný archiv v `BytesIO`. Studio dělá při kontrole SHA další převod celého blobu na `ArrayBuffer`. Store už umí po blocích ověřit hash a chrání neměnné názvy. Vynucený výpadek mezi publikací souboru a DB commitem může zanechat osiřelý soubor k auditu. [Store](../scan2cad_recovery/store.py#L180) · [ZIP](../scan2cad_recovery/api.py#L1540) · [Browser download](../web/app.js#L1614)

**Oprava a přejímka.** Pro velké soubory použít omezený staging nebo stream stejného ověřeného snapshotu. Zachovat ochranu před změnou mezi kontrolou hashe a servírováním. ZIP skládat na disk s kvótou. Proměřit velké exporty, pomalý disk, disk full, přerušení v okamžiku publikace, obnovení backupu a návrat k RAW. Osiřelé soubory evidovat a uklízet prokazatelně podle referencí s bezpečnou obnovitelností.

### 13 · GPU a AI potřebují měřenou koordinaci se současným runtime

**Částečně ověřeno.** Host má RTX 5070 Ti 16 GB. Scheduler koordinuje účastníky používající jeho SQLite rezervace. Externí GPU aplikace jsou pro něj poradní zátěž a ověření PID připouští zbylou rezervaci při znovupoužití PID. README uvádí volitelnou offline AI s potřebou nezávislé kontroly komunikace. Lokální Torch `2.12.1+cu130` se liší od uzamčené `2.13.0+cu130`. [Scheduler](../scan2cad_recovery/gpu_scheduler.py#L244) · [AI model manager](../scan2cad_recovery/model_manager.py#L223) · [Lock](../uv.lock#L1296) · [Offline politika](../README.md#L86)

**Oprava a přejímka.** Měřit obsazenost VRAM celého procesu i alokátoru a důvod CPU fallbacku. U testu současného Studio/CLI/MCP/AI provozu doložit skutečnou identitu používaného modelu, odmítnutí záměny, ukončení workerů a shodu numeriky po fallbacku. Rezervaci spojit s identitou pokusu a životností procesu tam, kde se projeví stale lease. Zahrnout provoz bez modelu a bez přístupu k síti. AI návrhy svázat s revizí, podklady a explicitním schválením změny.

### 14 · REST, MCP a CLI potřebují společnou přejímku stejného artefaktu

**Částečně ověřeno.** Výsledek pro otevřenou plochu a solid má sdílenou kategorizaci a testy. Runtime identita MCP hashuje jeden modul, takže změnu importovaného validátoru bez změny tohoto modulu rozliší pouze doplňková identita buildu. Historická kombinace nula solidů a kladný objem je samostatná stopa. Aktuální validátor takový stav odmítá na úrovni doménové klasifikace. [MCP runtime](../scan2cad_recovery/mcp_server.py#L82) · [Mechanismus identity](../scan2cad_recovery/runtime_identity.py#L10) · [Validace](../scan2cad_recovery/result_quality.py#L23)

**Oprava a přejímka.** Odvodit identitu produktu ze sestaveného manifestu včetně validačního modulu, nativní DLL a cílového runtime. Všemi vstupy ověřit jednu revizi a stejné hashe RAW/STEP: import více pohledů, potvrzená kalibrace, fotografie, návrh, rollback, nový kandidát, potvrzení a export. Samostatně porovnat otevřený STEP a validní solid, typy odpovědí, jednotky, chybové kódy a záměnu artefaktu. Zdroj a instalovanou distribuci ověřit samostatně.

### 15 · Wheel deklaruje univerzální kompatibilitu a README širší lock než skutečnost

**Potvrzeno čerstvým buildem a izolovanou instalací.** Vznikl `py3-none-any` wheel s `Root-Is-Purelib: true` a přibalenou x64 Windows DLL. README připouští novější Python, uzamčená konfigurace omezuje prostředí na Windows AMD64 a Python 3.11. Bez explicitního Pythonu zvolil `uv` ve fresh env verzi 3.14.6 a lock ji odmítl. Instalace se zadaným Pythonem 3.11 uspěla, `uv pip check` i tam hlásí chybějící `msvc-runtime` pro PyMeshLab. Stávající GPU venv má navíc konflikt závislostí Torch/setuptools, který v uzamčeném GPU prostředí ověřen nebyl. [Konfigurace a wheel](../pyproject.toml#L41) · [README](../README.md#L14) · [Python platform tags](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)

**Oprava a přejímka.** Vydávat správně označený Windows wheel nebo dodat nativní komponentu jako samostatný platformový balík a doložit smysluplný CPU fallback. Sjednotit README, metadata a lock se skutečně podporovanou maticí. V čistém prostředí ověřit instalaci s reálnými závislostmi, `uv pip check`, Studio, worker a nativní akceleraci. Při sestavení DLL svázat její zdroj, Rust lock a hash artefaktu. Audit našel shodu všech deseti exportovaných symbolů s deklaracemi ve zdroji. Stabilizovat také seznam souborů sdist. Při lokálním buildu navíc obsahoval existující generované `web/dist` a soubor `web/ts`. Čistá kopie build vstupů tyto položky do sdist nezařadila. Seznamy položek obou wheelů se shodovaly.

### 16 · Frontend CI vynechává existující regresi a distribuční matice se rozchází

**Potvrzeno.** Všech deset `tests/*.cjs` dalo 87 prošlých testů a 1 selhání. Test multi-scan vyhledává route v `api.py`, přesunutou do `routes/scans.py`. GitHub job vybírá jen pět souborů a tento test vynechá. TypeScript gate zahrnuje `web/ts` a deklarace, hlavní JavaScript obslouží syntax test, moduly pod `web/app` stávající CI smyčka míjí. Lokální CI používá `not browser`, GitHub `not browser and not distribution`. Široká Python sada odhalila sedm testů mířících na staré umístění implementace a chybějící popis operace OpenAPI. Paralelní změna opravila cíle testů i popis a cílené kontroly nového stavu prošly. [Regresní test](../tests/test_multiscan_resume.cjs#L118) · [Přesunutá route](../scan2cad_recovery/routes/scans.py#L191) · [CI](../.github/workflows/ci.yml#L40) · [Lokální CI](../scripts/run_local_ci.ps1#L119) · [TypeScript](../tsconfig.json)

**Oprava a přejímka.** Testovat přesunutou routu přes HTTP a UI chování, spouštět všechny Node testy a rekurzivní syntax kontrolu. Zavést samostatný job pro `distribution` se skutečným buildem a instalací. Lokální a vzdálené příkazy sjednotit. CI zaznamená vynechané testy s důvodem, GPU job skutečný device a build. Typové kontroly rozšiřovat po hranicích stavu a API, kde zachytí záměnu kandidáta a jednotek.

### 17 · Quest PCVR má důkaz syntetické geometrie, chybí reprodukovatelný headset build

**Částečně ověřeno.** Syntetický Python smoke prošel pro 15°, 30° a 45°. CI spouští Python geometrii a statické Unity kontrakty. Repo sleduje `Packages/manifest.json`; `packages-lock.json` není verzovaný. Skript očekává editor `6000.0.66f2`, dostupný editor na hostu je `6000.5.4f1`. Přejímka skutečného headsetu, optiky a runtime čeká. [Quest CI](../.github/workflows/pcvr-geometry.yml#L27) · [Unity build](../scripts/build_pcvr_windows.ps1#L19) · [Unity verze](../pcvr/ProjectSettings/ProjectVersion.txt) · [Quest postup](../pcvr/README.md#L96)

**Oprava a přejímka.** Uzamknout doloženou Unity/Meta/OpenXR konfiguraci a vytvořit build smoke z čisté kopie. Na Quest 3 ověřit kalibraci, orientaci obou kamer, kvalitu a latenci při natočení, ztrátu sledování, přerušení Linku, omezení fronty a paměti, obsluhu po reconnectu a uložení pozorování do správného projektu. VR i Studio musí zobrazovat skutečný stav kalibrace a původ výsledku.

### 18 · Licence, SBOM a bezpečnost vydaných závislostí potřebují jednu ověřitelnou stopu

**Potvrzeno pro Windows strom závislostí.** OSV mezi 247 veřejnými verzemi crates v normálním a build stromu Tauri našlo `url 2.5.8` s bezpečnostní opravou od 2.5.9. Dále označilo `rand 0.7.3` s podmíněným problémem a neudržované `instant 0.1.13` a `fxhash 0.2.1`. Dosažitelnost z běžných produktových vstupů nebyla ověřena. Python audit locku a npm audit doběhly bez zjištěných zranitelností v jejich rozsahu. [Zamčené url](../src-tauri/Cargo.lock#L3465) · [RustSec url](https://rustsec.org/advisories/RUSTSEC-2026-0592.html) · [RustSec rand](https://rustsec.org/advisories/RUSTSEC-2026-0097.html) · [RustSec instant](https://rustsec.org/advisories/RUSTSEC-2024-0384.html) · [RustSec fxhash](https://rustsec.org/advisories/RUSTSEC-2025-0057.html)

**Oprava a přejímka.** Aktualizovat `url` na opravenou verzi v locku, znovu sestavit desktop a ověřit lokální navigaci. Pro ostatní záznamy rozhodnout podle skutečně dostupných funkcí a cest. Registr uvádí výzkumné soubory s nekomerčními podmínkami a případy s neuzavřenou licencí. Inventář ručně uvádí jiné verze Trimesh a FastAPI než lock a obecnou offline deklaraci. Generovat SBOM a licenční výpis ze skutečného instalátoru, wheelu a sidecaru. Uzavřít původ a redistribuci fixture, modelů a binárek. Zavést pravidelnou RustSec kontrolu aktivních Windows závislostí. Na distribuci ověřit loopback, origin, oprávnění terminálu, workery a síťovou izolaci volitelných providerů. Migraci Tauri řešit s měřením startu a regresními testy desktopových toků. [Registr dat](../fixtures/dataset_registry.json#L52) · [Inventář](LICENSE_INVENTORY.md) · [Tauri v1](https://v1.tauri.app/)

## P2 — optimalizace a údržba

### 19 · Viewer, metrologie a multi-scan potřebují výkonnostní brány podle reálné zátěže

**Měřeno na místním syntetickém případu.** Pro 5 120 trojúhelníků a 400 bodů vyšlo indexované měření bod–síť 37,4 ms proti 548,3 ms u naivního, medián tří opakování po zahřátí. Největší rozdíl výsledků byl přibližně `3,6 × 10⁻¹⁵ mm`. Poměr přibližně 14,7× platí pro tento vstup. Ve vieweru může software fallback při manipulaci překreslovat každou změnu ukazatele a znovu promítat a řadit geometrii. Přínos jeho optimalizace zatím nebyl změřen. [Indexovaná vzdálenost](../scan2cad_recovery/metrology_benchmark.py#L295) · [Viewer draw](../web/viewer.js#L355) · [Pointer a wheel](../web/viewer.js#L752)

**Další práce.** Profilovat horké fáze podle tabulky níže. Zavést maximálně jeden render na frame, LOD při interakci a práci mimo UI vlákno pouze tam, kde profil ukáže přínos. U multi-scan oddělit cenu čtení, registrace a merge, u metrologie cenu přípravy indexu a samotné query. Sdílet mezivýsledky podle vstupního hashe, parametrů a verze algoritmu po ověření invalidace. U datasetu zaznamenávat pokrytí a chybu vedle času.

### 20 · Rozpracovaný refaktor potřebuje dokončení podle skutečných rozhraní

**Potvrzeno mapováním a statickou kontrolou.** Po dosavadních přesunech má API 3 075 řádků, MCP 6 309, general reconstruction 3 403 a Studio app 3 965. Kontrola `F401,F841` v produkčním Pythonu našla 113 hlášení o importech a 32 o proměnných, běžná Ruff brána povoluje jen `F821`. Rozměr souboru je signál pro orientaci. Konkrétní náklady jsou dvojí registrace událostí, rozdílný výběr kandidáta, různá pravidla fallbacku a testy závislé na fyzickém umístění routy. [Ruff nastavení](../pyproject.toml#L86) · [Aktuální refaktor](SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md) · [Rozhraní API](../scan2cad_recovery/api.py#L114)

**Oprava a přejímka.** Dokončit rozdělení po stabilních schopnostech. Nejdřív sdílená identita kandidáta/exportu a orchestrátor úloh, pak typované služby pro vstup, metrologii, Studio a MCP. Zachovat snapshot veřejných nástrojů, HTTP a perzistentních kontraktů. Nevyužité importy, proměnné, servisní obaly a staré packaging cesty čistit po ověření volajících včetně pluginů a dynamických symbolů. Rozsah úspor určit až po této kontrole. Dokumentace má jeden aktuální přehled stavu s odkazy na časově označené důkazy. README aktualizovat z nové baseline a starší výsledky ponechat v auditní historii.

## Přejímka celého produktu

| Oblast | Podmínka dokončení |
|---|---|
| Import, kalibrace a rámce | PLY/OBJ/STL s ověřenými i neznámými jednotkami, velké koordináty, nativní parser a shodné chybové stavy CLI/REST/MCP. Fyzické měřítko má doložený zdroj. Změna kalibrace invaliduje závislé návrhy. |
| Multi-scan, fotografie a anotace | Stejný díl 3–8 pohledů, slabý překryv, symetrie, špatný díl, odlišná hustota a chybný počáteční pose. Kalibrované fotografie a reprojekce se skutečným ROI a zakrytím. Označení 2D/3D, poznámky a změny se obnoví po restartu a zneplatní po změně zdroje. |
| Čištění a doplnění | Šum, stojan, cílené odebrání a návrat k RAW. Důkaz zachování tenké hrany, díry a úmyslné asymetrie. Pro mirror/rotational opravy doložit dostatečné pozorované pokrytí a chování v neznámých oblastech. |
| CAD, nativní editace a Design Around | Kontrolované rozměry a topologie po reimportu STEP, nezávislé řezy, rozlišení editovatelného feature stromu, otevřené plochy a tessellace. Úpravy z 3D výběru s revizí, uzamčením parametru a potvrzením. Návrh kolem skenu s nezávislou kolizní kontrolou. |
| Studio a alternativní vstupy | Basic a Advanced v instalované aplikaci, klávesnice a focus, změna DPI, resize a WebGL context restore. Uložený projekt, výběr kandidáta, správné exporty, historie, restart a rollback. MCP/REST/CLI pracují se stejnou identitou kandidáta a potvrzení. |
| Data, bezpečnost a provoz | Migrace a obnova produkčně velké workspace, read-only integrita, konflikty revizí, procesní strom a simulace poruchy. Samostatně ověřit zamčenou instalaci a skutečně offline provoz včetně volitelné AI. |
| Quest PCVR | Reprodukovatelný build, skutečné zařízení, kalibrace, ovládání, bezpečný reconnect, neověřená pozorování a jasný vztah ke schválené geometrii. |
| Vydání | Finální identita artefaktu, původ/licence a SBOM, čistá Windows VM, distribuce a podpůrná dokumentace. Samostatný fyzický Ferret/CMM důkaz. |

## Měřicí plán

Na tomto hostu je Ryzen 7 7800X3D, přibližně 32 GB RAM a RTX 5070 Ti s 16 GB VRAM. Zopakovat na referenčním Windows PC s deklarovaným minimem 8 GB RAM a bez GPU. Výkonnostní limity schválit po baseline. Pro chyby, ztrátu původu a nesprávně potvrzenou geometrii platí nulová tolerance.

Zdrojový benchmark dokončil pět opakování na každé velikosti. Uváděný P95 je orientační vzorek této konfigurace během auditu. CPU kNN zpracoval celé mračno, GPU dotazoval 512 bodů proti celé sadě. GPU vzdálenosti i indexy odpovídaly CPU oraclu pro jeho dotazy. Špička alokátoru GPU při 500 000 bodech byla 66,01 MiB. Tyto hodnoty pokrývají dílčí algoritmy. [Benchmark](../scripts/benchmark_performance.py#L75)

| Body | Náhled LOD P95 | CPU kNN P95 | CPU kNN s cache P95 | GPU dlaždice P95 |
|---:|---:|---:|---:|---:|
| 10 000 | 37 ms | 17 ms | 17 ms | 14 ms |
| 100 000 | 210 ms | 213 ms | 215 ms | 130 ms |
| 500 000 | 234 ms | 1 300 ms | 1 203 ms | 644 ms |

| Scénář | Měřit a ověřit |
|---|---|
| Studený start, teplý start a první 3D náhled | Čas k interakci, první progress, P50/P95 na dané konfiguraci, počet běžících procesů a jejich ukončení. Zdroj, wheel a instalátor měřit zvlášť. |
| Upload 60k, 500k a 5M bodů, produkčně velká síť | Propustnost, špička RSS celého procesního stromu, dočasné místo, čekání lehkého API při uploadu, odezva cancel a dobíhání. Pro vyšší objem doložit přijetí nebo řízené odmítnutí. |
| Multi-scan 2/4/8 pohledů, čištění a CAD | Čas a paměť fází, pokrytí, p95 a maximum odchylky, zachování otvorů a stěn, počet ručních oprav. Srovnat CPU a GPU ve shodné toleranci. |
| Studio 3D na GPU a software fallbacku | P95 času snímku, latence výběru a posunu, počet dlouhých úloh UI, odpojení a obnovení WebGL, velikost náhledu a vizuální zachování detailu. |
| Průběžná práce CAD + AI, export a backup | Špičky RSS/VRAM/disku, čekání na rezervaci, důvody fallbacku, numerickou shodu výstupů, odpovědi při přerušení a neporušenou historii revizí. |

**Pořadí práce.** Nejdříve 01–04 a regresní testy. Potom identita artefaktu, běh úloh a sjednocení CI. Dále geometrická kvalita a výkonnostní baseline. Současně připravit Ferret, CMM, Quest a clean-VM důkazy pro finální přejímku. Ostatní refaktor provádět po doložených hranicích až s ochranou současných toků.

## Ověření v této relaci

- Celá sada `-m "unit or integration"` bez testmon selekce **2 004 passed, 8 failed, 5 skipped**, 44 podtestů, 29m19s. Sedm pádů odpovídalo starým cílům mocků zjednodušení sítě a hledání textu rout fotopózy. Osmý pád způsobilo chybějící pole `description` v operaci `frame/register`. Starší kopie testů reprodukovala všech sedm pádů z topologie a fotopózy. SHA-256 JUnit `54308c774ec71a6729f56f0bfbb2dbfed7cbef4bf686d8446fa02fd6f1b6e722`.
- Následné cílené kontroly po paralelních úpravách **42 passed** pro topologii, fotopózu, kontrakty a API tok. Zkouška souběžného potvrzení a snapshot OpenAPI **2 passed**. Širší topologické a rekonstrukční kontroly **98 passed**. Celý běh unit/integration po těchto změnách zatím neproběhl.
- Python cíleně na REST/MCP kontrakty, distribuci zdroje, výsledkovou semantiku, benchmark a Quest. **148 passed**, 44 podtestů. Použit Python 3.11.9 ze stávajícího venv.
- Cílené běhy MCP včetně stdio, pozastavení a obnovení a metrologie/DXF **23 passed**. Plná sada `-m gpu` **265 passed**. Na RTX 5070 Ti samostatně prošla CUDA tensorová operace. GPU běh používá místní Torch 2.12.1.
- Chromium `-m browser` **89 passed**. Samostatná sada `-m "e2e and not browser and not distribution"` **67 passed**. Obě bez testmon selekce.
- Frontend `npm run typecheck` a rekurzivní `node --check` prošly. Všech 88 Node testů dalo **87 passed, 1 failed**. `npm audit` hlásí 0 zranitelností.
- Python `ruff check .` a 36 souborů v mypy matici CI prošlo. Nadstandardní diagnostika `F401,F841` je popsaná v nálezu 20. `uv lock --check --offline` prošlo. `uv audit --locked --preview-features audit-command` hlásí 0 známých zranitelností a rizikových stavů v 109 balících.
- Rust `fmt` pro oba projekty, `clippy -D warnings`, **9 testů** geometrického jádra a `cargo check --locked --offline` pro Tauri prošly. Tauri check dokládá kompilaci, přejímací instalace je samostatná brána. Quest Python stereo a pose smoke prošly na syntetických datech.
- Wheel a sdist prošly buildem z izolované kopie vstupů. V samostatném zamčeném CPU prostředí s Pythonem 3.11, bez Torch a mimo zdrojový strom odpověděly Studio, `app.js`, layout a autorizované API verze HTTP 200. Nativní DLL byla dostupná. Instalované CLI vyexportovalo syntetickou destičku. Opětovný import STEP potvrdil jeden validní solid o objemu 15 607,301 mm³. Geometrická přejímka kandidáta zůstala `INSUFFICIENT_DATA`. Kontrola závislostí hlásí viz nález 15. PyInstaller reprodukoval chybu z nálezu 01.
- Nezávislé krátké reprodukce použily izolovanou SQLite, živé ASGI handlery, dočasné artefakty a jeden párovaný organický CAD vstup. Celý organický benchmark nebyl přepočítán. Historický report byl ověřen hashem a uvedeným obsahem. Repozitářový privacy skript prošel nad 1 370 sledovanými soubory a jeho sadou vzorů a ignore pravidel.

**Rozsah a mezery.** Audit pokrývá hlavní produktové a provozní toky s prioritou na vstupní, perzistentní a validační hranice. Jednotlivé geometrické rodiny, všechny větve UI, experimentální AI modely, každá fixture a každý řádek historických auditů neměly individuální přejímku. Chybí finální Windows instalátor a čistá VM, fyzický Ferret/CMM, živý Quest 3, produkční síťová izolace, měření souběhu s externí AI, cloudové CI pro tuto pracovní kopii a audit závislostí posledního instalátoru. Lokální Hub MCP a jeho Agent OS API v relaci nejsou vystavené. Hodnocení používá nativní Git a příkazové kontroly, stav úlohy je v Codex goalu.
