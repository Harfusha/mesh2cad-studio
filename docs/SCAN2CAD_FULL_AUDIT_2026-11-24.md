# Scan2CAD Studio — úplný audit

> Datovaný podklad, nikoli aktivní backlog. Zbývající práci udržujte v [živém plánu](PLAN.md).

**24. listopadu 2026 · 45 položek auditu · `NOT_RELEASED`**

Audit pokrývá backend, REST, MCP, CLI, Studio, nativní geometrii, Windows balení, Docker, FreeCAD, výrobu, Quest, AI, fixture, metrologii, dokumentaci a CI. Výchozí zátěž je jeden operátor s možným souběhem Studia, MCP, CAD workerů, lokálního modelu a Questu. [Předchozí audit](SCAN2CAD_AUDIT_2026-11-24.md) · [Plán dokončení](SCAN2CAD_COMPLETION_PLAN.md) · [Auditní stopa](SCAN2CAD_AUDIT_TRACEABILITY.md)

Kontrolovaný stav vychází z HEAD `a2c2b3e440b177e6cd64665b8c7c8e9873d2a876` a obsahuje **1 431 souborů**. Z toho 1 370 sledovaných a 61 nesledovaných mimo Git ignore. Před testy jsem kopii izoloval a ověřil SHA-256 každého souboru. Otisk manifestu je `2938bc4718d32a178d91d533a43cd5170ace2b23280a58e46a20247802b07020`. Volitelné ignorované benchmarkové soubory mají vlastní ověřenou sadu. Cache, místní modely, historické binárky a virtuální prostředí sloužily podle potřeby jako vstupy k odděleným kontrolám. [Evidence po souborech](../evidence/scan2cad_full_audit_2026-11-24.json)

**Stop podmínky vydání.** Opravit spuštění kódu přes CAD integrace, vyhodnocování metrologie a výroby, Windows balení i čisté CI. Doplnit přejímku současného instalátoru, Ferret a nezávislé metrologie. Až potom uzavřít průchod na konkrétní revizi, hashích a hardwaru. Dopad novějších oprav je uveden na konci.

## Převzaté nálezy 01–20

Čísla odpovídají detailům v prvním auditu. Stav zohledňuje aktuální izolovanou kopii, nové testy a stejné zdrojové cesty. [Důkazy a postupy reprodukce](SCAN2CAD_AUDIT_2026-11-24.md)

| Číslo | Priorita a závada | Aktuální stav a podmínka opravy | Zdroj |
|---|---|---|---|
| 01 | P0 Windows PyInstaller spec | **Zopakováno oficiálním release skriptem.** Wheel vznikl. PyInstaller hledá DLL pod `packaging/scan2cad_recovery` a končí. Opravit všechny tři cesty a prověřit frozen server mimo repo. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L13) |
| 02 | P0 Metrologie bez důkazu hlásí PASS | **Zopakováno z čerstvého wheelu.** JSON při nule měření vrátí PASS a 100 %. CLI počítá ISO třídu porovnáním parametrů se sebou. Ověřit nedostupné, neplatné a skutečně párované důkazy pro REST, HTML a CLI. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L19) |
| 03 | P0 Výběr kandidáta a heatmapa | **Zopakováno z čerstvého wheelu.** Pro kandidáta B report vrátí RMS 0,25 mm z validace A. Heatmapa na rovné ploše vrátí RMS 14,1421 mm místo hodnot nejvýše 0,02 mm. Používá vrcholy a v náhradní cestě surový sken bez kalibrace. Vázat výstupy na kandidáta a počítat ortogonální odchylky. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L27) |
| 04 | P0 G-kód a DFM | Studio nabízí DXF jako `.gcode` a nepodložené DFM. Odebrat zavádějící tlačítko a stavy, dokud neprojdou skutečné výrobní kontroly a validace obsahu. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L35) |
| 05 | P0 Windows, Ferret a CMM přejímka | **Zopakováno 15/15 syntetických porovnání a 0/15 nezávislých fyzických.** Aktuální instalátor sestavit, ověřit na čisté VM včetně restartu a procesního stromu. Doplnit reálné pohledy Ferret a samostatnou fyzickou přejímku. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L41) |
| 06 | P1 Dvojí routa historie a jednorázový stream | **Zopakováno na 132 operacích.** `events` a `project_events` sdílejí stejnou metodu a URL, první vrací `detail`. Sjednotit typ odpovědi, doplnit kurzor a test odběru po připojení. Novější pracovní delta odstranila duplicitní registraci. Zbývá stream a případná kompatibilita odpovědi. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L49) |
| 07 | P1 Upload blokuje event loop | Synchronní parse, SQLite a publikace běží v async handleru. Změřit lehké API a cancel při velkém uploadu a použít omezený worker. Stejně prověřit Quest ingest. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L55) |
| 08 | P1 Restart a vlastnictví CAD jobu | Startup maže záměr zrušení a obnovuje stav bez identifikace původního workeru. Zavést jednoho vlastníka workspace nebo perzistentní revizi pokusu, potom izolovaně ověřit pád a souběh. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L61) |
| 09 | P1 Univerzální rekonstrukce a věrnost | Známý párovaný Limulus dává solid se shodou 1,25 %. Vyžadovat stejný validační kontrakt u všech CAD strategií a fallbacků, včetně reimportu a pozorovatelnosti. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L67) |
| 10 | P1 Benchmark kvalita a trasovatelnost | Počty dokončení a solidů vyžadují samostatná geometrická kritéria. Strategii engine report ztrácí. Přidat JUnit/JSON důkaz po případu, původ a nezávislý oracle. Viz 30. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L73) |
| 11 | P1 Velký sken a multi-scan alokace | Hranice 128 MiB/500k vrcholů a vstup 206 966 373 bajtů zůstávají. K velkým skenům přidat bezpečnou diskovou cestu a měřit 2/4/8 pohledů. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L79) |
| 12 | P1 ZIP, disk a paměť | Celé artefakty a ZIP v paměti zůstávají. Oddělit hashovaný snapshot, stream a staging s kvótou. Prověřit pád mezi publikací a DB commitem, disk full a obnovu. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L85) |
| 13 | P1 GPU/AI koordinace | **Vzniklo přesné prostředí Torch 2.13.0+cu130; CUDA běží.** Běžný testovací DB má závislost na sdílených rezervacích. Viz 31. Živá jedno-tokenová inference `qwen2.5-coder:3b` a měření VRAM v aktuální release bráně prošly. Nápor více nezávislých providerů zůstává k přejímce. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L91) |
| 14 | P1 Parita REST/MCP/CLI | OpenAPI snapshot sedí a seznam MCP má 87 nástrojů. Identita MCP stále hashuje hlavně vstupní modul. Dovést společné potvrzení, identitu artefaktů a plný scénář skutečného vstupu. Viz 21 a 26. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L97) |
| 15 | P1 Wheel a podpora Pythonu | Oficiální build stále vyrábí `py3-none-any` s Windows DLL. Fresh locked CPU i GPU environment vznikly. `uv pip check` v GPU venv hlásí chybějící `msvc-runtime` pro PyMeshLab. Ujasnit platformy a metadata. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L103) |
| 16 | P1 Neúplné frontend CI | **Zopakováno 87/88.** CI vynechává selhávající `test_multiscan_resume.cjs`, který kontroluje text původní routy. Rozšířit test discovery a ověřovat routy živým kontraktem. Viz 22. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L109) |
| 17 | P1 Quest PCVR | **26 C# souborů prošlo Roslyn syntaxí, syntetická stereo sada prošla.** Exact build zastaví chybějící Unity `6000.0.66f2`. Potřeba uzamčené sestavy a skutečné kamery, kalibrace, synchronizace a ovládání. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L115) |
| 18 | P1 SBOM, závislosti a licence | Python a npm audity bez zjištěné zranitelnosti v jejich rozsahu. Rust Windows závislosti mají samostatné advisories. Doložit opravu `url`, licence a SBOM konkrétních distribuovaných souborů. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L121) |
| 19 | P2 Odezva a výkon | Lokální mikroměření bod–trojúhelník a předchozí LOD/kNN mají reprodukovatelnou metodiku. Navázat měřením studeného startu, vieweru, datových rozpočtů a úplného CAD toku. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L129) |
| 20 | P2 Rozpracovaný refaktor | `api.py` má 3 075 řádků, `mcp_server.py` 6 309 a `web/app.js` 3 965 v základní kopii. Pokračovat po doménách kandidát, worker, export, cal/registrace a validace. Pokrýt každé veřejné rozhraní a odstraňovat reálně mrtvé větve. | [Detail](SCAN2CAD_AUDIT_2026-11-24.md#L135) |

## Nové blokátory a provozní nálezy

### 21 · P0 Surový CAD Python se přes MCP spouští v procesu služby

**Důkaz.** Kontrolovaný test s nahrazeným workerem ukázal, že `cad_compile_script` zavolá kompilátor i s neexistujícím projektem. Veřejná signatura nemá potvrzení. Skutečný worker používá přímý `exec`. REST vyžaduje potvrzení, ale jeho procesový timeout řeší délku běhu a práva procesu neomezuje. SSE v použité konfiguraci poslouchá na loopbacku a má ochranu proti DNS rebindingu. Tuto hranici je nutné zachovat. [MCP](../scan2cad_recovery/mcp_server.py#L3088) · [Worker](../scan2cad_recovery/cad_worker.py#L302) · [REST](../scan2cad_recovery/api.py#L2582)

**Oprava.** Agentické cesty směrovat na validovaný CAD IR. Surové skripty, pokud zůstanou, musí mít explicitní akci pro důvěryhodný vstup, scope projektu a hash kódu, izolovaný proces s omezenými IO právy a procesní strom. Selhání autorizace či revize musí přijít před workerem. Přejímka vyžaduje neprovedení workeru bez podmínek a kontrolovanou ukázku validní konstrukce.

### 22 · P0 Čistý Rust job závisí na lokálním sidecaru

**Důkaz.** `cargo check --locked --offline` v izolované kopii selhal na `path matching binaries/scan2cad-server-x86_64-pc-windows-msvc.exe not found`. Dev build na původním hostu s existujícím sidecarem dříve prošel. Git obsahuje signaturu `externalBin`, výsledný soubor je ignorovaný. CI spouští Rust check na samostatném runneru bez kroku sestavení sidecaru. [Tauri konfigurace](../src-tauri/tauri.conf.json#L47) · [CI job](../.github/workflows/ci.yml#L73)

**Oprava.** Pro CI použít samostatnou ověřenou cestu kompilace shellu s explicitním build vstupem nebo sestavovat sidecar v návazném jobu. Release musí vždy převzít autentický hashovaný artefakt pro daný target. Přejímka na čistém runneru s prázdným targetem a bez lokálního `src-tauri/binaries`.

### 23 · P0 CMM program certifikuje jediný syntetický bod a ignoruje asymetrickou toleranci

**Důkaz.** Bod s odchylkou +0,09 mm při mezích −0,10/+0,03 mm vrátil `PASS`, `certified=true` a připsal mu výchozí přístroj Zeiss Prismo a ISO 10360-8. Algoritmus používá normu vektoru a maximum absolutních mezí. Obě meze se tak sloučí do symetrického pásma. ISO 10360-8 se podle ISO věnuje přejímce a opakovanému ověřování výkonu konkrétních souřadnicových měřicích systémů. [CMM výpočet](../scan2cad_recovery/cmm_inspector.py#L59) · [ISO 10360-8](https://www.iso.org/standard/54522.html)

**Oprava.** Odlišit směrovou veličinu s asymetrickou mezí a prostorovou vzdálenost s jediným limitem. Vyžadovat konečné hodnoty, správné jednotky, identitu přístroje a doložený protokol. Výpočet vrací stav kontroly tolerance a rozsah vzorku. Přijetí a certifikační atribut musí být zvlášť vázané na ověřený externí důkaz.

### 24 · P0 3MF export přijme vadnou geometrii a ztrácí vazbu na projekt

**Důkaz.** REST vrátil 200 pro chybějící projekt a vytvořil 3MF se třemi vrcholy a trojúhelníkem odkazujícím na index 9. Obyčejný název `Část` i nečíselný údaj v souřadnicích vyvolaly 500. Funkce pouze ověřuje neprázdnost, konverze NumPy stojí mimo obsluhu očekávaných chyb. 3MF referencuje vrcholy podle jejich indexů. [REST 3MF](../scan2cad_recovery/api.py#L3024) · [Zápis formátu](../scan2cad_recovery/threemf_export.py#L39) · [Specifikace 3MF](https://github.com/3MFConsortium/spec_core/blob/master/3MF%20Core%20Specification.md)

**Oprava.** Pro výrobní export používat ověřený artefakt konkrétního kandidáta, prověřit jednotky, konečnost, indexy, reprezentaci sítě, velikost a podporovanou topologii. Pojmenování přes bezpečný Unicode attachment. Přidat akceptační test importu do podporovaného sliceru a odmítnutí otevřených nebo chybných případů podle capability.

### 25 · P1 Docker má tři nezávislé blokátory

**Důkaz.** Skutečný build selhal na chybějícím `libgl1-mesa-glx` v použitém `python:3.11-slim`. Oddělený Linux build s uzamčeným `uv 0.11.30` selhal na podporovaných prostředích locku pro Windows AMD64 Python 3.11. `uvicorn --factory` navíc dostává továrnu vyžadující `data_dir` a `token`, ale recipe je nepředává. Docker navrhuje naslouchat na všech rozhraních, desktopový kontrakt předpokládá loopback. [Dockerfile](../Dockerfile#L2) · [Lock konfigurace](../pyproject.toml#L41) · [Factory](../scan2cad_recovery/api.py#L114)

**Oprava.** Potvrdit, zda Linux je udržovaná experimentální distribuce. Pokud ano, zavést doložený Linux lock, uzamčenou základnu a vlastní start s explicitní cestou, tokenem, bezpečnou vazbou a smoke. Jinak vyřadit zastaralý Dockerfile a sjednotit README s reálným rozsahem.

### 26 · P1 Report CAD skriptu potvrzuje STEP round-trip bez reimportu

**Důkaz.** Worker zkontroluje živý OCC tvar a zapíše STEP/STL. Do validace vloží `step_roundtrip=True` a předpokládaný analytický objem rovný naměřenému. Kanonizace je textová a geometry reimport neprovádí. REST fast-live metrologie navíc čte poslední sken podle projektu, z neznámého měřítka vyrobí faktor 1 a porovnává vzorek proti vrcholům STL. [Worker report](../scan2cad_recovery/cad_worker.py#L321) · [REST metrologie](../scan2cad_recovery/api.py#L2606) · [Kanonizace](../scan2cad_recovery/step_canonicalizer.py#L9)

**Oprava.** Validaci aktualizovat až po nezávislém reimportu právě zapsaných bajtů. Změřit topologii a objem podle doložených referencí. Hodnocení skenu svázat s hashovými vstupy, kalibrací a rámcem. Chybějící nebo zkorumpovanou referenci vrátit jako vyhodnotitelný stav chyby.

### 27 · P1 FreeCAD makro nemá bezpečný tok a generuje jinou geometrii

**Důkaz.** Popsané spuštění synchronizace v makru pouze vypíše inicializaci. Funkce má natvrdo nastavený port a spouští obsah odpovědi v procesu FreeCAD bez ověření hashe. Generátor skládá obecné Part objekty, vkládá výchozí rozměry a na závěr zapisuje jeden `Part::Feature`. Operace bez vlastní větve se zahodí a otvory řežou pouze první těleso. Technicky deklarovaný živý parametrický strom z toho nevzniká. [Makro](../scripts/freecad_bridge_addon.py#L17) · [Převod prvků](../scan2cad_recovery/cad_bridge.py#L37) · [Výsledný objekt](../scan2cad_recovery/cad_bridge.py#L95)

**Oprava.** Vázat přenos na konkrétního kandidáta a jeho validaci. Přenášet data nebo ověřený export, který FreeCAD bezpečně otevře. Nepodporované operace a rozdílné rozměry zastavit. Přejímka FreeCAD zahrne otvory, více těles, ukončenou transakci, aktualizaci a změnu nativního parametru.

### 28 · P1 Slicer dispatch ignoruje projekt a původ souboru

**Důkaz.** Bez existujícího projektu prošel neškodný dry-run s dočasným souborem mimo workspace. Endpoint používá přímo `model_path`; následný dispatch podporuje i systémový handler souboru. `DISPATCHED` potvrzuje předání požadavku. [REST dispatch](../scan2cad_recovery/api.py#L3011) · [Slicer proces](../scan2cad_recovery/slicer_integration.py#L106)

**Oprava.** Běžné předání omezit na schválený STEP/STL/3MF identifikované revize a známý podporovaný nástroj. Obecný výběr lokálního souboru vést samostatnou uživatelskou akcí. Chyby startu a chybějící slicer vracet předvídatelně. Přejímka prověří scope, příponu, Unicode názvy a chování bez instalovaného sliceru.

### 29 · P1 Alternativní odinstalace maže celý předaný adresář

**Staticky potvrzeno.** Argument `--dir` se předává rovnou odinstalaci se `shutil.rmtree(..., ignore_errors=True)`. Vygenerovaný skript rovněž maže celý obsah. Kontrola vlastnictví, manifest odstraněných položek a rozlišení uživatelských dat chybí. Jde o existující alternativní bootstrap vedle oficiálního Tauri balení. [Bootstrap uninstall](../scripts/installer_bootstrap.py#L114) · [Přímá CLI odinstalace](../scripts/installer_bootstrap.py#L138) · [Alternativní packaging](../scripts/package_windows.py#L1)

**Oprava.** Zvolit jedinou podporovanou instalační cestu. Pokud bootstrap zůstane, zapisovat ověřený instalační marker a odstraňovat pouze manifestem spravované položky. Neznámý cíl nebo soubory zanechat. Otestovat netknutý vlastní obsah v izolované dočasné složce. Audit odinstalaci nespouštěl.

### 30 · P1 Výchozí benchmark žádá soubory dostupné jen na autorském počítači

**Důkaz.** Čistá kopie má 114 ze 126 hashovaných referencí hlavní sady a všechny vstupní párované i reálné organické skeny. Chybí 12 hlavních referencí a pět dvojic organických referencí OBJ/PLY. Všech 22 souborů se shodným hashem bylo dostupných v ignorovaném adresáři původní workspace. Pro všech 164 kontrolovaných referencí a skenů seděly hashe po dohledání declared scope; 142 bylo přímo v auditované kopii. Běžící cleaning v samostatné kopii dokončil 342/378 hlavních případů a 9/24 organických. [Registr](../fixtures/strict_large_benchmark_registry.json) · [Organický manifest](../fixtures/large_scale_benchmark/organic/SCAN_MANIFEST.json) · [Benchmark CLI](../scripts/run_strict_large_benchmark.py#L956)

**Oprava.** Zavést veřejně reprodukovatelný profil s dostupnými licencovanými vstupy a zvlášť místní rozšíření. Preflight musí vypsat chybějící soubory před drahým výpočtem. Produkční benchmark potřebuje ID běhu, hashe zdrojů a odvozenin, kontrolu jednotek a limity času každého případu. Přejímka porovná čistý checkout a úmyslně rozšířený profil.

### 31 · P1 GPU regresní testy závisí na hostu a živé rezervaci

**Důkaz.** Na skutečné RTX 5070 Ti s uzamčeným Torch 2.13.0+cu130 prošlo 263/265 testů. Test GGUF očekává příponu lokálního souboru. Čistá kopie našla podporovaný Ollama blob bez přípony. Test dvou rezervací používá výchozí sdílenou DB. S vlastní DB prošel, s živou kontrolovanou rezervací 768 MiB zopakoval `cpu,cpu` místo `cpu,cuda`. To odpovídá snížené dostupné kapacitě. [GGUF detekce](../scan2cad_recovery/model_manager.py#L191) · [Model test](../tests/test_model_manager.py#L286) · [Rezervační test](../tests/test_performance_and_scheduling.py#L143) · [SQLite rezervace](../scan2cad_recovery/gpu_scheduler.py#L77)

**Oprava.** Unit test modelu postavit na řízené fixture, formát a ověřený digest ověřovat mimo název souboru. Real-runtime test označit a spouštět s doloženým modelem. Souběhový test izolovat od existujících rezervací a samostatně ověřit fallback při řízené zátěži.

### 32 · P1 Octree API nemá produkčního výrobce dat

**Důkaz.** Obě routy čtou `octree.json` a dlaždice z adresáře projektu. V aplikačním zdroji vzniká instance builderu pouze v getteru. Aktivní build octree v dohledaných voláních zajišťují testy ruční přípravou dat. [Octree routy](../scan2cad_recovery/api.py#L3040) · [Builder](../scan2cad_recovery/pointcloud_octree.py#L112) · [Ruční příprava fixture](../tests/test_new_features_api.py#L112)

**Oprava.** Pokud produkt skutečně potřebuje streamované LOD, vytvořit octree z importovaného a ověřeného skenu jako bounded job. Vázat na hash zdroje, jednotky, verzi a kvótu. Jinak capability skrýt. Zkouška začíná běžným uploadem a končí správnou dlaždicí po restartu.

### 33 · P1 DFM geometrické heuristiky nedokládají výrobu

**Důkaz.** Obyčejný kvádr s kolmými stěnami vrací `moldable_injection=true`. Maska úkosu vynechá úhel 0°. Plochu dna přitom vyhodnotí jako převis vyžadující podpěru, protože nepoužívá kontaktní rovinu. Kontrola CNC hledá konkávnost podmínkou úhlu většího než π a reportuje z odvozeného počtu obecných varování. [DFM výpočet](../scan2cad_recovery/dfm_analyzer.py#L59)

**Oprava.** Vyžadovat orientaci, stavební a dělicí rovinu a validní povrch. Dělat kontrolu po procesech, včetně skutečné konkávnosti a lokální tloušťky. Výstupy označit jako jednotlivá měření nebo doporučení s rozsahem. Otestovat kvádr, převis, nulový úkos, dutinu, tenkou stěnu a otevřenou plochu.

### 34 · P1 PMI exporter hlásí EXPORTED i nad vstupem bez formátu STEP

**Důkaz.** Obyčejný soubor s diagnostickým textem a jediným calloutem vrátil `EXPORTED` a `pmi_count=1`. Výstup neměl hlavičku STEP. Funkce přepisuje hlavičku a dopisuje entity jako text, platnost schématu a vazbu na skutečné geometrické prvky nekontroluje. [PMI export](../scan2cad_recovery/step_pmi_exporter.py#L34) · [Návratový stav](../scan2cad_recovery/step_pmi_exporter.py#L124)

**Oprava.** Pokud se PMI dodává jako capability, načíst skutečný STEP, zapisovat anotace podporovanou knihovnou a oddělit textové poznámky od sémantických vazeb. Doložit čitelnost a shodu PMI v nezávislém editoru. Do té doby držet návrh anotací ve strukturovaném reportu.

### 35 · P1 Segmentace ze skupiny bez souvislosti vyrobí jeden díl

**Důkaz.** Čtyřicet izolovaných bodů 10 mm od sebe při toleranci 1 mm vrátilo `ASSEMBLY_SEGMENTED` s jedním tělesem. Pokud žádný klastr nesplní minimum, kód zabalí všechna data do jednoho klastru. U hustého klastru navíc každá expanze znovu vrací sousedy a odebírá první prvek Python seznamu. [Segmentace](../scan2cad_recovery/assembly_separator.py#L47) · [Volající pipeline](../scan2cad_recovery/unified_pipeline.py#L33)

**Oprava.** Zavést stav nedostatečné evidence a vykázat nezatříděné body. Ověřit volbu radiusu vůči měřítku a hustotě a měřit záměrně husté oblasti. Optimalizovat frontu a počet kandidátních dvojic podle naměřeného profilu.

### 36 · P2 Běžné neplatné vstupy skončí interní chybou

**Důkaz.** REST odmítl bez přihlášení všech 128 chráněných operací. Neascii hodnota v Bearer hlavičce skončila 500 v porovnání `hmac.compare_digest`. Více geometrických handlerů konvertuje netypované hodnoty mimo blok zpracování chyby. Stejný vzor porovnání používá WebSocket terminálu. [HTTP auth](../scan2cad_recovery/api.py#L154) · [WebSocket auth](../scan2cad_recovery/api.py#L2676) · [Příklad numerického endpointu](../scan2cad_recovery/api.py#L2972)

**Oprava.** Definovat striktní typ vstupů a dekódovat token jako povolenou ASCII reprezentaci před konstantním porovnáním. Neplatný doklad má vrátit řízené odmítnutí. Dovolená geometrie projde Pydantic kontraktem a má explicitní stropy tvaru, hodnot a velikosti.

### 37 · P1 CLI fyzické přejímky vrátí úspěch se syntetickým souborem

**Důkaz.** Čerstvá validace reprodukovala `all_accepted=true`, 15/15 geometrií, `dataset_class=synthetic`, `physical_evidence_status=UNVERIFIED` a 0 nezávislých skenů. CLI pojmenované jako fyzická přejímka odvozuje návratový kód z `all_accepted`. Samostatná release brána při stejné fixture vykazuje správně nulu. [CLI](../scripts/run_acceptance_validation.py#L7) · [Validační stav](../scan2cad_recovery/acceptance_validator.py#L380) · [Release politika](../scan2cad_recovery/release_gate.py#L293)

**Oprava.** Příkazy pro syntetickou geometrii a fyzickou přejímku musí mít přesně odpovídající názvy, datové stavy a návratové kódy. Schéma a test ověří, že CI nikdy nepřevezme syntetický PASS jako fyzický důkaz.

### 38 · P2 STEP kanonizace přepisuje datum i mimo hlavičku

**Důkaz.** Deterministický přepis času se aplikuje na celý soubor. Test s poznámkou s časovým údajem na konci korektního STEP změnil její text. Rovněž se natvrdo zapisuje verze translátoru 7.9. Identita konstrukčního obsahu a provenance mají různou životnost. [STEP kanonizace](../scan2cad_recovery/step_canonicalizer.py#L9)

**Oprava.** Normalizovat výlučně známá proměnlivá pole generované hlavičky, uchovat původní metadata a skutečnou verzi kernelu. Porovnat časy buildu při totožné geometrii a ověřit zachování uživatelských a produktových polí.

### 39 · P2 Git nese lokální coverage databázi a nejednotné důkazy o bězích

**Důkaz.** Sledovaný `.coverage` je SQLite snapshot s devíti absolutními cestami. Historické release JSON mají různé tvary a část z nich postrádá revizi na nejvyšší úrovni. Lokální privacy skript prošel nad celým sledovaným seznamem a vlastní sadou vzorů. Záznam coverage potřebuje explicitní původ. [Sledovaný coverage soubor](../.coverage) · [Starší release report](../reports/audit2_release_gate_current.json) · [Privacy kontrola](../scripts/audit_data_privacy.py#L18)

**Oprava.** Ukládat coverage jako výstup konkrétního CI běhu pod revizí, s relativními cestami a metadaty prostředí. Historické doklady archivovat a deklarovanou podporu odvozovat od čerstvé ověřené matice.

### 40 · P2 Produktové návody slibují širší funkčnost, než dokládají vstupy a testy

**Důkaz.** Návod deklaruje plnou kompatibilitu s více CAD systémy. Stavový plán používá pro FreeCAD popis živé synchronizace a pro assembly historické `VERIFIED` z úzkých syntetických testů. Výsledky 27 a 35 ukazují konkrétní mezery. Audit nalezl absolutní `file://` odkazy s cestou konkrétního stroje. [Beginner guide](BEGINNER_GUIDE.md#L28) · [FreeCAD položka](SCAN2CAD_COMPLETION_PLAN.md#L1469) · [Assembly ověření](SCAN2CAD_COMPLETION_PLAN.md#L1401)

**Oprava.** Při vydání generovat přehled funkcí, jejich stavu a testovaného prostředí. Vysvětlit rozdíl mezi STEP geometrií, editační historií a podporou konkrétního editoru. Přepsat přenositelné interní odkazy na relativní. Historické výsledky uchovat s datem a rozsahem.

### 41 · P1 Voxel redukce mění výsledek mezi Rust a NumPy

Rust pro každý voxel vrací průměr souřadnic a pořadí podle iterace `HashMap`. NumPy vrací první bod v daném voxelu. V téže buňce z x = 0,10 a 0,40 tedy vznikne 0,25 v Rustu a 0,10 bez DLL. Opakované nativní volání mezi výstupními body střídalo pořadí. Neplatný vstup tvaru (2, 6) se v Rustu tiše vyložil jako čtyři XYZ body, NumPy zachovalo tvar (2, 6). Chování mění vstup do úklidu podle dostupnosti DLL. U 50 000 rovnoměrně generovaných bodů byl medián 13,5 ms v Rustu a 49,5 ms v NumPy. U 500 000 bodů 141,6 ms a 858,8 ms. Sedm zahřátých opakování na velikost s voxelem 0,25 mm. Výkon porovnat znovu po sjednocení reprezentanta voxelu. [Python rozhraní](../scan2cad_recovery/rust_geometry.py#L287) · [Rust voxel pipeline](../crates/scan2cad-geometry-core/src/lib.rs#L152) · [Volající úklid](../scan2cad_recovery/scan_cleaning.py#L2406)

**Oprava a přejímka.** Validovat konečné pole Nx3 ještě před FFI, sjednotit reprezentanta voxelu a řazení, ověřit stejné výsledky s DLL i bez ní. Použít jak běžný sken, tak hraniční voxelové souřadnice, záporné souřadnice, prázdný vstup a opakované běhy.
### 42 · P1 Výchozí benchmarkové čištění zhoršuje přesné skeny

Na 114 dostupných referencích v průmyslovém tieru klesla průměrná obousměrná shoda z **97,04 % na 86,06 %**, přestože RMS kleslo v průměru o 87,54 %. Shoda je minimum přední přesnosti a zpětného pokrytí. U spotřebitelského tieru se posunula jen 19,96 → 20,59 % a u silně poškozených dat 6,07 → 7,52 %. Zkouška použila syntetické poškození nad referencemi a benchmarkové výchozí přichycení k primitivům. Dopad konkrétních kroků čištění vyžaduje řízené srovnání. [Výchozí čištění](../scripts/run_strict_large_benchmark.py#L226) · [Obousměrná metrika](../scan2cad_recovery/metrology_benchmark.py#L102)

**Oprava a přejímka.** Změřit odděleně odstraňování odlehlých bodů, přichycení, rekonstrukci symetrie a voxelizaci. Přesnou oblast ponechat beze změny, pokud není doložen geometrický přínos. Pro každý režim zveřejnit obě směrové metriky, nejhorší případy a zachování tenkých stěn a hran. Ověřit odpovídající chování na skutečných datech.
### 43 · P1 Jednotkový test spustí nainstalovaný OrcaSlicer

Test deklaruje mock spuštění, ale zachytí `subprocess.Popen` a `webbrowser.open`. Aktivní Windows větev používá `os.startfile`. Při auditu opravdu spustila lokální OrcaSlicer s dočasným `model.3mf` obsahujícím testovací text. Instance spuštěné auditem byly zavřeny. V CI test závisí na registraci protokolu a dostupnosti nainstalované aplikace. [Test](../tests/test_slicer_and_3mf.py#L96) · [Windows dispatch](../scan2cad_recovery/slicer_integration.py#L135)

**Oprava a přejímka.** V unit testu zachytit přesnou Windows i exe větev, asertovat argumenty a nulový počet skutečných externích spuštění. Reálnou asociaci souborů zkoušet samostatným distribučním testem v čisté VM.
### 44 · P1 Výběr CAD plochy a přepnutí náhledu selžou v Chromium

Na izolované kopii zůstal při výběru parametrické plochy stav „Klikněte…“ i po průchodu 121 pozicemi viewportu. Stejný test selhal i v cíleném opakování. Druhý test v celé sadě po kliknutí na „Možný výsledek“ stále zobrazoval původní vzorkovaný sken. Při cíleném opakování prošel. Prohlížeč používá výběr z promítnutých CAD trojúhelníků. Čerstvé načtení skenu může smazat `fixtureComparison`, zatímco tlačítko zůstane funkčně bez odezvy. Poslední souvislost je hypotéza ze zdroje. [Výběr plochy](../web/viewer.js#L887) · [Přepsání náhledu](../web/viewer.js#L492) · [Browser test plochy](../tests/test_browser_gui.py#L405) · [Browser test řezu](../tests/test_browser_gui.py#L1597)

**Oprava a přejímka.** Zachytit stav aktivní vrstvy, projektované souřadnice a načtenou vazbu face→feature při neúspěšném kliknutí. Klikat na známou viditelnou plochu při změně DPI a resize, ověřit i výběr stromem. Pro před/po vyvolat souběh načtení skenu a návrhu a ověřit viditelnou, dostupnou a správně navázanou verzi náhledu.
### 45 · P2 Dva regresní testy se zastaví před ověřením zamýšleného chování

Test nevytvořitelné otevřené plochy nahrazuje výběr poloměru funkcí přijímající jen poziční argumenty. Produkční kód předává `candidate_budget`, proto test končí TypeError před geometrickými asercemi. Při izolovaném opakování s kompatibilním testovacím dvojníkem dostala funkce rozpočet 8 a všechny aserce prošly. Test projekce fotografie přes MCP očekává kořenové `.venv/Scripts/python.exe`. Relokovaná kopie končí WinError 2 před navázáním stdio. Přímý průchod přes aktivní interpreter ověřil 87 schémat a odpověď PROJECT_NOT_FOUND. [Test plochy](../tests/regression/test_local_density_surface.py#L105) · [Předaný rozpočet](../scan2cad_recovery/pointcloud_surface.py#L318) · [Foto MCP test](../tests/test_mcp_server.py#L48)

**Oprava a přejímka.** Přijmout a asertovat pojmenovaný rozpočet v testu plochy, doplnit jednu reálnou PyMeshLab E2E variantu a pro stdio používat `sys.executable`. Oba testy musí projít z neměnné kopie spuštěné z externího venv.
## Kontrolní matice celého projektu

Evidence rozlišuje strukturální kontrolu, cílené čtení a dosažený kód v testech. Staticky zkontrolovaný soubor může obsahovat neprocvičené větve. Binární obálka a hash dokládají formát a integritu bajtů. Fyzická geometrie vyžaduje kalibrovaný vstup, referenci a přejímací protokol.

| Oblast | Provedená kontrola | Podmínka dokončení |
|---|---|---|
| Project a vstupy | Mapování Store/REST/MCP importů, formáty, limity, locale a práce s cestou. Obálka nebo strukturální počty u 588 souborů geometrie. | Běžný i velký příjem, poškození a řízená chybová typologie, restart a integrita RAW. |
| Kalibrace, rámce, multi-scan | Kontrakty PLY, explicitní jednotky, data a počty registrovaných datasetů, známé testy registrace a sloučení. | 3–8 reálných pohledů, slabý překryv a periodické díly, neplatná kalibrace, invalidace navazujícího stavu. |
| Fotografie a vision | Parsování obrazových kontejnerů, revizní vazby, projekce, verze modelu, fallback a evidenční označení. | Skutečné párované fotky a skeny včetně zakrytí/zkreslení, validace lokalizovaných značek a návratu po restartu. |
| Noise, cleaning a symetrie | Produkční limity a benchmarkové výstupy, testy chráněných ploch a neznámého pokrytí, mapování CPU/GPU variant. | Měření na dílech s přípravkem, zachování tenkého detailu a úmyslné asymetrie, vratná oprava a RAW. |
| B-Rep, editace a Design Around | CAD IR, worker, strategie, export, skica, constraints, nativní fit a Design Around kontroly. | Reimport nezávislým postupem, referenční topologie, přesné řezy, negativní scénáře, editace prvků a ověřený clearance. |
| Metrologie a výroba | Zkoušky prázdného reportu, smíchaných kandidátů, rozměrů, CMM, fallback heatmapy, DFM, PMI, 3MF a sliceru. | Důkaz původu po celé trase a řízené odmítnutí při chybě. Shoda geometrie a měrných jednotek. |
| API, MCP a CLI | 124 OpenAPI cest, 132 operací, 87 MCP schémat. Živý anonymní průchod. Ověření auth, duplicit a kontroly exportů. | Jeden model potvrzení, hash, revize, chybový kontrakt a runtime identita napříč všemi vstupy. |
| Persistence, backup a joby | SQLite a WAL, transakce, kontrola cest, procesní hranice a regresní matice. | Reálný souběh, pád procesu a disku, dlouhé artefakty, ověřený restore a ukončení všech potomků. |
| AI a GPU | Locked Torch runtime, CUDA operace, dostupnost fallbacků, statické pinování modelu a testy rezervací. | Ověřený digest skutečně obsluhujícího modelu, zdrojová evidence pro návrh a rollout pod živou kombinovanou zátěží. |
| Studio a ovládání | TypeScript, JS syntax, Node testy, navigační odkazy, 402 statických ID, lokální assets a Chromium běh. | Přejímka v nativním runtime, klávesnice, focus, DPI, výběr parametrických ploch a WebGL recovery. Použitelnost reálných importů a exportů. |
| Rust a Windows | Geometrické jádro, fmt, clippy, čistý Tauri check, oficiální release skript a wheel. | Opravený sidecar build, SBOM a podpis, instalace a restart na čisté Windows VM bez vývojových nástrojů. |
| Linux/Docker a FreeCAD | Skutečný Docker build a oddělená kontrola locku. Statický interop, výrobní model a kompatibilita. | Jednoznačný runtime kontrakt a samostatný E2E důkaz pro každou inzerovanou distribuci a editor. |
| Quest | C# syntax, soubory scén, backendové kontrakty, syntetický stereo/pose smoke a pokus o exact build. | Cílové Unity a Meta SDK, skutečný headset, dvě kamery s časovou vazbou, restart spojení, kalibrace a integrita výsledku. |
| Data, licence a historie | Registry 164 hashových záznamů, binární obálky, JSON/TOML/YAML, relativní dokumentační vazby a privacy kontrola sledovaných souborů. | Reprodukce z čistě dostupných a redistribuovatelných podkladů, SBOM finálního artefaktu a ověřený původ binárek. |

## Pořadí oprav a měření

1. Uzavřít 01–04 a 21–24. Zprovoznit čisté CI a zabránit nepodloženému přijetí nebo výrobnímu výstupu. Zvlášť vyhodnotit 29, 37 a 41–45.
2. Sjednotit identitu kandidáta, kalibrace a revize pro každý export a každou cestu. Uzavřít worker lifecycle, obnovení a odvolání práce při pádu.
3. Zpřesnit CAD a geometrii. Použít oddělené vzorky pro fit a validaci, přesný bod–trojúhelník, nezávislé řezy a metriky pro pokrytí, falešné doplnění a topologii. Doložit kategorie parametrický solid, otevřená plocha, tessellovaný model a nerozhodný stav.
4. Měřit studený start a první náhled, zvlášť intake, registraci, geometrický fit, validaci a export. Porovnat CPU a CUDA na stejném počtu dotazů a se shodnou chybou. Testovat 60k, 500k a 5M bodů, 2/4/8 pohledů, p95 latence, paměť procesního stromu, VRAM a prostor stagingu. Pilotní stroj 8 GB/CUDA off a referenční 32 GB/RTX 5070 Ti.
5. Udržovat levnou regresní sadu na PR a reprezentativní velký benchmark s per-case timeoutem, hashem, fixním seedem a uloženými výsledky. U rychlosti uvádět i zachovaný detail a stav validace.
6. Před release uzavřít clean VM, offline, Ferret/CMM a Quest dle rozsahu vydání. Hashe instalátoru, wheelu, sidecaru, Rust DLL, modelů a licencí musí patřit ke stejné revizi.

## Výsledky a meze důkazu

### Soubory, kontrakty a statické kontroly

- SHA-256 a rozsah kontrol po všech 1 431 souborech obsahuje příloha. Provedeno 476 syntaktických kompilací Pythonu, 35 kontrol syntaxe JS, 26 rozborů C# pomocí Roslynu, 7 rozborů PowerShellu a parsování 79 JSON, 7 TOML a 2 YAML. Strukturální test zahrnul 588 geometrických souborů a 23 obrazových kontejnerů. Relativní odkazy ověřeny pro 66 Markdown souborů. Zbývajících 13 souborů prošlo samostatnou kontrolou. Tři historické zálohy prošly aktuálním ověřovačem manifestu, hashů a databázových referencí, tři Quest shadery strukturální kontrolou, ICNS kontrolou bloků a DLL kontrolou PE i živým načtením. Lokální coverage databáze prošla SQLite quick check a čtyři historické návratové záznamy byly čitelně rozebrány.
- OpenAPI běhový výstup odpovídal uloženému kontraktu. V základní kopii 128 chráněných kombinací metoda/cesta odmítlo anonymní požadavek s 401. Čtyři veřejné status endpointy odpověděly 200. Mapa přílohy uvádí schémata všech 87 MCP nástrojů. Postupně testované workflow a schémata dokládají různé úrovně pokrytí.
- Projektově nastavený Ruff a mypy prošly. Mypy v běžné konfiguraci zkontroloval 36 souborů. Rozšířená zkouška nad 160 produkčními moduly našla 2 355 hlášení v 91 souborech se stávajícími přísnými volbami. Rozšířený Ruff našel 439 hlášení v produkci a skriptech. Použít jako výchozí stav pro postupné zavádění kontrol v jednotlivých modulech.
- npm audit a uv audit v kontrolovaných stromech nehlásily známou zranitelnost. Windows Rust strom s `custom-protocol` zahrnul 225 verzí crates v sestavovacím stromu. OSV označil čtyři páry crate a verze. `url 2.5.8` aktualizovat alespoň na 2.5.9. `rand 0.7.3` prověřit podle použitého targetu, `fxhash` a `instant` posoudit jako neudržované závislosti. [url](https://rustsec.org/advisories/RUSTSEC-2026-0592.html) · [rand](https://rustsec.org/advisories/RUSTSEC-2026-0097.html) · [fxhash](https://rustsec.org/advisories/RUSTSEC-2025-0057.html) · [instant](https://rustsec.org/advisories/RUSTSEC-2024-0384.html)

### Testy a sestavení

| Kontrola | Výsledek |
|---|---|
| Python Windows bez označení GPU, browser, distribution | 2 085 prošlo, 2 selhaly, 5 přeskočeno, 358 vyřazeno selekcí. Dalších 44 podtestů prošlo. Selhání hustoty a foto MCP viz 45. |
| Python rychlá jednotková coverage | 1 382 prošlo, 1 selhal, 1 přeskočen, 44 podtestů prošlo. Pokrytí řádků 63,68 % (19 694/30 928, 160 souborů). Selhání foto MCP testu pevně očekává `.venv` přímo v kořeni kopie. Přímá stdio zkouška přes skutečný interpreter prošla, včetně seznamu 87 schémat a očekávaného PROJECT_NOT_FOUND. |
| Chromium, browser marker | 87 prošlo, 2 selhaly, všechny vybrané testy doběhly. Opakování selhání viz 44. Test náhledu řezu v opakování prošel a představuje otevřenou nestabilitu. |
| CPU bez Torch, vybrané API, joby a zdroje | 21 prošlo, 4 vyřazeny selekcí. Čerstvě instalovaný wheel mimo repo načetl Rust DLL, `/health` a Studio vrátily 200, OCC dal 210 mm³ pro kvádr 5 × 6 × 7 mm. |
| GPU přes uzamčený Torch 2.13.0+cu130 | 263 prošlo, 2 selhaly, 2 185 vyřazeno selekcí. Selhání viz 31. Dva cílené testy rezervací prošly ve zvláštní databázi. |
| Studio Node a TypeScript | 87 prošlo, 1 selhal, všech 10 testovacích souborů. Typecheck a syntaktické kontroly prošly. |
| Rust | 9 z 9 testů jádra, dvě kontroly fmt a clippy jádra prošly. Čistý Tauri `cargo check` selhal kvůli chybějícímu serverovému sidecaru. |
| Vydávací balení a distribuční testy | Oficiální skript vytvořil wheel a selhal na PyInstaller spec. Distribuční sada 1 test prošel, 2 selhaly na chybějícím artefaktu, 1 přeskočen kvůli chybějícímu EXE. Produkční instalátor nevznikl. |
| Docker | Sestavení selhalo na systémovém balíčku. Pokus o Linux `uv sync --locked` selhal samostatně na omezení architektury v locku. |
| FreeCAD a Quest | FreeCAD makro a exporter prověřeny staticky. Quest C# syntax a syntetické stereo/pose zkoušky prošly. Build skončil na chybějící přesné verzi Unity. |
| Pozdější změna REST kontraktu | Novější integrace má jeden úspěšný route test. Živé GET historie a stream vrátily 200 a běhové OpenAPI se shodovalo s kontraktem. Historie vrací `detail, sequence, type`. Stream poslal existující událost a uzavřel se. |

Řádkové pokrytí této rychlé sady je pouze 20,6 % u `api.py`, 15,7 % u živého Quest toku, 8,2 % u CLI a 6 % u release gate. Prioritu doplnění určují následky chyby a pokrytí v integračních testech. Coverage výstup má hodnoty po jednotlivých modulech.

### Geometrické benchmarky

| Vstup | Výsledek |
|---|---|
| Čistá kopie, úklid 126 referencí × 3 úrovně | 342/378, 36 případů bez referenčních souborů. Organické čištění 9/24, pouze nepárované případy. Konec s kódem 1, čas 148,68 s. |
| Čistá kopie, úklid + 18 reprezentativních CAD případů | 12/18 zpracováno, 6 z těchto 12 se solidem. Všech 12 hlásilo 100 % v použité metrice. Organický CAD 9 z 9 dostupných, všechno bez nezávislé reference. Hlavní čištění 342/378. Konec s kódem 1, čas 1 303,33 s při souběhu s dalšími zkouškami. |
| Místní doplněk 22 přesně hashovaných vstupů | 378/378 úklid, 24/24 organické čištění a 24/24 organický CAD při rozpočtu 2 000 bodů na případ. Pro 15 párovaných CAD modelů 0,32 % průměrná geometrická shoda a 0,15 % medián. Devět reálných vstupů bez známé reference. Jeden další hlavní CAD případ hlásil 100 % a žádný solid. Konec s kódem 0, čas 255,06 s. |
| Fyzická přejímací sada | 15/15 syntetických porovnání přijatých. Nezávislé CMM 0/15. Samostatná přejímka Ferret zůstává bez doloženého průchodu. |

Aktuální release gate doběhla s kódem 2 a stavem `NOT_RELEASED`. Za blokátory označila chybějící přejímku čisté instalace a offline použití a fyzickou evidenci 0/15. Brána hlásí syntetický PASS pevnou konstantou. Samostatný validační běh výše skutečně ověřil 15 syntetických případů. [Release gate](../scan2cad_recovery/release_gate.py#L487)

### Stav pracovního adresáře a zbývající přejímka

Souhrnné testy patří k výchozí izolované kopii. Během auditu přibyly nejprve změny šesti souborů a následně třinácti. Druhá izolovaná kopie má stejných 1 431 cest a otisk `970d4303d5356e91bd3f7e32fdb0c1eb077be74a63177f9008eca2759fcce363`. Třetí izolovaná kopie uzavírá auditní stav s 18 změněnými soubory a otiskem `a385da84c2c2a097911f381b9d197950d9d1e7970cd6f25ce2bfb872f66da0a1`. Příloha uvádí hash změněných souborů z každé fáze. Žádný vstup z první izolované kopie se běhy nezměnil.

- **01 Windows.** Novější PyInstaller spec opravuje cesty webových souborů a Rust DLL. Opakování oficiálního buildu překonalo první zkoušku a selhalo na třetí cestě. PyInstaller hledá `packaging/scripts/run_cli.py`. Vstup do `Analysis` musí používat `repo_root`. Aktuální Windows instalátor stále nevznikl. [Spec](../packaging/scan2cad-server.spec#L23)
- **06 Historie.** Zůstala jedna routa. Novější OpenAPI odpovídá živé odpovědi při samostatném ověření. Stream stále jednorázově odešle existující data.
- **21 CAD skripty.** Přímá exekuce přes MCP je v druhé kopii vypnutá, náhradou je CAD IR. REST výslovně vyžaduje souhlas a ověří revizi před spuštěním workeru. Ověřeno cílenými testy. Potvrzený REST skript nadále spouští Python pod účtem aplikace, bez doloženého OS omezení.
- **24 3MF.** Nejnovější kontrolovaná kopie vyžaduje potvrzený kandidát a ověří hash jeho STL. Úspěšný požadavek se syntetickým kandidátem obsahoval správný hash, český název a platně parsovatelné XML. Neplatná geometrie, chybějící projekt a kandidát byly odmítnuty. Zbývají dva případy. Název s nepovoleným řídicím znakem pro XML 1.0 vrátil 200 s neparsovatelným XML. Nenulový trojúhelník s hranou 0,00001 mm prošel validací a serializace na čtyři desetinná místa slila jeho tři vrcholy. Validaci opakovat po kvantizaci souřadnic a omezit metadata na platné XML znaky. [Validátor a serializace](../scan2cad_recovery/threemf_export.py#L44) · [Exportní routa](../scan2cad_recovery/api.py#L3041)
- **02 Metrologie.** Nejnovější kopie obsahuje dva regresní testy pro chybějící měření. Oba selhaly. ISO vrátilo `CONFORMING` a povrchový report `PASS`. [Testy metrologie](../tests/test_metrology_and_dxf.py#L35)
- **Ověření rozdílu.** Ve druhé kopii prošlo všech sedm vybraných testů CAD, potvrzení a revize, MCP, REST kontraktu a statické konfigurace Tauri. Ve třetí kopii 14 testů prošlo a dva metrologické selhaly, dalších 10 bylo mimo selekci. Samostatný 3MF smoke použil reálný STEP/STL kvádr se syntetickým validačním a původovým záznamem. Fyzickou přejímku Ferret, nezávislé CMM 0/15, skutečný Quest a čistou instalaci současného Windows artefaktu eviduje jako otevřené podmínky. Lokální Hub MCP v této relaci nebyl vystaven. Stav práce je v Codex goalu.

## Následné změny ve sdílené pracovní kopii — 24. 11. 2026

Následující opravy patří ke sdílenému, již změněnému pracovnímu stromu. Nemění hash ani rozsah výše uvedených izolovaných auditních snapshotů.

- **01 · PyInstaller.** Spec nyní odvozuje repo root a používá jej i pro `scripts/run_cli.py` a `pathex`; statická regresní kontrola pokrývá všechny vstupní cesty. Skutečný frozen build a čistá VM zatím nejsou ověřeny.
- **02 · Metrologie.** Nula měření vrací `INSUFFICIENT_DATA`, ne `PASS`/`CONFORMING`. CLI už neporovnává návrh se sebou. REST report vyžaduje přesný kandidát a ověřené artefakty. To nedokládá fyzické měření ani nezávislou metrologii.
- **03 · Heatmapa.** Vzdálenost se počítá k trojúhelníkové ploše. Endpoint vyžaduje konkrétního kandidáta, jeho zdrojový hash, potvrzené měřítko a aktuální registrační rámec. Vydává nepodepsaný geometrický odhad s `calibrated=false`, `certified=false`; synthetic cube smoke ověřil nulovou odchylku. Fyzický oracle a širší velikostní rozpočet zůstávají otevřené.
- **04 · Výrobní UI.** Odstraněno tlačítko, které stahovalo DXF jako G-kód. DFM i převisy nyní zůstávají „nevyhodnoceno“ bez běhu příslušné analýzy. Hmotnost se odhaduje až po výběru materiálu; boxový odhad objemu byl odstraněn.
- **21 · CAD Python.** Předchozí změna vypnula surový Python přes MCP; REST vyžaduje potvrzení, scope/revizi před workerem a omezení životnosti/procesního stromu. Nejde o OS sandbox; skript stále běží pod účtem služby a tato hranice brání přijetí jako dokončené.
- **23 · CMM.** Asymetrická tolerance vyžaduje explicitní osu a používá podepsanou projekci. Výsledek neuděluje certifikaci ani nevymýšlí přístroj či normu. Testy ověřují kladnou odchylku +0,09 mm proti horní mezi +0,03 mm.
- **24 · 3MF.** REST přijímá jen potvrzeného kandidáta z projektu s validním round-tripem a solidem; ověřuje hash STL, indexy, tvary, konečnost, limity, nenulovou plochu, XML 1.0 metadata a zachovává malé rozměry bez zaokrouhlení na 0,0001 mm. API smoke vytvořil ZIP pro uzavřený STL kvádr a odmítl raw geometrii. Import do živého sliceru zůstává neověřen.
- **41 · Rust/NumPy voxel.** Vstup je striktní konečné `Nx3`; obě cesty vracejí centroidy a lexikograficky seřazené voxelové klíče. Starší DLL bez voxel ABI 2 bezpečně použije NumPy. Rust byl sestaven a jeho cílené jednotkové testy prošly v dočasném target adresáři.

Tyto dílčí opravy nepřevádějí celkový audit z `NOT_RELEASED`. Po jejich posledních úpravách je nutné zopakovat plnou Python a browser matici, CI/release packaging a samostatnou instalaci. Nevyřešené zůstávají celý bezpečný OS sandbox pro CAD skripty, všechny ostatní auditní nálezy, fyzická CMM/Ferret přejímka, skutečný Quest/Unity běh, offline čistý instalátor a rozsáhlý modulový refaktor UI/API/MCP.

### Doplňující ověření browser a Rust — 24. 11. 2026

Po úplné browser matici (87 passed, 2 failed) byly oba konkrétní testy spuštěny znovu: CAD výběr plochy (`test_chromium_gui_with_same_origin_session`) samostatně 1/1 a režim Studio při registraci sleeve (`test_sleeve_gui_project_registration_analysis_step_rebuild`) samostatně 1/1. Následný společný běh obou testů prošel 2/2. Původní dvě chyby se tak v cíleném opakování nereprodukovaly; příčinu původních timeoutů nelze z dostupného důkazu určit a úplná browser matice zůstává 87/89. Neprováděla se žádná změna aplikačního kódu pro tyto symptomy.

Po úpravě formátování právě změněných Rust podmínek prošly `cargo fmt --check --manifest-path crates/scan2cad-geometry-core/Cargo.toml` a `git diff --check`. Širší Python/browser/packaging acceptance po všech změnách zůstává neprovedena.

### Doplňující API extrakce — 24. 11. 2026

AI model inventory, MCP status, historie/stream událostí a základní list/create workflow byly přesunuty do modulů `routes/ai.py`, `routes/system.py`, `routes/events.py` a `routes/workflows.py`. Runtime kontrakt zůstává 134 HTTP + 2 websocket; 42 HTTP tras nyní vlastní route moduly. Cílený API výběr po změně: 31 passed, Ruff passed. Pozastavení/obnovení/zrušení workflow, otázky, omezení, CAD, čištění a další handlery stále zůstávají v `api.py`; extrakce není dokončena.
