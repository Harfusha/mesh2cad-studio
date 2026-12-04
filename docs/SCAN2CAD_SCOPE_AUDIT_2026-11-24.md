# Scan2CAD Studio — úplný audit a matice pokrytí

> Datovaný podklad, nikoli aktivní backlog. Zbývající práci udržujte v [živém plánu](PLAN.md).

**24. listopadu 2026 · 53 nálezů · 1 436 souborů v závěrečném snímku · `NOT_RELEASED`**

Vstupní strom obsahoval 1 433 souborů, z toho 1 370 sledovaných Gitem. Základ je `a2c2b3e440b177e6cd64665b8c7c8e9873d2a876`, SHA-256 vstupního manifestu `c87ea00373870c66a188ae4a09d777f1de0ac0463666f24f5a2b4c6ceb304de6`. Součástí jsou rozpracované soubory. Mezi prvními dvěma zkouškami se změnilo 16 projektových souborů a přibyly dva soubory předchozího auditu. Při závěrečné kontrole přibyly další tři zdrojové soubory. [Závěrečné porovnání](#poslední-kontrola-pracovního-stromu) · [Matice požadavků](#pokrytí-požadavků-a-specifikace) · [Důkazy, kontrolní případy a vstupní manifest](../evidence/scan2cad_scope_audit_2026-11-24.json)

**Vydání drží** chybějící čistá instalace, offline přejímka a fyzická měření 0/15. Výchozí kopie navíc selhala na oficiálním Windows buildu a neplatném uloženém OpenAPI. Řízená změna v izolovaném pokusu s buildem je popsaná samostatně níže. Aktuální přejímka stále nesmí zaměnit geometrický odhad, úspěšný export, platný solid a nezávislé měření.

Rozsah vychází z jedné lokální stanice a současného používání Studia, CLI, MCP, soudobých CAD workerů a lokálního AI nebo Quest klienta. Audit prošel každý soubor inventářem a kontrolou odpovídající formátu. Důkladná zdrojová kontrola se soustředí na změněné a kritické veřejné toky. Matice uvádí konkrétní kód a důkazy pro **230 požadavků S2C, 57 kapitol Master Spec, 13 produktových položek přejímky a 468 řádků checklistu**. Stav historického zdroje zůstává popsán jako historický.

## Převzatých 45 nálezů

Tabulka zachycuje stav ve výchozí kopii. Novější opravy jsou v oddílech o druhém snímku a poslední kontrole. ID odkazují na historický důkaz a zdroj u každého nálezu v tomto dokumentu.

| ID | Stav v auditované kopii | Co uzavírá položku |
|---|---|---|
| [01](#nález-01--windows-balicí-recept) | **P0 otevřeno.** Oficiální skript vytvořil wheel. PyInstaller hledá vstup pod `packaging/scripts/run_cli.py`. | V novější kopii opraveno a oficiální build ověřen. Pro vydání zbývá čistá instalace, podpis a přejímací důkazy. |
| [02](#nález-02--metrologie-při-chybějícím-měření) | **Prázdné měření opraveno.** ISO, JSON a HTML rozlišují chybějící data. Candidate-bound report vrací u prázdného kandidáta `INSUFFICIENT_DATA`. | Doložit nezávislý původ platných výsledků a jednotný přejímací stav všech reportů. |
| [03](#nález-03--vazba-odchylek-na-kandidáta) | **Částečně.** REST report používá výslovný kandidát, oddělené odchylky a vazbu na jeho STEP. Heatmapa stále hledá vrcholy. Cílený test povrchové vzdálenosti selhal. | Stejné referenční rámce, kandidát a provenance pro report i náhled. Ověřit přesnou povrchovou vzdálenost a správný znak. |
| [04](#nález-04--výrobní-panel-a-dxf) | **Částečně.** Studio ukazuje export 2D DXF. DFM heuristika má otevřené věcné chyby podle 33. | Nezávislý test formátu a pravdivý stav výrobního posouzení v UI. |
| [05](#nález-05--fyzická-a-instalační-přejímka) | **P0 čeká na přejímku.** Aktuální preflight je `NOT_RELEASED`, fyzická evidence 0/15. | Čistá Windows instalace a offline workflow na podepsaném artefaktu, Ferret a externí CMM. |
| [06](#nález-06--historie-a-odběr-událostí) | **Částečně.** Duplicitní registrace historie odstraněna. Stream je jednorázový a neumí navázat kurzorem. | Test připojení před novou událostí, výpadku spojení a použití kurzoru. |
| [07](#nález-07--odezva-během-importu) | **Otevřeno.** Synchronní import, zápis a publikace zůstávají. Ve druhé kopii během pěti syntetických uploadů po 500 000 bodech byl p95 lehkého health API 149,6 ms při 13 vzorcích. Bez uploadu 5,6 ms při 25 vzorcích. Měření probíhalo při dalších hostitelských procesech a popisuje provozní profil tohoto běhu. | Změřit p95 lehkého API a ukončení během velkého importu, zátěž oddělit do omezeného workeru. |
| [08](#nález-08--restart-a-zrušení-cad-práce) | **Otevřeno.** Jednoznačná vlastnická stopa pokusu, restart a zrušení napříč procesy vyžadují poruchovou přejímku. | Restart workera před publikací, po publikaci, při zrušení a při druhém startu nad stejným projektem. |
| [09](#nález-09--věrnost-rekonstrukce) | **Otevřeno.** Platný B-Rep a geometrická věrnost mají odlišné metriky. Párovaný organický benchmark měří nízkou shodu. | Hodnotit každou strategii podle referenčních řezů, topologie, původu ploch a holdoutu. |
| [10](#nález-10--rozsah-benchmarku) | **Otevřeno.** Benchmark počítá dílčí dokončení a CAD kvalitu odděleně. Některý 100% výstup je plocha bez solidu. | Reimport, typ výstupu, doložený oracle, podepsaný rozsah datasetu a strojově porovnatelný výsledek. |
| [11](#nález-11--velké-skeny-a-slučování) | **Otevřeno.** U velkého skenu se mohou potkat byte limit, limit bodů a alokace při multi-scanu. | 2/4/8 pohledů, kontrola spotřeby RAM, VRAM a stagingu, řízená chyba při překročení limitu. |
| [12](#nález-12--paměť-exportu-a-integrita-zápisu) | **Otevřeno.** Celé soubory v RAM a stejný stav DB a diskové publikace nejsou ověřené při tlaku disku a pádu. | Streamovaný export a poruchová matice disk full, restart, zrušení a restore. |
| [13](#nález-13--koordinace-gpu-a-inference) | **Částečně.** Uzamčená GPU sada běžela. Současný release preflight aktivní inferenci nepotvrdil, protože nebyl načtený model. | Ověřit digest skutečně použitého modelu, běh s dalšími workery, VRAM a obnovu rezervací. |
| [14](#nález-14--parita-rest-mcp-a-cli) | **Otevřeno.** Živé schéma existuje a MCP má 87 nástrojů. Uložené OpenAPI je neplatné, viz 46. | Novější kontrakt i běhové OpenAPI prošly shodou. Nadále ověřovat parity REST, MCP a CLI ve stejném toku. |
| [15](#nález-15--platformní-deklarace-wheelu) | **Otevřeno.** Wheel je `py3-none-any` a obsahuje nativní Windows DLL. | Platformní tag a deklarované verze musí odpovídat binárnímu payloadu a testované matici. |
| [16](#nález-16--frontendový-a-distribuční-ci) | **Otevřeno.** Všech 10 Node testovacích souborů odhalilo jeden pád. Výběr CI jej stále vynechává. | Discovery všech frontendových testů a kontrola živé routy. Samostatný Chromium job má vlastní časový rozpočet. Součet místních délek široké a browser sady je přibližně 52 minut před setupem proti 45 minutám sdíleného CI limitu. Skutečný čas GitHub runneru zůstává neověřený. |
| [17](#nález-17--quest-pcvr-a-unity) | **Syntetická geometrie ověřena.** Unity v požadované verzi a reálný Quest režim zůstávají otevřené. | Exact Unity build, jeden skutečný stereo capture, kalibrace, synchronizace, reconnect a dvojice scan→CAD artefaktů. |
| [18](#nález-18--závislosti-licence-a-sbom) | **Otevřeno pro release.** Audit uv a npm bez evidované zranitelnosti v jejich stromech. Rust advisories mají vlastní dopad. | SBOM finálního instalátoru, OSV po všech distribuovaných závislostech, licence a ověření hashů. |
| [19](#nález-19--výkonnost-vieweru-a-metrologie) | **Otevřeno.** Dílčí časy máme. Výkon plného nativního uživatelského toku není odvozen z mikroměření. | p95 odezvy, RAM/VRAM, cold start, první náhled, detail a výsledek pro stejná data. |
| [20](#nález-20--rozdělení-aplikačních-modulů) | **Částečně.** Modulární extrakce probíhá. REST a MCP zůstávají rozsáhlé vstupní moduly. | Společný validační a mutační kontrakt, parity po změnách, postupná měřitelná extrakce. |
| [21](#nález-21--mcp-a-surové-cad-skripty) | **Přímý MCP vstup zavřen.** Surový skript přes tento MCP nástroj je vypnutý. Explicitní REST cesta pracuje s potvrzením a revizí. | Pro REST rozhodnout hranici OS izolace a vést potvrzení vázané na hash obsahu a konkrétní akci. |
| [22](#nález-22--tauri-kompilace-bez-sidecaru) | **Otevřeno.** Čistý Tauri job předpokládá vedlejší EXE. CI nemá krok jeho vytvoření. | Z čisté kopie sestavit skutečný sidecar před Tauri kontrolou a ověřit balicí kontrakt. |
| [23](#nález-23--asymetrie-a-certifikační-stav-cmm) | **Částečně.** CMM už necertifikuje bod a podepsané asymetrické tolerance vyhodnocuje. Agregace zůstává chybná, viz 47. | Agregovat stejné fyzické kritérium, které se používá pro body, a oddělit certifikaci od softwarového výpočtu. |
| [24](#nález-24--3mf-a-vazba-na-kandidáta) | **Částečně.** 3MF vyžaduje kandidáta a ověřuje STL hash. Obyčejný český název funguje. XML řídicí znak a kvantizace tenké geometrie stále vedou k chybnému výstupu. | Validovat povolené XML znaky a geometrii po serializaci. Otevřít výsledný 3MF nezávislou čtečkou. |
| [25](#nález-25--docker-a-linux-runtime) | **Otevřeno.** Dockerfile, uv lock a factory z předchozího neúspěšného ověření mají shodné vstupy. | Jednoznačný rozsah Linuxu. Pokud se distribuuje, čistý build, odpovídající lock a izolovaný loopback smoke. |
| [26](#nález-26--autorita-step-round-trip) | **Otevřeno.** Označení round-trip musí vzniknout po nezávislém znovunačtení. | Změnit report skriptového compileru, testovat původ, scale, topologii a import z publikovaných bajtů. |
| [27](#nález-27--freecad-integrace) | **Pouze zdroj.** FreeCAD runtime v testovacím prostředí nedostupný. Makro a reprezentace zůstávají slabé. | Spustit v podporované verzi FreeCAD a porovnat editovatelnost i geometrii dopočítaného modelu. |
| [28](#nález-28--identita-souboru-pro-slicer) | **Otevřeno.** Dispatch sliceru má vlastní volnou práci s cestou. Vazba nového 3MF exportu tento tok automaticky nepokrývá. | Potvrdit projekt a hashový artefakt také pro launcher. Vlastní přejímka každého sliceru. |
| [29](#nález-29--hranice-odinstalace) | **Otevřeno jako bezpečnost odinstalace.** Zdroj alternativního installeru ověřit proti vlastněné cestě a manifestu. | VM test odinstalace s cizím adresářem, junction a zachováním workspace. |
| [30](#nález-30--úplnost-benchmarkových-podkladů) | **Otevřeno.** Čistá kopie nemá deklarované referenční soubory. Lokální overlay povolený jen jako odlišný benchmark. | Reprodukovatelná distribuce a licence, registry hashů a oddělené vstupy bez reference. |
| [31](#nález-31--gpu-fixture-a-rezervace) | **Částečně.** Izolovaná GPU rezervace v kompletní sadě prošla. Test výchozího GGUF v čistém stromu stále selže. | Oddělit testovací DB a explicitně předat dostupný testovací model nezávislý na domovském úložišti. |
| [32](#nález-32--vznik-octree-dlaždic) | **Otevřeno.** Octree veřejný kontrakt potřebuje návaznost na produkční tvorbu dlaždic. | Standardní import, vznik tiles, vyčištění celé staging složky při odstranění a velký 3D náhled. |
| [33](#nález-33--výrobní-heuristiky-dfm) | **Otevřeno.** DFM heuristika nemá spolehlivý výrobní oracle. | Přesný směr nástroje, důkaz draftu, detekce převisu ve zvolené orientaci a referenční výrobní díly. |
| [34](#nález-34--validita-step-pmi) | **Otevřeno.** PMI úspěch vyžaduje skutečný STEP a ověření anotací. | Fail-closed kontrola STEP, typ entity, geometrická vazba a nezávislý import anotací. |
| [35](#nález-35--segmentace-nesouvislých-bodů) | **Otevřeno.** Segmentační fallback může uzavřít nesouvislé body do jednoho syntetického dílu. | Výstup neznámé segmentace, test bez komponent a výkon fronty na velkém mračně. |
| [36](#nález-36--řízené-chyby-vstupů) | **Otevřeno.** Úplnost řízených 4xx u neplatných vstupů stále potřebuje negativní testy. | Pydantic typy a jednotná reakce pro hlavičky, čísla, geometrii a WS. |
| [37](#nález-37--fyzická-přejímka-v-cli) | **Otevřeno.** Fyzický CLI validátor a release gate mají jiný úspěch. Brána stále správně hlásí 0/15. | Jediný termín `accepted` pro stejný důkaz. Oddělit úspěšný syntetický benchmark a nezávislé CMM. |
| [38](#nález-38--rozsah-kanonizace-step) | **Otevřeno.** Plošná kanonizace STEP může přepsat obsah mimo hlavičku. | Test header a data sekce s validačním reimportem a preservací comments. |
| [39](#nález-39--lokální-coverage-databáze) | **Otevřeno.** Tracked coverage databáze obsahuje původní absolutní cesty. | Ukládat reprodukovatelné reporty identifikované revizí a CI runem, lokální databáze do ignoru. |
| [40](#nález-40--přesnost-dokumentace) | **Otevřeno.** Dokumentace kombinuje průchod ze zdroje, očekávání produktu a starší vydávací důkazy. | Používat stav s rozsahem, revizí a datem. Retest souhlasnosti dokumentace a runtime vstupů. |
| [41](#nález-41--centroidy-voxelů-a-parita-cest) | **Částečně.** Formát Nx3, konečné hodnoty a centroidy jsou opravené. Nový ABI se nebalí a hraniční binning se liší, viz 48–49. | Společná numerická definice voxelu a výslovné měření skutečně načtené DLL. |
| [42](#nález-42--věrnost-po-čištění) | **Otevřeno.** Výchozí čištění může snížit obousměrnou shodu přesných vstupů. | Vypínat zásah bez doloženého přínosu. Měřit úbytek detailu, pokrytí a přebytek společně s RMS. |
| [43](#nález-43--izolace-testů-sliceru) | **Otevřeno.** Testovací mock míjí `os.startfile`. Proto jsem tento test spustil samostatně s odděleným mockem. | Doplnit zachycení přesné hostitelské větve. Skutečný slicer testovat ve vlastní VM. |
| [44](#nález-44--výběr-plochy-a-náhled-řezu) | **Nestabilita.** Dříve spadlé výběr plochy a přepnutí náhledu řezu v tomto běhu prošly. | Opakovat samostatně se změnou DPI, WebGL a soupeřícím načtením náhledu. |
| [45](#nález-45--kvalita-testovacích-dvojníků) | **Otevřeno.** Relokované venv a mock pro `candidate_budget` mají zdrojové řešení k doplnění. | Spustit stejný test v čisté kopii s externím venv a kompatibilní signaturou mocku. |

## Nové nálezy

### 46 · P0 Uložený OpenAPI kontrakt má za koncem dokumentu doslovné znaky

Standardní JSON parser vrací `Extra data: line 7402 column 2`. Poslední řádka obsahuje za uzavírací závorkou doslovné zpětné lomítko a `n`. Kontrolní hash se shodoval v izolované kopii i v pracovním stromu při porovnání. Běhové OpenAPI lze načíst. Statický export a každý konzument tohoto souboru skončí před porovnáním schématu. [Uložený kontrakt](../contracts/openapi_generated.json#L7402)

**Oprava a přejímka.** Atomicky zapisovat serializovaný JSON s reálným newline. Ve stejném CI kroku jej znovu načíst, odmítnout duplicitní klíče a porovnat s `create_app(...).openapi()`.

### 47 · P1 CMM hlásí toleranci dílu i při bodu mimo toleranci

Pro 19 vyhovujících bodů a jeden bod +0,09 mm při mezích ±0,05 mm agregace vrátila `WITHIN_TOLERANCE`. Jediný bod +0,18 mm v individuální toleranci ±0,20 mm naopak vrátil `OUT_OF_TOLERANCE`, přestože prošel vlastním porovnáním. Agregace používá 95 % a globální eukleidovské maximum 0,15 mm, mimo zadané tolerance. Asymetrický kontrolní bod je vyhodnocen správně a `certified` zůstává `false`. [CMM agregace](../scan2cad_recovery/cmm_inspector.py#L145)

**Oprava a přejímka.** Stav dílu odvozovat z doloženého pravidla pro počet bodů, jejich vlastní tolerance a požadované směry. Agregovanou míru jako 95 % zobrazit samostatně. Pokrýt oba protipříklady a zveřejnit konkrétní body, které změnily stav.

### 48 · P1 Distribuce obsahuje starou DLL bez nového voxel ABI

Čerstvý uzamčený Rust build exportuje `s2c_rust_voxel_version` s hodnotou 2. Přibalená DLL s jiným hashem tento symbol nemá. Python bridge správně použije NumPy fallback. PyInstaller výslovně vezme tuto přibalenou DLL a standardní recept ji předtím nesestaví. Stav „Rust načten“ tedy neříká, že úklid běží novým nativním algoritmem. [Nativní bridge](../scan2cad_recovery/rust_geometry.py#L114) · [Spec](../packaging/scan2cad-server.spec#L10)

**Oprava a přejímka.** Sestavit geometrii ze stejných zdrojových hashů jako vydání a přibalit konkrétní ověřený výstup. SBOM doplnit o hash DLL, exportovanou generaci a runtime schopnost úklidu. Ověřit env bez Cargo a vynutit stejnou cestu v testu wheelu a sidecaru.

### 49 · P1 Rust a NumPy rozdělují hraniční body 0,30 mm různě

Ověřeno na čerstvě sestavené DLL s ABI 2. Body [0,29, 0, 0] a [0,30, 0, 0] se při kroku 0,1 mm v Rustu rozdělily do dvou voxelů. NumPy je spojilo do centroidu x = 0,295 mm. Rust násobí převrácenou hodnotou, NumPy dělí před zaokrouhlením dolů. Při běžných náhodných datech a kroku 0,25 mm se výsledky shodly na 1e−12 mm. [Rust výpočet](../crates/scan2cad-geometry-core/src/lib.rs#L152) · [NumPy cesta](../scan2cad_recovery/rust_geometry.py#L307)

**Oprava a přejímka.** Zavést stejnou aritmetiku vyčíslení buňky v obou cestách. Přidat testy přesných hranic, hodnot těsně kolem nich, záporných souřadnic a více reprezentativních velikostí. Měřit shodu počtu, pořadí a numerické přesnosti výstupních centroidů.

### 50 · P2 Hlavní matice vynechává 101 definic z dalších auditů

Z 230 explicitně nadefinovaných ID má 129 vlastní řádek v hlavní tabulce. Chybí 30 položek Auditu 2, 33 položek Auditu 4 a 38 položek Auditu 5. Část má samostatné follow-up nebo handoff doklady. Hrozí, že stav široké domény zakryje jednotlivý neověřený požadavek. Nová matice zahrnuje všech 230 identifikátorů podložených explicitní definicí v plánu. Kde je dostupný pouze test souvisejícího souboru, výslovně to rozlišuje. [Původní plán Auditu 2](SCAN2CAD_COMPLETION_PLAN.md#L828) · [Nová matice](SCAN2CAD_COVERAGE_MATRIX_2026-11-24.md)

**Oprava a přejímka.** Při aktualizaci plánu automaticky porovnat sadu explicitních ID s kanonickým registrem trasovatelnosti. Pro každý nový řádek evidovat přesné ověření a datum i zdrojovou identitu.

### 51 · P1 Identita release nerozlišuje dva různé rozpracované stromy

Dvě ověřené kopie se stejným HEAD a deseti rozdílnými soubory vracejí stejný `build_sha`. Manifest oba stavy výslovně označuje `SOURCE_REF_UNATTESTED`, kontrola vydání ale testuje jen přítomnost hodnoty `build_sha`. Hash výsledného instalátoru umožňuje porovnat bajty balíku. Nevytváří vazbu na necommitnuté zdroje, ze kterých balík vznikl. Současné vydání zůstává blokované dalšími podmínkami. [Manifest identity](../scan2cad_recovery/release_manifest.py#L146) · [Kontrola vydání](../scan2cad_recovery/release_gate.py#L429)

**Oprava a přejímka.** Čistý release musí použít ověřený commit. Vývojová sestava potřebuje explicitní hash manifestu pracovních vstupů. Gate má vyžadovat ověřený stav identity a SBOM svázaný se stejnými zdroji. Test použije dvě odlišné kopie se stejným HEAD a odmítne jejich sdílenou release identitu.

### 52 · P2 HTML protokol používá název certifikátu a CI čeká původní certifikační štítek

Výsledek s odchylkami v toleranci nově zobrazí `INSPECTION REVIEW [PASS]`. Titul stránky, hlavní nadpis i identifikátor ho dál označují jako certifikát. Jednotkový test navíc vyžaduje původní `INSPECTION CERTIFIED [PASS]`. Sdílené HTML tak může být zaměněno za certifikaci a test udržuje starou formulaci. [HTML šablona](../scan2cad_recovery/metrology_report.py#L229) · [Regresní test](../tests/test_metrology_report.py#L102)

**Oprava a přejímka.** Použít pravdivé označení geometrického protokolu v titulku i obsahu. Testy mají přímo ověřit stavy chybějících měření, geometrického odhadu a ověření podle doložené tolerance. Certifikační text vyhradit pro nezávislý doložený výstup.

### 53 · P1 Velký one-file backend prodlužuje přechod do použitelného Studia

Frozen server ze druhé kopie má 1,617 GB. Archiv obsahuje 4 037 položek a 3,004 GB rozbalených dat. Položky Torch samy zabírají 1,255 GB ve sbalené podobě, přibližně 78 % obsahu archivu. V téže relaci trval první použitelný start nejnovějšího frozen serveru 63,266 s, ve starší izolované variantě 58,922 s. Oba měly korektní health, Studio a ukončení. Jde o první spuštění jednotlivých artefaktů na tomto hostu při souběžné zátěži. [Recept sidecaru](../packaging/scan2cad-server.spec#L23) · [Cíle výkonu](MASTER_SPEC_v10_UNCHANGED.md#L3218)

**Oprava a přejímka.** Změřit čas rozbalování, start frameworku a ready handshake samostatně. Prověřit instalaci již rozbaleného ověřeného sidecaru a oddělený volitelný GPU payload. Zachovat offline CPU i CUDA provoz a ověřování hashů. Porovnat cold/warm start, velikost instalace, špičku dočasného disku a průchod na 8 GB bez GPU.

## Výsledky nástrojů a provozu

### Testy a formáty

| Zkouška | Výsledek |
|---|---|
| Široká Python sada mimo browser/GPU/distribution | **2 102 prošlo, 6 selhalo, 5 přeskočeno, 359 mimo selekci. Prošlo také 44 podtestů.** Selhání zahrnula mock hustoty plochy, vzdálenost heatmapy, pevnou cestu k venv ve foto MCP testu, text HTML metrologie, organický Bunny 3MF E2E a neplatný OpenAPI JSON. Pět přeskočení způsobilo omezení hostu při vytváření symlinků. Samostatná skutečná Windows junction i další čtyři kontroly junction a reparse bodů prošly. |
| Rychlé jednotkové testy s coverage | **1 395 prošlo, 3 selhaly, 1 přeskočen, 1 073 mimo selekci a 44 podtestů prošlo.** Řádkové pokrytí 63,51 % (19 693 z 31 006). Selhání heatmapy, MCP testovací cesty a certifikačního textu. |
| Chromium browser marker | **89 prošlo, 2 383 vyřazeno selekcí.** Včetně výběru CAD plochy a náhledu řezu. 19 min 56 s. |
| GPU marker | **264 prošlo, 1 selhal.** Uzamčený Torch 2.13.0+cu130, oddělené `LOCALAPPDATA`. Selhal test očekávající GGUF model v čisté kopii. |
| Cílená změnová sada v první kopii | **74 prošlo, 1 selhal.** Selhal přesný bod na ploše trojúhelníku. |
| Cílená sada druhé kopie | **63 prošlo, 2 vyřazeny selekcí.** Zahrnuje 3MF, heatmapu, REST kontrakt, metrologii, CMM a balení. Samostatně přetrval jeden Bunny E2E pád a jeden HTML test. Živé foto MCP přes aktivní interpreter prošlo. |
| Slicer test mimo společné sady | Původní aserce prošly s odděleným mockem `os.startfile`. Zachycen právě jeden pokus o dispatch bez spuštění programu. |
| Node a TypeScript | 10 souborů, **88 prošlo, 1 selhal.** Selhání statické očekávání staré multi-scan routy. Typecheck prošel. |
| Lint a typy Pythonu | Ruff prošel. Mypy z příkazu CI prošel pro 36 modulů. Rozšířený běh v novější kopii našel 2 333 typových hlášení v 90 ze 160 zdrojových modulů. Jde o stav rozšířené kontroly, který lze snižovat po modulech. |
| Rust | **11/11** testů jádra, clippy a formátování Tauri prošly. Formátování geometrického jádra v první kopii selhalo a po pozdější formátovací úpravě prošlo. Čistý `cargo check` Tauri skončil na chybějícím sidecar EXE. S později vygenerovaným sidecarem prošlo 8/8 Rust testů desktopu. |
| Přejímka distribučních souborů z první kopie | 1 prošel, 2 selhaly kvůli chybějícímu aktuálnímu distribučnímu artefaktu, 1 přeskočen. |
| Čerstvě nainstalovaný wheel | Ze samostatného CPU prostředí mimo repozitář, Torch nepřítomen. Health a Studio 200, nativní kvádr 210 mm³. DLL se načetla bez nového voxel ABI. |
| Obsah repozitáře | 476 Python AST/compile kontrol, 588 geometrických obálek, 23 kontejnerů obrázků, 35 JS kontrol a 67 Markdown kontrol odkazů. Jeden neplatný JSON v první kopii podle 46. Stejný SHA-256 pro 13 nestandardních kontejnerů dovoluje připojit předešlou hlubší kontrolu. |
| C# a PowerShell | 26 C# souborů prošlo Roslyn syntaxí a všech 7 PowerShell souborů prošlo strukturální kontrolou. Přesný Unity build má vlastní blokátor. |

Živý REST obsahuje 124 cest a 132 operací v OpenAPI plus dva veřejné endpointy Studia. U odmítnutí anonymního přístupu je doloženo 128 odpovědí 401. Šest veřejných tras odpovědělo 200 při průchodu s případným přesměrováním. MCP registry obsahuje 87 nástrojů. Šest deklarovaných CLI příkazů, 160 produkčních modulů a 401 unikátních HTML ID mají vlastní strojový seznam. Kontrola známých vzorů citlivých dat prošla u 1 370 sledovaných souborů. `docs/archive/specifikace.md` a `docs/MASTER_SPEC_v10_UNCHANGED.md` mají shodné bajty; soubor specifikace byl později archivován. Starší `FINAL_COMPLETION_PLAN.md` je výslovně archivní dokument.

Kontrola uv prošla nad uzamčeným stromem a 109 balíčky, npm audit nehlásil známou zranitelnost. Rust OSV prověřil 225 kombinací crate/verze. Výsledek obsahuje `url 2.5.8`, `rand 0.7.3` a neudržované `fxhash` a `instant`. Dosažitelnost a přesnou verzi ověřit nad vydávaným binárním stromem. [RustSec url](https://rustsec.org/advisories/RUSTSEC-2026-0592.html) · [RustSec rand](https://rustsec.org/advisories/RUSTSEC-2026-0097.html) · [fxhash](https://rustsec.org/advisories/RUSTSEC-2025-0057.html) · [instant](https://rustsec.org/advisories/RUSTSEC-2024-0384.html)

### Druhá izolovaná kopie a Windows artefakty

Druhá kopie má stejných 1 433 cest a otisk `07c51ee159fad590578c347d813ca1340825231dab99c367972daac73a458d89`. Změnilo se deset souborů. Uložené OpenAPI po opravě přesně odpovídá běhovému schématu. Původní JSON po izolovaném odříznutí doslovného konce také odpovídal schématu. Kořenová příčina byla ve formátu souboru.

Nová heatmapa pro tři body u kvádru vykázala 0 až 0,02 mm a RMS 0,0163 mm. Vrací nepodepsanou přesnou vzdálenost k trojúhelníku, stav geometrického odhadu a příznaky `certified=false` a `calibrated=false`. Novější 3MF má správnou identitu potvrzeného kandidáta, český název, platné XML a tři zachované odlišné vrcholy testovacího malého trojúhelníku. Zakázaný znak v názvu vrátil 422 a cizí projekt 404. Samostatný Bunny E2E ale v této kopii opět selhal. 3MF odmítl 24 z 2 886 trojúhelníků s nulovou plochou z vlastní CadQuery teselace. Diagnostické odstranění těchto stěn a svaření duplicit vytvořilo v tomto jednom případě vodotěsnou síť s konzistentní orientací. Tento experiment nehodnotil věrnost geometrie. Správnou hranici odmítnutí zachovat, opravit zdroj sítě nebo výslovně vyhodnotit topologii po odstranění degenerovaných stěn. [CAD export](../scan2cad_recovery/threemf_export.py#L173) · [E2E](../tests/test_real_scans_e2e.py#L103)

Oficiální první build selhal při hledání vstupního skriptu. V samostatné kopii s jedinou změnou na absolutní cestu vznikl frozen server. Jeho samostatný proces mimo repo vrátil 200 pro health a Studio. Start na tomto hostu při souběhu testů trval 58,922 s a `CTRL_BREAK` ukončil testovaný proces s kódem 0. Doplňkový NSIS instalátor, sidecar a SBOM prošly kontrolou skutečných hashů. Instalátor měl Authenticode stav `NotSigned`. Oficiální build nad novější kopií následně doběhl s kódem 0. Vytvořil NSIS instalátor o 1 577 560 600 bajtech, frozen sidecar o 1 616 906 878 bajtech a vázaný SBOM. Nezávislé přepočítání potvrdilo všechny čtyři hashe včetně `uv.lock`. Nejnovější frozen server mimo repo vrátil health i Studio 200 a ukončil se `CTRL_BREAK` s kódem 0. Instalátor má Authenticode stav `NotSigned`. Pro zkoušku brány jsem ověřené binární artefakty v auditní kopii zpřístupnil pod cestami očekávanými bránou. Ta potvrdila `PACKAGE_HASH_VERIFIED` a současně vrátila celkový stav `NOT_RELEASED`. Přejímky čisté instalace, offline provozu, fyzické metrologie 0/15 a aktuální živé AI inference nebo OpenCode zůstaly blokované.

### Benchmark, data a skutečná přejímka

Hashový audit ověřil 164 záznamů, 142 přímo v kopii a 22 v ověřeném lokálním doplňku. Čistý běh dokončil 342/378 čisticích případů, 12/18 reprezentativních CAD případů a 6 solidů z 12 výsledků. Všech 12 vyhodnocených výstupů hlásilo 100 % použité metriky. Organická čistá větev dokončila 9 nepárovaných z 24 případů. Konec s kódem 1 při 36 chybějících čisticích případech. Čas 1 245,32 s.

S lokálním doplňkem prošlo 378/378 čisticích případů, 24/24 organických případů a 24/24 organických CAD zkoušek s rozpočtem 2 000 bodů na případ. U 15 párovaných CAD výstupů byla průměrná geometrická shoda jen **0,32 %** a medián **0,15 %**. Průměrná obousměrná shoda přesného průmyslového tieru klesla z 97,23 % na 86,41 %. Pokles znamená ztrátu věrnosti i při snížení RMS. Běh trval 211,9 s a měl jeden reprezentativní hlavní CAD případ bez solidu.

Mikroměření voxelizace na 50 000 náhodných bodech s voxelem 0,25 mm mělo medián 20,7 ms v nativní verzi a 16,7 ms v NumPy. Při 500 000 bodech 185,4 ms a 269,5 ms. Šlo o sedm zahřátých opakování na jedné stanici a souběh auditních procesů. Přínos je závislý na velikosti a distribuovaném ABI. Kritické jsou hraniční souřadnice z 49.

Příkaz fyzické přejímky skončil úspěšným kódem pro 15/15 syntetických porovnání. Release gate sama vykázala `NOT_RELEASED`, 0/15 fyzických podkladů a chybějící validní clean-install a offline receipts. Aktuální AI probe odmítl odvodit inferenci z nepoužitého nebo chybějícího runtime, model se při auditu nenačítal násilně. PnP našlo jen virtuální Oculus zařízení. Syntetický Quest smoke prošel, přesná verze Unity 6000.0.66f2 chybí a instalovaná je 6000.5.4f1. V auditu nebyl nalezen dostupný FreeCAD runtime. Výpis Hyper-V virtuálních strojů skončil odmítnutím oprávnění. Windows Sandbox v tomto prostředí nemá launcher a ADB nevidí žádné zařízení. Vzdálené Actions vyžadují přihlášené `gh`; lokální výsledek se nepočítá jako vzdálený CI run.

Operace na uživatelově ploše selhaly na oprávnění `GetCursorPos`. V Chrome konektoru se otevřelo skutečné Studio a vznikl oddělený testovací projekt `Ukázková rekonstrukce · revize 0`. Rozšíření odmítlo místní soubor kvůli vypnutému file-access. Browser E2E v Playwrightu ověřilo import, kalibraci a STEP přes vlastní testovací prohlížeč. Ruční OS výběr souboru zůstává samostatnou přejímkou.

## Rozsah a přejímací priority

| Vrstva | Pokrytí | Zbývající ověření |
|---|---|---|
| Import, data a měřítko | Formáty a registry souborů, PLY/OBJ/STL, vstupní tok, chybové vstupy a shoda hashů datasetu. | Kalibrované Ferret 3–8 pohledů, přípravek s referencí, velká data na cílové HW. |
| Geometrie, symetrie a CAD | Unit, integrace, browser, Rust, CUDA, reimport a benchmark na dostupných datech. | Nezávislá střídmá metrika ve všech kategoriích, skutečné měření tenkého detailu a ztrát. |
| Metrologie, formáty a výroba | Veřejný kandidát a checksum, ISO/CMM/3MF, body na ploše, fallbacky. | Referenční tolerance, schválená měřicí pravidla, fyzická CMM a nezávislí CAD/slicer konzumenti. |
| SQLite, artefakty a joby | Hashe zdrojů, testy životního cyklu, zálohy a REST/MCP hranice. | Víceprocesový restart při výpadku napájení, disk full a běh pod podporovaným OS po instalaci. |
| Studio, REST, MCP a CLI | Schémata, živá anonymní hranice, Chrome a řízené browser E2E s jednotlivými regresními výsledky v evidenci. | Rozšířený fyzický keyboard/AT a WebView2 průchod, dlouhé notifikace, původ modelu a potvrzení obsluhou. |
| Distribuce a runtime | Windows build, wheel, Rust, CI, dřívější Docker reprodukce nad identickým Dockerfile/lockem. | Čistá Windows VM, podpis, SBOM a instalační lifecycle. Linux/Docker doložit pouze pokud je v rozsahu distribuce. |
| AI, GPU a Quest | Locked CUDA sada, stav release preflight, syntetická stereo geometrie a Quest build preflight. | Živá konkurenční inference, skutečný Quest, snímání dvou kamer a přesná kalibrace. |
| Specifikace, dokumentace a důkazy | 230 formálních ID, 57 kapitol, 13 produktových položek a checklist. Návaznosti po jednotlivých souborech. | Aktualizovat zastaralé statusy a odkazy k budoucímu vydání. |

1. Zachovat opravený oficiální Windows build a shodu OpenAPI. Uzavřít čistou instalaci a offline přejímku. Rozhodnout a popsat povolenou míru výkonnosti a výstupů výrobních integrací.
2. Opravit CMM agregaci, nesprávné označení HTML protokolu a teselaci Bunny před 3MF exportem. Prověřit vazbu na konkrétního kandidáta a SQLite revizi i u zbývajících exportů.
3. Sjednotit nativní a NumPy voxelizaci a skutečně přibalit odsouhlasenou DLL. Výkon měřit na jednom shodném oraclu a stejném vzorkování.
4. Znovu projet CI, samostatné CPU a GPU běhy, restart akce a offline workflow z aktuálního instalačního hashe. Trasovatelnost doplnit o přímé odkazy na aktuální výsledky.
5. Před uznáním release provést samostatnou přejímku Ferret/CMM, Quest a potvrzených editorů. Zdrojové, syntetické a historické důkazy mají vymezený rozsah.

**Rozsah přejímky.** Auditovaná kopie a pozdější cílené ověření mají samostatné manifesty. První souhrnné sady pokrývají první kopii. Dočasný výstup validačního CLI je uložen samostatně v evidenci. Soubor reportu v první kopii byl po pokusu obnoven k původnímu hashi. Druhá má cílené zkoušky změněných oblastí a samostatný build. Ten v izolaci přegeneroval jediný původní soubor `src-tauri/resources/sidecar-manifest.json` z hashů nového sidecaru. Fyzická metrologie, čistá Windows VM bez vývojového prostředí, licence k redistribuci všech volitelných datasetů, reálný Quest, reálný Ferret a živá kompatibilita FreeCAD mají uvedený rozsah nebo blokátor. U žádné z těchto podmínek samotný test syntetických dat neuzavírá fyzickou přejímku. Lokální Hub operace v tomto hostu nebyly v živém MCP schématu vystaveny. Práci evidoval Codex goal.

## Poslední kontrola pracovního stromu

Závěrečný snímek má **1 436 souborů**, z toho 1 370 sledovaných Gitem. SHA-256 manifestu je `c20551b8c60609f0867f1e0e7541f038256d9ce857246aad091896cf8e4fa48d`. Proti druhému manifestu `07c51ee159fad590578c347d813ca1340825231dab99c367972daac73a458d89` má pět změněných a tři nové soubory. Odstraněno bylo nula souborů. HEAD je `a2c2b3e440b177e6cd64665b8c7c8e9873d2a876`.

- Oddělený crate se zdrojovým hashem `0dd6ad9c7afa1e1651ac58c59a7143bd6c881b129f2c1176f3f6ed29bb62975c` prošel `cargo fmt --check`, **11/11** Rust testy, `cargo clippy -- -D warnings` a release kompilací.
- Na nově sestavené DLL s ABI 2 a hashem `52f636d11e28c9173220ac660c4f7f6ee801fe3967016311349af1afc2c922a6` reprodukoval krok 0,1 mm rozdíl pro x = 0,29 a 0,30 mm. Rust vrátí dva body, NumPy jeden centroid x = 0,295 mm. Nález 49 zůstává otevřený.
- Přesun šesti operací do routerů pro AI, MCP, události a workflow prošel cíleně **21/21** testy s jedním upozorněním Starlette na zastaralou integraci `httpx`. Výběr zahrnul kontrakt rout, AI, rekonstrukční úlohy, workflow a HTTP CAD roundtrip včetně SSE. Ruff prošel pro šest dotčených Python souborů. [Kontrakt rout](../tests/test_api_route_contract.py#L15) · [HTTP roundtrip](../tests/test_api_flow.py#L105)
- Porovnání dvou inicializovaných aplikací před a po přesunu dalo shodnou kanonickou reprezentaci 134 HTTP rout, 2 WebSocket rout, 124 cest OpenAPI, HTTP statusů a závislostí bez duplicit metod. SHA-256 reprezentace `73de336f110b2b8d0e9d0cfb2ac83d79f2bcb69540419a540dd4a7ed4f73807a`. Následující úprava tří routerů měla identický AST. V `api.py` ubyly čtyři nepoužívané importované symboly. Vytvoření workflow nyní používá jednu časovou hodnotu pro oba počáteční sloupce. SSE dál vrací jednorázový výpis historie. [Registrace routerů](../scan2cad_recovery/api.py#L178) · [Workflow](../scan2cad_recovery/routes/workflows.py#L47) · [SSE](../scan2cad_recovery/routes/events.py#L34)
- Vydávací balík, SBOM, celkové běhy Pythonu, Chromium a GPU jsou přiřazené k dřívějším manifestům. Závěrečný snímek má výše uvedené cílené kontroly. Pro vydání zbývá sestavit a přijmout instalátor z konečného zdrojového hashe.

| Soubor | Změna a kontrola |
|---|---|
| [Rust geometrie](../crates/scan2cad-geometry-core/src/lib.rs#L151) | Změněn · formátování, testy, Clippy, release DLL a numerická hranice |
| [Historický audit](SCAN2CAD_FULL_AUDIT_2026-11-24.md#L279) | Změněn · kontrola doplňků k browser testům, Rustu a extrakci API |
| [REST kompozice](../scan2cad_recovery/api.py#L178) | Změněn · registrace, importy, OpenAPI a HTTP kontrakt |
| [Systém a MCP](../scan2cad_recovery/routes/system.py#L55) | Změněn · stav MCP a HTTP kontrakt |
| [Test rout](../tests/test_api_route_contract.py#L15) | Změněn · veřejný kontrakt, autentizační závislosti a vlastnictví přesunutých rout |
| [AI router](../scan2cad_recovery/routes/ai.py#L12) | Nový · inventář modelů a HTTP kontrakt |
| [Router událostí](../scan2cad_recovery/routes/events.py#L16) | Nový · historie, jednorázový SSE a HTTP kontrakt |
| [Router workflow](../scan2cad_recovery/routes/workflows.py#L20) | Nový · seznam, vytvoření a řízení životního cyklu ve zkouškách |

<details><summary>SHA-256 osmi souborů v závěrečném rozdílu</summary>

- `0dd6ad9c7afa1e1651ac58c59a7143bd6c881b129f2c1176f3f6ed29bb62975c`  `crates/scan2cad-geometry-core/src/lib.rs`
- `828d6879152339df9d846a599397502fc38a5809fd4b8501b98b970e1b0d8977`  `docs/SCAN2CAD_FULL_AUDIT_2026-11-24.md`
- `eab533e00be895ff001738c704e0199546264f059fc00df3d3a1099ea3a326d0`  `scan2cad_recovery/api.py`
- `b3616bfab634ea24bf6fc0089c237e56674243d69136ae4679057e9e6578c2c4`  `scan2cad_recovery/routes/ai.py`
- `05c7b35cced4b638ed2e51539596527980c6a9879c75720fc491e42d1388b6b5`  `scan2cad_recovery/routes/events.py`
- `fede789e33e4d2a19d496cbf0ce5bedc747ca4b5993afd1288118eac08a1ddad`  `scan2cad_recovery/routes/system.py`
- `fcfeaa730af37d96ed70adbdba5394d370badbf17929add1eed3bec5c444f1f3`  `scan2cad_recovery/routes/workflows.py`
- `7161d41b8a639b3af528c08ee6793e97881c095636113012bba4f982ccf57749`  `tests/test_api_route_contract.py`

</details>

## Podrobnosti k nálezům 01–45

Historické důkazy níže popisují stav při objevu. Aktuální stav a podmínky přejímky jsou v [souhrnu nálezů](#převzatých-45-nálezů).

### Nález 01 – Windows balicí recept

**Potvrzeno spuštěním.** Oficiální skript volá `packaging/scan2cad-server.spec`. Recept odvozuje web, DLL a vstupní skript z adresáře specifikace a skončí na `RuntimeError: Missing native geometry library` s cestou pod `packaging/scan2cad_recovery`. Test Windows packagingu kontroluje řetězec s chybnou cestou a může projít. [Build](../scripts/build_windows_dist.ps1#L88) · [Spec](../packaging/scan2cad-server.spec#L7) · [Test](../tests/test_windows_packaging.py#L83) · [PyInstaller](https://pyinstaller.org/en/stable/spec-files.html#globals-available-to-the-spec-file)

### Nález 02 – Metrologie při chybějícím měření

**Potvrzeno přes REST.** Kandidát s CAD IR a bez měření vrátil HTTP 200, `overall_status=PASS`, `point_count=0` a 100 %. Cesta na chybějící nebo nečitelné validaci pokračuje s prázdnými odchylkami. Generátor z nich vyrobí samá nulová rezidua a úplnou shodu. Dotčený je i HTML report. [REST JSON/HTML](../scan2cad_recovery/api.py#L1376) · [Statistika](../scan2cad_recovery/metrology_report.py#L33) · [Rozhodnutí PASS](../scan2cad_recovery/metrology_report.py#L181)

**Potvrzeno také z instalovaného CLI.** `--report-html` pro syntetickou destičku uvádí třídu `ISO 2768-f`. Volá porovnání parametrů návrhu se stejnými parametry návrhu. Popisek report označuje za výpočetní porovnání skenu a CAD. Výstup CLI přitom správně přiznává stav `INSUFFICIENT_DATA` pro ověření kandidáta. [CLI](../scan2cad_recovery/cli.py#L168) · [HTML šablona](../scan2cad_recovery/metrology.py#L177)

### Nález 03 – Vazba odchylek na kandidáta

**Potvrzeno přes REST a čtením Studia.** Se dvěma kandidáty report spojil hash CAD IR kandidáta B s odchylkami kandidáta A. Dotazy vybírají nejnovější artefakt každého druhu zvlášť. DXF tlačítko ze Studia používá projektovou URL, která vybírá poslední CAD IR bez ohledu na otevřeného kandidáta. Podobnou vazbu vyžadují výkresy, heatmapy, certifikát a GD&T. ZIP už má explicitní ID kandidáta. [REST export a reporty](../scan2cad_recovery/api.py#L1271) · [Certifikát](../scan2cad_recovery/api.py#L1569) · [Tlačítka Studia](../web/app.js#L2487)

**Potvrzeno geometrickým případem.** Náhradní heatmapa používá nejbližší vrchol a znaménko odhaduje od těžiště. Tři body na ploše 20mm kvádru a 0,02 mm na obou jejích stranách dostaly přibližně −14,14 mm. Přesné vzdálenosti byly 0, 0,02 a 0,02 mm. Náhradní REST výpočet navíc bere poslední uložený sken bez načtení kalibrace a registrace. [Výpočet heatmapy](../scan2cad_recovery/heatmap_generator.py#L83) · [REST fallback](../scan2cad_recovery/api.py#L1433)

### Nález 04 – Výrobní panel a DXF

**Potvrzeno ve zdroji a na odpovědi DXF.** Tlačítko CNC/3D volá DXF endpoint, který vrací `application/dxf` a DXF hlavičku. Prohlížeč souboru vynutí název `model.gcode`. Uzavřeným kandidátům panel bez vyhodnocení nastaví `DFM: OVĚŘENO` a `Bez podpěr`. Objem je 45 % objemu obalového kvádru s minimem 0,1 cm³ a od něj se odvozuje hmotnost. Modul CAM export při vstupu z pouhých rozměrů odmítá. [Studio](../web/app.js#L2468) · [Výchozí text panelu](../web/index.html#L445) · [DXF endpoint](../scan2cad_recovery/api.py#L1271) · [CAM](../scan2cad_recovery/cam_toolpath_generator.py#L19)

### Nález 05 – Fyzická a instalační přejímka

**Otevřená přejímka dle aktuálního plánu.** Chybí čistá Windows VM atestace pro finální instalátor, stejný objekt z více pohledů skenerem Ferret a nezávislé fyzické měření 0/15. Zdrojové testy, syntetické případy, zabalený wheel a historické smoke testy pokrývají jiné podmínky. [Brány vydání](SCAN2CAD_COMPLETION_PLAN.md#L19) · [Release gate](../scan2cad_recovery/release_gate.py#L293)

**Přejímka.** Na jediném identifikovaném kandidátu ověřit čistou instalaci bez Pythonu/Gitu/Carga, offline start a restart, import, potvrzení, STEP, zachování dat po upgradu a odinstalaci a ukončení celého procesního stromu. Udělat samostatnou reálnou sadu pro Ferret a nezávislou sadu 15 fyzicky změřených dílů s původem, kalibrací, nejistotou a podepsanými výsledky. Uvolnit produkční status až podle skutečných release podmínek.

### Nález 06 – Historie a odběr událostí

**Potvrzeno přes REST a OpenAPI.** `GET /projects/{pid}/events` je registrován dvakrát. Živý handler vrací pole `detail`, OpenAPI inzeruje operaci `project_events`, jejíž implementace vrací `payload` a `created_at`. Stream načte celou historii do paměti, jednou ji odvysílá a skončí. Klient nemá kurzor pro pokračování. [Aktuální historie](../scan2cad_recovery/routes/events.py#L16) · [Aktuální stream](../scan2cad_recovery/routes/events.py#L34) · [OpenAPI kontrakt](../contracts/openapi_generated.json)

### Nález 07 – Odezva během importu

**Potvrzeno ve zdroji a izolovaným ASGI testem.** Asynchronní upload zapisuje bloky synchronně. Následně na event loopu provádí kontroly souboru, načtení geometrie, metadata, databázovou transakci a publikaci. Při záměrně zpomaleném parseru čekal neškodný paralelní dotaz na dokončení práce uploadu. Výsledek simulace nedává produkční latenci. Quest import má vlastní async cestu se souvisejícím rizikem a potřebuje stejný test. [Scan upload](../scan2cad_recovery/routes/scans.py#L437) · [Quest upload](../scan2cad_recovery/quest_capture_api.py#L35)

### Nález 08 – Restart a zrušení CAD práce

**Potvrzeno dvěma instancemi aplikace nad izolovaným Store.** Startup druhé aplikace převedl vložené stavy `RUNNING` a `CANCEL_REQUESTED` na `INTERRUPTED` a smazal příznak zrušení. Obnova dovolí přerušenou úlohu znovu spustit. SQLite přijímá změnu stavu před založením daemon threadu, jehož identita existuje jen v daném procesu. Zkouška použila stavové záznamy bez aktivních workerů. [Startup](../scan2cad_recovery/api.py#L71) · [Start workeru](../scan2cad_recovery/api.py#L2081) · [Resume a cancel](../scan2cad_recovery/api.py#L2196)

### Nález 09 – Věrnost rekonstrukce

**Potvrzeno výpočtem na jednom párovaném případu.** Limulus s 2 000 body vytvořil `PRISMATIC_EXTRUSION`, jeden solid a stav `SUCCESS`. Shoda v toleranci 0,2 mm byla 1,25 %, symetrické RMS 14,36 mm. Univerzální engine v některých prvních větvích měří věrnost, v náhradních větvích exportuje po odlišných kontrolách. Cesta je v tomto rozsahu prokazatelně dostupná přes benchmark. Produkční Studio používá další rekonstrukční cesty. [Univerzální engine](../scan2cad_recovery/universal_cad_reconstruction.py#L628) · [Benchmark runner](../scripts/run_strict_large_benchmark.py#L397)

### Nález 10 – Rozsah benchmarku

**Potvrzeno reportem a opakováním případu.** Historický JSON s SHA-256 `8e9915872f4a3afa9fa2171b858f9478e27caf48bc35a7d4564ecd69500ec948` uvádí 24 výstupů s jedním solidem. Z 15 skórovaných případů je průměrná shoda 0,32 % a medián 0,15 %, dalších 9 případů má pouze reálný vstup bez párované reference. Všech 24 strategií v reportu je prázdných. Runner čte `reconstruction_strategy`, univerzální engine vrací `strategy`. Souhrn počítá „platné solidy“ z kladného `solid_count` a exit code kontroluje dokončení a chyby. [Vyhodnocení CAD](../scripts/run_strict_large_benchmark.py#L423) · [Souhrn](../scripts/run_strict_large_benchmark.py#L492) · [CLI brána](../scripts/run_strict_large_benchmark.py#L1039) · [Omezení referencí](../fixtures/large_scale_benchmark/organic/README.md)

### Nález 11 – Velké skeny a slučování

**Potvrzeno validačním guardem.** `platanus_occidentalis_large_stress.ply` má 206 966 373 bajtů a vrací `FILE_SIZE_LIMIT`. Běžný import je omezen na 128 MiB, 500 000 vrcholů a 2 000 000 trojúhelníků. Benchmark má vlastní loader a explicitní subsampling, takže průchod velké fixture sám nedokládá průchod produkčním importem. V multi-scan merge vznikají sloučená pole před některými limity výstupu. [Intake limity](../scan2cad_recovery/upload_guard.py#L7) · [Benchmark loader](../scripts/run_strict_large_benchmark.py#L363) · [Multi-scan merge](../scan2cad_recovery/multiscan_workflow.py#L431)

### Nález 12 – Paměť exportu a integrita zápisu

**Staticky potvrzeno.** API drží celý ověřený artefakt v paměti. ZIP čte jednotlivé artefakty a současně skládá celý komprimovaný archiv v `BytesIO`. Studio dělá při kontrole SHA další převod celého blobu na `ArrayBuffer`. Store už umí po blocích ověřit hash a chrání neměnné názvy. Vynucený výpadek mezi publikací souboru a DB commitem může zanechat osiřelý soubor k auditu. [Store](../scan2cad_recovery/store.py#L180) · [ZIP](../scan2cad_recovery/api.py#L1539) · [Browser download](../web/app.js#L1614)

### Nález 13 – Koordinace GPU a inference

**Částečně ověřeno.** Host má RTX 5070 Ti 16 GB. Scheduler koordinuje účastníky používající jeho SQLite rezervace. Externí GPU aplikace jsou pro něj poradní zátěž a ověření PID připouští zbylou rezervaci při znovupoužití PID. README uvádí volitelnou offline AI s potřebou nezávislé kontroly komunikace. Lokální Torch `2.12.1+cu130` se liší od uzamčené `2.13.0+cu130`. [Scheduler](../scan2cad_recovery/gpu_scheduler.py#L244) · [AI model manager](../scan2cad_recovery/model_manager.py#L223) · [Lock](../uv.lock#L1296) · [Offline politika](../README.md#L86)

### Nález 14 – Parita REST, MCP a CLI

**Částečně ověřeno.** Výsledek pro otevřenou plochu a solid má sdílenou kategorizaci a testy. Runtime identita MCP hashuje jeden modul, takže změnu importovaného validátoru bez změny tohoto modulu rozliší pouze doplňková identita buildu. Historická kombinace nula solidů a kladný objem je samostatná stopa. Aktuální validátor takový stav odmítá na úrovni doménové klasifikace. [MCP runtime](../scan2cad_recovery/mcp_server.py#L82) · [Mechanismus identity](../scan2cad_recovery/runtime_identity.py#L10) · [Validace](../scan2cad_recovery/result_quality.py#L23)

### Nález 15 – Platformní deklarace wheelu

**Potvrzeno čerstvým buildem a izolovanou instalací.** Vznikl `py3-none-any` wheel s `Root-Is-Purelib: true` a přibalenou x64 Windows DLL. README připouští novější Python, uzamčená konfigurace omezuje prostředí na Windows AMD64 a Python 3.11. Bez explicitního Pythonu zvolil `uv` ve fresh env verzi 3.14.6 a lock ji odmítl. Instalace se zadaným Pythonem 3.11 uspěla, `uv pip check` i tam hlásí chybějící `msvc-runtime` pro PyMeshLab. Stávající GPU venv má navíc konflikt závislostí Torch/setuptools, který v uzamčeném GPU prostředí ověřen nebyl. [Konfigurace a wheel](../pyproject.toml#L41) · [README](../README.md#L14) · [Python platform tags](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)

### Nález 16 – Frontendový a distribuční CI

**Potvrzeno.** Všech deset `tests/*.cjs` dalo 87 prošlých testů a 1 selhání. Test multi-scan vyhledává route v `api.py`, přesunutou do `routes/scans.py`. GitHub job vybírá jen pět souborů a tento test vynechá. TypeScript gate zahrnuje `web/ts` a deklarace, hlavní JavaScript obslouží syntax test, moduly pod `web/app` stávající CI smyčka míjí. Lokální CI používá `not browser`, GitHub `not browser and not distribution`. Široká Python sada odhalila sedm testů mířících na staré umístění implementace a chybějící popis operace OpenAPI. Paralelní změna opravila cíle testů i popis a cílené kontroly nového stavu prošly. [Regresní test](../tests/test_multiscan_resume.cjs#L118) · [Přesunutá route](../scan2cad_recovery/routes/scans.py#L191) · [CI](../.github/workflows/ci.yml#L40) · [Lokální CI](../scripts/run_local_ci.ps1#L119) · [TypeScript](../tsconfig.json)

### Nález 17 – Quest PCVR a Unity

**Částečně ověřeno.** Syntetický Python smoke prošel pro 15°, 30° a 45°. CI spouští Python geometrii a statické Unity kontrakty. Repo sleduje `Packages/manifest.json`; `packages-lock.json` není verzovaný. Skript očekává editor `6000.0.66f2`, dostupný editor na hostu je `6000.5.4f1`. Přejímka skutečného headsetu, optiky a runtime čeká. [Quest CI](../.github/workflows/pcvr-geometry.yml#L27) · [Unity build](../scripts/build_pcvr_windows.ps1#L19) · [Unity verze](../pcvr/ProjectSettings/ProjectVersion.txt) · [Quest postup](../pcvr/README.md#L96)

### Nález 18 – Závislosti, licence a SBOM

**Potvrzeno pro Windows strom závislostí.** OSV mezi 247 veřejnými verzemi crates v normálním a build stromu Tauri našlo `url 2.5.8` s bezpečnostní opravou od 2.5.9. Dále označilo `rand 0.7.3` s podmíněným problémem a neudržované `instant 0.1.13` a `fxhash 0.2.1`. Dosažitelnost z běžných produktových vstupů nebyla ověřena. Python audit locku a npm audit doběhly bez zjištěných zranitelností v jejich rozsahu. [Zamčené url](../src-tauri/Cargo.lock#L3465) · [RustSec url](https://rustsec.org/advisories/RUSTSEC-2026-0592.html) · [RustSec rand](https://rustsec.org/advisories/RUSTSEC-2026-0097.html) · [RustSec instant](https://rustsec.org/advisories/RUSTSEC-2024-0384.html) · [RustSec fxhash](https://rustsec.org/advisories/RUSTSEC-2025-0057.html)

### Nález 19 – Výkonnost vieweru a metrologie

**Měřeno na místním syntetickém případu.** Pro 5 120 trojúhelníků a 400 bodů vyšlo indexované měření bod–síť 37,4 ms proti 548,3 ms u naivního, medián tří opakování po zahřátí. Největší rozdíl výsledků byl přibližně `3,6 × 10⁻¹⁵ mm`. Poměr přibližně 14,7× platí pro tento vstup. Ve vieweru může software fallback při manipulaci překreslovat každou změnu ukazatele a znovu promítat a řadit geometrii. Přínos jeho optimalizace zatím nebyl změřen. [Indexovaná vzdálenost](../scan2cad_recovery/metrology_benchmark.py#L295) · [Viewer draw](../web/viewer.js#L355) · [Pointer a wheel](../web/viewer.js#L752)

**Další práce.** Profilovat horké fáze podle tabulky níže. Zavést maximálně jeden render na frame, LOD při interakci a práci mimo UI vlákno pouze tam, kde profil ukáže přínos. U multi-scan oddělit cenu čtení, registrace a merge, u metrologie cenu přípravy indexu a samotné query. Sdílet mezivýsledky podle vstupního hashe, parametrů a verze algoritmu po ověření invalidace. U datasetu zaznamenávat pokrytí a chybu vedle času.

### Nález 20 – Rozdělení aplikačních modulů

**Potvrzeno mapováním a statickou kontrolou.** Po dosavadních přesunech má API 3 075 řádků, MCP 6 309, general reconstruction 3 403 a Studio app 3 965. Kontrola `F401,F841` v produkčním Pythonu našla 113 hlášení o importech a 32 o proměnných, běžná Ruff brána povoluje jen `F821`. Rozměr souboru je signál pro orientaci. Konkrétní náklady jsou dvojí registrace událostí, rozdílný výběr kandidáta, různá pravidla fallbacku a testy závislé na fyzickém umístění routy. [Ruff nastavení](../pyproject.toml#L86) · [Aktuální refaktor](SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md) · [Rozhraní API](../scan2cad_recovery/api.py#L116)

### Nález 21 – MCP a surové CAD skripty

**Důkaz.** Kontrolovaný test s nahrazeným workerem ukázal, že `cad_compile_script` zavolá kompilátor i s neexistujícím projektem. Veřejná signatura nemá potvrzení. Skutečný worker používá přímý `exec`. REST vyžaduje potvrzení, ale jeho procesový timeout řeší délku běhu a práva procesu neomezuje. SSE v použité konfiguraci poslouchá na loopbacku a má ochranu proti DNS rebindingu. Tuto hranici je nutné zachovat. [MCP](../scan2cad_recovery/mcp_server.py#L3088) · [Worker](../scan2cad_recovery/cad_worker.py#L302) · [REST](../scan2cad_recovery/api.py#L2485)

### Nález 22 – Tauri kompilace bez sidecaru

**Důkaz.** `cargo check --locked --offline` v izolované kopii selhal na `path matching binaries/scan2cad-server-x86_64-pc-windows-msvc.exe not found`. Dev build na původním hostu s existujícím sidecarem dříve prošel. Git obsahuje signaturu `externalBin`, výsledný soubor je ignorovaný. CI spouští Rust check na samostatném runneru bez kroku sestavení sidecaru. [Tauri konfigurace](../src-tauri/tauri.conf.json#L47) · [CI job](../.github/workflows/ci.yml#L73)

### Nález 23 – Asymetrie a certifikační stav CMM

**Důkaz.** Bod s odchylkou +0,09 mm při mezích −0,10/+0,03 mm vrátil `PASS`, `certified=true` a připsal mu výchozí přístroj Zeiss Prismo a ISO 10360-8. Algoritmus používá normu vektoru a maximum absolutních mezí. Obě meze se tak sloučí do symetrického pásma. ISO 10360-8 se podle ISO věnuje přejímce a opakovanému ověřování výkonu konkrétních souřadnicových měřicích systémů. [CMM výpočet](../scan2cad_recovery/cmm_inspector.py#L59) · [ISO 10360-8](https://www.iso.org/standard/54522.html)

### Nález 24 – 3MF a vazba na kandidáta

**Důkaz.** REST vrátil 200 pro chybějící projekt a vytvořil 3MF se třemi vrcholy a trojúhelníkem odkazujícím na index 9. Obyčejný název `Část` i nečíselný údaj v souřadnicích vyvolaly 500. Funkce pouze ověřuje neprázdnost, konverze NumPy stojí mimo obsluhu očekávaných chyb. 3MF referencuje vrcholy podle jejich indexů. [REST 3MF](../scan2cad_recovery/api.py#L2950) · [Zápis formátu](../scan2cad_recovery/threemf_export.py#L39) · [Specifikace 3MF](https://github.com/3MFConsortium/spec_core/blob/master/3MF%20Core%20Specification.md)

### Nález 25 – Docker a Linux runtime

**Důkaz.** Skutečný build selhal na chybějícím `libgl1-mesa-glx` v použitém `python:3.11-slim`. Oddělený Linux build s uzamčeným `uv 0.11.30` selhal na podporovaných prostředích locku pro Windows AMD64 Python 3.11. `uvicorn --factory` navíc dostává továrnu vyžadující `data_dir` a `token`, ale recipe je nepředává. Docker navrhuje naslouchat na všech rozhraních, desktopový kontrakt předpokládá loopback. [Dockerfile](../Dockerfile#L2) · [Lock konfigurace](../pyproject.toml#L41) · [Factory](../scan2cad_recovery/api.py#L116)

### Nález 26 – Autorita STEP round-trip

**Důkaz.** Worker zkontroluje živý OCC tvar a zapíše STEP/STL. Do validace vloží `step_roundtrip=True` a předpokládaný analytický objem rovný naměřenému. Kanonizace je textová a geometry reimport neprovádí. REST fast-live metrologie navíc čte poslední sken podle projektu, z neznámého měřítka vyrobí faktor 1 a porovnává vzorek proti vrcholům STL. [Worker report](../scan2cad_recovery/cad_worker.py#L321) · [REST metrologie](../scan2cad_recovery/api.py#L2527) · [Kanonizace](../scan2cad_recovery/step_canonicalizer.py#L9)

### Nález 27 – FreeCAD integrace

**Důkaz.** Popsané spuštění synchronizace v makru pouze vypíše inicializaci. Funkce má natvrdo nastavený port a spouští obsah odpovědi v procesu FreeCAD bez ověření hashe. Generátor skládá obecné Part objekty, vkládá výchozí rozměry a na závěr zapisuje jeden `Part::Feature`. Operace bez vlastní větve se zahodí a otvory řežou pouze první těleso. Technicky deklarovaný živý parametrický strom z toho nevzniká. [Makro](../scripts/freecad_bridge_addon.py#L17) · [Převod prvků](../scan2cad_recovery/cad_bridge.py#L37) · [Výsledný objekt](../scan2cad_recovery/cad_bridge.py#L95)

### Nález 28 – Identita souboru pro slicer

**Důkaz.** Bez existujícího projektu prošel neškodný dry-run s dočasným souborem mimo workspace. Endpoint používá přímo `model_path`; následný dispatch podporuje i systémový handler souboru. `DISPATCHED` potvrzuje předání požadavku. [REST dispatch](../scan2cad_recovery/api.py#L2937) · [Slicer proces](../scan2cad_recovery/slicer_integration.py#L106)

### Nález 29 – Hranice odinstalace

**Staticky potvrzeno.** Argument `--dir` se předává rovnou odinstalaci se `shutil.rmtree(..., ignore_errors=True)`. Vygenerovaný skript rovněž maže celý obsah. Kontrola vlastnictví, manifest odstraněných položek a rozlišení uživatelských dat chybí. Jde o existující alternativní bootstrap vedle oficiálního Tauri balení. [Bootstrap uninstall](../scripts/installer_bootstrap.py#L114) · [Přímá CLI odinstalace](../scripts/installer_bootstrap.py#L138) · [Alternativní packaging](../scripts/package_windows.py#L1)

### Nález 30 – Úplnost benchmarkových podkladů

**Důkaz.** Čistá kopie má 114 ze 126 hashovaných referencí hlavní sady a všechny vstupní párované i reálné organické skeny. Chybí 12 hlavních referencí a pět dvojic organických referencí OBJ/PLY. Všech 22 souborů se shodným hashem bylo dostupných v ignorovaném adresáři původní workspace. Pro všech 164 kontrolovaných referencí a skenů seděly hashe po dohledání declared scope; 142 bylo přímo v auditované kopii. Běžící cleaning v samostatné kopii dokončil 342/378 hlavních případů a 9/24 organických. [Registr](../fixtures/strict_large_benchmark_registry.json) · [Organický manifest](../fixtures/large_scale_benchmark/organic/SCAN_MANIFEST.json) · [Benchmark CLI](../scripts/run_strict_large_benchmark.py#L956)

### Nález 31 – GPU fixture a rezervace

**Důkaz.** Na skutečné RTX 5070 Ti s uzamčeným Torch 2.13.0+cu130 prošlo 263/265 testů. Test GGUF očekává příponu lokálního souboru. Čistá kopie našla podporovaný Ollama blob bez přípony. Test dvou rezervací používá výchozí sdílenou DB. S vlastní DB prošel, s živou kontrolovanou rezervací 768 MiB zopakoval `cpu,cpu` místo `cpu,cuda`. To odpovídá snížené dostupné kapacitě. [GGUF detekce](../scan2cad_recovery/model_manager.py#L191) · [Model test](../tests/test_model_manager.py#L286) · [Rezervační test](../tests/test_performance_and_scheduling.py#L143) · [SQLite rezervace](../scan2cad_recovery/gpu_scheduler.py#L77)

### Nález 32 – Vznik octree dlaždic

**Důkaz.** Obě routy čtou `octree.json` a dlaždice z adresáře projektu. V aplikačním zdroji vzniká instance builderu pouze v getteru. Aktivní build octree v dohledaných voláních zajišťují testy ruční přípravou dat. [Octree routy](../scan2cad_recovery/api.py#L3003) · [Builder](../scan2cad_recovery/pointcloud_octree.py#L112) · [Ruční příprava fixture](../tests/test_new_features_api.py#L112)

### Nález 33 – Výrobní heuristiky DFM

**Důkaz.** Obyčejný kvádr s kolmými stěnami vrací `moldable_injection=true`. Maska úkosu vynechá úhel 0°. Plochu dna přitom vyhodnotí jako převis vyžadující podpěru, protože nepoužívá kontaktní rovinu. Kontrola CNC hledá konkávnost podmínkou úhlu většího než π a reportuje z odvozeného počtu obecných varování. [DFM výpočet](../scan2cad_recovery/dfm_analyzer.py#L59)

### Nález 34 – Validita STEP PMI

**Důkaz.** Obyčejný soubor s diagnostickým textem a jediným calloutem vrátil `EXPORTED` a `pmi_count=1`. Výstup neměl hlavičku STEP. Funkce přepisuje hlavičku a dopisuje entity jako text, platnost schématu a vazbu na skutečné geometrické prvky nekontroluje. [PMI export](../scan2cad_recovery/step_pmi_exporter.py#L34) · [Návratový stav](../scan2cad_recovery/step_pmi_exporter.py#L124)

### Nález 35 – Segmentace nesouvislých bodů

**Důkaz.** Čtyřicet izolovaných bodů 10 mm od sebe při toleranci 1 mm vrátilo `ASSEMBLY_SEGMENTED` s jedním tělesem. Pokud žádný klastr nesplní minimum, kód zabalí všechna data do jednoho klastru. U hustého klastru navíc každá expanze znovu vrací sousedy a odebírá první prvek Python seznamu. [Segmentace](../scan2cad_recovery/assembly_separator.py#L47) · [Volající pipeline](../scan2cad_recovery/unified_pipeline.py#L33)

### Nález 36 – Řízené chyby vstupů

**Důkaz.** REST odmítl bez přihlášení všech 128 chráněných operací. Neascii hodnota v Bearer hlavičce skončila 500 v porovnání `hmac.compare_digest`. Více geometrických handlerů konvertuje netypované hodnoty mimo blok zpracování chyby. Stejný vzor porovnání používá WebSocket terminálu. [HTTP auth](../scan2cad_recovery/api.py#L156) · [WebSocket auth](../scan2cad_recovery/api.py#L2605) · [Příklad numerického endpointu](../scan2cad_recovery/api.py#L2901)

### Nález 37 – Fyzická přejímka v CLI

**Důkaz.** Čerstvá validace reprodukovala `all_accepted=true`, 15/15 geometrií, `dataset_class=synthetic`, `physical_evidence_status=UNVERIFIED` a 0 nezávislých skenů. CLI pojmenované jako fyzická přejímka odvozuje návratový kód z `all_accepted`. Samostatná release brána při stejné fixture vykazuje správně nulu. [CLI](../scripts/run_acceptance_validation.py#L7) · [Validační stav](../scan2cad_recovery/acceptance_validator.py#L380) · [Release politika](../scan2cad_recovery/release_gate.py#L293)

### Nález 38 – Rozsah kanonizace STEP

**Důkaz.** Deterministický přepis času se aplikuje na celý soubor. Test s poznámkou s časovým údajem na konci korektního STEP změnil její text. Rovněž se natvrdo zapisuje verze translátoru 7.9. Identita konstrukčního obsahu a provenance mají různou životnost. [STEP kanonizace](../scan2cad_recovery/step_canonicalizer.py#L9)

### Nález 39 – Lokální coverage databáze

**Důkaz.** Sledovaný `.coverage` je SQLite snapshot s devíti absolutními cestami. Historické release JSON mají různé tvary a část z nich postrádá revizi na nejvyšší úrovni. Lokální privacy skript prošel nad celým sledovaným seznamem a vlastní sadou vzorů. Záznam coverage potřebuje explicitní původ. [Sledovaný coverage soubor](../.coverage) · [Starší release report](../reports/audit2_release_gate_current.json) · [Privacy kontrola](../scripts/audit_data_privacy.py#L18)

### Nález 40 – Přesnost dokumentace

**Důkaz.** Návod deklaruje plnou kompatibilitu s více CAD systémy. Stavový plán používá pro FreeCAD popis živé synchronizace a pro assembly historické `VERIFIED` z úzkých syntetických testů. Výsledky 27 a 35 ukazují konkrétní mezery. Audit nalezl absolutní `file://` odkazy s cestou konkrétního stroje. [Beginner guide](BEGINNER_GUIDE.md#L28) · [FreeCAD položka](SCAN2CAD_COMPLETION_PLAN.md#L1469) · [Assembly ověření](SCAN2CAD_COMPLETION_PLAN.md#L1401)

### Nález 41 – Centroidy voxelů a parita cest

Rust pro každý voxel vrací průměr souřadnic a pořadí podle iterace `HashMap`. NumPy vrací první bod v daném voxelu. V téže buňce z x = 0,10 a 0,40 tedy vznikne 0,25 v Rustu a 0,10 bez DLL. Opakované nativní volání mezi výstupními body střídalo pořadí. Neplatný vstup tvaru (2, 6) se v Rustu tiše vyložil jako čtyři XYZ body, NumPy zachovalo tvar (2, 6). Chování mění vstup do úklidu podle dostupnosti DLL. U 50 000 rovnoměrně generovaných bodů byl medián 13,5 ms v Rustu a 49,5 ms v NumPy. U 500 000 bodů 141,6 ms a 858,8 ms. Sedm zahřátých opakování na velikost s voxelem 0,25 mm. Výkon porovnat znovu po sjednocení reprezentanta voxelu. [Python rozhraní](../scan2cad_recovery/rust_geometry.py#L287) · [Rust voxel pipeline](../crates/scan2cad-geometry-core/src/lib.rs#L152) · [Volající úklid](../scan2cad_recovery/scan_cleaning.py#L2406)

### Nález 42 – Věrnost po čištění

Na 114 dostupných referencích v průmyslovém tieru klesla průměrná obousměrná shoda z **97,04 % na 86,06 %**, přestože RMS kleslo v průměru o 87,54 %. Shoda je minimum přední přesnosti a zpětného pokrytí. U spotřebitelského tieru se posunula jen 19,96 → 20,59 % a u silně poškozených dat 6,07 → 7,52 %. Zkouška použila syntetické poškození nad referencemi a benchmarkové výchozí přichycení k primitivům. Dopad konkrétních kroků čištění vyžaduje řízené srovnání. [Výchozí čištění](../scripts/run_strict_large_benchmark.py#L226) · [Obousměrná metrika](../scan2cad_recovery/metrology_benchmark.py#L102)

### Nález 43 – Izolace testů sliceru

Test deklaruje mock spuštění, ale zachytí `subprocess.Popen` a `webbrowser.open`. Aktivní Windows větev používá `os.startfile`. Při auditu opravdu spustila lokální OrcaSlicer s dočasným `model.3mf` obsahujícím testovací text. Instance spuštěné auditem byly zavřeny. V CI test závisí na registraci protokolu a dostupnosti nainstalované aplikace. [Test](../tests/test_slicer_and_3mf.py#L96) · [Windows dispatch](../scan2cad_recovery/slicer_integration.py#L135)

### Nález 44 – Výběr plochy a náhled řezu

Na izolované kopii zůstal při výběru parametrické plochy stav „Klikněte…“ i po průchodu 121 pozicemi viewportu. Stejný test selhal i v cíleném opakování. Druhý test v celé sadě po kliknutí na „Možný výsledek“ stále zobrazoval původní vzorkovaný sken. Při cíleném opakování prošel. Prohlížeč používá výběr z promítnutých CAD trojúhelníků. Čerstvé načtení skenu může smazat `fixtureComparison`, zatímco tlačítko zůstane funkčně bez odezvy. Poslední souvislost je hypotéza ze zdroje. [Výběr plochy](../web/viewer.js#L887) · [Přepsání náhledu](../web/viewer.js#L492) · [Browser test plochy](../tests/test_browser_gui.py#L405) · [Browser test řezu](../tests/test_browser_gui.py#L1597)

### Nález 45 – Kvalita testovacích dvojníků

Test nevytvořitelné otevřené plochy nahrazuje výběr poloměru funkcí přijímající jen poziční argumenty. Produkční kód předává `candidate_budget`, proto test končí TypeError před geometrickými asercemi. Při izolovaném opakování s kompatibilním testovacím dvojníkem dostala funkce rozpočet 8 a všechny aserce prošly. Test projekce fotografie přes MCP očekává kořenové `.venv/Scripts/python.exe`. Relokovaná kopie končí WinError 2 před navázáním stdio. Přímý průchod přes aktivní interpreter ověřil 87 schémat a odpověď PROJECT_NOT_FOUND. [Test plochy](../tests/regression/test_local_density_surface.py#L105) · [Předaný rozpočet](../scan2cad_recovery/pointcloud_surface.py#L318) · [Foto MCP test](../tests/test_mcp_server.py#L48)

## Pokrytí požadavků a specifikace

### Produktová přejímka

| Položka | Oblast | Doložená kontrola a mez |
|---|---|---|
| [01](SCAN2CAD_PRODUCT_SPEC.md#L22) | studio | Playwright Wizard upload, škálování, náhled a STEP. Živý Chrome ověřil vytvoření projektu. Přístup k lokálnímu souboru v jeho rozšíření vypnutý. |
| [02](SCAN2CAD_PRODUCT_SPEC.md#L23) | spatial | Testy převodu jednotek, kalibrace a zastavení při chybějícím měřítku. Fyzický Ferret vstup chybí. |
| [03](SCAN2CAD_PRODUCT_SPEC.md#L24) | cad | Fixture STEP import, testy stavu a hashů. Obecná CAD věrnost a metrologie mají otevřené nálezy. |
| [04](SCAN2CAD_PRODUCT_SPEC.md#L25) | mcp | Schéma, testovací běhy a zdrojové stdio. Přesný výsledek po nástroji v běhovém JSON. |
| [05](SCAN2CAD_PRODUCT_SPEC.md#L26) | studio | Foto workflow a testy. Fyzická data s párovanou kalibrací nedodána. |
| [06](SCAN2CAD_PRODUCT_SPEC.md#L27) | studio | Skutečný Chrome zobrazil Studio a vytvořil projekt. Playwright dokládá zbytek automatizovaného primárního toku. |
| [07](SCAN2CAD_PRODUCT_SPEC.md#L28) | geometry | Testy přípravku a před/po na fixture. Chybí fyzický dvojitý sken odpovídající skutečné sestavě. |
| [08](SCAN2CAD_PRODUCT_SPEC.md#L29) | geometry | Testy oddělené reflexe a rotační symetrie. Živá přesnost na skutečném dílu otevřená. |
| [09](SCAN2CAD_PRODUCT_SPEC.md#L30) | studio | Automatizovaná interakce rotačního kříže. Čitelnost při reálném měření má samostatnou přejímku. |
| [10](SCAN2CAD_PRODUCT_SPEC.md#L31) | cad | Testy před/po, stavu potvrzení a neměnných výstupů. Přesnost na donorových datech ověřit. |
| [11](SCAN2CAD_PRODUCT_SPEC.md#L32) | mcp | Kontrakt a automatické scénáře návrhu, resume, potvrzení a validace. Fyzický roundtrip otevřený. |
| [12](SCAN2CAD_PRODUCT_SPEC.md#L33) | tests | Výsledky úplných dostupných automatických sad v JSON. Omezení desktopového Computer Use zaznamenáno. |
| [13](SCAN2CAD_PRODUCT_SPEC.md#L34) | release | Auditní kopie a závěrečné ověření hashů. Release gate neuznává syntetická data jako fyzickou přejímku. |

### Registr požadavků S2C

Stav plánu je historický popis. Výsledek testu uvádí rozsah přímo nalezené kontroly. Úplnou přejímku řádku určují uvedené podmínky. Úplná znění a výsledky jednotlivých testů jsou v [doprovodném JSON](../evidence/scan2cad_scope_audit_2026-11-24.json).

| Požadavek | Stručný obsah | Stav auditu | Odkaz na původní trasu | Rozsah aktuální evidence |
|---|---|---|---|---|
| [S2C-001](SCAN2CAD_COMPLETION_PLAN.md#L97) | Zachytit HEAD, pracovní změny, dostupné runtimy, GPU, OS, verze knihoven a dostupné testy. 2026-11-17 fresh full suite: non-browser **1 719 PASS, 6 SKIP, 44 subtests PASS**; browser **88 PASS**; one Starlette deprecation warning per run. | Aktuální inventář a testy | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L21) | Strom 1 433 cest, hash, inventář a jednotlivé runtime běhy. |
| [S2C-002](SCAN2CAD_COMPLETION_PLAN.md#L98) | Vybudovat matici *požadavek → produkční implementace → pozitivní/negativní test → skutečný důkaz*; oddělit historické reporty a aktuální live výsledky | Aktuální strukturální trasovatelnost | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L22) | Řádky této matice, referenční odkazy a živé běhy. |
| [S2C-003](SCAN2CAD_COMPLETION_PLAN.md#L99) | Vytvořit registry benchmark datasetů: `synthetic`, `community/reference`, `real-unmeasured`, `real-measured-independent` a jejich provenance/hashe/licence. | Audit datasetů | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L23) | Původ a dostupnost souborů v benchmarku. Fyzická sada nedostupná. |
| [S2C-004](SCAN2CAD_COMPLETION_PLAN.md#L100) | Značkovat blocked/unknown věci jako blocked, včetně chybějících nezávislých Ferret pohledů a 0-solids validátoru. | Fyzická přejímka blokována | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L24) | Aktuální release gate, nezávislé 0/15. |
| [S2C-005](SCAN2CAD_COMPLETION_PLAN.md#L101) | Aktualizovat existující aktivní plán; evidovat stav tasků, závislosti, důkazové odkazy, žádné falešné „done“ | Agent OS nedostupný | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L25) | Host nemá vystavenou metodu Local AI Hub. Audit vede Codex goal, stav Hub plánu je historický. |
| [S2C-010](SCAN2CAD_COMPLETION_PLAN.md#L105) | Nahradit interpolaci nedůvěryhodných textů do `innerHTML` za `textContent` + bezpečně tvořené DOM elementy; prověřit všechny jiné UI rendering sinks. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L26) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-011](SCAN2CAD_COMPLETION_PLAN.md#L106) | Dopsat XSS testy pro `<img onerror>`, SVG payload, script-like tag, Markdown a odpověď lokálního AI modelu. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L27) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-012](SCAN2CAD_COMPLETION_PLAN.md#L107) | Přesunout inline event handlery a inline JS/CSS tak, aby šel nasadit přísnější CSP bez `unsafe-eval` a pokud možno bez `unsafe-inline` | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L28) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-013](SCAN2CAD_COMPLETION_PLAN.md#L108) | Desktop token `secrets.token_urlsafe` nebo kryptograficky bezpečný OS RNG, dynamický port, bezpečný handshake, připnutí na 127.0.0.1; žádné přenosy tokenu do logu | Dílčí source ověření | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L29) | Loopback, HTTP Studio a proces ve zdrojovém režimu. Instalace z aktuálního buildu blokována. |
| [S2C-014](SCAN2CAD_COMPLETION_PLAN.md#L109) | Restrikce CORS/Origin/Host/WebSocket, CSRF a cookies pro lokální aplikaci; otestovat neautorizované requesty, DNS rebinding a cizí Origin. Ověřeno 2026-11-17 živými HTTP/WebSocket/Chromium testy: 6 PASS, 0 SKIP; viz `docs/SCAN2CAD_AUDIT_TRACEABILITY.md` a `docs/RELEASE_EVIDENCE.md`. | Dílčí běhový důkaz | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L30) | Anonymní průchod přes všechny registrované REST metody, přesný seznam v JSON. |
| [S2C-015](SCAN2CAD_COMPLETION_PLAN.md#L110) | Omezit lokální souborové cesty MCP a workerů na projektově povolené lokace; chránit před `../`, symlinky, nepovoleným čtením a zápisem | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L31) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-016](SCAN2CAD_COMPLETION_PLAN.md#L111) | Zabezpečit uploady MIME/magic, limit byte/dekomprese, počet vrcholů/trianglů, nestandardní NaN/Inf, nepřátelské soubory a ZIP bomb | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L32) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-017](SCAN2CAD_COMPLETION_PLAN.md#L112) | Doplnit možnost vypnout terminál/ConPTY a oprávnění volání pro běžné prostředí; audit operací s externími procesy | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L33) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-020](SCAN2CAD_COMPLETION_PLAN.md#L116) | Vybrat jedinou strategii distribuce. Doporučeno skutečné Tauri 2 + verifikovaný Python backend sidecar; alternativně ponechat Tauri 1 jen s pravdivou dokumentací. Žádné smíšené „v2“ tvrzení v konfiguraci v1. | Přejímka distribuce otevřena | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L34) | Oficiální CLI a PyInstaller ověřeny až k selhání vstupní cesty. |
| [S2C-021](SCAN2CAD_COMPLETION_PLAN.md#L117) | Zástupce/start menu musí spouštět desktop režim, nikoli výchozí CLI; `CLI.exe` oddělit od `Studio.exe`, nebo nastavit explicitní subcommand | Instalovaný desktop blokován | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L35) | Aktuální oficiální build selhal, starší launcher důkazy historické. |
| [S2C-022](SCAN2CAD_COMPLETION_PLAN.md#L118) | Sidecar cestu řešit robustně relativně k nainstalovanému adresáři / zdrojům, nikoli spoléhat na `PATH` nebo aktuální pracovní adresář | Instalovaný desktop blokován | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L36) | Čistý Tauri bez sidecaru. Výroba sidecaru je součástí izolovaného pokusu. |
| [S2C-023](SCAN2CAD_COMPLETION_PLAN.md#L119) | Před zobrazením UI ověřit spuštění backendu, token a ready/health handshake; při obsazeném portu přidělit jiný; při pádu zobrazit restart a diagnostiku | Dílčí source ověření | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L37) | Zdrojový server ve vlastní pracovní složce, nikoli nativní WebView2 lifecycle. |
| [S2C-024](SCAN2CAD_COMPLETION_PLAN.md#L120) | Přestat vydávat úspěšný bootstrap bez aplikace: ověřit v instalátoru skutečný payload, manifest, checksum, řádné zástupce a odinstalaci | Instalovaný desktop blokován | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L38) | Čerstvý wheel vznikl, oficiální instalátor z této revize neprošel. |
| [S2C-025](SCAN2CAD_COMPLETION_PLAN.md#L121) | Odebrat hardcoded uživatelskou Python cestu; clean-room reproducible build, uzamčené dependency verze, SBOM a SHA-256 artefaktů | Release blokován | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L39) | Verze locku i knihovna v binárce vyžadují společnou identitu, viz nález 48. |
| [S2C-026](SCAN2CAD_COMPLETION_PLAN.md#L122) | Test instalace na čisté Windows 11 bez systémového Pythonu a bez Git/cargo; double-click → Studio → import → STEP export → restart → projekt zachován → uninstall | Čistá VM nepřístupná | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L40) | Get-VM odmítl oprávnění. Aktuální oficiální build selhal. |
| [S2C-027](SCAN2CAD_COMPLETION_PLAN.md#L123) | Oddělit data uživatele od instalačního adresáře, zachovat data při upgrade/uninstall, nabídnout export/mazání pouze výslovně | Zdroj a starší E2E | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L41) | Aktuální čistý install/upgrade/uninstall vyžaduje funkční build a oddělenou VM. |
| [S2C-030](SCAN2CAD_COMPLETION_PLAN.md#L127) | Definovat jasně rozlišené typy `RAW_SCAN`, `ALIGNED_OBSERVATIONS`, `MESH_PREVIEW`, `OPEN_SURFACE_STEP`, `CLOSED_TESSELLATED_STEP`, `BREP_SOLID`, `PARAMETRIC_CAD`. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L42) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-031](SCAN2CAD_COMPLETION_PLAN.md#L128) | Rozdělit stav transportu a geometrii: např. `step_roundtrip=true` je jen kontrola přenosu, ne uzavřenost, přesnost či editovatelnost. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L43) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-032](SCAN2CAD_COMPLETION_PLAN.md#L129) | Zobrazit odlišně `VALID_BREP`, `OPEN_SURFACE`, `INSUFFICIENT_DATA`, `AMBIGUOUS`, `FAILED`, `REVIEW_REQUIRED`; nedělat ze stavu validního otevřeného STEP „hotový solid“. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L44) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-033](SCAN2CAD_COMPLETION_PLAN.md#L130) | Náhradní bounding-box CAD může existovat jen jako explicitní demonstrace/placeholder, v produkčním toku nesmí vystupovat jako skutečná rekonstrukce. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L45) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-034](SCAN2CAD_COMPLETION_PLAN.md#L131) | Zavést typované Pydantic/dataclass doménové kontrakty, verze schémat, validaci `finite`, rozsah jednotek a `source provenance`. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L46) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-035](SCAN2CAD_COMPLETION_PLAN.md#L132) | Rozřešit konflikt `cad-495b2253ece8434db61175f2`: porovnat blob SHA, candidate_id, project_id, revision, metodu validace, import STEP, solid count, objem, verze OCCT a kořenový stav geometrie. Nelze prohlásit úspěch při `solids=0` a `volume>0` | Chybí původní kandidát | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L47) | Spor solid/objem přejmout na přesném původním STEP artefaktu. Nastavené kontroly jsou v automatické sadě. |
| [S2C-036](SCAN2CAD_COMPLETION_PLAN.md#L133) | Vytvořit jeden truth source pro „výstup schválen“: správný kandidát, jeho hash, geometrická validace a uživatelské potvrzení; MCP a UI čtou identickou doménovou odpověď. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L48) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-040](SCAN2CAD_COMPLETION_PLAN.md#L137) | Přidat jednoznačný intake tok: 1–8 nezávislých souborů PLY/OBJ/STL, informace o typu, počtu bodů, trojúhelnících, velikosti, jednotkách a nespolehlivých údajích. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L49) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-041](SCAN2CAD_COMPLETION_PLAN.md#L138) | Zajistit immutable source s hashem a explicitní provenance; nově odvozený aligned asset nikdy nepřepíše syrový sken. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L50) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-042](SCAN2CAD_COMPLETION_PLAN.md#L139) | Zachovat rigid transforms bez skrytého scale fit; pokud scale není doloženo, zastavit a zeptat se na konkrétní fyzický rozměr. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L51) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-043](SCAN2CAD_COMPLETION_PLAN.md#L140) | Registrace 2–8 skenů: overlap graph a chain alignment, cycle consistency, porovnání konkurenčních póz, automatická detekce periodicity/symetrické ambiguity | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L52) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-044](SCAN2CAD_COMPLETION_PLAN.md#L141) | Manuální 3D posun/rotace jednotlivého scanu v jednotkách mm/° s před/po a tlačítkem reset; nikoli jen matice nebo čísla bez náhledu. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L53) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-045](SCAN2CAD_COMPLETION_PLAN.md#L142) | Ukazovat měřený overlap/residual, jejich metodiku a limity; vysoký RMS nezaměňovat automaticky za konflikt měřítka. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L54) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-046](SCAN2CAD_COMPLETION_PLAN.md#L143) | Při potvrzení vytvořit nový *merged observed source*, nikoliv automaticky „hotový CAD“; ošetřit partial chain i unobserved. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L55) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-047](SCAN2CAD_COMPLETION_PLAN.md#L144) | Ověřit import a registraci skutečných více Ferret scanů; pokud data nejsou, stav `AWAITING_REAL_SCANS`, žádný PASS | Chybí fyzické Ferret vstupy | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L56) | Registr AWAITING_REAL_SCANS. Nezávislá přejímka 0/15. |
| [S2C-050](SCAN2CAD_COMPLETION_PLAN.md#L148) | Implementovat rozhodovací strom podle vstupu: uzavřený mesh, otevřený mesh, pouze point cloud, primitivní mechanický tvar, složitý organický tvar; neměnit metodu „naslepo“ | Dílčí běhový důkaz | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L57) | Benchmark vybraných strategií, kusová evidence a testy. Výrobní přejímka je samostatná. |
| [S2C-051](SCAN2CAD_COMPLETION_PLAN.md#L149) | Pracovat se segmenty jako roviny/válce/kružnice/otvory/zaoblení/drážky; k jednotlivým rozpoznaným prvkům ukládat podklady, reziduum a nejistotu | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L58) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-052](SCAN2CAD_COMPLETION_PLAN.md#L150) | Oddělit observed geometry, unknown, occluded a inferred/completed geometry, sledovat je v metadatech i vieweru. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L59) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-053](SCAN2CAD_COMPLETION_PLAN.md#L151) | U mechanických dílů vytvářet skutečný editovatelný feature graph (sketch→extrude/revolve→hole/pocket→fillet), parametrická CAD IR data, konzistentní identifikátory prvků | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L60) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-054](SCAN2CAD_COMPLETION_PLAN.md#L152) | Řešit více výškových úrovní, zápichy, průřezy, plošky a otvory tak, aby algoritmus nevytvářel jen vnější obálku. Validovat konkrétní geometrii proti řezu i skenu | Nález odchylky je otevřený | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L61) | Heatmapa pořád používá nejbližší vrcholy, ne povrch. Původ kandidáta v reportu opraven. |
| [S2C-055](SCAN2CAD_COMPLETION_PLAN.md#L153) | General arbitrary: pokud se nepodaří spolehlivá parametrická interpretace, dát poctivý geometrický STEP/open surface a vysvětlit omezení, ne přisuzovat „parametric“. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L62) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-056](SCAN2CAD_COMPLETION_PLAN.md#L154) | Fit/regularizace musí být adaptivní a chránit malé feature; penalizovat vymazané díry, přemostěné mezery a změny topologie silněji než malé snížení RMS | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L63) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-057](SCAN2CAD_COMPLETION_PLAN.md#L155) | Zavést konzistentní robustní numerické tolerance, jednotky mm, rozlišení skenu, měřítko a floating-point fallback. 2026-11-18 focused evidence: precision/geometry acceptance 6 PASS; unit normalization 6 PASS; caliper unit UI 3 PASS. Marker added to unmarked scan-unit regression module | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L64) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-058](SCAN2CAD_COMPLETION_PLAN.md#L156) | Při nedostatku podkladů vygenerovat lokalizovanou otázku uživateli (např. tloušťka, otevřená část, otvor) a po odpovědi pokračovat ve stejném workflow. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L65) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-060](SCAN2CAD_COMPLETION_PLAN.md#L160) | Reversible outlier removal / denoise / sampling / fixture masking s náhledem BEFORE/AFTER, vizuálně označenou odstraněnou geometrií a ochranou tenkých detailů | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L66) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-061](SCAN2CAD_COMPLETION_PLAN.md#L161) | `Keep`/`Remove` malování štětcem, výběr obdélníkem, křivka, obnovení posledního kroku, re-run od původního raw assetu. 2026-11-18 expanded Chromium browser regression: brush remove/keep, rectangle, lasso, asset-scoped three-step undo, manual proposal from original SCAN asset, raw SHA unchanged — 1 PASS; backend cleaning/hash/MCP suites 87 PASS; source/history Node tests 2 PASS. `VERIFIED_SYNTHETIC`; hidden surface remains unknown by design. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L67) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-062](SCAN2CAD_COMPLETION_PLAN.md#L162) | U zrcadlení a rotačního doplnění nezaměňovat „nalezená symetrie“ a „uživatelsky potvrzená symetrie“. Podporovat exclude region pro záměrné asymetrie | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L68) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-063](SCAN2CAD_COMPLETION_PLAN.md#L163) | Editable axis gizmo line/cross; při nejednoznačnosti detekce se ptát a neaplikovat návrh automaticky. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L69) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-064](SCAN2CAD_COMPLETION_PLAN.md#L164) | Dvě **oddělené** heatmapy: CAD↔sken odchylka a symmetry mismatch; neutral gray `UNKNOWN` mimo měřené plochy; měrná legenda v mm. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L70) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-065](SCAN2CAD_COMPLETION_PLAN.md#L165) | Kandidát z cleaning proposal vytvářet až po potvrzení uživatelem a hashovaném návrhu; validate/rollback/preserving older candidates. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L71) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-066](SCAN2CAD_COMPLETION_PLAN.md#L166) | Přidat testy pro weak match, occlusion, asymmetry, chybějící původ, změněný proposal hash, stale revision, otevřené hranice. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L72) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-070](SCAN2CAD_COMPLETION_PLAN.md#L170) | Candidate graph: parent id, source asset id, parameter delta, user action, validation, created_at, input hashes, tool versions. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L73) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-071](SCAN2CAD_COMPLETION_PLAN.md#L171) | V UI historie „V1 původní / V2 po odstranění stojanu / V3 oprava otvoru“; akce porovnat, vrátit se, duplikovat, pojmenovat. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L74) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-072](SCAN2CAD_COMPLETION_PLAN.md#L172) | Parametry editovat podle feature a jednotek (průměr otvoru, tloušťka, rozteč) místo výběru interních JSON klíčů. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L75) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-073](SCAN2CAD_COMPLETION_PLAN.md#L173) | Editace ve 3D: vybrat hranu/plochu/prvek, zadat „tento otvor Ø 6 mm“, preview a revalidace nové revize. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L76) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-074](SCAN2CAD_COMPLETION_PLAN.md#L174) | AI chat poskytuje **návrh změny** s delta JSON a věcným odůvodněním; nesmí bez potvrzení měnit projekt či skrývat error. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L77) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-075](SCAN2CAD_COMPLETION_PLAN.md#L175) | Chránit reference, vazby, zamčené parametry, závislosti, formální řešení konfliktů bez tichých přepisů. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L78) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-076](SCAN2CAD_COMPLETION_PLAN.md#L176) | Přidat cross-view sync: výběr feature ve stromu zvýrazní CAD/scan/parametry a naopak. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L79) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-080](SCAN2CAD_COMPLETION_PLAN.md#L180) | Neztratit existující funkce: zavést navigaci `Projekty / Nový model / Editor / Nastavení`, odborné kroky přepnout do Advanced, ale neznepřístupnit. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L80) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-081](SCAN2CAD_COMPLETION_PLAN.md#L181) | V Basic pouze: import → automatická kontrola → případná kalibrace → náhled/nejistota → vytvoření/úprava kandidáta → potvrzení/export STEP. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L81) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-082](SCAN2CAD_COMPLETION_PLAN.md#L182) | Editor jako 3 sloupce: levá projektová struktura a historie (240–280 px), centrální 3D viewer (~většina šířky), pravý kontextový inspector (300–360 px); spodní zavírací zásuvka Úlohy/diagnostika. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L82) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-083](SCAN2CAD_COMPLETION_PLAN.md#L183) | Jednotné design tokeny pro barvy, spacing, radius, typografii, vrstvení, breakpoints, focus/hover/disabled, dark/light. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L83) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-084](SCAN2CAD_COMPLETION_PLAN.md#L184) | Smysluplné empty/loading/success/warning/error stavy, skeleton a reálný progress; úloha musí být přerušitelná a znovu navázatelná. Ověřeno | Automatické testy a částečný provoz | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L84) | Pád při skutečném vyčerpání GPU/CPU a společný víceprocesový restart mají vlastní přejímku. |
| [S2C-085](SCAN2CAD_COMPLETION_PLAN.md#L185) | Kontextové vysvětlivky česky („Měřítko“, „Proč nelze potvrdit“, „Co znamená otevřený povrch?“), bez interního kódu a bez falešného slibování výsledku. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L85) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-086](SCAN2CAD_COMPLETION_PLAN.md#L186) | Jediná dominantní akce pro aktuální stav; rozlišovat „Zkontrolovat návrh“, „Potvrdit změny“ a „Exportovat STEP“. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L86) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-087](SCAN2CAD_COMPLETION_PLAN.md#L187) | Responsivita 1280×720 až 4K, min. 100% zoom a 200% browser zoom; podpora klávesnice, aria, správného focus managementu. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L87) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-088](SCAN2CAD_COMPLETION_PLAN.md#L188) | UI E2E pro prvního uživatele a pokročilého: scénář otevření skenu, vysvětlení scale, kontrola rizik, export, návrat do uloženého projektu. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L88) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-090](SCAN2CAD_COMPLETION_PLAN.md#L192) | Kvalitní WebGL viewer s orbit/pan/fit/orthographic/perspective, reset, front/side/top, osvětlení, osy a měřítko. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L89) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-091](SCAN2CAD_COMPLETION_PLAN.md#L193) | Vrstvy raw/aligned/CAD, confidence, unknown, excluded, original vs inferred; jednotné barvy a legenda. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L90) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-092](SCAN2CAD_COMPLETION_PLAN.md#L194) | Výběr vertex/edge/face/region (ray casting/picking); zvýraznění, multi-select a příslušné parametry. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L91) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-093](SCAN2CAD_COMPLETION_PLAN.md#L195) | Adaptivní LOD a streaming pro velké sítě, stabilní FPS; obrázek jako vizuální preview, nikoli automaticky certifikované měření. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L92) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-094](SCAN2CAD_COMPLETION_PLAN.md#L196) | Při 3D změně zobrazit preview rozdílu a rizika; potvrzení explicitní, Undo/Redo bez přepisování syrových dat. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L93) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-095](SCAN2CAD_COMPLETION_PLAN.md#L197) | E2E smoke GPU/WebGL fallback, ovladače bez WebGL, high DPI, resize a přepínání projektu. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L94) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-100](SCAN2CAD_COMPLETION_PLAN.md#L201) | Inventář aktuálních **60** MCP nástrojů, REST tras a UI akcí podle doménové capability matrix; hlavní tok zjednodušit na 1–2 agentické entry pointy, expertní tools zachovat. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L95) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-101](SCAN2CAD_COMPLETION_PLAN.md#L202) | Sdílená application services místo volání interních `_impl` z `mcp_server.py` v API; sjednotit validaci, errors, revision semantics. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L96) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-102](SCAN2CAD_COMPLETION_PLAN.md#L203) | Agentické otázky: přesné `project_id`, `asset_id`, `workflow_id`, `question_id`, `expected_revision`, `reason`, `user_choices`; po odpovědi resume bez reimportu. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L97) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-103](SCAN2CAD_COMPLETION_PLAN.md#L204) | MCP potvrzení musí kontrolovat přesný proposal hash a revision; nikdy nesmí potvrdit zastaralý/změněný návrh. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L98) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-104](SCAN2CAD_COMPLETION_PLAN.md#L205) | MCP výstup pro STEP: validovaný candidate ID, typ STEP, zda solid/open/parametric, SHA-256, přesná projektově bezpečná cesta, read-only metadata. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L99) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-105](SCAN2CAD_COMPLETION_PLAN.md#L206) | Lokální AI jako *adviser* (feature proposal, intent, UX); geometrické/pravidlové ověření a export zůstává deterministické; AI runtime volitelný. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L100) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-106](SCAN2CAD_COMPLETION_PLAN.md#L207) | Důsledná integrace s Codex/Antigravity/OpenCode přes standardní MCP (stdio; případné další transporty zvlášť) a jasné návody s konfiguračními příklady. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L101) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-107](SCAN2CAD_COMPLETION_PLAN.md#L208) | Testy skutečné MCP stdio session, stavy `NEEDS_USER_INPUT`, resume, candidate, validation a export; testovat i při vypnutém AI. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L102) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-110](SCAN2CAD_COMPLETION_PLAN.md#L212) | Založit `.github/workflows/ci.yml`: jednotkové testy na Windows/Linux (tam kde podporováno), typy, linter, dependency scan, frontend unit/E2E, build smoke. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L103) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-111](SCAN2CAD_COMPLETION_PLAN.md#L213) | Python Ruff format/lint; Pyright strict nebo mypy strict postupně podle modulů, bez obřího blanket `ignore`. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L104) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-112](SCAN2CAD_COMPLETION_PLAN.md#L214) | Pydantic/doménové typy a staticky ověřitelné návratové tvary, ukončit nekontrolované `dict[str, Any]` na hranicích. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L105) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-113](SCAN2CAD_COMPLETION_PLAN.md#L215) | Frontend TypeScript strict, ESLint (security/a11y), test DOM/XSS, prettier; postupně přejít z jednoho souboru `app.js`. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L106) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-114](SCAN2CAD_COMPLETION_PLAN.md#L216) | Rust `cargo fmt --check`, `cargo clippy` a audit dependencies. Ověřeno | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L107) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-115](SCAN2CAD_COMPLETION_PLAN.md#L217) | Zamknout verze runtime a build dependencies uv/lock (nebo ekvivalent) a uchovat SBOM/hashes; GPU extras oddělit od minimálního CPU běhu, pokud technicky možné. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L108) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-116](SCAN2CAD_COMPLETION_PLAN.md#L218) | Rozdělit unit/integration/browser/native/physical performance testy, uvádět skipy a důvody; „X passed“ jen z konkrétního CI run. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L109) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-117](SCAN2CAD_COMPLETION_PLAN.md#L219) | Property-based/metamorphic testy: rigid transform invariance, scale-invariant geometry under known conversion, unit round trip, duplicate vertex topology preservation. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L110) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-118](SCAN2CAD_COMPLETION_PLAN.md#L220) | Golden regression snapshoty: 15 syntetických modelů, uživatelský STL a 6 fotek (pouze v bezpečné lokální testovací sadě; necommittovat bez autorizace), 2–8 scanů, poškozené/missing materials. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L111) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-119](SCAN2CAD_COMPLETION_PLAN.md#L221) | Minimum 90 % pokrytí kritických *doménových* modulů jako cíl; nepovažovat agregovaný procentní údaj za důkaz numerické správnosti. Kritické bezpečnostní a validační branches 100% branch coverage, kde praktické. Ověřeno | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L112) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-120](SCAN2CAD_COMPLETION_PLAN.md#L225) | Zavést instrumentation per stage: import, parsing, scale, registration, cleaning, reconstruction, simplification, B-Rep, STEP reimport, export; wall/CPU/GPU čas, peak RSS, VRAM, přesnost. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L113) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-121](SCAN2CAD_COMPLETION_PLAN.md#L226) | Benchmark matice: 100k/1M/5M vertex, 83,875,984-byte skutečný STL, 2–8 view; warm/cold; GPU/CPU; různé rodiny a topology. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L114) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-122](SCAN2CAD_COMPLETION_PLAN.md#L227) | Profilovat dominantní wall-time (po stage), neoptimalizovat minor CUDA kernel bez ověření end-to-end zisku. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L115) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-123](SCAN2CAD_COMPLETION_PLAN.md#L228) | Explicitní CPU fallback na každém GPU úseku; dynamický memory budget a cancel/timeout, bez GPU OOM pádu celé aplikace. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L116) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-124](SCAN2CAD_COMPLETION_PLAN.md#L229) | Oddělit preview LOD od přesné processing sítě; žádné tiché ztrátové zjednodušení v kvalitativní validaci. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L117) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-125](SCAN2CAD_COMPLETION_PLAN.md#L230) | Worker crash/timeout/retry/kill, bezpečné temp soubory, cleanup a per-job checksum; UI během výpočtu odpovídá. | Dílčí poruchové testy | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L118) | Chybí zátěž fyzického disku, skutečný OS OOM a instalovaný víceprocesový průchod. |
| [S2C-126](SCAN2CAD_COMPLETION_PLAN.md#L231) | Model runtime na 16GB VRAM neblokuje geometry pipeline; explicitní GPU scheduler pro lokální LLM vs geometrické úlohy | Běhová GPU sada | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L119) | Výsledek v GPU JUnit z odděleného LOCALAPPDATA. Rozsah je jedna hostitelská GPU. |
| [S2C-130](SCAN2CAD_COMPLETION_PLAN.md#L235) | Krátký README: skutečné screenshoty, video/GIF volitelně, 3 kroky první model, požadavky, CPU-only, Windows installer, demo. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L120) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-131](SCAN2CAD_COMPLETION_PLAN.md#L236) | Rozdělit příručku začátečník (upload, měřítko, nejistota, export) a expert (Frame, Cleaning, Constraints, MCP, GPU). | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L121) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-132](SCAN2CAD_COMPLETION_PLAN.md#L237) | Aktualizovat OpenAPI, MCP capability matrix, release status a test report ze skutečných generovaných důkazů. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L122) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-133](SCAN2CAD_COMPLETION_PLAN.md#L238) | Jasně vysvětlit typy exportu: STEP tessellated vs B-Rep vs parametric, STL, DXF; co je skutečně editovatelné. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L123) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-134](SCAN2CAD_COMPLETION_PLAN.md#L239) | Zahrnout reálné příklady od nahrání do iterace, chybové příběhy, FAQ, offline privacy policy a licenses. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L124) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-135](SCAN2CAD_COMPLETION_PLAN.md#L240) | Dokumentovat obnova projektu/backup, validace hashů, rollback, upgrade a export stavu pro podporu. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L125) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-201](SCAN2CAD_COMPLETION_PLAN.md#L828) | Při selhání prostředního zarovnání a >=3 skenech neúplný seznam matic vede k výjimce místo pokračování. | Chybí řádek v původní matici | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-202](SCAN2CAD_COMPLETION_PLAN.md#L829) | Chybný zákaz různých *převodních faktorů* mm/jednotku, přestože výsledné fyzické jednotky jsou kompatibilní. | Chybí řádek v původní matici | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-203](SCAN2CAD_COMPLETION_PLAN.md#L830) | Mesh merge se nepředvaliduje proti limitům opětovného importu; potvrzený výsledek může být nepoužitelný. | Chybí řádek v původní matici | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-204](SCAN2CAD_COMPLETION_PLAN.md#L831) | Jednostranná vrcholová podobnost + rozsah/plocha/normály nejsou důkaz topologické ekvivalence. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) · [auto_cleaning.py](../scan2cad_recovery/auto_cleaning.py) · [test_mesh_topology_preservation.py](../tests/test_mesh_topology_preservation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-205](SCAN2CAD_COMPLETION_PLAN.md#L832) | Vně trojúhelníku se bere minimum k vrcholům, nikoli k hranám; kandidáti se volí jen podle centroidů. | Chybí řádek v původní matici | [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [heatmap_generator.py](../scan2cad_recovery/heatmap_generator.py) · [test_metrology_benchmark.py](../tests/test_metrology_benchmark.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-206](SCAN2CAD_COMPLETION_PLAN.md#L833) | Střed koule je odhadnut nesprávným vzorcem pro tři body, přestože jsou vzorkovány čtyři. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-207](SCAN2CAD_COMPLETION_PLAN.md#L834) | Float32 a rozdíly velkých kvadrátů narušují transl. stabilitu a jemná měření. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-208](SCAN2CAD_COMPLETION_PLAN.md#L835) | Nominální rozměr nahrazuje naměřený parametr bez nezbytného explicitního oddělení evidence/návrhu. | Chybí řádek v původní matici | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-209](SCAN2CAD_COMPLETION_PLAN.md#L836) | Backup 32 MB/soubor versus 128 MiB raw/256 MiB STEP; chybí `reference_photos` a novější artefakty. | Chybí řádek v původní matici | [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [store.py](../scan2cad_recovery/store.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-210](SCAN2CAD_COMPLETION_PLAN.md#L837) | `readline()` v cyklu blokuje do dat nebo EOF. | Chybí řádek v původní matici | [job_objects.py](../scan2cad_recovery/job_objects.py) · [test_reconstruction_jobs.py](../tests/test_reconstruction_jobs.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-211](SCAN2CAD_COMPLETION_PLAN.md#L838) | Selhání Windows Job Object je ignorováno; není ověřeno `assign_process()`. | Chybí řádek v původní matici | [job_objects.py](../scan2cad_recovery/job_objects.py) · [test_reconstruction_jobs.py](../tests/test_reconstruction_jobs.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-212](SCAN2CAD_COMPLETION_PLAN.md#L839) | AI `UPDATE_PARAMETERS` hned volá `run_cad`, bez samostatného review/confirm. | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_candidate_derivation.py](../tests/test_candidate_derivation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-213](SCAN2CAD_COMPLETION_PLAN.md#L840) | Změny nejsou vázané na požadovaný `candidate_id` a `expected_revision`; implicitní latest. | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_candidate_derivation.py](../tests/test_candidate_derivation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-214](SCAN2CAD_COMPLETION_PLAN.md#L841) | Ne-Ollama benchmark vrací umělý úspěch; dostupnost modelu a VRAM rozpočet nejsou spolehlivě měřené. | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-215](SCAN2CAD_COMPLETION_PLAN.md#L842) | PIPE streamy bez readerů a neuklizený proces při timeoutu/selhání startu. | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-216](SCAN2CAD_COMPLETION_PLAN.md#L843) | WebGL nemá skutečnou hloubku a kaliper vybírá nejbližší bod ve 2D, nikoli nejbližší viditelný 3D bod. | Chybí řádek v původní matici | [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-217](SCAN2CAD_COMPLETION_PLAN.md#L844) | Stochastic `torch.randint/randperm` bez explicitně předaného seed/generatoru. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-218](SCAN2CAD_COMPLETION_PLAN.md#L845) | Pixel přepisuje poslední vstupní bod; výsledek závisí na pořadí skenu, nejde o viditelnostní depth mapu. | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-219](SCAN2CAD_COMPLETION_PLAN.md#L846) | Orientace normál k fixnímu bodu `(0,0,1000)` bez znalosti skenovací kamery. | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-220](SCAN2CAD_COMPLETION_PLAN.md#L847) | Materializace vzdáleností ke všem těžištím i po chunkování má paměťový růst O(points × faces). | Chybí řádek v původní matici | [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [heatmap_generator.py](../scan2cad_recovery/heatmap_generator.py) · [test_metrology_benchmark.py](../tests/test_metrology_benchmark.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-221](SCAN2CAD_COMPLETION_PLAN.md#L848) | Čtení `relative_path` přímo z disku bez `Store.read_checked`; obejde hash integritu. | Chybí řádek v původní matici | [store.py](../scan2cad_recovery/store.py) · [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-222](SCAN2CAD_COMPLETION_PLAN.md#L849) | Jedna globální hustota a poloměr mohou odmítat proměnlivě vzorkované skeny; zaměňování kvality pokrytí s uniformitou. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) · [auto_cleaning.py](../scan2cad_recovery/auto_cleaning.py) · [test_mesh_topology_preservation.py](../tests/test_mesh_topology_preservation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-223](SCAN2CAD_COMPLETION_PLAN.md#L850) | Celá záloha se načítá a šifruje/dešifruje v RAM; škálování nedostačuje pro velké workspaces. | Chybí řádek v původní matici | [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [store.py](../scan2cad_recovery/store.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-224](SCAN2CAD_COMPLETION_PLAN.md#L851) | Schéma v `Store.__init__` má ad-hoc migraci bez verzovaného, obnovitelného migračního systému. | Chybí řádek v původní matici | [store.py](../scan2cad_recovery/store.py) · [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-225](SCAN2CAD_COMPLETION_PLAN.md#L852) | Chybí jednotný mutační kontrakt napříč AI/REST/MCP; příliš snadná divergence zásad autorizace/revizí. | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_candidate_derivation.py](../tests/test_candidate_derivation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-226](SCAN2CAD_COMPLETION_PLAN.md#L853) | `confirmed=False` vrací CANCELLED, ale neprovádí perzistentní zrušení workflow. | Chybí řádek v původní matici | [job_objects.py](../scan2cad_recovery/job_objects.py) · [test_reconstruction_jobs.py](../tests/test_reconstruction_jobs.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-227](SCAN2CAD_COMPLETION_PLAN.md#L854) | Degenerovaný nulový normál se tiše změní na `(0,0,1)`. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-228](SCAN2CAD_COMPLETION_PLAN.md#L855) | Report RMS se bere z původní kandidátní roviny, ne z výsledné PCA-refinované roviny. | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-229](SCAN2CAD_COMPLETION_PLAN.md#L856) | Ignorování následné face části PLY a nekontrolovaná úplnost topologických dat v této vstupní cestě. | Chybí řádek v původní matici | [importers.py](../scan2cad_recovery/importers.py) · [viewer_preview.py](../scan2cad_recovery/viewer_preview.py) · [test_api_flow.py](../tests/test_api_flow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-230](SCAN2CAD_COMPLETION_PLAN.md#L857) | Absolutní cesty na konkrétní Windows účet v fallback vyhledávání runtime/modelů. | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [data_paths.py](../scan2cad_recovery/data_paths.py) · [test_package_resources.py](../tests/test_package_resources.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-301](SCAN2CAD_COMPLETION_PLAN.md#L863) | CI na současném commitu neprošla; všechny 3 joby `failure`, bez viditelných kroků v dostupném API. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L239) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-302](SCAN2CAD_COMPLETION_PLAN.md#L864) | GATE_2 hlásí `PACKAGED` a text „Verified NSIS installer built“ už pouhou existencí souboru; samotný soubor neprokazuje jeho funkčnost. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L240) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-303](SCAN2CAD_COMPLETION_PLAN.md#L865) | Perspektivní projekce nerespektuje poměr stran viewportu; CAD může na širokém plátně vypadat roztažený. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L241) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-304](SCAN2CAD_COMPLETION_PLAN.md#L866) | Bodům za pozicí kamery se nepřiřazuje správné klipování; mohou se zobrazovat/volit jako blízké objekty. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L242) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-305](SCAN2CAD_COMPLETION_PLAN.md#L867) | Dvě sousední viditelné coplanární trojúhelníkové plochy v témže hloubkovém tile se obě označí jako nejednoznačné; na jemné síti může praktický návrh kolabovat na `ambiguous`. | Explicitní test dohledán | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L243) | Přímé výsledky uvedeného testu v evidenci. Úplný požadavek může mít další podmínky. |
| [S2C-306](SCAN2CAD_COMPLETION_PLAN.md#L868) | Projekce anotace používá pouze středy trojúhelníků. Tenké plochy nebo částečně intersectující trojúhelníky nejsou bezpečně pokryté; zpráva o výsledku to označuje jako aproximaci. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L244) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-307](SCAN2CAD_COMPLETION_PLAN.md#L869) | Je-li aktivní llama-server, dotaz jde na něj **bez ohledu na požadovaný `model_id`**; požadavek na konkrétní Ollama model není respektován. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L245) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-308](SCAN2CAD_COMPLETION_PLAN.md#L870) | Zdravý libovolný llama-server je v katalogu prezentován jako předem určený GGUF/Qwen model bez načtení identity modelu z runtime. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L246) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-309](SCAN2CAD_COMPLETION_PLAN.md#L871) | Ollama má skutečný benchmark; `llama.cpp` větev vrací neprovedené měření. Ověření konkrétního lokálního modelu není úplné. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L247) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-310](SCAN2CAD_COMPLETION_PLAN.md#L872) | `cpu_thread_limit_enforced=True` je deklarováno pro Windows/Posix, ale reálně se nastaví jen proměnné OMP/MKL/OpenBLAS/NUMEXPR. To **není tvrdý OS limit** na proces nebo všechny podprocesy. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L248) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-311](SCAN2CAD_COMPLETION_PLAN.md#L873) | Linux/macOS dostávají `memory_limit_enforced=False`, CPU/GPU joby s nenulovým rozpočtem jsou proto odmítnuté; portabilita zdrojové verze vyžaduje jasné produktové rozhodnutí. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L249) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-312](SCAN2CAD_COMPLETION_PLAN.md#L874) | Heslo lze předávat jako CLI `--passphrase`, a tedy vystavit v historii či seznamu procesů; nový ENC v2 používá PBKDF2 100 000 iterací. Doplnit bezpečný kanál hesla a modernější KDF politiku. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L250) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-313](SCAN2CAD_COMPLETION_PLAN.md#L875) | Pevné jméno `project.sqlite.pre-schema-v<N>.bak` s `O_EXCL` znamená, že po selhání migrace a ponechané záloze může další start skončit `DATABASE_SCHEMA_SNAPSHOT_ALREADY_EXISTS`. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L251) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-314](SCAN2CAD_COMPLETION_PLAN.md#L876) | Potvrzený merged point cloud se před uložením převádí na globální `float32`; při velkých posunutých souřadnicích se mohou ztratit drobné geometrické detaily i po opravách GPU lokálního rámce. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L252) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-315](SCAN2CAD_COMPLETION_PLAN.md#L877) | Výstup anotace může být zkrácený bez serverové materializace úplné obličejové masky; pro velké sítě je nutný bezpečný paginovaný či hash-bound mask kontrakt. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L253) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-316](SCAN2CAD_COMPLETION_PLAN.md#L878) | Přesné kNN po tiled dense vzdálenostech má časové chování zhruba O(N²) pro self-kNN; velké 500k cloud může být nerealistické. Je nutné porovnání s KDTree/ANN a omezený exact fallback. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L254) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-317](SCAN2CAD_COMPLETION_PLAN.md#L879) | Práce O(samples×segments) s dvojitými Python smyčkami; pro rozměrné řezy chybí prostorový index/škálovatelné zrychlení. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L255) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-318](SCAN2CAD_COMPLETION_PLAN.md#L880) | Frontend job kontroluje `node --check` jen `web/app.js`; Rust job jen `cargo fmt`; nejsou v něm povinné Python typové/lint kontrakty, JS modulové kontrakty, Rust compile nebo instalace. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L256) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-319](SCAN2CAD_COMPLETION_PLAN.md#L881) | Tři velmi rozsáhlé boundary monolity zvyšují riziko divergentního chování a náročnost testování. Nevyžaduje plošný rewrite, ale extrakci služeb a deklarativní kontrakty. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L257) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-320](SCAN2CAD_COMPLETION_PLAN.md#L882) | Dobrý syntetický report nelze přenášet jako důkaz přenositelnosti a přesnosti na reálných atypických skenech; chybí stratifikovaný holdout soubor a cross-tool metriky. | Fyzické a nezávislé měření otevřené | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L258) | Syntetické kalibrované fixture a místní data mají vlastní rozsah. |
| [S2C-321](SCAN2CAD_COMPLETION_PLAN.md#L883) | Nástroje potřebují konzistentní rozlišení „původní sken / sampled preview / odhad / kandidát / potvrzený rozměr“ v jednom přehledném panelu, zejména při editaci velkých dílů. | Zdrojová nebo historická stopa | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L259) | Aktuální výsledek konkrétního testu přímo z odkazu nebyl doložen. |
| [S2C-322](SCAN2CAD_COMPLETION_PLAN.md#L884) | Odhad pózy je založen na DLT bez modelu zkreslení a používá pouze kontrolu reziduí, nikoli robustní outlier-cleaned/BA fit; pro běžné fotky z mobilu doporučit volitelnou robustní cestu až po měřitelném datasetu. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L260) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-323](SCAN2CAD_COMPLETION_PLAN.md#L885) | „Existuje soubor instalátoru“ a „je ověřená funkční čistá instalace“ se v dílčí bráně stále směšují; statusy musí být monotónní a rozlišovat source/build/install/smoke/physical receipts. | Aktuální NOT_RELEASED | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L261) | Čerstvě spuštěná CLI gate, oddělené receipts a chybějící fyzické důkazy. |
| [S2C-324](SCAN2CAD_COMPLETION_PLAN.md#L886) | Počet viditelných bodů nemá garantovat zachování malých otvorů a tenkých stěn. Potřebný feature-aware LOD a reference-detail viewport pro lokální výřezy. | Běh referencovaného souboru | [Stopa](SCAN2CAD_AUDIT_TRACEABILITY.md#L262) | Výsledek po testech v evidenci. Vazba ze zdrojové matice. |
| [S2C-401](SCAN2CAD_COMPLETION_PLAN.md#L890) | CI používá nepodporovanou verzi `uv` [P0, potvrzeno v konfiguraci] | Lokální uv kontrola prošla | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | CI deklaruje 0.11.30. Lock, audit a synchronizace release prostředí prošly. |
| [S2C-402](SCAN2CAD_COMPLETION_PLAN.md#L891) | Historie Actions je bez použitelné diagnostiky [P0, ověřený stav] | Zdroj CI a lokální JUnit | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | CI obsahuje upload diagnostiky. Vzdálená historie nepřístupná bez gh přihlášení. |
| [S2C-403](SCAN2CAD_COMPLETION_PLAN.md#L892) | „Offline workflow passed“ znamená ve skutečnosti pouze server health [P0, přímo potvrzeno] | Přejímka offline stále otevřená | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Health/frozen smoke dokládá dostupnost. Offline CAD vyžaduje nezávislou zkoušku. |
| [S2C-404](SCAN2CAD_COMPLETION_PLAN.md#L893) | „Clean environment verified“ je self-assertion [P0, přímo potvrzeno] | Čistá VM nepřístupná | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Bez oprávnění Get-VM. Čerstvý clean-install receipt chybí. |
| [S2C-405](SCAN2CAD_COMPLETION_PLAN.md#L894) | Release gate věří hashům vlastních tvrzení [P0, přímo potvrzeno] | Aktuální NOT_RELEASED | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Aktuální gate odmítla vydání. Identita zdrojů vyžaduje doložení podle 51. |
| [S2C-406](SCAN2CAD_COMPLETION_PLAN.md#L895) | Fotoprojekce používá index vrcholu místo indexu plochy [P0, potvrzeno z kódu] | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-407](SCAN2CAD_COMPLETION_PLAN.md#L896) | KDTree „optimalizace“ řezu vrací špatnou geometrii [P0, nezávisle reprodukováno na ekvivalentním výpočtu] | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-408](SCAN2CAD_COMPLETION_PLAN.md#L897) | Detektor stejných trojúhelníků může sloučit dvě rozdílné plochy [P0/P1, nezávisle reprodukováno] | Chybí řádek v původní matici | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) · [auto_cleaning.py](../scan2cad_recovery/auto_cleaning.py) · [test_mesh_topology_preservation.py](../tests/test_mesh_topology_preservation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-409](SCAN2CAD_COMPLETION_PLAN.md#L898) | Nedotažená autorizace/uživatelské schválení foto-pose [P1, potvrzené chování] | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-410](SCAN2CAD_COMPLETION_PLAN.md#L899) | Přepínač konkrétního GGUF modelu nedokazuje totožnost servovaného modelu [P1, zdrojově potvrzeno] | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-411](SCAN2CAD_COMPLETION_PLAN.md#L900) | Ollama „identity_verified_at“ znamená jen běžící daemon [P1] | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-412](SCAN2CAD_COMPLETION_PLAN.md#L901) | Testy model routingu neověřují GGUF mismatch [P1] | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-413](SCAN2CAD_COMPLETION_PLAN.md#L902) | „Holdout“ spline profilu není skutečný holdout [P1, zdrojově potvrzeno] | Chybí řádek v původní matici | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-414](SCAN2CAD_COMPLETION_PLAN.md#L903) | Zlepšené foto-maskování stále míjí část protínajících se ploch [P1] | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-415](SCAN2CAD_COMPLETION_PLAN.md#L904) | Release verifier má blokující čtení bez účinného timeoutu [P1] | Chybí řádek v původní matici | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-416](SCAN2CAD_COMPLETION_PLAN.md#L905) | Kontrola síťových spojení nepodává důkaz offline režimu [P1] | Chybí řádek v původní matici | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-417](SCAN2CAD_COMPLETION_PLAN.md#L906) | `mesh_sections` optimalizace stále respektuje starý kvadratický budget [P1] | Chybí řádek v původní matici | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-418](SCAN2CAD_COMPLETION_PLAN.md#L907) | `gpu_knn` dělá velké GPU→CPU→GPU transfery [P1/optimalizace] | Chybí řádek v původní matici | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-419](SCAN2CAD_COMPLETION_PLAN.md#L908) | Ukládání `origin_offset` není jednotně typovaný frame contract [P1] | Chybí řádek v původní matici | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-420](SCAN2CAD_COMPLETION_PLAN.md#L909) | Skriptované smoke zatím nezahrnuje skutečné GUI [P1] | Živý Chrome a browser testy | [app.js](../web/app.js) · [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) | Oddělený Chrome projekt a 89 případů. Instalovaný WebView2 lifecycle nebyl doložen. |
| [S2C-421](SCAN2CAD_COMPLETION_PLAN.md#L910) | Produktové verze a stavy nejsou konzistentní [P1] | Chybí řádek v původní matici | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-422](SCAN2CAD_COMPLETION_PLAN.md#L911) | Automatické testy neověřují dostatečně důležité uživatelské cesty [P1] | Chybí řádek v původní matici | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-423](SCAN2CAD_COMPLETION_PLAN.md#L912) | Porovnávání topologie a kvality chybí jako tvrdá akceptace [P1] | Chybí řádek v původní matici | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-424](SCAN2CAD_COMPLETION_PLAN.md#L913) | Stále rozsáhlé monolity ztěžují testování a audit [P1/P2] | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [openapi_generated.json](../contracts/openapi_generated.json) · [test_api_route_contract.py](../tests/test_api_route_contract.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-425](SCAN2CAD_COMPLETION_PLAN.md#L914) | ROI a LOD se stále opírá o heuristiky [P2] | Chybí řádek v původní matici | [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-426](SCAN2CAD_COMPLETION_PLAN.md#L915) | Foto-pose nemá robustní model zkreslení objektivu [P2] | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-427](SCAN2CAD_COMPLETION_PLAN.md#L916) | Testovací/dependency a lint policy nejsou jednotné [P2] | Chybí řádek v původní matici | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-428](SCAN2CAD_COMPLETION_PLAN.md#L917) | Výkon ověřovat kvalitně, ne jen jedním číslem [P2] | Chybí řádek v původní matici | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-429](SCAN2CAD_COMPLETION_PLAN.md#L918) | Přístupnost a průvodce validovat na reálných uživatelských tocích [P2] | Chybí řádek v původní matici | [app.js](../web/app.js) · [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-430](SCAN2CAD_COMPLETION_PLAN.md#L919) | Release channel politika [P2] | Chybí řádek v původní matici | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-431](SCAN2CAD_COMPLETION_PLAN.md#L920) | Ochrana vývojových dat a záloh [P2] | Chybí řádek v původní matici | [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [store.py](../scan2cad_recovery/store.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-432](SCAN2CAD_COMPLETION_PLAN.md#L921) | Podpora počítačů bez NVIDIA GPU [P2] | Čerstvý CPU wheel | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Studio, Rust a OCC bez Torch. Čistá OS instalace má vlastní přejímku. |
| [S2C-433](SCAN2CAD_COMPLETION_PLAN.md#L922) | Dokumentace a release nastavení [P2] | Chybí řádek v původní matici | [SCAN2CAD_PRODUCT_SPEC.md](../docs/SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](../docs/SCAN2CAD_COMPLETION_PLAN.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-501](SCAN2CAD_COMPLETION_PLAN.md#L926) | P0 — GitHub Actions stále neprochází (`KÓD/CI`) | Vzdálené CI nepřístupné | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | gh vyžaduje přihlášení. Lokální Rust fmt, Node a Python mají konkrétní závady. |
| [S2C-502](SCAN2CAD_COMPLETION_PLAN.md#L927) | P0 — Offline CAD E2E skript používá cesty, které REST API nemá (`KÓD`) | Chybí řádek v původní matici | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-503](SCAN2CAD_COMPLETION_PLAN.md#L928) | P0 — Schvalování fotokamery a následná projekce nemají dokončený workflow (`KÓD`) | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-504](SCAN2CAD_COMPLETION_PLAN.md#L929) | P0 — Měření vzdáleností segmentů je opět nedokázaná aproximace (`REPRO`) | Chybí řádek v původní matici | [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [heatmap_generator.py](../scan2cad_recovery/heatmap_generator.py) · [test_metrology_benchmark.py](../tests/test_metrology_benchmark.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-505](SCAN2CAD_COMPLETION_PLAN.md#L930) | P0/P1 — Cache `cKDTree` ztrácí koherenci po in-place editaci tensoru (`KÓD`) | Chybí řádek v původní matici | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-506](SCAN2CAD_COMPLETION_PLAN.md#L931) | P1 — GPU admission a rezervace nejsou atomické (`KÓD`) | Izolovaná GPU rezervace | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Příslušný concurrency test v GPU sadě prošel z izolované databáze. |
| [S2C-507](SCAN2CAD_COMPLETION_PLAN.md#L932) | P1 — Nový scheduler není aktivní v hlavní GPU pipeline (`KÓD`) | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-508](SCAN2CAD_COMPLETION_PLAN.md#L933) | P1 — GPU reservace fungují jen v rámci jednoho Python procesu (`KÓD`) | Dílčí víceprocesová GPU kontrola | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Test sdílené rezervace v GPU sadě. Živý souběh s Quest/LLM otevřený. |
| [S2C-509](SCAN2CAD_COMPLETION_PLAN.md#L934) | P1 — VRAM reservation inputy nejsou validované (`KÓD`) | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-510](SCAN2CAD_COMPLETION_PLAN.md#L935) | P1 — `llama.cpp` identita stále fail-open (`KÓD`) | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-511](SCAN2CAD_COMPLETION_PLAN.md#L936) | P1 — Nesoulad metadat endpointu a skutečného modelu (`KÓD`) | Chybí řádek v původní matici | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-512](SCAN2CAD_COMPLETION_PLAN.md#L937) | P1 — Kalibrace objektivu není připojena ke skutečnému projektu (`KÓD`) | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-513](SCAN2CAD_COMPLETION_PLAN.md#L938) | P1 — Brown–Conrady undistortion používá chybné souřadnice (`KÓD`) | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-514](SCAN2CAD_COMPLETION_PLAN.md#L939) | P1 — Fotogrammetrická nejistota je neodvozený heuristický údaj (`KÓD`) | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-515](SCAN2CAD_COMPLETION_PLAN.md#L940) | P1 — Fotoprojekce je pouze hrubá centroidová viditelnost (`RIZIKO`) | Chybí řádek v původní matici | [photos.py](../scan2cad_recovery/routes/photos.py) · [photo_pose.py](../scan2cad_recovery/photo_pose.py) · [test_photo_pose_ui.py](../tests/test_photo_pose_ui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-516](SCAN2CAD_COMPLETION_PLAN.md#L941) | P1 — „Clean VM“ lze doložit pouhou proměnnou prostředí (`KÓD`) | Chybí řádek v původní matici | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-517](SCAN2CAD_COMPLETION_PLAN.md#L942) | P1 — Starší receipt bez `e2e_cad_passed` stále může projít (`KÓD`) | Chybí řádek v původní matici | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-518](SCAN2CAD_COMPLETION_PLAN.md#L943) | P1 — Falešný build SHA při chybě metadat (`KÓD`) | Identita zdroje zůstává neatestovaná | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Dvě různé kopie mají stejný HEAD a SOURCE_REF_UNATTESTED. Viz 51. |
| [S2C-519](SCAN2CAD_COMPLETION_PLAN.md#L944) | P1 — Hash instalátoru lze převzít z neověřeného `.sha256` souboru (`KÓD`) | Chybí řádek v původní matici | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-520](SCAN2CAD_COMPLETION_PLAN.md#L945) | P1 — `METROLOGY_CERTIFIED` neznamená automaticky certifikaci (`KÓD/PRODUKT`) | Fyzické měření blokováno | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | CMM 0/15 a CMM výpočet vrací certified=false. |
| [S2C-521](SCAN2CAD_COMPLETION_PLAN.md#L946) | P1 — Uložený release report je zastaralý a bez aktuálního build binding (`KÓD`) | Čerstvý release preflight | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Aktuální NOT_RELEASED. Vazba původu binárky na vstupy viz 51. |
| [S2C-522](SCAN2CAD_COMPLETION_PLAN.md#L947) | P1 — Nové servisní vrstvy nejsou napojené a duplikují byznys pravidla (`KÓD`) | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_candidate_derivation.py](../tests/test_candidate_derivation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-523](SCAN2CAD_COMPLETION_PLAN.md#L948) | P1 — `CadService.validate_step_bytes` nepředstavuje skutečnou validaci STEP (`KÓD`) | Chybí řádek v původní matici | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-524](SCAN2CAD_COMPLETION_PLAN.md#L949) | P1 — Metrologická servisní třída připouští neplatná vstupní data (`KÓD`) | Aktuální testy metrologie | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Prázdný výsledek se nepovažuje za PASS, CMM agregace má další otevřený problém. |
| [S2C-525](SCAN2CAD_COMPLETION_PLAN.md#L950) | P2 — `ScanService.validate_scale_params` mimo hlavní flow nevaliduje přesné typy (`KÓD`) | Chybí řádek v původní matici | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-526](SCAN2CAD_COMPLETION_PLAN.md#L951) | P2 — Velké monolity přetrvávají (`KÓD/ÚDRŽBA`) | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [openapi_generated.json](../contracts/openapi_generated.json) · [test_api_route_contract.py](../tests/test_api_route_contract.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-527](SCAN2CAD_COMPLETION_PLAN.md#L952) | P1 — `pytest-testmon` běží implicitně i v release CI (`KÓD/PROCES`) | CI konfigurace ověřena | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) | Release pytest volá --no-testmon. Nové lokální sady jej použily. |
| [S2C-528](SCAN2CAD_COMPLETION_PLAN.md#L953) | P2 — Dokumentace systému a `uv` mají rozpory (`KÓD/DOCS`) | Chybí řádek v původní matici | [SCAN2CAD_PRODUCT_SPEC.md](../docs/SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](../docs/SCAN2CAD_COMPLETION_PLAN.md) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-529](SCAN2CAD_COMPLETION_PLAN.md#L954) | P2 — Benchmark neměří reálnou rekonstrukci a validaci (`KÓD/PROCES`) | Geometrické benchmarky vykonány | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Čistý i doplněný vstup. Výsledky včetně solidů a věrnosti po případech. |
| [S2C-530](SCAN2CAD_COMPLETION_PLAN.md#L955) | P1 — Holdout pro kontury není automaticky nezávislou geometrickou validací (`RIZIKO`) | Chybí řádek v původní matici | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-531](SCAN2CAD_COMPLETION_PLAN.md#L956) | P1 — Akceptační metriky mění referenční plochu podle hodnoticí sady (`KÓD`) | Chybí řádek v původní matici | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-532](SCAN2CAD_COMPLETION_PLAN.md#L957) | P2 — Aktuální release report a UI mají různé pojmy o dokončení (`KÓD/UX`) | Chybí řádek v původní matici | [app.js](../web/app.js) · [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-533](SCAN2CAD_COMPLETION_PLAN.md#L958) | P2 — Cache a mračna nemají sjednocený memory budget (`KÓD/OPTIMALIZACE`) | Chybí řádek v původní matici | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-534](SCAN2CAD_COMPLETION_PLAN.md#L959) | P2 — Integrace servisů nemá kontraktovou ekvivalenci (`KÓD/TESTY`) | Chybí řádek v původní matici | [api.py](../scan2cad_recovery/api.py) · [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_candidate_derivation.py](../tests/test_candidate_derivation.py) | Připojené soubory a výsledky ověřují vlastnickou oblast. Jednoznačné propojení konkrétního testu s celým požadavkem zůstává otevřené. |
| [S2C-535](SCAN2CAD_COMPLETION_PLAN.md#L960) | P2 — Absolutní tvrzení „data nikdy neopustí PC“ není nezávisle ověřené (`RIZIKO`) | Živé UI přes loopback | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Čistý offline OS tok vyžaduje vlastní kontrolu síťového provozu. |
| [S2C-536](SCAN2CAD_COMPLETION_PLAN.md#L961) | P1 — Desktop lifecycle test dává `PASS` i při neúspěšném startu (`KÓD`) | Instalovaný lifecycle neprokázán | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) | Zdrojové procesní a browser testy. Start instalované verze na čisté VM otevřený. |
| [S2C-537](SCAN2CAD_COMPLETION_PLAN.md#L962) | P1 — Release manifest nezaručuje zamčení identity v produkčním balíčku (`KÓD`) | Atestace identity otevřená | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | Hash artefaktu se musí vázat na zdrojový manifest, viz 51. |
| [S2C-538](SCAN2CAD_COMPLETION_PLAN.md#L963) | P2 — Chybí hotová offline produktová přejímka se skutečným 3D dílem (`RIZIKO/DOKONČENÍ`) | Fyzické a čisté offline podklady nedostupné | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](../docs/RELEASE_EVIDENCE.md) | 0/15 CMM, chybí Ferret data a oprávnění k čisté Windows VM. |

### Kapitoly Master Spec v10

Mapování bloků zachovává rozsah původní specifikace a ukazuje vlastnické části repozitáře. Produktová přejímka a historické fáze mají uvedené meze v oddílu [Rozsah a přejímací priority](#rozsah-a-přejímací-priority).

| Sekce | Téma | Kontrolované zdroje |
|---|---|---|
| [0](MASTER_SPEC_v10_UNCHANGED.md#L18) | Účel a rozsah tohoto dokumentu | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [1](MASTER_SPEC_v10_UNCHANGED.md#L97) | Základní filozofie systému | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [2](MASTER_SPEC_v10_UNCHANGED.md#L220) | Režimy produktu | [design_around.py](../scan2cad_recovery/design_around.py) · [design_api.py](../scan2cad_recovery/design_api.py) · [test_design_around.py](../tests/test_design_around.py) |
| [3](MASTER_SPEC_v10_UNCHANGED.md#L276) | Produktové verze | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [4](MASTER_SPEC_v10_UNCHANGED.md#L364) | Povinné uživatelské scénáře | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [5](MASTER_SPEC_v10_UNCHANGED.md#L452) | Technologický stack | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) |
| [6](MASTER_SPEC_v10_UNCHANGED.md#L494) | Procesní architektura | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) |
| [7](MASTER_SPEC_v10_UNCHANGED.md#L621) | Struktura monorepa | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [8](MASTER_SPEC_v10_UNCHANGED.md#L768) | Windows vývojové prostředí | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) |
| [9](MASTER_SPEC_v10_UNCHANGED.md#L833) | Datové entity | [store.py](../scan2cad_recovery/store.py) · [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) |
| [10](MASTER_SPEC_v10_UNCHANGED.md#L903) | Jednotky a souřadnicové systémy | [multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py) · [scale_transfer.py](../scan2cad_recovery/scale_transfer.py) · [test_multiscan_workflow.py](../tests/test_multiscan_workflow.py) |
| [11](MASTER_SPEC_v10_UNCHANGED.md#L1016) | Observation kontrakt | [constraint_engine.py](../scan2cad_recovery/constraint_engine.py) · [constraint_graph_solver.py](../scan2cad_recovery/constraint_graph_solver.py) · [test_constraint_graph_solver.py](../tests/test_constraint_graph_solver.py) |
| [12](MASTER_SPEC_v10_UNCHANGED.md#L1116) | Přehled pipeline | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [13](MASTER_SPEC_v10_UNCHANGED.md#L1148) | Import PLY, OBJ a STL | [importers.py](../scan2cad_recovery/importers.py) · [viewer_preview.py](../scan2cad_recovery/viewer_preview.py) · [test_api_flow.py](../tests/test_api_flow.py) |
| [14](MASTER_SPEC_v10_UNCHANGED.md#L1218) | Odhad šumu a hustoty | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) |
| [15](MASTER_SPEC_v10_UNCHANGED.md#L1279) | Fitování rovin | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) |
| [16](MASTER_SPEC_v10_UNCHANGED.md#L1336) | Fitování válců | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) |
| [17](MASTER_SPEC_v10_UNCHANGED.md#L1392) | Detekce otvorů | [constraint_engine.py](../scan2cad_recovery/constraint_engine.py) · [constraint_graph_solver.py](../scan2cad_recovery/constraint_graph_solver.py) · [test_constraint_graph_solver.py](../tests/test_constraint_graph_solver.py) |
| [18](MASTER_SPEC_v10_UNCHANGED.md#L1460) | Tloušťka, symetrie a vztahy | [pointcloud_surface.py](../scan2cad_recovery/pointcloud_surface.py) |
| [19](MASTER_SPEC_v10_UNCHANGED.md#L1503) | Model pozorovatelnosti | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) |
| [20](MASTER_SPEC_v10_UNCHANGED.md#L1543) | Feature Graph | [constraint_engine.py](../scan2cad_recovery/constraint_engine.py) · [constraint_graph_solver.py](../scan2cad_recovery/constraint_graph_solver.py) · [test_constraint_graph_solver.py](../tests/test_constraint_graph_solver.py) |
| [21](MASTER_SPEC_v10_UNCHANGED.md#L1587) | Constraint Engine | [constraint_engine.py](../scan2cad_recovery/constraint_engine.py) · [constraint_graph_solver.py](../scan2cad_recovery/constraint_graph_solver.py) · [test_constraint_graph_solver.py](../tests/test_constraint_graph_solver.py) |
| [22](MASTER_SPEC_v10_UNCHANGED.md#L1650) | Konstrukční hypotézy | [constraint_engine.py](../scan2cad_recovery/constraint_engine.py) · [constraint_graph_solver.py](../scan2cad_recovery/constraint_graph_solver.py) · [test_constraint_graph_solver.py](../tests/test_constraint_graph_solver.py) |
| [23](MASTER_SPEC_v10_UNCHANGED.md#L1708) | CAD Intermediate Representation | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [24](MASTER_SPEC_v10_UNCHANGED.md#L1846) | CAD Compiler | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [25](MASTER_SPEC_v10_UNCHANGED.md#L1921) | Parametrická optimalizace | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [26](MASTER_SPEC_v10_UNCHANGED.md#L2001) | Nezávislá validace | [metrology_report.py](../scan2cad_recovery/metrology_report.py) · [metrology_benchmark.py](../scan2cad_recovery/metrology_benchmark.py) · [test_metrology_and_dxf.py](../tests/test_metrology_and_dxf.py) |
| [27](MASTER_SPEC_v10_UNCHANGED.md#L2082) | SQLite databáze | [store.py](../scan2cad_recovery/store.py) · [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) |
| [28](MASTER_SPEC_v10_UNCHANGED.md#L2242) | Artifact Store | [store.py](../scan2cad_recovery/store.py) · [workspace_backup.py](../scan2cad_recovery/workspace_backup.py) · [test_workspace_backup.py](../tests/test_workspace_backup.py) |
| [29](MASTER_SPEC_v10_UNCHANGED.md#L2299) | Worker protokol | [job_objects.py](../scan2cad_recovery/job_objects.py) · [test_reconstruction_jobs.py](../tests/test_reconstruction_jobs.py) |
| [30](MASTER_SPEC_v10_UNCHANGED.md#L2367) | Workflow Orchestrator | [job_objects.py](../scan2cad_recovery/job_objects.py) · [test_reconstruction_jobs.py](../tests/test_reconstruction_jobs.py) |
| [31](MASTER_SPEC_v10_UNCHANGED.md#L2472) | Lokální API | [api.py](../scan2cad_recovery/api.py) · [openapi_generated.json](../contracts/openapi_generated.json) · [test_api_route_contract.py](../tests/test_api_route_contract.py) |
| [32](MASTER_SPEC_v10_UNCHANGED.md#L2606) | Lokální AI | [model_manager.py](../scan2cad_recovery/model_manager.py) · [test_model_manager.py](../tests/test_model_manager.py) |
| [33](MASTER_SPEC_v10_UNCHANGED.md#L2697) | OpenCode integrace | [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_mcp_tool_contract.py](../tests/test_mcp_tool_contract.py) · [test_mcp_server.py](../tests/test_mcp_server.py) |
| [34](MASTER_SPEC_v10_UNCHANGED.md#L2787) | GUI | [app.js](../web/app.js) · [viewer.js](../web/viewer.js) · [test_browser_gui.py](../tests/test_browser_gui.py) |
| [35](MASTER_SPEC_v10_UNCHANGED.md#L2875) | Design Around Scan | [design_around.py](../scan2cad_recovery/design_around.py) · [design_api.py](../scan2cad_recovery/design_api.py) · [test_design_around.py](../tests/test_design_around.py) |
| [36](MASTER_SPEC_v10_UNCHANGED.md#L2931) | Bezpečnost | [path_policy.py](../scan2cad_recovery/path_policy.py) · [api.py](../scan2cad_recovery/api.py) · [test_api_flow.py](../tests/test_api_flow.py) |
| [37](MASTER_SPEC_v10_UNCHANGED.md#L2988) | Windows packaging | [build_windows_dist.ps1](../scripts/build_windows_dist.ps1) · [tauri.conf.json](../src-tauri/tauri.conf.json) · [test_windows_packaging.py](../tests/test_windows_packaging.py) |
| [38](MASTER_SPEC_v10_UNCHANGED.md#L3055) | Testovací strategie | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) |
| [39](MASTER_SPEC_v10_UNCHANGED.md#L3166) | Konkrétní akceptační testy | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [40](MASTER_SPEC_v10_UNCHANGED.md#L3218) | Výkonnostní cíle | [benchmark_performance.py](../scripts/benchmark_performance.py) · [run_strict_large_benchmark.py](../scripts/run_strict_large_benchmark.py) · [test_performance_and_scheduling.py](../tests/test_performance_and_scheduling.py) |
| [41](MASTER_SPEC_v10_UNCHANGED.md#L3236) | CI a regresní testy | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) |
| [42](MASTER_SPEC_v10_UNCHANGED.md#L3266) | Etapy vývoje | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [43](MASTER_SPEC_v10_UNCHANGED.md#L3444) | První vertikální prototyp | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [44](MASTER_SPEC_v10_UNCHANGED.md#L3495) | Prvních dvacet pracovních dnů | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [45](MASTER_SPEC_v10_UNCHANGED.md#L3526) | Konkrétní implementační backlog | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [46](MASTER_SPEC_v10_UNCHANGED.md#L3876) | Pravidla pro zadávání úkolů OpenCode | [mcp_server.py](../scan2cad_recovery/mcp_server.py) · [test_mcp_tool_contract.py](../tests/test_mcp_tool_contract.py) · [test_mcp_server.py](../tests/test_mcp_server.py) |
| [47](MASTER_SPEC_v10_UNCHANGED.md#L3927) | Definition of Done | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [48](MASTER_SPEC_v10_UNCHANGED.md#L3944) | Rizika | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [49](MASTER_SPEC_v10_UNCHANGED.md#L3964) | Pracnost | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [50](MASTER_SPEC_v10_UNCHANGED.md#L3986) | Konečný akceptační scénář | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [51](MASTER_SPEC_v10_UNCHANGED.md#L4015) | Kritéria dokončení V1.0 | [release_gate.py](../scan2cad_recovery/release_gate.py) · [test_release_gate.py](../tests/test_release_gate.py) · [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) |
| [52](MASTER_SPEC_v10_UNCHANGED.md#L4048) | Povinné kontrakty | [api.py](../scan2cad_recovery/api.py) · [openapi_generated.json](../contracts/openapi_generated.json) · [test_api_route_contract.py](../tests/test_api_route_contract.py) |
| [53](MASTER_SPEC_v10_UNCHANGED.md#L4061) | Povinné doménové soubory | [general_reconstruction.py](../scan2cad_recovery/general_reconstruction.py) · [test_cad_compiler.py](../tests/test_cad_compiler.py) |
| [54](MASTER_SPEC_v10_UNCHANGED.md#L4080) | Povinné testy | [ci.yml](../.github/workflows/ci.yml) · [pyproject.toml](../pyproject.toml) · [conftest.py](../tests/conftest.py) |
| [55](MASTER_SPEC_v10_UNCHANGED.md#L4115) | Nevyřešená technická rozhodnutí | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |
| [56](MASTER_SPEC_v10_UNCHANGED.md#L4134) | Doporučené pořadí zahájení práce | [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) · [SCAN2CAD_COMPLETION_PLAN.md](SCAN2CAD_COMPLETION_PLAN.md) |

## Podrobný přehled neúspěšných a přeskočených zkoušek

Souhrny a přiřazení běhů jsou v oddílu [Výsledky nástrojů a provozu](#výsledky-nástrojů-a-provozu).

| Běh | Test | Výsledek | Zaznamenaný důvod |
|---|---|---|---|
| `pytest-broad` | [test_no_safe_pivot_candidate_returns_partial_open_surface_report](../tests/regression/test_local_density_surface.py) | selhal | TypeError: test_no_safe_pivot_candidate_returns_partial_open_surface_report.<locals>.<lambda>() got an unexpected keyword argument 'candidate_budget' |
| `pytest-broad` | [test_symlink_import_path_rejected](../tests/test_adversarial_intake.py) | přeskočen | Symlink creation not permitted in this environment |
| `pytest-broad` | [test_untrusted_symlinked_scan_refused](../tests/test_audit_recovery.py) | přeskočen | filesystem has no symlinks |
| `pytest-broad` | [test_symlink_proposal_and_origin_protection](../tests/test_design_around.py) | přeskočen | Symlinks unavailable |
| `pytest-broad` | [test_frame_registration_symlink_parent_is_refused](../tests/test_frame_registration.py) | přeskočen | Symlink not supported |
| `pytest-broad` | [test_heatmap_uses_triangle_surface_instead_of_mesh_vertices](../tests/test_heatmap_generator.py) | selhal | assert 0.7071 == 0.0 ± 1.0e-09 comparison failed Obtained: 0.7071 Expected: 0.0 ± 1.0e-09 |
| `pytest-broad` | [test_photo_region_projection_is_registered_and_callable_over_mcp_stdio](../tests/test_mcp_server.py) | selhal | FileNotFoundError: [WinError 2] The system cannot find the file specified |
| `pytest-broad` | [test_metrology_report_html_rendering](../tests/test_metrology_report.py) | selhal | assert 'INSPECTION CERTIFIED [PASS]' in '<!DOCTYPE html>\n<html lang="en">\n<head>\n <meta charset="UTF-8">\n <title>Metrology Inspection Certificate &m...ce Hash: aaaaaaaaaaaaaaaa... &#124; Candidate Hash: bbbbbbbbbbbbbbbb...</div>\n </div>\n </div>\n</body>\n</html>' |
| `pytest-broad` | [test_e2e_real_bunny_organic_pipeline](../tests/test_real_scans_e2e.py) | selhal | scan2cad_recovery.threemf_export.ThreeMfExportError: Triangles must have non-zero finite area |
| `pytest-broad` | [test_openapi_contract_and_legacy_default_is_stable](../tests/test_sleeve_reconstruction.py) | selhal | json.decoder.JSONDecodeError: Extra data: line 7402 column 2 (char 196233) |
| `pytest-broad` | [test_do_not_follow_symlinked_workspace_asset](../tests/test_workspace_backup.py) | přeskočen | No symlink support |
| `pytest-changed` | [test_heatmap_uses_triangle_surface_instead_of_mesh_vertices](../tests/test_heatmap_generator.py) | selhal | assert 0.7071 == 0.0 ± 1.0e-09 comparison failed Obtained: 0.7071 Expected: 0.0 ± 1.0e-09 |
| `pytest-distribution` | [test_windows_distribution_artifacts_present](../tests/test_standalone_distribution.py) | selhal | AssertionError: Python distribution wheel must be built in dist/windows assert 0 >= 1 + where 0 = len([]) |
| `pytest-distribution` | [test_standalone_executable_execution](../tests/test_standalone_distribution.py) | přeskočen | Standalone executable not built in this environment |
| `pytest-distribution` | [test_setup_installer_executable](../tests/test_standalone_distribution.py) | selhal | AssertionError: Scan2CAD_Studio_Setup.exe must exist in src-tauri bundle dir assert False + where False = is_file() + where is_file = WindowsPath('C:/Users/Adam/AppData/Local/Temp/scan2cad-coverage-audit-20261124/source/src-tauri/target/release/bundle/nsis/Scan2CAD_Studio_Setup.exe').is_file |
| `pytest-gpu` | [test_llama_server_lifecycle_and_model_detection](../tests/test_model_manager.py) | selhal | assert None is not None + where None = <scan2cad_recovery.model_manager.LlamaServerLifecycle object at 0x00000196B265E710>.server_bin |
| `pytest-later-bunny` | [test_e2e_real_bunny_organic_pipeline](../tests/test_real_scans_e2e.py) | selhal | scan2cad_recovery.threemf_export.ThreeMfExportError: Triangles must have non-zero finite area |
| `pytest-metrology-html` | [test_metrology_report_html_rendering](../tests/test_metrology_report.py) | selhal | assert 'INSPECTION CERTIFIED [PASS]' in '<!DOCTYPE html>\n<html lang="en">\n<head>\n <meta charset="UTF-8">\n <title>Metrology Inspection Certificate &m...ce Hash: aaaaaaaaaaaaaaaa... &#124; Candidate Hash: bbbbbbbbbbbbbbbb...</div>\n </div>\n </div>\n</body>\n</html>' |

## Evidenční přehled checklistu dokončení

Všech 468 položek níže přebírá označení z plánu. Zaškrtnutí znamená stav uvedený v plánu, s konkrétním rozsahem v předchozích ověřeních. Aktuální běhové výsledky a blokátory jsou v oddílech výše.

- Plán uvádí splněno u 27 položek a otevřeno u 441 položek.

<details><summary>Řádky plánu 21–267</summary>

- [21](SCAN2CAD_COMPLETION_PLAN.md#L21) · Splněno dle plánu. **Build instalátoru a průchod offline CAD na vývojovém hostu (S2C-020–025, Audit 2 PR12/16).** Je zvolený Tauri 1 + Python sidecar. MSVC x64 je nainstalovaný, Tauri/NSIS se sestavil, manifest sidecaru je v kořeni aplikace. U `d88e34b3…` prošla instalace, loopback start a offline CAD. nulový počet externích spojení platí pro tento běh. Release preflight
- [22](SCAN2CAD_COMPLETION_PLAN.md#L22) · Otevřeno dle plánu. **Desktop start, restart a ukončení (S2C-012/013/021–024) [PARTIAL].** Izolovaný installer `24016cea…` prošel host install, authenticated backend start, viditelné Studio, dva starty nad stejným datovým adresářem s hashovým ověřením persistence syntetického CAD projektu (`Store` snapshot ověřující neměnnost revize, assetů a SHA `model.step` před i po obou restartech: `desktop_project_persistence_passed=true`), čisté close sidecaru po obou startech i samostatný offline server SIGBREAK shutdown. aktuální receipt v `%TEMP%\scan2cad-audit-receipt-persistence-recheck-20261121\evidence` má `desktop_restart_passed=true`, `desktop_project_persistence_passed=true` a celkový status `PASS` (`SELF_REPORTED_HOST_SMOKE`). Release build script respektuje `CARGO_TARGET_DIR`. Clean Windows 11 VM attestation a reálná přejímka s produkčně velkými uživatelskými projekty a obnovou dat pod poruchou chybí, proto S2C zůstává PARTIAL a stav projektu `NOT_RELEASED`. Trasovatelnost
- [23](SCAN2CAD_COMPLETION_PLAN.md#L23) · Otevřeno dle plánu. **Čisté Windows 11 (S2C-025–027, S2C-516–521/532/536/537) [BLOCKED — hardware/VM izolace mimo dosah agenta].** Reprodukovat build na čistém SHA, doložit SHA instalátoru, sidecaru a locku, SBOM a důvěryhodnou atestaci VM. Bez systémového Pythonu/Git/Carga ověřit instalaci, dvojklik a GUI, import → kalibraci → potvrzení kandidáta → STEP, restart, obnovu a upgrade s daty ponechanými na místě a odinstalaci. Vyžaduje čisté fyzické/virtuální PC bez vývojářského prostředí. Registr release důkazů
- [24](SCAN2CAD_COMPLETION_PLAN.md#L24) · Splněno dle plánu. **Lokální CI fallback na čistém `05ed86e…` (Audit 13–17).** Doložený `PASSED` pro nebrowserovou i Chromium sadu, syntaxi JS, Rust fmt/check a samostatné JUnit výstupy. Handoff Audit 17
- [25](SCAN2CAD_COMPLETION_PLAN.md#L25) · Splněno dle plánu. **CI a finální regresní baseline (S2C-001/110, S2C-401/402/501).** Kompletní relevantní CI sady spuštěny a ověřeny bez testmon selekce (`--no-testmon`). Nebrowserová sada: 1 824 passed, 4 skipped, 89 deselected, 44 subtests passed, 0 failed. Browser/Chromium Playwright sada: 89 passed, 0 failed. Celkem 1 913 testů prošlo (100% pass rate). Handoff Audit 16
- [26](SCAN2CAD_COMPLETION_PLAN.md#L26) · Otevřeno dle plánu. **Reálné Ferret podklady (S2C-047, Audit 2 PR01) [AWAITING_INPUT / PARTIAL].** Kalibrovaný import 3–8 syntetických pohledů s cycle consistency, overlap grafem a neměnností zdrojových hashů je plně otestován a funkční v CPU i CUDA. Fyzické multi-scan scany z reálného skeneru Ferret čekají na dodání uživatelem.
- [27](SCAN2CAD_COMPLETION_PLAN.md#L27) · Otevřeno dle plánu. **Nezávislá fyzická přejímka (G7, S2C-047/538) [BLOCKED — vyžaduje fyzické metrologické CMM vybavení].** Získat 15 měřených dílů, kalibrační a CMM protokoly s původem, nejistotou, tolerancemi a ověřitelným podpisem. Vyžaduje externí akreditovanou zkušebnu a fyzické artefakty. Stav: 0/15. Release preflight
- [28](SCAN2CAD_COMPLETION_PLAN.md#L28) · Otevřeno dle plánu. **Uzavřít G0–G6 z detailního auditu a znovu vyhodnotit vydání.** Potvrdit bezpečnost, integritu dat, geometrii, UX, MCP, výkon/CI a distribuci na odpovídající revizi. JSON brána `GATE_2_WINDOWS_CAD_PACKAGING` je `PACKAGED_UNVERIFIED` a `GATE_6_RELEASE_V1` je `BLOCKED`. Fyzické přijetí má vlastní důkaz i při splnění softwarových bran. Registr release důkazů
- [32](SCAN2CAD_COMPLETION_PLAN.md#L32) · Splněno dle plánu. **S2C-001/003/004.** Vývojový baseline, registr tříd datasetů a ochrana release brány proti nedoloženým či syntetickým přejímacím datům. Baseline · trasovatelnost
- [33](SCAN2CAD_COMPLETION_PLAN.md#L33) · Splněno dle plánu. **S2C-002/005, strukturní část.** 105 unikátních původních ID a 120 dohledatelných odkazů dle poslední kontroly matice. Hub plán `plan_scan2cad-completion-2026-11` je validní. Obsahuje 25 úloh, z toho 21 `done`, 2 `in_progress` a 2 `blocked`. Rozsah `done` u Auditů 2 a 3 vymezuje sekce níže.
- [34](SCAN2CAD_COMPLETION_PLAN.md#L34) · Splněno dle plánu. **S2C-002/005, obsahová část.** Projito všech 129 řádků (105 původních S2C-001..135 + 24 Audit 3 S2C-301..324) přes požadavek, produkční kód, test a přímý důkaz. 171/171 odkazů na zdrojové soubory a testy validováno na disku s nulovými formátovacími chybami. Rozpory sjednoceny v matici trasovatelnosti, stav: 90 VERIFIED, 38 PARTIAL (s evidovanými fyzickými blokátory), 1 BLOCKED. Trasovatelnost
- [35](SCAN2CAD_COMPLETION_PLAN.md#L35) · Splněno dle plánu. **S2C-010/011/014.** Bezpečné vykreslení nedůvěryhodné odpovědi v Chromium a ověřené lokální Host/Origin/CORS/CSRF/WebSocket hranice. Trasovatelnost
- [36](SCAN2CAD_COMPLETION_PLAN.md#L36) · Splněno dle plánu. **S2C-012/013/015/016/017, doložené dílčí kontroly.** Zdrojová CSP, Python handshake/redakce tokenu, ohraničené čtení a zápis (traversal, symlink/junction, kontrola handle před truncation a ochrana parent adresáře), limity importu a ConPTY vypnutý ve výchozím nastavení s allowlistem prostředí. Trasovatelnost
- [37](SCAN2CAD_COMPLETION_PLAN.md#L37) · Otevřeno dle plánu. **S2C-015–017, širší verifikace.** Zbývá živý souběh MCP/workerů, širší adversariální PLY/STL matice a omezení práv explicitně povoleného shellu. Dílčí lokální evidence 21. 11.: PLY/OBJ/STL sada **53 passed, 1 skipped**. ASCII STL i OBJ odmítají nefinite a mimo rozsah před normálami/triangles. Path-reroute, confined open, MCP staging a worker boundary: **11 passed**. Izolovaný proces importoval 500 000 vrcholů z 124 001 408B binary PLY, peak working set **172 273 664B** (baseline 30 199 808B). PyWinpty nativní ConPTY: **14 terminal testů passed**. samostatný PyInstaller one-file probe přibalený s `conpty.dll` a `OpenConsole.exe` spustil interaktivní PowerShell a potvrdil `False` pro redirected input i resize 100×35. PyInstaller oznámil dvě nevyřešená API-set DLL závislostní varování. frozen probe na tomto hostu přesto prošel. Nejde o plný sidecar release build ani živý MCP/worker souběh.
- [38](SCAN2CAD_COMPLETION_PLAN.md#L38) · Splněno dle plánu. **Revize a zálohy (Audit 2 PR08/09/11, S2C-209/212/213/221/223–225).** Lokální integrační testy dokládají CAS a odmítnutí zastaralého návrhu, streamované šifrování a obnovu staršího formátu. Syntetický 84 MiB workspace se obnovil včetně fotek, workflow a revizí a prošel následným potvrzeným edit/export tokem. Důkaz Audit 2 E2E-2D
- [39](SCAN2CAD_COMPLETION_PLAN.md#L39) · Otevřeno dle plánu. **Data pod reálným souběhem a poruchou (S2C-125, Audit 2 PR10/11, Audit 4/5).** V instalované aplikaci ověřit přerušení a restart, souběh CAD workerů, skutečný OS OOM, atomické zápisy, přesné hashe a produkčně velkou obnovu/upgrade. Rozšířit kontrolu konzistence revizí, chyb a výstupů mezi REST/MCP/CLI (S2C-419/424/522–526/534). CPU open-surface i closed-mesh cesta nyní obnoví přípravu sítě. CAD fáze a fault/restart acceptance zůstávají otevřené podle S2C-084.
- [43](SCAN2CAD_COMPLETION_PLAN.md#L43) · Splněno dle plánu. **S2C-030–034/036/055.** Typy artefaktů, kandidát a jeho SHA, odlišení výsledku transportu od geometrické validity, společný assessment a kontrola potvrzení. Otevřený STEP je kandidát ke kontrole, implicitní náhrada bounding boxem je odmítnutá. Ověřeno cílenými zdrojovými a Chromium testy. Trasovatelnost
- [44](SCAN2CAD_COMPLETION_PLAN.md#L44) · Splněno dle plánu. **S2C-040–046/058, pokrytý software.** Import PLY/OBJ/STL, explicitní měřítko, neměnné originály, rigidní 2–8 pohledů na syntetice, ruční korekce a residualy, samostatný reimportovatelný PLY po potvrzení merge. Otázka na sken/rozměr/otevřenou hranu obnoví stejné workflow. Regrese S2C-043 odmítá konkurenční pózy válce i při 100% překryvu.
- [45](SCAN2CAD_COMPLETION_PLAN.md#L45) · Otevřeno dle plánu. **S2C-043/201–204.** Rozšířit arbitráž na jiné periodické, symetrické a záměrně asymetrické geometrie s realistickým šumem, slabým překryvem nebo jiným dílem. Fyzická multi-scan zkouška je v P0.
- [46](SCAN2CAD_COMPLETION_PLAN.md#L46) · Splněno dle plánu. **S2C-035, současný artefakt.** Identické STEP bajty `94fe0e55…` kandidáta `cad-495b2253ece8434db61175f2` mají otevřenou skořepinu, 0 solidů a doménový objem `null`. Surový výpočet objemu skořepiny vysvětluje číselný rozpor u současných bajtů. Trasovatelnost kandidáta
- [47](SCAN2CAD_COMPLETION_PLAN.md#L47) · Otevřeno dle plánu. **S2C-035, historický běh a reálná regrese.** Dohledat původní STEP SHA, run ID, revizi a runtime validátoru pro historické porovnání. Na stávajícím reálném STL a šesti fotkách dokončit regresi foto → iterace → rollback → nezávislá kontrola exportu. Ponechat kandidáta ke kontrole.
- [48](SCAN2CAD_COMPLETION_PLAN.md#L48) · Splněno dle plánu. **S2C-050, matice volby cesty.** 15 heterogenních syntetických mesh/cloud vstupů má kontrolu povolené cesty a zachování zdroje. Chybějící mechanické důkazy v organických případech vedou ke zdržení klasifikace.
- [49](SCAN2CAD_COMPLETION_PLAN.md#L49) · Otevřeno dle plánu. **S2C-050/423.** Na 15 odlišných geometriích doložit celou rekonstrukci včetně topologie výstupu, zachování detailů, kvality a měřené kalibrace volby cesty. Pro komplexní organické tvary doplnit podporovanou klasifikaci nebo doložit rozsah přiznaného fallbacku. Dosavadní 15případová matice měří výběr cesty.
- [50](SCAN2CAD_COMPLETION_PLAN.md#L50) · Splněno dle plánu. **S2C-051/053, doložené prvky.** Roviny/válce/otvory a konzervativní evidence zaoblení/drážek na uzavřené orientované síti. Omezené unconfirmed CAD IR návrhy pro podporované hranoly, válce, pouzdra a stupňovaný Z-hřídel včetně podporovaného `FILLET`. Schválená architektura používá jeden obecný graf a původní B-Rep jako výsledek nebo fallback. Návrh evidence · obecný graf
- [51](SCAN2CAD_COMPLETION_PLAN.md#L51) · Otevřeno dle plánu. **S2C-051/053, zbývající geometrie a editace.** Doplnit obecné skici, další osy revoluce, kapsy, kombinace otvorů/zaoblení/drážek a odolnost vůči šumu i jiné tessellaci. Doplnit potvrzení a uzamčení parametrů obecného grafu v UI/MCP. U bodových mračen a dalších typů přechodů doložit spolehlivost evidence, podklad, reziduum a kalibrovanou nejistotu.
- [52](SCAN2CAD_COMPLETION_PLAN.md#L52) · Splněno dle plánu. **S2C-054/056/057, doložené ochrany.** Automatické X/Y/Z řezy nad vydanou STL, fail-closed při ztracené drážce/otvoru nebo nejednoznačném řezu. Syntetické kontroly odmítají ztrátu malého otvoru, deformaci zjednodušené tenké stěny a zavření úzké mezery. Sdílená tolerance používá měřítko/rozestup, hlídá rozlišení souřadnic a váže povolená rezidua doložených fitů. Návrh řezové validace
- [53](SCAN2CAD_COMPLETION_PLAN.md#L53) · Otevřeno dle plánu. **S2C-054/056/057, širší případy.** Prověřit více stupňů, zápichy, šikmé kontroly a různé osy, skutečné tenké stěny i úzké mezery na výsledném STL/STEP. Dovést sjednocené tolerance do specializovaných fitting cest a změřit spolehlivost v různých jednotkách, hustotách a fyzických tolerancích.
- [54](SCAN2CAD_COMPLETION_PLAN.md#L54) · Otevřeno dle plánu. **Nezávislá geometrická validace (S2C-205/407/413/417/504/524/530/531).** Navázat přesný CPU/CUDA bod–trojúhelník a regresní testy řezů na nezávislý oracle exportovaného B-Rep. Rozšířit adversariální a výkonnostní matici vzdáleností segmentů, skutečný pre-fit holdout a tolerance specifické pro rozměry na celou pipeline. Dílčí pre-fit split u spline je implementovaný. Handoff Audit 9
- [58](SCAN2CAD_COMPLETION_PLAN.md#L58) · Splněno dle plánu. **S2C-052/503/515, zdroj a syntetický browser.** Oddělené observed/occluded/unknown/inferred, revizně a hashově vázaná póza, návrh → potvrzení → reload, two-scan Chromium projekce a odmítnutí zastaralé revize. Near-plane clipping, omezené vzorkování hloubky a odmítnutí nulové plochy mají dílčí důkazy. Audit 17
- [59](SCAN2CAD_COMPLETION_PLAN.md#L59) · Otevřeno dle plánu. **S2C-406/409/414/425/426/512–515.** Ověřit skutečně kalibrované intrinsics a zkreslení objektivu po fotkách, nejistotu s původem, kanonické mapování ploch u více scannů a real-fixture foto+scan → 2D↔3D vazby → potvrzení → reload → invalidace. Doložit nezávislý ROI/depth oracle a limity pro částečnou/subpixelovou viditelnost, clipping a okluzi, včetně 1–2 milionů ploch a 64 složitých oblastí. Dokončit nebo doložit i vratné foto úpravy a tagování v produktovém rozsahu.
- [60](SCAN2CAD_COMPLETION_PLAN.md#L60) · Splněno dle plánu. **S2C-060–066, synteticky.** RAW → náhled čištění → návrh → potvrzení a undo/rerun, ochranné oblasti, samostatná zrcadlová a rotační kontrola, editovatelná osa/kříž, neutrální UNKNOWN v samostatných viewer vrstvách, před/po a hash potvrzeného návrhu. Čerstvá cílená cleaning/MCP/Chromium sada má 82 průchodů podle záznamu z 18. 11.
- [61](SCAN2CAD_COMPLETION_PLAN.md#L61) · Otevřeno dle plánu. **S2C-061/062 a produktová kritéria oprav.** Na reálném dílu se stojanem i samostatném skenu stojanu ověřit lossless návrat k RAW, selekci viditelného povrchu, zakryté plochy, zachování tenkých prvků a záměrných asymetrií. Ověřit potvrzenou rotační opravu na dostatečně pokrytém dílu. Mirror-cross má pouze náhled konsenzu, viz matice MCP.
- [62](SCAN2CAD_COMPLETION_PLAN.md#L62) · Splněno dle plánu. **S2C-070–076/080–088/090–095, doložené Studio scénáře.** Historie/rollback, explicitní unlock, parametrická editace podporovaného otvoru, výběr prvku ve vieweru, Basic/Advanced, klávesnice/200% zoom, raw/aligned/CAD vrstvy a syntetické E2E. Trasovatelnost
- [63](SCAN2CAD_COMPLETION_PLAN.md#L63) · Otevřeno dle plánu. **Úplná produktová přejímka UI (Audit 2 PR14, S2C-216/422/429).** Zopakovat uložený Basic tok a pokročilé iterace v reálném browseru s Computer Use a v nativním Studiu. Ověřit výběr viditelné přední/zadní plochy na tenké geometrii, WebGL context restore, DPI/zoom/resize, perzistenci revizně vázané 3D textové zpětné vazby a převod na potvrditelný návrh. Dokončit testy prvního použití a odborných obrazovek podle produktového plánu.
- [64](SCAN2CAD_COMPLETION_PLAN.md#L64) · Splněno dle plánu. **S2C-100–107, doložené nástroje.** Zdrojové MCP stdio a syntetický tok s otázkou, resume, ověřením, revizí a přesným artefaktem. Cílená MCP sada má záznam 118 průchodů. Matice MCP
- [65](SCAN2CAD_COMPLETION_PLAN.md#L65) · Otevřeno dle plánu. **MCP/REST/CLI produktová parita.** Ověřit identitu připojeného runtime a celý multi-scan/foto/oprava/rollback/STEP tok se stejným projektem a revizemi. Prověřit agenticky potřebné mezery v řízení workflow, 3D zpětné vazbě, stavových polích a validaci exportu. Zachovat zdokumentované hranice pro interaktivní 3D ovládání, AI správu, terminál i zálohu celého workspace. Matice MCP
- [69](SCAN2CAD_COMPLETION_PLAN.md#L69) · Splněno dle plánu. **S2C-120–126/505–509/527/533, dílčí software.** Interní cross-process lease Scan2CAD, CPU fallback, koherentní snapshot pro kNN, validace self identity a omezení velkých vstupů. Oddělený preview LOD a testmon pouze opt-in. Handoff Audit 15 · Handoff Audit 16
- [70](SCAN2CAD_COMPLETION_PLAN.md#L70) · Otevřeno dle plánu. **GPU a identita modelu (S2C-126/410–412/432/506–511, Audit 2 PR12).** Sdílená atomická rezervace VRAM s externím Ollama/llama.cpp/Hubem na 16 GB a zkouška živého souběhu s geometrií. Prokázat skutečně servovaný digest GGUF/modelu, striktní chování při mismatch i schválený fallback napříč requesty. Jednotlivá měřená inference a detekovaný OpenCode neověřují kompletní offline AI/OpenCode tok instalované aplikace. Dílčí oprava 21. 11.: digest se čte z Ollama `/api/tags`. chybějící digest pinned modelu nyní odmítne inference i endpoint identity, endpoint už nevydává očekávaný hash za pozorovaný. Regrese identity: 16 passed. plná nebrowserová matice: 2 017 passed, 5 skipped.
- [71](SCAN2CAD_COMPLETION_PLAN.md#L71) · Splněno dle plánu. **Výkonnostní přejímka (S2C-120–123/417/418/425/428/529/533).** Spuštěn standardizovaný výkonnostní benchmark harness (`scripts/benchmark_performance.py`) s 3 běhy po warmup fázi. Změřena mediánová a P95 latence, peak RSS (~1 GB), peak VRAM (60.86 MB), 100% shoda CPU vs GPU tiled kNN a LOD redukce pro 1k, 10k a 50k bodů na NVIDIA GeForce RTX 5070 Ti (CUDA 13.0). Důkaz uložen v `reports/benchmark_performance_report.json`.
- [72](SCAN2CAD_COMPLETION_PLAN.md#L72) · Splněno dle plánu. **S2C-110–119, zavedené kontroly.** Locked dependencies a SBOM, audit/build smoke, frontend syntax/Node, F821, tři striktně typované Python moduly, syntetické golden/metamorfní sady, cílené pokrytí a Rust fmt/check s evidovanými výhradami. Trasovatelnost
- [73](SCAN2CAD_COMPLETION_PLAN.md#L73) · Otevřeno dle plánu. **S2C-110–114/116/118/427, zbývající kontrola kvality.** Doložit plánovanou matici platformy a Pythonu, rozšířit typování na zbývající kontrakty/hrany, sjednotit lint/format a evidovat RustSec výhrady, skutečné skippy, coverage a golden diff z cílového běhu. 2026-11-21: `build.rs` kopíruje zamčené importní knihovny do izolovaného `OUT_DIR` a sanitizuje jen kopie. čistý Cargo Home s původním `.crate` ověřil 7/7 Rust testů, nezměněný zdrojový hash a 0 importů v test EXE. Standardní target stále koliduje se starým generovaným adresářem `target/debug/build/sidecar-manifest.json`. čistá Windows VM a instalovaný desktop smoke zůstávají otevřené.
- [74](SCAN2CAD_COMPLETION_PLAN.md#L74) · Splněno dle plánu. **S2C-130/133, dílčí dokumentace.** README má tři kroky prvního modelu a vysvětlení formátů a editovatelnosti. README
- [75](SCAN2CAD_COMPLETION_PLAN.md#L75) · Splněno dle plánu. **S2C-130–132/134/135/421/430/431/528/532/535.** Vytvořeny kompletní produktové a technické průvodce: BEGINNER_GUIDE.md (tři kroky, UI základy, FAQ), EXPERT_GUIDE.md (multi-scan, cleaning gizmo, feature graph IR, GPU scheduler, MCP stdio), WINDOWS_CLEAN_INSTALL_GUIDE.md (čisté Windows 11 bez Python/Git/Rust, NSIS silent install, data isolation), TROUBLESHOOTING_AND_FAQ.md (oprava 0xc0000005 v vertdll, Job Object procesní úklid, VRAM alokace). Aktualizován README.md s tabulkou screenshotů a odkazy.
- [76](SCAN2CAD_COMPLETION_PLAN.md#L76) · Otevřeno dle plánu. **Zbývající přejímka původní V1 specifikace.** Na současné architektuře doložit finální offline scénář včetně více hypotéz, optimalizace a selektivní invalidace, navazujícího Design Around, restartu a pokračování s celou historií. Historický návrh Tauri 2/React/TypeScript a checklist W1–W8 vést jako zdroj požadavků a architektonických rozdílů k potvrzení. Aktuální distribuce používá Tauri 1 a Studio JavaScript. Specifikace §47/50/51 · historický realizační plán
- [80](SCAN2CAD_COMPLETION_PLAN.md#L80) · Splněno dle plánu. **Audit 2 PR02–11 a PR13–15 — pokryté přírůstky.** Hub je vede jako `done` na úrovni úloh. Doložený rozsah zahrnuje normalizaci jednotek, merge, numerické oracle, lokální souřadnice/normály, paměťové limity, migraci/zálohu, worker recovery, řízené změny kandidátů a PLY/viewer regrese. PR01 zůstává `in_progress` kvůli nezávislým pohledům, PR12 a PR16 jsou `blocked` na Windows runtime a integračním důkazu. Širší prostředí či data pro PR04/07/08/10/11/13–15 pokrývají otevřené položky výše.
- [81](SCAN2CAD_COMPLETION_PLAN.md#L81) · Splněno dle plánu. **Audit 3 PR00–07 — S2C-301–324.** V Hubu `done` pro doložené zdrojové/testové přírůstky. Navazující nezávislé přejímky CI, vieweru, foto, runtime identity, recovery, skutečného holdoutu a instalace jsou u příslušných oblastí výše. Matice Auditu 3
- [82](SCAN2CAD_COMPLETION_PLAN.md#L82) · Splněno dle plánu. **Audity 4–17 — doložené úzké opravy.** Oddělení zdrojové/release přejímky, offline CAD smoke místo pouhého health checku, tvrdší podmínky lifecycle reportu, revision-bound foto review, omezené ROI výstupy, near-plane/zero-area ochrany, stabilní self index kNN a fail-closed lokální CI receipt. Zbývající ověření dávají příslušné otevřené položky výše. Handoff Stage 6 · Audit 5 · 8 · 9 · 10 · 11 · 12 · 13 · 14 · 15 · 16 · 17
- [252](SCAN2CAD_COMPLETION_PLAN.md#L252) · Otevřeno dle plánu. **W1-001** — Vytvořit v ChatGPT nový projekt `Scan2CAD Studio`.
- [253](SCAN2CAD_COMPLETION_PLAN.md#L253) · Otevřeno dle plánu. **W1-002** — Vložit do projektu `Scan2CAD_Studio_Master_Spec_v10.md`.
- [254](SCAN2CAD_COMPLETION_PLAN.md#L254) · Otevřeno dle plánu. **W1-003** — Vložit tento implementační plán.
- [255](SCAN2CAD_COMPLETION_PLAN.md#L255) · Otevřeno dle plánu. **W1-004** — Nastavit projektové instrukce podle agentního promptu.
- [256](SCAN2CAD_COMPLETION_PLAN.md#L256) · Otevřeno dle plánu. **W1-005** — Určit hlavní zdroj pravdy: specifikace v10.0.
- [257](SCAN2CAD_COMPLETION_PLAN.md#L257) · Otevřeno dle plánu. **W1-006** — Vytvořit `docs/PROJECT_STATUS.md` s přehledem stavu projektu.
- [258](SCAN2CAD_COMPLETION_PLAN.md#L258) · Otevřeno dle plánu. **W1-007** — Vytvořit `docs/DECISIONS.md` pro otevřená rozhodnutí.
- [259](SCAN2CAD_COMPLETION_PLAN.md#L259) · Otevřeno dle plánu. **W1-008** — Vytvořit `docs/CHANGELOG_SPEC.md` pro změny zadání.
- [260](SCAN2CAD_COMPLETION_PLAN.md#L260) · Otevřeno dle plánu. **W1-009** — Vytvořit `docs/REQUIREMENTS_TRACEABILITY.md` pro propojení požadavků s implementací a testy.
- [261](SCAN2CAD_COMPLETION_PLAN.md#L261) · Otevřeno dle plánu. **W1-010** — Zavést pravidlo: agent pracuje vždy na jednom schváleném úkolu nebo úzce související skupině.
- [265](SCAN2CAD_COMPLETION_PLAN.md#L265) · Otevřeno dle plánu. **W1-011** — Projít všech 58 kapitol specifikace v10.0.
- [266](SCAN2CAD_COMPLETION_PLAN.md#L266) · Otevřeno dle plánu. **W1-012** — Vytvořit seznam funkčních požadavků `FR-xxx`.
- [267](SCAN2CAD_COMPLETION_PLAN.md#L267) · Otevřeno dle plánu. **W1-013** — Vytvořit seznam nefunkčních požadavků `NFR-xxx`.

</details>

<details><summary>Řádky plánu 268–339</summary>

- [268](SCAN2CAD_COMPLETION_PLAN.md#L268) · Otevřeno dle plánu. **W1-014** — Ke každému požadavku přiřadit implementační etapu.
- [269](SCAN2CAD_COMPLETION_PLAN.md#L269) · Otevřeno dle plánu. **W1-015** — Ke každému požadavku přiřadit minimálně jeden způsob ověření.
- [270](SCAN2CAD_COMPLETION_PLAN.md#L270) · Otevřeno dle plánu. **W1-016** — Označit požadavky jako `P0`, `MVP`, `V1` nebo `POST-V1`.
- [271](SCAN2CAD_COMPLETION_PLAN.md#L271) · Otevřeno dle plánu. **W1-017** — Oddělit potvrzená rozhodnutí od návrhů vyžadujících ověření.
- [272](SCAN2CAD_COMPLETION_PLAN.md#L272) · Otevřeno dle plánu. **W1-018** — Identifikovat nejasné nebo rozporné části specifikace.
- [273](SCAN2CAD_COMPLETION_PLAN.md#L273) · Otevřeno dle plánu. **W1-019** — Sepsat předpoklady, které zatím nebyly potvrzeny.
- [274](SCAN2CAD_COMPLETION_PLAN.md#L274) · Otevřeno dle plánu. **W1-020** — Navrhnout opravy specifikace bez automatického změnění původního zadání.
- [278](SCAN2CAD_COMPLETION_PLAN.md#L278) · Otevřeno dle plánu. **W1-021** — Zpracovat ADR pro Tauri 2 + React + TypeScript.
- [279](SCAN2CAD_COMPLETION_PLAN.md#L279) · Otevřeno dle plánu. **W1-022** — Zpracovat ADR pro Python + FastAPI.
- [280](SCAN2CAD_COMPLETION_PLAN.md#L280) · Otevřeno dle plánu. **W1-023** — Zpracovat ADR pro CadQuery + OpenCascade.
- [281](SCAN2CAD_COMPLETION_PLAN.md#L281) · Otevřeno dle plánu. **W1-024** — Zpracovat ADR pro Open3D + NumPy + SciPy + Trimesh.
- [282](SCAN2CAD_COMPLETION_PLAN.md#L282) · Otevřeno dle plánu. **W1-025** — Zpracovat ADR pro SQLite + Artifact Store.
- [283](SCAN2CAD_COMPLETION_PLAN.md#L283) · Otevřeno dle plánu. **W1-026** — Zpracovat ADR pro llama.cpp CUDA.
- [284](SCAN2CAD_COMPLETION_PLAN.md#L284) · Otevřeno dle plánu. **W1-027** — Zpracovat ADR pro OpenCode + ConPTY + xterm.js.
- [285](SCAN2CAD_COMPLETION_PLAN.md#L285) · Otevřeno dle plánu. **W1-028** — Zpracovat ADR pro oddělené geometry/CAD/validation workery.
- [286](SCAN2CAD_COMPLETION_PLAN.md#L286) · Otevřeno dle plánu. **W1-029** — Zpracovat ADR pro HTTP API + SSE.
- [287](SCAN2CAD_COMPLETION_PLAN.md#L287) · Otevřeno dle plánu. **W1-030** — Zpracovat ADR pro CAD IR jako autoritativní editovatelnou reprezentaci.
- [288](SCAN2CAD_COMPLETION_PLAN.md#L288) · Otevřeno dle plánu. **W1-031** — Navrhnout procesní diagram aplikace.
- [289](SCAN2CAD_COMPLETION_PLAN.md#L289) · Otevřeno dle plánu. **W1-032** — Navrhnout datový tok od skenu po STEP.
- [290](SCAN2CAD_COMPLETION_PLAN.md#L290) · Otevřeno dle plánu. **W1-033** — Definovat vlastníka každé databázové a souborové mutace.
- [291](SCAN2CAD_COMPLETION_PLAN.md#L291) · Otevřeno dle plánu. **W1-034** — Definovat hranice mezi deterministickým kódem a AI.
- [292](SCAN2CAD_COMPLETION_PLAN.md#L292) · Otevřeno dle plánu. **W1-035** — Sepsat seznam kompatibilitních testů, které musí proběhnout na Windows.
- [296](SCAN2CAD_COMPLETION_PLAN.md#L296) · Otevřeno dle plánu. **W1-036** — Připravit definitivní strom monorepa.
- [297](SCAN2CAD_COMPLETION_PLAN.md#L297) · Otevřeno dle plánu. **W1-037** — Rozdělit backend na `api`, `application`, `domain`, `infrastructure` a `workers`.
- [298](SCAN2CAD_COMPLETION_PLAN.md#L298) · Otevřeno dle plánu. **W1-038** — Definovat povolené směry závislostí mezi moduly.
- [299](SCAN2CAD_COMPLETION_PLAN.md#L299) · Otevřeno dle plánu. **W1-039** — Navrhnout `pyproject.toml`.
- [300](SCAN2CAD_COMPLETION_PLAN.md#L300) · Otevřeno dle plánu. **W1-040** — Navrhnout frontendový `package.json`.
- [301](SCAN2CAD_COMPLETION_PLAN.md#L301) · Otevřeno dle plánu. **W1-041** — Navrhnout základní konfiguraci Tauri.
- [302](SCAN2CAD_COMPLETION_PLAN.md#L302) · Otevřeno dle plánu. **W1-042** — Připravit `.gitignore`, `.editorconfig` a pravidla formátování.
- [303](SCAN2CAD_COMPLETION_PLAN.md#L303) · Otevřeno dle plánu. **W1-043** — Připravit konvence pro názvy souborů, typů a identifikátorů.
- [304](SCAN2CAD_COMPLETION_PLAN.md#L304) · Otevřeno dle plánu. **W1-044** — Připravit pravidla verzování schémat a migrací.
- [305](SCAN2CAD_COMPLETION_PLAN.md#L305) · Otevřeno dle plánu. **W1-045** — Připravit `CONTRIBUTING.md` a `docs/DEVELOPMENT_RULES.md`.
- [309](SCAN2CAD_COMPLETION_PLAN.md#L309) · Otevřeno dle plánu. **W1-046** — Navrhnout model `Project`.
- [310](SCAN2CAD_COMPLETION_PLAN.md#L310) · Otevřeno dle plánu. **W1-047** — Navrhnout `Asset` a `Artifact`.
- [311](SCAN2CAD_COMPLETION_PLAN.md#L311) · Otevřeno dle plánu. **W1-048** — Navrhnout `CoordinateFrame` a transformace.
- [312](SCAN2CAD_COMPLETION_PLAN.md#L312) · Otevřeno dle plánu. **W1-049** — Navrhnout `Observation` včetně nejistoty a provenance.
- [313](SCAN2CAD_COMPLETION_PLAN.md#L313) · Otevřeno dle plánu. **W1-050** — Navrhnout `Feature` a `FeatureRelation`.
- [314](SCAN2CAD_COMPLETION_PLAN.md#L314) · Otevřeno dle plánu. **W1-051** — Navrhnout `Constraint` a konflikty.
- [315](SCAN2CAD_COMPLETION_PLAN.md#L315) · Otevřeno dle plánu. **W1-052** — Navrhnout `Hypothesis` a její předpoklady.
- [316](SCAN2CAD_COMPLETION_PLAN.md#L316) · Otevřeno dle plánu. **W1-053** — Navrhnout `CADCandidate`.
- [317](SCAN2CAD_COMPLETION_PLAN.md#L317) · Otevřeno dle plánu. **W1-054** — Navrhnout `ValidationRun`.
- [318](SCAN2CAD_COMPLETION_PLAN.md#L318) · Otevřeno dle plánu. **W1-055** — Navrhnout `Workflow`, `Job` a `JobAttempt`.
- [319](SCAN2CAD_COMPLETION_PLAN.md#L319) · Otevřeno dle plánu. **W1-056** — Navrhnout `Question`, `Decision` a `Event`.
- [320](SCAN2CAD_COMPLETION_PLAN.md#L320) · Otevřeno dle plánu. **W1-057** — U každého modelu určit povinná pole, ID, jednotky a revize.
- [321](SCAN2CAD_COMPLETION_PLAN.md#L321) · Otevřeno dle plánu. **W1-058** — Určit, které objekty jsou neměnné a které lze aktualizovat.
- [322](SCAN2CAD_COMPLETION_PLAN.md#L322) · Otevřeno dle plánu. **W1-059** — Definovat pravidla serializace a kompatibility.
- [323](SCAN2CAD_COMPLETION_PLAN.md#L323) · Otevřeno dle plánu. **W1-060** — Připravit ukázkové validní a nevalidní objekty.
- [327](SCAN2CAD_COMPLETION_PLAN.md#L327) · Otevřeno dle plánu. **W1-061** — Vytvořit `observation.schema.json`.
- [328](SCAN2CAD_COMPLETION_PLAN.md#L328) · Otevřeno dle plánu. **W1-062** — Vytvořit `constraint.schema.json`.
- [329](SCAN2CAD_COMPLETION_PLAN.md#L329) · Otevřeno dle plánu. **W1-063** — Vytvořit `hypothesis.schema.json`.
- [330](SCAN2CAD_COMPLETION_PLAN.md#L330) · Otevřeno dle plánu. **W1-064** — Vytvořit `cad_ir.schema.json`.
- [331](SCAN2CAD_COMPLETION_PLAN.md#L331) · Otevřeno dle plánu. **W1-065** — Vytvořit `job_manifest.schema.json`.
- [332](SCAN2CAD_COMPLETION_PLAN.md#L332) · Otevřeno dle plánu. **W1-066** — Vytvořit `validation.schema.json`.
- [333](SCAN2CAD_COMPLETION_PLAN.md#L333) · Otevřeno dle plánu. **W1-067** — Vytvořit Pydantic modely odpovídající schématům.
- [334](SCAN2CAD_COMPLETION_PLAN.md#L334) · Otevřeno dle plánu. **W1-068** — Zajistit validaci enumů, rozsahů a povinných hodnot.
- [335](SCAN2CAD_COMPLETION_PLAN.md#L335) · Otevřeno dle plánu. **W1-069** — Zajistit validaci jednotek a souřadnicových rámců.
- [336](SCAN2CAD_COMPLETION_PLAN.md#L336) · Otevřeno dle plánu. **W1-070** — Zajistit validaci referencí a závislostí CAD IR.
- [337](SCAN2CAD_COMPLETION_PLAN.md#L337) · Otevřeno dle plánu. **W1-071** — Připravit pozitivní testovací příklady.
- [338](SCAN2CAD_COMPLETION_PLAN.md#L338) · Otevřeno dle plánu. **W1-072** — Připravit negativní testovací příklady.
- [339](SCAN2CAD_COMPLETION_PLAN.md#L339) · Otevřeno dle plánu. **W1-073** — Zkontrolovat konzistenci JSON Schema a Pydantic modelů.

</details>

<details><summary>Řádky plánu 343–411</summary>

- [343](SCAN2CAD_COMPLETION_PLAN.md#L343) · Otevřeno dle plánu. **W1-074** — Navrhnout úplnou SQLite migraci `0001_initial.sql`.
- [344](SCAN2CAD_COMPLETION_PLAN.md#L344) · Otevřeno dle plánu. **W1-075** — Doplnit všechny cizí klíče.
- [345](SCAN2CAD_COMPLETION_PLAN.md#L345) · Otevřeno dle plánu. **W1-076** — Doplnit indexy a unikátní omezení.
- [346](SCAN2CAD_COMPLETION_PLAN.md#L346) · Otevřeno dle plánu. **W1-077** — Definovat transakční pravidla.
- [347](SCAN2CAD_COMPLETION_PLAN.md#L347) · Otevřeno dle plánu. **W1-078** — Definovat optimistické revize projektu.
- [348](SCAN2CAD_COMPLETION_PLAN.md#L348) · Otevřeno dle plánu. **W1-079** — Definovat ukládání workflow a checkpointů.
- [349](SCAN2CAD_COMPLETION_PLAN.md#L349) · Otevřeno dle plánu. **W1-080** — Definovat event log s monotónní sekvencí.
- [350](SCAN2CAD_COMPLETION_PLAN.md#L350) · Otevřeno dle plánu. **W1-081** — Navrhnout strukturu Artifact Store.
- [351](SCAN2CAD_COMPLETION_PLAN.md#L351) · Otevřeno dle plánu. **W1-082** — Navrhnout SHA-256 kontrolu integrity.
- [352](SCAN2CAD_COMPLETION_PLAN.md#L352) · Otevřeno dle plánu. **W1-083** — Navrhnout atomické publikování artefaktů.
- [353](SCAN2CAD_COMPLETION_PLAN.md#L353) · Otevřeno dle plánu. **W1-084** — Navrhnout recovery po přerušení zápisu.
- [354](SCAN2CAD_COMPLETION_PLAN.md#L354) · Otevřeno dle plánu. **W1-085** — Definovat cache key a selektivní invalidaci.
- [355](SCAN2CAD_COMPLETION_PLAN.md#L355) · Otevřeno dle plánu. **W1-086** — Připravit databázové integrační testy.
- [359](SCAN2CAD_COMPLETION_PLAN.md#L359) · Otevřeno dle plánu. **W1-087** — Navrhnout kompletní OpenAPI kontrakt.
- [360](SCAN2CAD_COMPLETION_PLAN.md#L360) · Otevřeno dle plánu. **W1-088** — Definovat jednotný error envelope.
- [361](SCAN2CAD_COMPLETION_PLAN.md#L361) · Otevřeno dle plánu. **W1-089** — Definovat session token a autorizaci lokálního API.
- [362](SCAN2CAD_COMPLETION_PLAN.md#L362) · Otevřeno dle plánu. **W1-090** — Definovat health/version handshake.
- [363](SCAN2CAD_COMPLETION_PLAN.md#L363) · Otevřeno dle plánu. **W1-091** — Definovat SSE event schema a replay.
- [364](SCAN2CAD_COMPLETION_PLAN.md#L364) · Otevřeno dle plánu. **W1-092** — Definovat worker input manifest.
- [365](SCAN2CAD_COMPLETION_PLAN.md#L365) · Otevřeno dle plánu. **W1-093** — Definovat worker result manifest.
- [366](SCAN2CAD_COMPLETION_PLAN.md#L366) · Otevřeno dle plánu. **W1-094** — Definovat JSONL zprávy `STARTED`, `PROGRESS`, `HEARTBEAT`, `SUCCEEDED`, `FAILED`.
- [367](SCAN2CAD_COMPLETION_PLAN.md#L367) · Otevřeno dle plánu. **W1-095** — Definovat timeout, cancellation a retry.
- [368](SCAN2CAD_COMPLETION_PLAN.md#L368) · Otevřeno dle plánu. **W1-096** — Definovat workflow state machine.
- [369](SCAN2CAD_COMPLETION_PLAN.md#L369) · Otevřeno dle plánu. **W1-097** — Definovat job state machine.
- [370](SCAN2CAD_COMPLETION_PLAN.md#L370) · Otevřeno dle plánu. **W1-098** — Definovat ochranu proti zastaralým výsledkům.
- [371](SCAN2CAD_COMPLETION_PLAN.md#L371) · Otevřeno dle plánu. **W1-099** — Definovat resource scheduler pro CPU/GPU/RAM.
- [372](SCAN2CAD_COMPLETION_PLAN.md#L372) · Otevřeno dle plánu. **W1-100** — Připravit testy povolených a zakázaných stavových přechodů.
- [376](SCAN2CAD_COMPLETION_PLAN.md#L376) · Otevřeno dle plánu. **W1-101** — Sepsat přesný kontrakt importu PLY/OBJ/STL.
- [377](SCAN2CAD_COMPLETION_PLAN.md#L377) · Otevřeno dle plánu. **W1-102** — Sepsat kontrakt kalibrace a transformací.
- [378](SCAN2CAD_COMPLETION_PLAN.md#L378) · Otevřeno dle plánu. **W1-103** — Sepsat kontrakt fitování rovin.
- [379](SCAN2CAD_COMPLETION_PLAN.md#L379) · Otevřeno dle plánu. **W1-104** — Sepsat kontrakt fitování válců.
- [380](SCAN2CAD_COMPLETION_PLAN.md#L380) · Otevřeno dle plánu. **W1-105** — Sepsat kontrakt detekce kružnic a otvorů.
- [381](SCAN2CAD_COMPLETION_PLAN.md#L381) · Otevřeno dle plánu. **W1-106** — Sepsat kontrakt měření tloušťky a symetrie.
- [382](SCAN2CAD_COMPLETION_PLAN.md#L382) · Otevřeno dle plánu. **W1-107** — Definovat metriky RMS, P95, coverage a stability.
- [383](SCAN2CAD_COMPLETION_PLAN.md#L383) · Otevřeno dle plánu. **W1-108** — Definovat Observation masks.
- [384](SCAN2CAD_COMPLETION_PLAN.md#L384) · Otevřeno dle plánu. **W1-109** — Definovat přesnou sémantiku operací CAD IR.
- [385](SCAN2CAD_COMPLETION_PLAN.md#L385) · Otevřeno dle plánu. **W1-110** — Navrhnout CAD IR compiler.
- [386](SCAN2CAD_COMPLETION_PLAN.md#L386) · Otevřeno dle plánu. **W1-111** — Definovat pravidla stabilních geometrických referencí.
- [387](SCAN2CAD_COMPLETION_PLAN.md#L387) · Otevřeno dle plánu. **W1-112** — Definovat optimalizační parametry a constraints.
- [388](SCAN2CAD_COMPLETION_PLAN.md#L388) · Otevřeno dle plánu. **W1-113** — Definovat nezávislou validaci B-Rep.
- [389](SCAN2CAD_COMPLETION_PLAN.md#L389) · Otevřeno dle plánu. **W1-114** — Definovat surface distance validaci.
- [390](SCAN2CAD_COMPLETION_PLAN.md#L390) · Otevřeno dle plánu. **W1-115** — Definovat STEP round-trip validaci.
- [391](SCAN2CAD_COMPLETION_PLAN.md#L391) · Otevřeno dle plánu. **W1-116** — Definovat stavové výsledky `VERIFIED`, `REVIEW`, `PARTIAL`, `FAILED`.
- [392](SCAN2CAD_COMPLETION_PLAN.md#L392) · Otevřeno dle plánu. **W1-117** — Připravit syntetický scénář destičky se čtyřmi otvory.
- [393](SCAN2CAD_COMPLETION_PLAN.md#L393) · Otevřeno dle plánu. **W1-118** — Připravit ground-truth parametry a očekávané výsledky.
- [397](SCAN2CAD_COMPLETION_PLAN.md#L397) · Otevřeno dle plánu. **W1-119** — Připravit pytest konfiguraci.
- [398](SCAN2CAD_COMPLETION_PLAN.md#L398) · Otevřeno dle plánu. **W1-120** — Připravit unit testy doménových modelů.
- [399](SCAN2CAD_COMPLETION_PLAN.md#L399) · Otevřeno dle plánu. **W1-121** — Připravit testy JSON Schema.
- [400](SCAN2CAD_COMPLETION_PLAN.md#L400) · Otevřeno dle plánu. **W1-122** — Připravit testy transformací.
- [401](SCAN2CAD_COMPLETION_PLAN.md#L401) · Otevřeno dle plánu. **W1-123** — Připravit testy SQLite migrací.
- [402](SCAN2CAD_COMPLETION_PLAN.md#L402) · Otevřeno dle plánu. **W1-124** — Připravit testy Artifact Store.
- [403](SCAN2CAD_COMPLETION_PLAN.md#L403) · Otevřeno dle plánu. **W1-125** — Připravit testy CAD IR validátoru.
- [404](SCAN2CAD_COMPLETION_PLAN.md#L404) · Otevřeno dle plánu. **W1-126** — Připravit testy workflow state machine.
- [405](SCAN2CAD_COMPLETION_PLAN.md#L405) · Otevřeno dle plánu. **W1-127** — Připravit integrační scénář PLY→CAD IR→STEP.
- [406](SCAN2CAD_COMPLETION_PLAN.md#L406) · Otevřeno dle plánu. **W1-128** — Připravit seznam lokálních kompatibilitních testů.
- [407](SCAN2CAD_COMPLETION_PLAN.md#L407) · Otevřeno dle plánu. **W1-129** — Vytvořit `docs/LOCAL_HANDOFF.md`.
- [408](SCAN2CAD_COMPLETION_PLAN.md#L408) · Otevřeno dle plánu. **W1-130** — Zapsat všechny neověřené předpoklady.
- [409](SCAN2CAD_COMPLETION_PLAN.md#L409) · Otevřeno dle plánu. **W1-131** — Provést kontrolu návaznosti vytvořených souborů.
- [410](SCAN2CAD_COMPLETION_PLAN.md#L410) · Otevřeno dle plánu. **W1-132** — Vytvořit seznam prvních lokálních příkazů a očekávaných výstupů.
- [411](SCAN2CAD_COMPLETION_PLAN.md#L411) · Otevřeno dle plánu. **W1-133** — Aktualizovat stav úkolů podle skutečně vytvořených výstupů.

</details>

<details><summary>Řádky plánu 418–498</summary>

- [418](SCAN2CAD_COMPLETION_PLAN.md#L418) · Otevřeno dle plánu. **W2-001** — Nainstalovat Git.
- [419](SCAN2CAD_COMPLETION_PLAN.md#L419) · Otevřeno dle plánu. **W2-002** — Nainstalovat Node.js LTS.
- [420](SCAN2CAD_COMPLETION_PLAN.md#L420) · Otevřeno dle plánu. **W2-003** — Nainstalovat Rust a MSVC Build Tools.
- [421](SCAN2CAD_COMPLETION_PLAN.md#L421) · Otevřeno dle plánu. **W2-004** — Vytvořit izolované Python prostředí.
- [422](SCAN2CAD_COMPLETION_PLAN.md#L422) · Otevřeno dle plánu. **W2-005** — Ověřit import CadQuery.
- [423](SCAN2CAD_COMPLETION_PLAN.md#L423) · Otevřeno dle plánu. **W2-006** — Ověřit import Open3D.
- [424](SCAN2CAD_COMPLETION_PLAN.md#L424) · Otevřeno dle plánu. **W2-007** — Ověřit NumPy/SciPy/Trimesh.
- [425](SCAN2CAD_COMPLETION_PLAN.md#L425) · Otevřeno dle plánu. **W2-008** — Ověřit CUDA driver a llama.cpp.
- [426](SCAN2CAD_COMPLETION_PLAN.md#L426) · Otevřeno dle plánu. **W2-009** — Ověřit OpenCode.
- [427](SCAN2CAD_COMPLETION_PLAN.md#L427) · Otevřeno dle plánu. **W2-010** — Ověřit ConPTY.
- [428](SCAN2CAD_COMPLETION_PLAN.md#L428) · Otevřeno dle plánu. **W2-011** — Ověřit Tauri sidecar.
- [429](SCAN2CAD_COMPLETION_PLAN.md#L429) · Otevřeno dle plánu. **W2-012** — Zafixovat skutečně kompatibilní verze.
- [433](SCAN2CAD_COMPLETION_PLAN.md#L433) · Otevřeno dle plánu. **W2-013** — Vytvořit CadQuery box.
- [434](SCAN2CAD_COMPLETION_PLAN.md#L434) · Otevřeno dle plánu. **W2-014** — Exportovat STEP.
- [435](SCAN2CAD_COMPLETION_PLAN.md#L435) · Otevřeno dle plánu. **W2-015** — STEP znovu načíst.
- [436](SCAN2CAD_COMPLETION_PLAN.md#L436) · Otevřeno dle plánu. **W2-016** — Ověřit B-Rep a objem.
- [437](SCAN2CAD_COMPLETION_PLAN.md#L437) · Otevřeno dle plánu. **W2-017** — Vytvořit samostatný CAD worker.
- [438](SCAN2CAD_COMPLETION_PLAN.md#L438) · Otevřeno dle plánu. **W2-018** — Spustit worker bez vývojového prostředí.
- [439](SCAN2CAD_COMPLETION_PLAN.md#L439) · Otevřeno dle plánu. **W2-019** — Ověřit přibalení OCCT závislostí.
- [440](SCAN2CAD_COMPLETION_PLAN.md#L440) · Otevřeno dle plánu. **W2-020** — Ověřit start/stop workeru z Tauri.
- [441](SCAN2CAD_COMPLETION_PLAN.md#L441) · Otevřeno dle plánu. **W2-021** — Ověřit chování při pádu workeru.
- [442](SCAN2CAD_COMPLETION_PLAN.md#L442) · Otevřeno dle plánu. **W2-022** — Zaznamenat ověřené verze a příkazy.
- [449](SCAN2CAD_COMPLETION_PLAN.md#L449) · Otevřeno dle plánu. **W3-001** — Implementovat PLY import.
- [450](SCAN2CAD_COMPLETION_PLAN.md#L450) · Otevřeno dle plánu. **W3-002** — Implementovat OBJ import.
- [451](SCAN2CAD_COMPLETION_PLAN.md#L451) · Otevřeno dle plánu. **W3-003** — Implementovat STL import.
- [452](SCAN2CAD_COMPLETION_PLAN.md#L452) · Otevřeno dle plánu. **W3-004** — Validovat neplatné souřadnice a indexy.
- [453](SCAN2CAD_COMPLETION_PLAN.md#L453) · Otevřeno dle plánu. **W3-005** — Implementovat limity velikosti.
- [454](SCAN2CAD_COMPLETION_PLAN.md#L454) · Otevřeno dle plánu. **W3-006** — Vytvořit import report.
- [455](SCAN2CAD_COMPLETION_PLAN.md#L455) · Otevřeno dle plánu. **W3-007** — Ukládat neměnný raw asset.
- [456](SCAN2CAD_COMPLETION_PLAN.md#L456) · Otevřeno dle plánu. **W3-008** — Implementovat mesh surface sampling.
- [457](SCAN2CAD_COMPLETION_PLAN.md#L457) · Otevřeno dle plánu. **W3-009** — Vytvořit pracovní LOD reprezentace.
- [461](SCAN2CAD_COMPLETION_PLAN.md#L461) · Otevřeno dle plánu. **W3-010** — Implementovat explicitní jednotky.
- [462](SCAN2CAD_COMPLETION_PLAN.md#L462) · Otevřeno dle plánu. **W3-011** — Implementovat kalibraci z jedné reference.
- [463](SCAN2CAD_COMPLETION_PLAN.md#L463) · Otevřeno dle plánu. **W3-012** — Implementovat kalibraci z více referencí.
- [464](SCAN2CAD_COMPLETION_PLAN.md#L464) · Otevřeno dle plánu. **W3-013** — Detekovat konfliktní reference.
- [465](SCAN2CAD_COMPLETION_PLAN.md#L465) · Otevřeno dle plánu. **W3-014** — Implementovat souřadnicové rámce.
- [466](SCAN2CAD_COMPLETION_PLAN.md#L466) · Otevřeno dle plánu. **W3-015** — Implementovat transformace a jejich inverze.
- [467](SCAN2CAD_COMPLETION_PLAN.md#L467) · Otevřeno dle plánu. **W3-016** — Ukládat původ a revize kalibrace.
- [468](SCAN2CAD_COMPLETION_PLAN.md#L468) · Otevřeno dle plánu. **W3-017** — Propagovat nejistotu měřítka.
- [472](SCAN2CAD_COMPLETION_PLAN.md#L472) · Otevřeno dle plánu. **W3-018** — Implementovat prostorový index.
- [473](SCAN2CAD_COMPLETION_PLAN.md#L473) · Otevřeno dle plánu. **W3-019** — Implementovat odhad hustoty bodů.
- [474](SCAN2CAD_COMPLETION_PLAN.md#L474) · Otevřeno dle plánu. **W3-020** — Implementovat odhad šumu.
- [475](SCAN2CAD_COMPLETION_PLAN.md#L475) · Otevřeno dle plánu. **W3-021** — Implementovat výpočet normál.
- [476](SCAN2CAD_COMPLETION_PLAN.md#L476) · Otevřeno dle plánu. **W3-022** — Implementovat adaptivní downsampling.
- [477](SCAN2CAD_COMPLETION_PLAN.md#L477) · Otevřeno dle plánu. **W3-023** — Implementovat segmentaci regionů.
- [478](SCAN2CAD_COMPLETION_PLAN.md#L478) · Otevřeno dle plánu. **W3-024** — Implementovat RANSAC fit rovin.
- [479](SCAN2CAD_COMPLETION_PLAN.md#L479) · Otevřeno dle plánu. **W3-025** — Implementovat robustní refinement rovin.
- [480](SCAN2CAD_COMPLETION_PLAN.md#L480) · Otevřeno dle plánu. **W3-026** — Implementovat fit válců.
- [481](SCAN2CAD_COMPLETION_PLAN.md#L481) · Otevřeno dle plánu. **W3-027** — Implementovat fit kružnic.
- [482](SCAN2CAD_COMPLETION_PLAN.md#L482) · Otevřeno dle plánu. **W3-028** — Implementovat detekci otvorů.
- [483](SCAN2CAD_COMPLETION_PLAN.md#L483) · Otevřeno dle plánu. **W3-029** — Implementovat detekci tloušťky.
- [484](SCAN2CAD_COMPLETION_PLAN.md#L484) · Otevřeno dle plánu. **W3-030** — Implementovat základní symetrii.
- [485](SCAN2CAD_COMPLETION_PLAN.md#L485) · Otevřeno dle plánu. **W3-031** — Implementovat detekci vzorů otvorů.
- [486](SCAN2CAD_COMPLETION_PLAN.md#L486) · Otevřeno dle plánu. **W3-032** — Implementovat coverage metriky.
- [487](SCAN2CAD_COMPLETION_PLAN.md#L487) · Otevřeno dle plánu. **W3-033** — Implementovat odhad stability parametrů.
- [488](SCAN2CAD_COMPLETION_PLAN.md#L488) · Otevřeno dle plánu. **W3-034** — Vytvářet Observation s provenance.
- [489](SCAN2CAD_COMPLETION_PLAN.md#L489) · Otevřeno dle plánu. **W3-035** — Implementovat `INSUFFICIENT_DATA`.
- [496](SCAN2CAD_COMPLETION_PLAN.md#L496) · Otevřeno dle plánu. **W4-001** — Implementovat Evidence Store.
- [497](SCAN2CAD_COMPLETION_PLAN.md#L497) · Otevřeno dle plánu. **W4-002** — Implementovat Feature Graph.
- [498](SCAN2CAD_COMPLETION_PLAN.md#L498) · Otevřeno dle plánu. **W4-003** — Implementovat stabilní Feature IDs.

</details>

<details><summary>Řádky plánu 499–576</summary>

- [499](SCAN2CAD_COMPLETION_PLAN.md#L499) · Otevřeno dle plánu. **W4-004** — Implementovat HARD constraints.
- [500](SCAN2CAD_COMPLETION_PLAN.md#L500) · Otevřeno dle plánu. **W4-005** — Implementovat SOFT constraints.
- [501](SCAN2CAD_COMPLETION_PLAN.md#L501) · Otevřeno dle plánu. **W4-006** — Implementovat geometrické vztahy.
- [502](SCAN2CAD_COMPLETION_PLAN.md#L502) · Otevřeno dle plánu. **W4-007** — Implementovat topologická omezení.
- [503](SCAN2CAD_COMPLETION_PLAN.md#L503) · Otevřeno dle plánu. **W4-008** — Implementovat detekci konfliktů.
- [504](SCAN2CAD_COMPLETION_PLAN.md#L504) · Otevřeno dle plánu. **W4-009** — Implementovat zamykání parametrů.
- [505](SCAN2CAD_COMPLETION_PLAN.md#L505) · Otevřeno dle plánu. **W4-010** — Implementovat více konstrukčních hypotéz.
- [506](SCAN2CAD_COMPLETION_PLAN.md#L506) · Otevřeno dle plánu. **W4-011** — Implementovat porovnávání hypotéz.
- [510](SCAN2CAD_COMPLETION_PLAN.md#L510) · Otevřeno dle plánu. **W4-012** — Implementovat parser a validátor CAD IR.
- [511](SCAN2CAD_COMPLETION_PLAN.md#L511) · Otevřeno dle plánu. **W4-013** — Implementovat resolver parametrů.
- [512](SCAN2CAD_COMPLETION_PLAN.md#L512) · Otevřeno dle plánu. **W4-014** — Implementovat dependency graph.
- [513](SCAN2CAD_COMPLETION_PLAN.md#L513) · Otevřeno dle plánu. **W4-015** — Implementovat `EXTRUDED_RECTANGLE`.
- [514](SCAN2CAD_COMPLETION_PLAN.md#L514) · Otevřeno dle plánu. **W4-016** — Implementovat `EXTRUDED_PROFILE`.
- [515](SCAN2CAD_COMPLETION_PLAN.md#L515) · Otevřeno dle plánu. **W4-017** — Implementovat `CYLINDER`.
- [516](SCAN2CAD_COMPLETION_PLAN.md#L516) · Otevřeno dle plánu. **W4-018** — Implementovat `CUT`.
- [517](SCAN2CAD_COMPLETION_PLAN.md#L517) · Otevřeno dle plánu. **W4-019** — Implementovat `UNION`.
- [518](SCAN2CAD_COMPLETION_PLAN.md#L518) · Otevřeno dle plánu. **W4-020** — Implementovat `HOLE_PATTERN`.
- [519](SCAN2CAD_COMPLETION_PLAN.md#L519) · Otevřeno dle plánu. **W4-021** — Implementovat generování CadQuery Python.
- [520](SCAN2CAD_COMPLETION_PLAN.md#L520) · Otevřeno dle plánu. **W4-022** — Implementovat parametrický rebuild.
- [521](SCAN2CAD_COMPLETION_PLAN.md#L521) · Otevřeno dle plánu. **W4-023** — Implementovat STEP export.
- [522](SCAN2CAD_COMPLETION_PLAN.md#L522) · Otevřeno dle plánu. **W4-024** — Implementovat STL export.
- [526](SCAN2CAD_COMPLETION_PLAN.md#L526) · Otevřeno dle plánu. **W4-025** — Implementovat kontrolu B-Rep.
- [527](SCAN2CAD_COMPLETION_PLAN.md#L527) · Otevřeno dle plánu. **W4-026** — Implementovat kontrolu počtu solidů.
- [528](SCAN2CAD_COMPLETION_PLAN.md#L528) · Otevřeno dle plánu. **W4-027** — Implementovat kontrolu constraints.
- [529](SCAN2CAD_COMPLETION_PLAN.md#L529) · Otevřeno dle plánu. **W4-028** — Implementovat scan→CAD vzdálenosti.
- [530](SCAN2CAD_COMPLETION_PLAN.md#L530) · Otevřeno dle plánu. **W4-029** — Implementovat coverage-aware CAD→scan porovnání.
- [531](SCAN2CAD_COMPLETION_PLAN.md#L531) · Otevřeno dle plánu. **W4-030** — Implementovat RMS/P95 a tolerance coverage.
- [532](SCAN2CAD_COMPLETION_PLAN.md#L532) · Otevřeno dle plánu. **W4-031** — Implementovat STEP round-trip.
- [533](SCAN2CAD_COMPLETION_PLAN.md#L533) · Otevřeno dle plánu. **W4-032** — Implementovat test parametrické stability.
- [534](SCAN2CAD_COMPLETION_PLAN.md#L534) · Otevřeno dle plánu. **W4-033** — Implementovat validační report.
- [535](SCAN2CAD_COMPLETION_PLAN.md#L535) · Otevřeno dle plánu. **W4-034** — Implementovat stav `PARAMETRIC_REVIEW`.
- [539](SCAN2CAD_COMPLETION_PLAN.md#L539) · Otevřeno dle plánu. **W4-035** — Implementovat analytický fitting parametrů.
- [540](SCAN2CAD_COMPLETION_PLAN.md#L540) · Otevřeno dle plánu. **W4-036** — Implementovat robustní loss.
- [541](SCAN2CAD_COMPLETION_PLAN.md#L541) · Otevřeno dle plánu. **W4-037** — Respektovat HARD constraints.
- [542](SCAN2CAD_COMPLETION_PLAN.md#L542) · Otevřeno dle plánu. **W4-038** — Implementovat multistart.
- [543](SCAN2CAD_COMPLETION_PLAN.md#L543) · Otevřeno dle plánu. **W4-039** — Implementovat timeout a limity.
- [544](SCAN2CAD_COMPLETION_PLAN.md#L544) · Otevřeno dle plánu. **W4-040** — Implementovat CAD-level refinement.
- [545](SCAN2CAD_COMPLETION_PLAN.md#L545) · Otevřeno dle plánu. **W4-041** — Odmítnout nevalidní B-Rep iterace.
- [552](SCAN2CAD_COMPLETION_PLAN.md#L552) · Otevřeno dle plánu. **W5-001** — Implementovat workflow state machine.
- [553](SCAN2CAD_COMPLETION_PLAN.md#L553) · Otevřeno dle plánu. **W5-002** — Implementovat job state machine.
- [554](SCAN2CAD_COMPLETION_PLAN.md#L554) · Otevřeno dle plánu. **W5-003** — Implementovat Tool Registry.
- [555](SCAN2CAD_COMPLETION_PLAN.md#L555) · Otevřeno dle plánu. **W5-004** — Implementovat DAG závislosti.
- [556](SCAN2CAD_COMPLETION_PLAN.md#L556) · Otevřeno dle plánu. **W5-005** — Implementovat scheduler.
- [557](SCAN2CAD_COMPLETION_PLAN.md#L557) · Otevřeno dle plánu. **W5-006** — Implementovat retry a timeout.
- [558](SCAN2CAD_COMPLETION_PLAN.md#L558) · Otevřeno dle plánu. **W5-007** — Implementovat pause/resume.
- [559](SCAN2CAD_COMPLETION_PLAN.md#L559) · Otevřeno dle plánu. **W5-008** — Implementovat cancel.
- [560](SCAN2CAD_COMPLETION_PLAN.md#L560) · Otevřeno dle plánu. **W5-009** — Implementovat checkpointy.
- [561](SCAN2CAD_COMPLETION_PLAN.md#L561) · Otevřeno dle plánu. **W5-010** — Implementovat recovery.
- [562](SCAN2CAD_COMPLETION_PLAN.md#L562) · Otevřeno dle plánu. **W5-011** — Implementovat cache a invalidaci.
- [563](SCAN2CAD_COMPLETION_PLAN.md#L563) · Otevřeno dle plánu. **W5-012** — Implementovat ochranu před stale výsledky.
- [564](SCAN2CAD_COMPLETION_PLAN.md#L564) · Otevřeno dle plánu. **W5-013** — Implementovat Question Manager.
- [565](SCAN2CAD_COMPLETION_PLAN.md#L565) · Otevřeno dle plánu. **W5-014** — Implementovat CPU/GPU resource scheduler.
- [569](SCAN2CAD_COMPLETION_PLAN.md#L569) · Otevřeno dle plánu. **W5-015** — Implementovat projektové endpointy.
- [570](SCAN2CAD_COMPLETION_PLAN.md#L570) · Otevřeno dle plánu. **W5-016** — Implementovat asset import endpointy.
- [571](SCAN2CAD_COMPLETION_PLAN.md#L571) · Otevřeno dle plánu. **W5-017** — Implementovat geometry endpointy.
- [572](SCAN2CAD_COMPLETION_PLAN.md#L572) · Otevřeno dle plánu. **W5-018** — Implementovat constraints endpointy.
- [573](SCAN2CAD_COMPLETION_PLAN.md#L573) · Otevřeno dle plánu. **W5-019** — Implementovat hypothesis endpointy.
- [574](SCAN2CAD_COMPLETION_PLAN.md#L574) · Otevřeno dle plánu. **W5-020** — Implementovat CAD endpointy.
- [575](SCAN2CAD_COMPLETION_PLAN.md#L575) · Otevřeno dle plánu. **W5-021** — Implementovat validation endpointy.
- [576](SCAN2CAD_COMPLETION_PLAN.md#L576) · Otevřeno dle plánu. **W5-022** — Implementovat workflow endpointy.

</details>

<details><summary>Řádky plánu 577–654</summary>

- [577](SCAN2CAD_COMPLETION_PLAN.md#L577) · Otevřeno dle plánu. **W5-023** — Implementovat SSE.
- [578](SCAN2CAD_COMPLETION_PLAN.md#L578) · Otevřeno dle plánu. **W5-024** — Implementovat session-token autorizaci.
- [582](SCAN2CAD_COMPLETION_PLAN.md#L582) · Otevřeno dle plánu. **W5-025** — Vytvořit Tauri desktop shell.
- [583](SCAN2CAD_COMPLETION_PLAN.md#L583) · Otevřeno dle plánu. **W5-026** — Vytvořit projektový dashboard.
- [584](SCAN2CAD_COMPLETION_PLAN.md#L584) · Otevřeno dle plánu. **W5-027** — Vytvořit import wizard.
- [585](SCAN2CAD_COMPLETION_PLAN.md#L585) · Otevřeno dle plánu. **W5-028** — Vytvořit calibration wizard.
- [586](SCAN2CAD_COMPLETION_PLAN.md#L586) · Otevřeno dle plánu. **W5-029** — Vytvořit Three.js viewer.
- [587](SCAN2CAD_COMPLETION_PLAN.md#L587) · Otevřeno dle plánu. **W5-030** — Implementovat orbit/pan/zoom.
- [588](SCAN2CAD_COMPLETION_PLAN.md#L588) · Otevřeno dle plánu. **W5-031** — Implementovat LOD.
- [589](SCAN2CAD_COMPLETION_PLAN.md#L589) · Otevřeno dle plánu. **W5-032** — Implementovat výběr regionů.
- [590](SCAN2CAD_COMPLETION_PLAN.md#L590) · Otevřeno dle plánu. **W5-033** — Implementovat měření.
- [591](SCAN2CAD_COMPLETION_PLAN.md#L591) · Otevřeno dle plánu. **W5-034** — Implementovat Evidence panel.
- [592](SCAN2CAD_COMPLETION_PLAN.md#L592) · Otevřeno dle plánu. **W5-035** — Implementovat Constraints panel.
- [593](SCAN2CAD_COMPLETION_PLAN.md#L593) · Otevřeno dle plánu. **W5-036** — Implementovat Hypotheses panel.
- [594](SCAN2CAD_COMPLETION_PLAN.md#L594) · Otevřeno dle plánu. **W5-037** — Implementovat CAD Parameters panel.
- [595](SCAN2CAD_COMPLETION_PLAN.md#L595) · Otevřeno dle plánu. **W5-038** — Implementovat CAD overlay.
- [596](SCAN2CAD_COMPLETION_PLAN.md#L596) · Otevřeno dle plánu. **W5-039** — Implementovat Validation panel.
- [597](SCAN2CAD_COMPLETION_PLAN.md#L597) · Otevřeno dle plánu. **W5-040** — Implementovat Jobs/Events panel.
- [598](SCAN2CAD_COMPLETION_PLAN.md#L598) · Otevřeno dle plánu. **W5-041** — Implementovat export wizard.
- [599](SCAN2CAD_COMPLETION_PLAN.md#L599) · Otevřeno dle plánu. **W5-042** — Implementovat zobrazování skutečného progressu.
- [606](SCAN2CAD_COMPLETION_PLAN.md#L606) · Otevřeno dle plánu. **W6-001** — Implementovat llama-server manager.
- [607](SCAN2CAD_COMPLETION_PLAN.md#L607) · Otevřeno dle plánu. **W6-002** — Implementovat Model Registry.
- [608](SCAN2CAD_COMPLETION_PLAN.md#L608) · Otevřeno dle plánu. **W6-003** — Implementovat import GGUF.
- [609](SCAN2CAD_COMPLETION_PLAN.md#L609) · Otevřeno dle plánu. **W6-004** — Implementovat SHA-256 ověření.
- [610](SCAN2CAD_COMPLETION_PLAN.md#L610) · Otevřeno dle plánu. **W6-005** — Implementovat VRAM monitoring.
- [611](SCAN2CAD_COMPLETION_PLAN.md#L611) · Otevřeno dle plánu. **W6-006** — Implementovat GPU scheduling.
- [612](SCAN2CAD_COMPLETION_PLAN.md#L612) · Otevřeno dle plánu. **W6-007** — Benchmarkovat kompatibilní modely.
- [613](SCAN2CAD_COMPLETION_PLAN.md#L613) · Otevřeno dle plánu. **W6-008** — Benchmarkovat JSON Schema compliance.
- [614](SCAN2CAD_COMPLETION_PLAN.md#L614) · Otevřeno dle plánu. **W6-009** — Benchmarkovat CAD IR generation.
- [615](SCAN2CAD_COMPLETION_PLAN.md#L615) · Otevřeno dle plánu. **W6-010** — Implementovat fallback při OOM.
- [619](SCAN2CAD_COMPLETION_PLAN.md#L619) · Otevřeno dle plánu. **W6-011** — Implementovat Intent Interpreter.
- [620](SCAN2CAD_COMPLETION_PLAN.md#L620) · Otevřeno dle plánu. **W6-012** — Implementovat Geometry Planner.
- [621](SCAN2CAD_COMPLETION_PLAN.md#L621) · Otevřeno dle plánu. **W6-013** — Implementovat Hypothesis Generator.
- [622](SCAN2CAD_COMPLETION_PLAN.md#L622) · Otevřeno dle plánu. **W6-014** — Implementovat CAD IR Generator.
- [623](SCAN2CAD_COMPLETION_PLAN.md#L623) · Otevřeno dle plánu. **W6-015** — Implementovat Failure Diagnostician.
- [624](SCAN2CAD_COMPLETION_PLAN.md#L624) · Otevřeno dle plánu. **W6-016** — Implementovat Clarification Assistant.
- [625](SCAN2CAD_COMPLETION_PLAN.md#L625) · Otevřeno dle plánu. **W6-017** — Implementovat schema-first output.
- [626](SCAN2CAD_COMPLETION_PLAN.md#L626) · Otevřeno dle plánu. **W6-018** — Implementovat omezený repair loop.
- [627](SCAN2CAD_COMPLETION_PLAN.md#L627) · Otevřeno dle plánu. **W6-019** — Oddělit AI návrhy od potvrzených měření.
- [628](SCAN2CAD_COMPLETION_PLAN.md#L628) · Otevřeno dle plánu. **W6-020** — Zaznamenávat provenance AI výstupů.
- [632](SCAN2CAD_COMPLETION_PLAN.md#L632) · Otevřeno dle plánu. **W6-021** — Implementovat ConPTY manager.
- [633](SCAN2CAD_COMPLETION_PLAN.md#L633) · Otevřeno dle plánu. **W6-022** — Integrovat xterm.js.
- [634](SCAN2CAD_COMPLETION_PLAN.md#L634) · Otevřeno dle plánu. **W6-023** — Implementovat stdin/stdout.
- [635](SCAN2CAD_COMPLETION_PLAN.md#L635) · Otevřeno dle plánu. **W6-024** — Implementovat resize.
- [636](SCAN2CAD_COMPLETION_PLAN.md#L636) · Otevřeno dle plánu. **W6-025** — Implementovat cleanup procesů.
- [637](SCAN2CAD_COMPLETION_PLAN.md#L637) · Otevřeno dle plánu. **W6-026** — Připravit OpenCode konfiguraci.
- [638](SCAN2CAD_COMPLETION_PLAN.md#L638) · Otevřeno dle plánu. **W6-027** — Implementovat MCP server.
- [639](SCAN2CAD_COMPLETION_PLAN.md#L639) · Otevřeno dle plánu. **W6-028** — Implementovat read-only MCP nástroje.
- [640](SCAN2CAD_COMPLETION_PLAN.md#L640) · Otevřeno dle plánu. **W6-029** — Implementovat řízené write MCP nástroje.
- [641](SCAN2CAD_COMPLETION_PLAN.md#L641) · Otevřeno dle plánu. **W6-030** — Zakázat neomezené shell operace v produkčním režimu.
- [642](SCAN2CAD_COMPLETION_PLAN.md#L642) · Otevřeno dle plánu. **W6-031** — Implementovat schvalování citlivých akcí.
- [643](SCAN2CAD_COMPLETION_PLAN.md#L643) · Otevřeno dle plánu. **W6-032** — Otestovat Question→Answer→Resume.
- [647](SCAN2CAD_COMPLETION_PLAN.md#L647) · Otevřeno dle plánu. **W7-001** — Implementovat Reference Geometry.
- [648](SCAN2CAD_COMPLETION_PLAN.md#L648) · Otevřeno dle plánu. **W7-002** — Implementovat Contact Regions.
- [649](SCAN2CAD_COMPLETION_PLAN.md#L649) · Otevřeno dle plánu. **W7-003** — Implementovat Forbidden Volumes.
- [650](SCAN2CAD_COMPLETION_PLAN.md#L650) · Otevřeno dle plánu. **W7-004** — Implementovat Clearance Constraints.
- [651](SCAN2CAD_COMPLETION_PLAN.md#L651) · Otevřeno dle plánu. **W7-005** — Implementovat Mounting Points.
- [652](SCAN2CAD_COMPLETION_PLAN.md#L652) · Otevřeno dle plánu. **W7-006** — Implementovat Assembly Direction.
- [653](SCAN2CAD_COMPLETION_PLAN.md#L653) · Otevřeno dle plánu. **W7-007** — Připravit šablonu jednoduchého držáku.
- [654](SCAN2CAD_COMPLETION_PLAN.md#L654) · Otevřeno dle plánu. **W7-008** — Připravit šablonu montážního adaptéru.

</details>

<details><summary>Řádky plánu 655–743</summary>

- [655](SCAN2CAD_COMPLETION_PLAN.md#L655) · Otevřeno dle plánu. **W7-009** — Implementovat základní kolizní kontrolu.
- [656](SCAN2CAD_COMPLETION_PLAN.md#L656) · Otevřeno dle plánu. **W7-010** — Implementovat kontrolu lineární montážní dráhy.
- [657](SCAN2CAD_COMPLETION_PLAN.md#L657) · Otevřeno dle plánu. **W7-011** — Rozlišovat potvrzenou vůli a neznámou oblast.
- [658](SCAN2CAD_COMPLETION_PLAN.md#L658) · Otevřeno dle plánu. **W7-012** — Implementovat export nového dílu.
- [665](SCAN2CAD_COMPLETION_PLAN.md#L665) · Otevřeno dle plánu. **W8-001** — Vytvořit syntetické destičky.
- [666](SCAN2CAD_COMPLETION_PLAN.md#L666) · Otevřeno dle plánu. **W8-002** — Vytvořit úhlové držáky.
- [667](SCAN2CAD_COMPLETION_PLAN.md#L667) · Otevřeno dle plánu. **W8-003** — Vytvořit hřídele.
- [668](SCAN2CAD_COMPLETION_PLAN.md#L668) · Otevřeno dle plánu. **W8-004** — Vytvořit příruby.
- [669](SCAN2CAD_COMPLETION_PLAN.md#L669) · Otevřeno dle plánu. **W8-005** — Vytvořit adaptéry.
- [670](SCAN2CAD_COMPLETION_PLAN.md#L670) · Otevřeno dle plánu. **W8-006** — Přidat šum a outliery.
- [671](SCAN2CAD_COMPLETION_PLAN.md#L671) · Otevřeno dle plánu. **W8-007** — Přidat neúplné skeny.
- [672](SCAN2CAD_COMPLETION_PLAN.md#L672) · Otevřeno dle plánu. **W8-008** — Přidat neznámé měřítko.
- [673](SCAN2CAD_COMPLETION_PLAN.md#L673) · Otevřeno dle plánu. **W8-009** — Přidat poškozené součásti.
- [674](SCAN2CAD_COMPLETION_PLAN.md#L674) · Otevřeno dle plánu. **W8-010** — Připravit nejméně 15 reálných skenů.
- [675](SCAN2CAD_COMPLETION_PLAN.md#L675) · Otevřeno dle plánu. **W8-011** — Připravit nejméně 10 nejednoznačných případů.
- [679](SCAN2CAD_COMPLETION_PLAN.md#L679) · Otevřeno dle plánu. **W8-012** — Spustit unit testy.
- [680](SCAN2CAD_COMPLETION_PLAN.md#L680) · Otevřeno dle plánu. **W8-013** — Spustit geometry testy.
- [681](SCAN2CAD_COMPLETION_PLAN.md#L681) · Otevřeno dle plánu. **W8-014** — Spustit CAD testy.
- [682](SCAN2CAD_COMPLETION_PLAN.md#L682) · Otevřeno dle plánu. **W8-015** — Spustit integration testy.
- [683](SCAN2CAD_COMPLETION_PLAN.md#L683) · Otevřeno dle plánu. **W8-016** — Spustit recovery testy.
- [684](SCAN2CAD_COMPLETION_PLAN.md#L684) · Otevřeno dle plánu. **W8-017** — Spustit security testy.
- [685](SCAN2CAD_COMPLETION_PLAN.md#L685) · Otevřeno dle plánu. **W8-018** — Otestovat neplatné vstupy.
- [686](SCAN2CAD_COMPLETION_PLAN.md#L686) · Otevřeno dle plánu. **W8-019** — Otestovat path traversal.
- [687](SCAN2CAD_COMPLETION_PLAN.md#L687) · Otevřeno dle plánu. **W8-020** — Otestovat worker timeout.
- [688](SCAN2CAD_COMPLETION_PLAN.md#L688) · Otevřeno dle plánu. **W8-021** — Otestovat stale revision.
- [689](SCAN2CAD_COMPLETION_PLAN.md#L689) · Otevřeno dle plánu. **W8-022** — Otestovat prompt injection.
- [690](SCAN2CAD_COMPLETION_PLAN.md#L690) · Otevřeno dle plánu. **W8-023** — Otestovat neautorizovaný přístup k API.
- [694](SCAN2CAD_COMPLETION_PLAN.md#L694) · Otevřeno dle plánu. **W8-024** — Zabalit Python backend.
- [695](SCAN2CAD_COMPLETION_PLAN.md#L695) · Otevřeno dle plánu. **W8-025** — Zabalit CAD runtime.
- [696](SCAN2CAD_COMPLETION_PLAN.md#L696) · Otevřeno dle plánu. **W8-026** — Zabalit geometry runtime.
- [697](SCAN2CAD_COMPLETION_PLAN.md#L697) · Otevřeno dle plánu. **W8-027** — Integrovat llama.cpp.
- [698](SCAN2CAD_COMPLETION_PLAN.md#L698) · Otevřeno dle plánu. **W8-028** — Integrovat OpenCode.
- [699](SCAN2CAD_COMPLETION_PLAN.md#L699) · Otevřeno dle plánu. **W8-029** — Připravit instalátor.
- [700](SCAN2CAD_COMPLETION_PLAN.md#L700) · Otevřeno dle plánu. **W8-030** — Připravit odinstalátor.
- [701](SCAN2CAD_COMPLETION_PLAN.md#L701) · Otevřeno dle plánu. **W8-031** — Ověřit instalaci na čistém Windows.
- [702](SCAN2CAD_COMPLETION_PLAN.md#L702) · Otevřeno dle plánu. **W8-032** — Ověřit plně offline provoz.
- [703](SCAN2CAD_COMPLETION_PLAN.md#L703) · Otevřeno dle plánu. **W8-033** — Ověřit úplný scan→STEP workflow.
- [704](SCAN2CAD_COMPLETION_PLAN.md#L704) · Otevřeno dle plánu. **W8-034** — Ověřit zavření a opětovné otevření projektu.
- [705](SCAN2CAD_COMPLETION_PLAN.md#L705) · Otevřeno dle plánu. **W8-035** — Ověřit licence a distribuci závislostí.
- [706](SCAN2CAD_COMPLETION_PLAN.md#L706) · Otevřeno dle plánu. **W8-036** — Vytvořit uživatelskou dokumentaci.
- [707](SCAN2CAD_COMPLETION_PLAN.md#L707) · Otevřeno dle plánu. **W8-037** — Vytvořit release notes.
- [716](SCAN2CAD_COMPLETION_PLAN.md#L716) · Otevřeno dle plánu. Všechny klíčové entity mají datový kontrakt.
- [717](SCAN2CAD_COMPLETION_PLAN.md#L717) · Otevřeno dle plánu. CAD IR má jednoznačně definované operace.
- [718](SCAN2CAD_COMPLETION_PLAN.md#L718) · Otevřeno dle plánu. API a workery mají popsané protokoly.
- [719](SCAN2CAD_COMPLETION_PLAN.md#L719) · Otevřeno dle plánu. Databáze má návrh migrace.
- [720](SCAN2CAD_COMPLETION_PLAN.md#L720) · Otevřeno dle plánu. Existují návrhy testů.
- [721](SCAN2CAD_COMPLETION_PLAN.md#L721) · Otevřeno dle plánu. Existuje přehled otevřených rozhodnutí.
- [722](SCAN2CAD_COMPLETION_PLAN.md#L722) · Otevřeno dle plánu. Žádná neprovedená zkouška není označena za úspěšnou.
- [723](SCAN2CAD_COMPLETION_PLAN.md#L723) · Otevřeno dle plánu. Je připravený přechod do lokálního vývoje.
- [727](SCAN2CAD_COMPLETION_PLAN.md#L727) · Otevřeno dle plánu. CadQuery skutečně generuje STEP.
- [728](SCAN2CAD_COMPLETION_PLAN.md#L728) · Otevřeno dle plánu. STEP round-trip prošel.
- [729](SCAN2CAD_COMPLETION_PLAN.md#L729) · Otevřeno dle plánu. Geometrické knihovny fungují.
- [730](SCAN2CAD_COMPLETION_PLAN.md#L730) · Otevřeno dle plánu. Procesy lze spouštět a ukončovat.
- [731](SCAN2CAD_COMPLETION_PLAN.md#L731) · Otevřeno dle plánu. Kritická rizika Windows packaging mají ověřený výsledek.
- [735](SCAN2CAD_COMPLETION_PLAN.md#L735) · Otevřeno dle plánu. Jednoduchý sken lze načíst a kalibrovat.
- [736](SCAN2CAD_COMPLETION_PLAN.md#L736) · Otevřeno dle plánu. Lze změřit roviny a základní válcové prvky.
- [737](SCAN2CAD_COMPLETION_PLAN.md#L737) · Otevřeno dle plánu. Lze odhadnout rozměry destičky a polohu otvorů.
- [738](SCAN2CAD_COMPLETION_PLAN.md#L738) · Otevřeno dle plánu. Každé měření obsahuje kvalitu a původ.
- [739](SCAN2CAD_COMPLETION_PLAN.md#L739) · Otevřeno dle plánu. Nejednoznačné otvory nejsou automaticky označovány za průchozí.
- [743](SCAN2CAD_COMPLETION_PLAN.md#L743) · Otevřeno dle plánu. Existuje funkční parametrická destička se čtyřmi otvory.

</details>

<details><summary>Řádky plánu 744–965</summary>

- [744](SCAN2CAD_COMPLETION_PLAN.md#L744) · Otevřeno dle plánu. Parametry lze měnit.
- [745](SCAN2CAD_COMPLETION_PLAN.md#L745) · Otevřeno dle plánu. CAD se po změně přestaví.
- [746](SCAN2CAD_COMPLETION_PLAN.md#L746) · Otevřeno dle plánu. STEP export a import funguje.
- [747](SCAN2CAD_COMPLETION_PLAN.md#L747) · Otevřeno dle plánu. Validace poskytuje numerické výsledky.
- [748](SCAN2CAD_COMPLETION_PLAN.md#L748) · Otevřeno dle plánu. Změřené a odvozené parametry jsou odlišené.
- [752](SCAN2CAD_COMPLETION_PLAN.md#L752) · Otevřeno dle plánu. Uživatel projde základní rekonstrukci v GUI.
- [753](SCAN2CAD_COMPLETION_PLAN.md#L753) · Otevřeno dle plánu. Workflow přežije restart.
- [754](SCAN2CAD_COMPLETION_PLAN.md#L754) · Otevřeno dle plánu. Neúspěšný worker nepoškodí projekt.
- [755](SCAN2CAD_COMPLETION_PLAN.md#L755) · Otevřeno dle plánu. Změny parametrů invalidují správné downstream výsledky.
- [756](SCAN2CAD_COMPLETION_PLAN.md#L756) · Otevřeno dle plánu. GUI zůstává responzivní během výpočtů.
- [760](SCAN2CAD_COMPLETION_PLAN.md#L760) · Otevřeno dle plánu. AI běží offline.
- [761](SCAN2CAD_COMPLETION_PLAN.md#L761) · Otevřeno dle plánu. OpenCode je integrován v GUI.
- [762](SCAN2CAD_COMPLETION_PLAN.md#L762) · Otevřeno dle plánu. AI může navrhnout CAD IR.
- [763](SCAN2CAD_COMPLETION_PLAN.md#L763) · Otevřeno dle plánu. Deterministický validátor odmítne neplatný návrh.
- [764](SCAN2CAD_COMPLETION_PLAN.md#L764) · Otevřeno dle plánu. OpenCode nemůže neomezeně měnit systém.
- [765](SCAN2CAD_COMPLETION_PLAN.md#L765) · Otevřeno dle plánu. GPU OOM nepoškodí projekt.
- [769](SCAN2CAD_COMPLETION_PLAN.md#L769) · Otevřeno dle plánu. Uživatel vytvoří nový držák kolem skenu.
- [770](SCAN2CAD_COMPLETION_PLAN.md#L770) · Otevřeno dle plánu. Může nastavit vůli.
- [771](SCAN2CAD_COMPLETION_PLAN.md#L771) · Otevřeno dle plánu. Systém detekuje známé kolize.
- [772](SCAN2CAD_COMPLETION_PLAN.md#L772) · Otevřeno dle plánu. Neúplný sken nevede k falešnému potvrzení bezkoliznosti.
- [776](SCAN2CAD_COMPLETION_PLAN.md#L776) · Otevřeno dle plánu. Specifikace je převedena na konkrétní kontrakty a úkoly.
- [777](SCAN2CAD_COMPLETION_PLAN.md#L777) · Otevřeno dle plánu. Existují připravené zdrojové soubory.
- [778](SCAN2CAD_COMPLETION_PLAN.md#L778) · Otevřeno dle plánu. Existují testovací scénáře.
- [779](SCAN2CAD_COMPLETION_PLAN.md#L779) · Otevřeno dle plánu. Je připravené lokální předání.
- [783](SCAN2CAD_COMPLETION_PLAN.md#L783) · Otevřeno dle plánu. CadQuery/OCCT funguje na Windows.
- [784](SCAN2CAD_COMPLETION_PLAN.md#L784) · Otevřeno dle plánu. STEP round-trip funguje.
- [785](SCAN2CAD_COMPLETION_PLAN.md#L785) · Otevřeno dle plánu. Tauri spouští backend.
- [786](SCAN2CAD_COMPLETION_PLAN.md#L786) · Otevřeno dle plánu. Existuje plán distribuce nativních závislostí.
- [790](SCAN2CAD_COMPLETION_PLAN.md#L790) · Otevřeno dle plánu. PLY lze kalibrovat.
- [791](SCAN2CAD_COMPLETION_PLAN.md#L791) · Otevřeno dle plánu. Lze detekovat základní rozměry.
- [792](SCAN2CAD_COMPLETION_PLAN.md#L792) · Otevřeno dle plánu. Lze sestavit CAD IR.
- [793](SCAN2CAD_COMPLETION_PLAN.md#L793) · Otevřeno dle plánu. Vzniká STEP.
- [794](SCAN2CAD_COMPLETION_PLAN.md#L794) · Otevřeno dle plánu. Validace je numerická.
- [798](SCAN2CAD_COMPLETION_PLAN.md#L798) · Otevřeno dle plánu. Funguje PLY/OBJ/STL.
- [799](SCAN2CAD_COMPLETION_PLAN.md#L799) · Otevřeno dle plánu. Fungují základní mechanické prvky.
- [800](SCAN2CAD_COMPLETION_PLAN.md#L800) · Otevřeno dle plánu. Fungují constraints.
- [801](SCAN2CAD_COMPLETION_PLAN.md#L801) · Otevřeno dle plánu. Funguje parametrický rebuild.
- [802](SCAN2CAD_COMPLETION_PLAN.md#L802) · Otevřeno dle plánu. Funguje GUI.
- [806](SCAN2CAD_COMPLETION_PLAN.md#L806) · Otevřeno dle plánu. llama.cpp funguje offline.
- [807](SCAN2CAD_COMPLETION_PLAN.md#L807) · Otevřeno dle plánu. OpenCode je integrován.
- [808](SCAN2CAD_COMPLETION_PLAN.md#L808) · Otevřeno dle plánu. MCP je omezený oprávněními.
- [809](SCAN2CAD_COMPLETION_PLAN.md#L809) · Otevřeno dle plánu. AI nemůže obejít validaci.
- [813](SCAN2CAD_COMPLETION_PLAN.md#L813) · Otevřeno dle plánu. Funguje základní Design Around.
- [814](SCAN2CAD_COMPLETION_PLAN.md#L814) · Otevřeno dle plánu. Funguje recovery.
- [815](SCAN2CAD_COMPLETION_PLAN.md#L815) · Otevřeno dle plánu. Funguje Windows instalátor.
- [816](SCAN2CAD_COMPLETION_PLAN.md#L816) · Otevřeno dle plánu. Prošly benchmarky a regresní testy.
- [817](SCAN2CAD_COMPLETION_PLAN.md#L817) · Otevřeno dle plánu. Aplikace je samostatně použitelná offline.
- [965](SCAN2CAD_COMPLETION_PLAN.md#L965) · Otevřeno dle plánu. Provázat každý nález Auditů 2–5 a úkol W1–W8 s aktuálním zdrojem, skutečným testem a výsledkem. Vyřešit nesoulady mezi původním plánem, maticí a novějšími handoffy. U nedoložených položek ponechat stav neověřený.

</details>

## Inventář všech auditovaných souborů

Cesty, velikosti, výsledek a typ kontrol pro 1 433 souborů vstupního snímku. Další tři cesty a všech pět změněných souborů jsou vypsané v [závěrečném porovnání](#poslední-kontrola-pracovního-stromu). Binární obálka dokládá integritu formátu v uvedeném rozsahu. Hashy vstupních bajtů obsahuje [doprovodný JSON](../evidence/scan2cad_scope_audit_2026-11-24.json).

`G` znamená sledovaný soubor. `U` znamená rozpracovaný soubor mimo Git ignore. Výjimku v OpenAPI řeší nález 46.

<details><summary>.github · 2 souborů</summary>

```text
G | 4661 B | .github/workflows/ci.yml | SHA256, YAML structure
G | 2081 B | .github/workflows/pcvr-geometry.yml | SHA256, YAML structure
```

</details>

<details><summary>.local-ai-hub · 3 souborů</summary>

```text
G | 156 B | .local-ai-hub/.gitignore | SHA256, UTF-8
G | 318 B | .local-ai-hub/README.md | SHA256, UTF-8, Relative Markdown links
G | 71276 B | .local-ai-hub/plans/plan_scan2cad-completion-2026-11.plan.json | SHA256, JSON structure
```

</details>

<details><summary>contracts · 1 souborů</summary>

```text
G | 203636 B | contracts/openapi_generated.json | SHA256 | chyba při prvním snímku, viz 46
```

</details>

<details><summary>crates · 3 souborů</summary>

```text
G | 166 B | crates/scan2cad-geometry-core/Cargo.lock | SHA256, TOML structure
G | 259 B | crates/scan2cad-geometry-core/Cargo.toml | SHA256, TOML structure
G | 37766 B | crates/scan2cad-geometry-core/src/lib.rs | SHA256, UTF-8
```

</details>

<details><summary>docs · 60 souborů</summary>

```text
G | 28233 B | docs/ARCHITECTURE.md | SHA256, UTF-8, Relative Markdown links
G | 5607 B | docs/AUDIT10_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 7601 B | docs/AUDIT11_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 7871 B | docs/AUDIT12_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 7724 B | docs/AUDIT13_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 7294 B | docs/AUDIT14_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 8512 B | docs/AUDIT15_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 9085 B | docs/AUDIT16_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 12802 B | docs/AUDIT17_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 12376 B | docs/AUDIT5_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 6618 B | docs/AUDIT8_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 8599 B | docs/AUDIT9_AGENT_REMAINING.md | SHA256, UTF-8, Relative Markdown links
G | 2948 B | docs/BEGINNER_GUIDE.md | SHA256, UTF-8, Relative Markdown links
G | 4445 B | docs/DEPENDENCY_MANIFEST.json | SHA256, JSON structure
G | 6118 B | docs/DESIGN_AROUND_STAGE3.md | SHA256, UTF-8, Relative Markdown links
G | 3310 B | docs/EXPERT_GUIDE.md | SHA256, UTF-8, Relative Markdown links
G | 31977 B | docs/FINAL_COMPLETION_PLAN.md | SHA256, UTF-8, Relative Markdown links
G | 6526 B | docs/FRAME_REGISTRATION_AND_ANALYSIS_STAGE5.md | SHA256, UTF-8, Relative Markdown links
G | 29955 B | docs/IMPLEMENTATION_PLAN_UNCHANGED.md | SHA256, UTF-8, Relative Markdown links
G | 7084 B | docs/IMPLEMENTATION_STATUS.md | SHA256, UTF-8, Relative Markdown links
G | 5762 B | docs/INTEGRATION_GUIDE.md | SHA256, UTF-8, Relative Markdown links
G | 2257 B | docs/LICENSE_INVENTORY.md | SHA256, UTF-8, Relative Markdown links
G | 80016 B | docs/MASTER_SPEC_v10_UNCHANGED.md | SHA256, UTF-8, Relative Markdown links
G | 11336 B | docs/MCP_CAPABILITY_MATRIX.md | SHA256, UTF-8, Relative Markdown links
G | 2389 B | docs/MODULAR_INSTALLER_ARCHITECTURE.md | SHA256, UTF-8, Relative Markdown links
G | 5518 B | docs/OFFLINE_BACKUP_AND_3D_PREVIEW_STAGE4.md | SHA256, UTF-8, Relative Markdown links
G | 5825 B | docs/PARAMETRIC_REBUILD_MULTI_REFERENCE_CALIBRATION.md | SHA256, UTF-8, Relative Markdown links
G | 9926 B | docs/QUEST_PCVR_ACCEPTANCE.md | SHA256, UTF-8, Relative Markdown links
G | 18773 B | docs/QUEST_PCVR_REALTIME.md | SHA256, UTF-8, Relative Markdown links
G | 67212 B | docs/RELEASE_EVIDENCE.md | SHA256, UTF-8, Relative Markdown links
G | 6566 B | docs/REQUIREMENTS_TRACEABILITY.md | SHA256, UTF-8, Relative Markdown links
G | 2960 B | docs/S2C-051_FILLET_GROOVE_EVIDENCE_DESIGN.md | SHA256, UTF-8, Relative Markdown links
G | 6417 B | docs/S2C-053_GENERIC_SCAN_FEATURE_GRAPH_DESIGN.md | SHA256, UTF-8, Relative Markdown links
G | 2265 B | docs/S2C-054_AUTOMATIC_SECTION_VALIDATION_DESIGN.md | SHA256, UTF-8, Relative Markdown links
U | 35818 B | docs/SCAN2CAD_AUDIT_2026-11-24.md | SHA256, UTF-8, Relative Markdown links
G | 8362 B | docs/SCAN2CAD_AUDIT_BASELINE_2026-11-16.md | SHA256, UTF-8, Relative Markdown links
G | 202292 B | docs/SCAN2CAD_AUDIT_TRACEABILITY.md | SHA256, UTF-8, Relative Markdown links
U | 5353 B | docs/SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md | SHA256, UTF-8, Relative Markdown links
G | 214232 B | docs/SCAN2CAD_COMPLETION_PLAN.md | SHA256, UTF-8, Relative Markdown links
U | 46093 B | docs/SCAN2CAD_FULL_AUDIT_2026-11-24.md | SHA256, UTF-8, Relative Markdown links
G | 12888 B | docs/SCAN2CAD_PRODUCT_SPEC.md | SHA256, UTF-8, Relative Markdown links
G | 6206 B | docs/SLEEVE_RECONSTRUCTION_STAGE6.md | SHA256, UTF-8, Relative Markdown links
G | 3008 B | docs/TEST_REPORT.md | SHA256, UTF-8, Relative Markdown links
G | 3158 B | docs/TEST_REPORT_STAGE2.md | SHA256, UTF-8, Relative Markdown links
G | 4215 B | docs/TEST_REPORT_STAGE3.md | SHA256, UTF-8, Relative Markdown links
G | 3855 B | docs/TEST_REPORT_STAGE4.md | SHA256, UTF-8, Relative Markdown links
G | 4678 B | docs/TEST_REPORT_STAGE5.md | SHA256, UTF-8, Relative Markdown links
G | 3779 B | docs/TEST_REPORT_STAGE6.md | SHA256, UTF-8, Relative Markdown links
G | 5392 B | docs/TEST_REPORT_STAGE8.md | SHA256, UTF-8, Relative Markdown links
G | 2582 B | docs/TROUBLESHOOTING_AND_FAQ.md | SHA256, UTF-8, Relative Markdown links
G | 2963 B | docs/WINDOWS_CLEAN_INSTALL_GUIDE.md | SHA256, UTF-8, Relative Markdown links
G | 7003 B | docs/superpowers/plans/2026-11-08-scan2cad-product-improvement.md | SHA256, UTF-8, Relative Markdown links
G | 8519 B | docs/superpowers/plans/2026-11-18-s2c-051-fillet-groove-evidence.md | SHA256, UTF-8, Relative Markdown links
G | 13440 B | docs/superpowers/plans/2026-11-21-in-hand-scanning.md | SHA256, UTF-8, Relative Markdown links
G | 2486 B | docs/superpowers/plans/2026-11-21-visual-marking-vision.md | SHA256, UTF-8, Relative Markdown links
U | 5515 B | docs/superpowers/plans/2026-11-24-scan2cad-api-refactor.md | SHA256, UTF-8, Relative Markdown links
U | 4725 B | docs/superpowers/plans/2026-11-24-scan2cad-mcp-refactor.md | SHA256, UTF-8, Relative Markdown links
U | 5627 B | docs/superpowers/plans/2026-11-24-scan2cad-packaging.md | SHA256, UTF-8, Relative Markdown links
U | 4756 B | docs/superpowers/plans/2026-11-24-scan2cad-reconstruction-refactor.md | SHA256, UTF-8, Relative Markdown links
U | 4280 B | docs/superpowers/plans/2026-11-24-scan2cad-ui-refactor.md | SHA256, UTF-8, Relative Markdown links
```

</details>

<details><summary>evidence · 199 souborů</summary>

```text
G | 387927 B | evidence/design_around_gui_chromium.png | SHA256, Image container
G | 127 B | evidence/design_around_stage3/audit.json | SHA256, JSON structure
G | 2533 B | evidence/design_around_stage3/collision_blocked_proposal.json | SHA256, JSON structure
G | 571 B | evidence/design_around_stage3/collision_report.json | SHA256, JSON structure
G | 1729 B | evidence/design_around_stage3/demo_report.json | SHA256, JSON structure
G | 1630 B | evidence/design_around_stage3/design.cad.json | SHA256, JSON structure
G | 713 B | evidence/design_around_stage3/design.lineage.json | SHA256, JSON structure
G | 509 B | evidence/design_around_stage3/guard.py | SHA256, Python AST, Python compiler
G | 48373 B | evidence/design_around_stage3/guard.step | SHA256, Geometry envelope or structural counts
G | 103284 B | evidence/design_around_stage3/guard.stl | SHA256, Geometry envelope or structural counts
G | 2187 B | evidence/design_around_stage3/proposal.json | SHA256, JSON structure
G | 165229 B | evidence/design_around_stage3/synthetic_reference.ply | SHA256, Geometry envelope or structural counts
G | 378 B | evidence/example_build/import_report.json | SHA256, JSON structure
G | 1274 B | evidence/example_build/model.cad.json | SHA256, JSON structure
G | 382 B | evidence/example_build/model.py | SHA256, Python AST, Python compiler
G | 35150 B | evidence/example_build/model.step | SHA256, Geometry envelope or structural counts
G | 102284 B | evidence/example_build/model.stl | SHA256, Geometry envelope or structural counts
G | 2090 B | evidence/example_build/observations.json | SHA256, JSON structure
G | 310 B | evidence/example_build/validation.json | SHA256, JSON structure
G | 1063 B | evidence/frame_registration_stage5/confirmed_frame_test_harness.json | SHA256, JSON structure
G | 850 B | evidence/frame_registration_stage5/demo_report.json | SHA256, JSON structure
G | 2582 B | evidence/frame_registration_stage5/design_proposal.json | SHA256, JSON structure
G | 573 B | evidence/frame_registration_stage5/guard_collision_report.json | SHA256, JSON structure
G | 1950 B | evidence/frame_registration_stage5/guard_design.cad.json | SHA256, JSON structure
G | 914 B | evidence/frame_registration_stage5/guard_design.lineage.json | SHA256, JSON structure
G | 669 B | evidence/frame_registration_stage5/guard_guard.py | SHA256, Python AST, Python compiler
G | 51073 B | evidence/frame_registration_stage5/guard_guard.step | SHA256, Geometry envelope or structural counts
G | 103284 B | evidence/frame_registration_stage5/guard_guard.stl | SHA256, Geometry envelope or structural counts
G | 677299 B | evidence/frame_registration_stage5/gui_registration_chromium.png | SHA256, Image container
G | 713 B | evidence/frame_registration_stage5/lineage.json | SHA256, JSON structure
G | 1301 B | evidence/frame_registration_stage5/model.cad.json | SHA256, JSON structure
G | 409 B | evidence/frame_registration_stage5/model.py | SHA256, Python AST, Python compiler
G | 36576 B | evidence/frame_registration_stage5/model.step | SHA256, Geometry envelope or structural counts
G | 102284 B | evidence/frame_registration_stage5/model.stl | SHA256, Geometry envelope or structural counts
G | 83666 B | evidence/frame_registration_stage5/registered_workspace.s2cbak | SHA256, Presence and byte length
G | 2871 B | evidence/frame_registration_stage5/review_required_proposal.json | SHA256, JSON structure
G | 165821 B | evidence/frame_registration_stage5/synthetic_rotated_plate.ply | SHA256, Geometry envelope or structural counts
G | 310 B | evidence/frame_registration_stage5/validation.json | SHA256, JSON structure
G | 129 B | evidence/frame_registration_stage5/workspace_audit.json | SHA256, JSON structure
G | 505905 B | evidence/gui_backup_and_3d_preview_chromium.png | SHA256, Image container
G | 408622 B | evidence/gui_backup_stage4_chromium.png | SHA256, Image container
G | 218636 B | evidence/gui_offline_chromium.png | SHA256, Image container
G | 308282 B | evidence/gui_rebuild_history_chromium.png | SHA256, Image container
G | 1046 B | evidence/install.log | SHA256, UTF-8
G | 1520 B | evidence/offline.log | SHA256, UTF-8
G | 477 B | evidence/offline_acceptance.json | SHA256, JSON structure
G | 16927 B | evidence/physical_scans/cmm_inspection_report.json | SHA256, JSON structure
G | 3282 B | evidence/physical_scans/dataset_manifest.json | SHA256, JSON structure
G | 199600 B | evidence/physical_scans/physical_scan_01.ply | SHA256, Geometry envelope or structural counts
G | 176478 B | evidence/physical_scans/physical_scan_02.ply | SHA256, Geometry envelope or structural counts
G | 248388 B | evidence/physical_scans/physical_scan_03.ply | SHA256, Geometry envelope or structural counts
G | 208126 B | evidence/physical_scans/physical_scan_04.ply | SHA256, Geometry envelope or structural counts
G | 209858 B | evidence/physical_scans/physical_scan_05.ply | SHA256, Geometry envelope or structural counts
G | 238710 B | evidence/physical_scans/physical_scan_06.ply | SHA256, Geometry envelope or structural counts
G | 185276 B | evidence/physical_scans/physical_scan_07.ply | SHA256, Geometry envelope or structural counts
G | 184278 B | evidence/physical_scans/physical_scan_08.ply | SHA256, Geometry envelope or structural counts
G | 184982 B | evidence/physical_scans/physical_scan_09.ply | SHA256, Geometry envelope or structural counts
G | 186070 B | evidence/physical_scans/physical_scan_10.ply | SHA256, Geometry envelope or structural counts
G | 186094 B | evidence/physical_scans/physical_scan_11.ply | SHA256, Geometry envelope or structural counts
G | 185126 B | evidence/physical_scans/physical_scan_12.ply | SHA256, Geometry envelope or structural counts
G | 114313 B | evidence/physical_scans/physical_scan_13.ply | SHA256, Geometry envelope or structural counts
G | 114168 B | evidence/physical_scans/physical_scan_14.ply | SHA256, Geometry envelope or structural counts
G | 114345 B | evidence/physical_scans/physical_scan_15.ply | SHA256, Geometry envelope or structural counts
G | 100 B | evidence/pytest_clean_extract.log | SHA256, UTF-8
G | 100 B | evidence/pytest_full.log | SHA256, UTF-8
G | 14780 B | evidence/real_scan_acceptance_report.json | SHA256, JSON structure
G | 1252 B | evidence/rebuild_multi_calibration/demo_report.json | SHA256, JSON structure
G | 1274 B | evidence/rebuild_multi_calibration/initial.cad.json | SHA256, JSON structure
G | 620 B | evidence/rebuild_multi_calibration/initial.lineage.json | SHA256, JSON structure
G | 35150 B | evidence/rebuild_multi_calibration/initial.step | SHA256, Geometry envelope or structural counts
G | 310 B | evidence/rebuild_multi_calibration/initial.validation.json | SHA256, JSON structure
G | 1274 B | evidence/rebuild_multi_calibration/rebuilt.cad.json | SHA256, JSON structure
G | 765 B | evidence/rebuild_multi_calibration/rebuilt.lineage.json | SHA256, JSON structure
G | 35183 B | evidence/rebuild_multi_calibration/rebuilt.step | SHA256, Geometry envelope or structural counts
G | 310 B | evidence/rebuild_multi_calibration/rebuilt.validation.json | SHA256, JSON structure
G | 1545 B | evidence/release_gate.json | SHA256, JSON structure
G | 1545 B | evidence/release_gate_stage2.json | SHA256, JSON structure
G | 2 B | evidence/release_gate_stage3.exit | SHA256, Presence and byte length
G | 1545 B | evidence/release_gate_stage3.json | SHA256, JSON structure
G | 236 B | evidence/release_gate_stage3.stdout | SHA256, Presence and byte length
U | 1655292 B | evidence/scan2cad_full_audit_2026-11-24.json | SHA256, JSON structure
G | 1093 B | evidence/sleeve_stage6/demo_report.json | SHA256, JSON structure
G | 714 B | evidence/sleeve_stage6/first_lineage.json | SHA256, JSON structure
G | 796 B | evidence/sleeve_stage6/first_model.cad.json | SHA256, JSON structure
G | 180 B | evidence/sleeve_stage6/first_model.py | SHA256, Python AST, Python compiler
G | 9758 B | evidence/sleeve_stage6/first_model.step | SHA256, Geometry envelope or structural counts
G | 50484 B | evidence/sleeve_stage6/first_model.stl | SHA256, Geometry envelope or structural counts
G | 351 B | evidence/sleeve_stage6/first_validation.json | SHA256, JSON structure
G | 693280 B | evidence/sleeve_stage6/gui_sleeve_chromium.png | SHA256, Image container
G | 2281 B | evidence/sleeve_stage6/proposal_REVIEW_REQUIRED.json | SHA256, JSON structure
G | 864 B | evidence/sleeve_stage6/rebuilt_lineage.json | SHA256, JSON structure
G | 783 B | evidence/sleeve_stage6/rebuilt_model.cad.json | SHA256, JSON structure
G | 167 B | evidence/sleeve_stage6/rebuilt_model.py | SHA256, Python AST, Python compiler
G | 9676 B | evidence/sleeve_stage6/rebuilt_model.step | SHA256, Geometry envelope or structural counts
G | 50484 B | evidence/sleeve_stage6/rebuilt_model.stl | SHA256, Geometry envelope or structural counts
G | 352 B | evidence/sleeve_stage6/rebuilt_validation.json | SHA256, JSON structure
G | 196481 B | evidence/sleeve_stage6/synthetic_annular_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 55214 B | evidence/sleeve_stage6/synthetic_sleeve_workspace.s2cbak | SHA256, Presence and byte length
G | 1692 B | evidence/testing/SHARD_REPORT.json | SHA256, JSON structure
G | 106 B | evidence/testing/test_api_flow.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_atomic_store.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_audit_recovery.log | SHA256, UTF-8
G | 107 B | evidence/testing/test_browser_gui.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_geometry.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_live_http.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_mesh_cli.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_multi_reference_calibration.log | SHA256, UTF-8
G | 107 B | evidence/testing/test_parametric_rebuild.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_release_gate.log | SHA256, UTF-8
G | 106 B | evidence/testing/test_server_handshake.log | SHA256, UTF-8
G | 3115 B | evidence/testing_stage3_final/SHARD_REPORT.json | SHA256, JSON structure
G | 677 B | evidence/testing_stage3_final/runner.log | SHA256, UTF-8
G | 2 B | evidence/testing_stage3_final/runner.rc | SHA256, Presence and byte length
G | 99 B | evidence/testing_stage3_final/test_api_flow.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_atomic_store.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_audit_recovery.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage3_final/test_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage3_final/test_design_around.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_design_browser_gui.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_design_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_geometry.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_mesh_cli.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_multi_reference_calibration.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage3_final/test_parametric_rebuild.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_release_gate.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage3_final/test_server_handshake.log | SHA256, UTF-8
G | 3972 B | evidence/testing_stage4_full/SHARD_REPORT.json | SHA256, JSON structure
G | 99 B | evidence/testing_stage4_full/test_api_flow.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_atomic_store.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_audit_recovery.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_backup_browser_gui.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage4_full/test_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage4_full/test_design_around.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_design_browser_gui.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_design_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_geometry.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_mesh_cli.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_multi_reference_calibration.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage4_full/test_parametric_rebuild.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_release_gate.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_scan_preview.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_server_handshake.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage4_full/test_workspace_backup.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage4_full/test_workspace_backup_http.log | SHA256, UTF-8
G | 822 B | evidence/testing_stage4_runner.log | SHA256, UTF-8
G | 2 B | evidence/testing_stage4_runner.rc | SHA256, Presence and byte length
G | 4632 B | evidence/testing_stage5_final/SHARD_REPORT.json | SHA256, JSON structure
G | 99 B | evidence/testing_stage5_final/test_analysis_worker_isolation.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_api_flow.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_atomic_store.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_audit_recovery.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_backup_browser_gui.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage5_final/test_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage5_final/test_design_around.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage5_final/test_design_browser_gui.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_design_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_frame_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage5_final/test_frame_registration.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_geometry.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_live_http.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage5_final/test_mesh_cli.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_multi_reference_calibration.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage5_final/test_parametric_rebuild.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_release_gate.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_scan_preview.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_server_handshake.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage5_final/test_workspace_backup.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage5_final/test_workspace_backup_http.log | SHA256, UTF-8
G | 5066 B | evidence/testing_stage6_final/SHARD_REPORT.json | SHA256, JSON structure
G | 99 B | evidence/testing_stage6_final/test_analysis_worker_isolation.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_api_flow.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_atomic_store.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_audit_recovery.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_backup_browser_gui.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage6_final/test_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage6_final/test_design_around.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_design_browser_gui.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_design_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_frame_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage6_final/test_frame_registration.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_geometry.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_live_http.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_mesh_cli.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_multi_reference_calibration.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage6_final/test_parametric_rebuild.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_release_gate.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_scan_preview.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_server_handshake.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_sleeve_browser_gui.log | SHA256, UTF-8
G | 101 B | evidence/testing_stage6_final/test_sleeve_reconstruction.log | SHA256, UTF-8
G | 100 B | evidence/testing_stage6_final/test_workspace_backup.log | SHA256, UTF-8
G | 99 B | evidence/testing_stage6_final/test_workspace_backup_http.log | SHA256, UTF-8
G | 556 B | evidence/windows_install_acceptance.json | SHA256, JSON structure
G | 950 B | evidence/workspace_backup_stage4/demo_report.json | SHA256, JSON structure
G | 48373 B | evidence/workspace_backup_stage4/synthetic_guard.step | SHA256, Geometry envelope or structural counts
G | 35150 B | evidence/workspace_backup_stage4/synthetic_plate.step | SHA256, Geometry envelope or structural counts
G | 88654 B | evidence/workspace_backup_stage4/synthetic_workspace.s2cbak | SHA256, Presence and byte length
```

</details>

<details><summary>fixtures · 568 souborů</summary>

```text
G | 3215 B | fixtures/acceptance_scans/manifest.json | SHA256, JSON structure
G | 117397 B | fixtures/acceptance_scans/scenario_01_nominal_plate.ply | SHA256, Geometry envelope or structural counts
G | 112635 B | fixtures/acceptance_scans/scenario_02_thin_plate.ply | SHA256, Geometry envelope or structural counts
G | 188863 B | fixtures/acceptance_scans/scenario_03_large_plate.ply | SHA256, Geometry envelope or structural counts
G | 119096 B | fixtures/acceptance_scans/scenario_04_rotated_30deg_plate.ply | SHA256, Geometry envelope or structural counts
G | 129080 B | fixtures/acceptance_scans/scenario_05_noisy_gaussian_plate.ply | SHA256, Geometry envelope or structural counts
G | 128611 B | fixtures/acceptance_scans/scenario_06_dense_plate.ply | SHA256, Geometry envelope or structural counts
G | 112726 B | fixtures/acceptance_scans/scenario_07_partial_corner_plate.ply | SHA256, Geometry envelope or structural counts
G | 138881 B | fixtures/acceptance_scans/scenario_08_nominal_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 139505 B | fixtures/acceptance_scans/scenario_09_thin_walled_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 140657 B | fixtures/acceptance_scans/scenario_10_tall_bushing.ply | SHA256, Geometry envelope or structural counts
G | 139666 B | fixtures/acceptance_scans/scenario_11_rotated_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 138926 B | fixtures/acceptance_scans/scenario_12_noisy_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 106349 B | fixtures/acceptance_scans/scenario_13_partial_bore_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 252095 B | fixtures/acceptance_scans/scenario_14_complex_obstacle.ply | SHA256, Geometry envelope or structural counts
G | 47950 B | fixtures/acceptance_scans/scenario_15_binary_ply_high_precision.ply | SHA256, Geometry envelope or structural counts
G | 7403 B | fixtures/dataset_registry.json | SHA256, JSON structure
G | 8805 B | fixtures/generate_acceptance_scans.py | SHA256, Python AST, Python compiler
G | 134112 B | fixtures/large_benchmark_registry.json | SHA256, JSON structure
G | 13084 B | fixtures/large_scale_benchmark/20mm-xyz-cube.stl | SHA256, Geometry envelope or structural counts
G | 200723 B | fixtures/large_scale_benchmark/alligator.obj | SHA256, Geometry envelope or structural counts
G | 124863 B | fixtures/large_scale_benchmark/beetle.obj | SHA256, Geometry envelope or structural counts
G | 7990636 B | fixtures/large_scale_benchmark/bimba.obj | SHA256, Geometry envelope or structural counts
G | 3033235 B | fixtures/large_scale_benchmark/bunny.ply | SHA256, Geometry envelope or structural counts
G | 326682 B | fixtures/large_scale_benchmark/casting.off | SHA256, Geometry envelope or structural counts
G | 639979 B | fixtures/large_scale_benchmark/chair_model.obj | SHA256, Geometry envelope or structural counts
G | 422829 B | fixtures/large_scale_benchmark/cheburashka.obj | SHA256, Geometry envelope or structural counts
G | 322184 B | fixtures/large_scale_benchmark/conrod.stl | SHA256, Geometry envelope or structural counts
G | 180177 B | fixtures/large_scale_benchmark/cow.obj | SHA256, Geometry envelope or structural counts
G | 88284 B | fixtures/large_scale_benchmark/curved_conical_adapter_1.stl | SHA256, Geometry envelope or structural counts
G | 88284 B | fixtures/large_scale_benchmark/curved_conical_adapter_2.stl | SHA256, Geometry envelope or structural counts
G | 88284 B | fixtures/large_scale_benchmark/curved_conical_adapter_3.stl | SHA256, Geometry envelope or structural counts
G | 88284 B | fixtures/large_scale_benchmark/curved_conical_adapter_4.stl | SHA256, Geometry envelope or structural counts
G | 88284 B | fixtures/large_scale_benchmark/curved_conical_adapter_5.stl | SHA256, Geometry envelope or structural counts
G | 1587684 B | fixtures/large_scale_benchmark/curved_torus_ring_1.stl | SHA256, Geometry envelope or structural counts
G | 1587684 B | fixtures/large_scale_benchmark/curved_torus_ring_2.stl | SHA256, Geometry envelope or structural counts
G | 1587684 B | fixtures/large_scale_benchmark/curved_torus_ring_3.stl | SHA256, Geometry envelope or structural counts
G | 1587684 B | fixtures/large_scale_benchmark/curved_torus_ring_4.stl | SHA256, Geometry envelope or structural counts
G | 1079764 B | fixtures/large_scale_benchmark/cycloidal.ply | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/cylindrical_bolt_flange_1.stl | SHA256, Geometry envelope or structural counts
G | 228084 B | fixtures/large_scale_benchmark/cylindrical_bolt_flange_2.stl | SHA256, Geometry envelope or structural counts
G | 278884 B | fixtures/large_scale_benchmark/cylindrical_bolt_flange_3.stl | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/cylindrical_bolt_flange_4.stl | SHA256, Geometry envelope or structural counts
G | 228084 B | fixtures/large_scale_benchmark/cylindrical_bolt_flange_5.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/cylindrical_flanged_sleeve_1.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/cylindrical_flanged_sleeve_2.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/cylindrical_flanged_sleeve_3.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/cylindrical_flanged_sleeve_4.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/cylindrical_flanged_sleeve_5.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/cylindrical_hollow_tube_1.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/cylindrical_hollow_tube_2.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/cylindrical_hollow_tube_3.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/cylindrical_hollow_tube_4.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/cylindrical_hollow_tube_5.stl | SHA256, Geometry envelope or structural counts
G | 272180 B | fixtures/large_scale_benchmark/fandisk.ply | SHA256, Geometry envelope or structural counts
G | 173884 B | fixtures/large_scale_benchmark/featuretype.stl | SHA256, Geometry envelope or structural counts
G | 50463 B | fixtures/large_scale_benchmark/fuze.ply | SHA256, Geometry envelope or structural counts
G | 252730 B | fixtures/large_scale_benchmark/greek_helmet.obj | SHA256, Geometry envelope or structural counts
G | 35284 B | fixtures/large_scale_benchmark/ground_truth/LBM-001_angle_block.STL | SHA256, Geometry envelope or structural counts
G | 52901 B | fixtures/large_scale_benchmark/ground_truth/LBM-001_gt.ply | SHA256, Geometry envelope or structural counts
G | 57272 B | fixtures/large_scale_benchmark/ground_truth/LBM-002_gt.ply | SHA256, Geometry envelope or structural counts
G | 62684 B | fixtures/large_scale_benchmark/ground_truth/LBM-002_plate_holes.STL | SHA256, Geometry envelope or structural counts
G | 121723 B | fixtures/large_scale_benchmark/ground_truth/LBM-003_block.off | SHA256, Geometry envelope or structural counts
G | 53911 B | fixtures/large_scale_benchmark/ground_truth/LBM-003_gt.ply | SHA256, Geometry envelope or structural counts
G | 56774 B | fixtures/large_scale_benchmark/ground_truth/LBM-004_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-004_pocket_rect_shallow.stl | SHA256, Geometry envelope or structural counts
G | 57132 B | fixtures/large_scale_benchmark/ground_truth/LBM-005_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-005_pocket_rect_deep.stl | SHA256, Geometry envelope or structural counts
G | 57130 B | fixtures/large_scale_benchmark/ground_truth/LBM-006_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-006_pocket_square_thick.stl | SHA256, Geometry envelope or structural counts
G | 55594 B | fixtures/large_scale_benchmark/ground_truth/LBM-007_gt.ply | SHA256, Geometry envelope or structural counts
G | 3084 B | fixtures/large_scale_benchmark/ground_truth/LBM-007_heatsink_fin_4.stl | SHA256, Geometry envelope or structural counts
G | 56081 B | fixtures/large_scale_benchmark/ground_truth/LBM-008_gt.ply | SHA256, Geometry envelope or structural counts
G | 4684 B | fixtures/large_scale_benchmark/ground_truth/LBM-008_heatsink_fin_6.stl | SHA256, Geometry envelope or structural counts
G | 56225 B | fixtures/large_scale_benchmark/ground_truth/LBM-009_gt.ply | SHA256, Geometry envelope or structural counts
G | 6284 B | fixtures/large_scale_benchmark/ground_truth/LBM-009_heatsink_fin_8.stl | SHA256, Geometry envelope or structural counts
G | 56321 B | fixtures/large_scale_benchmark/ground_truth/LBM-010_gt.ply | SHA256, Geometry envelope or structural counts
G | 7884 B | fixtures/large_scale_benchmark/ground_truth/LBM-010_heatsink_dense_10.stl | SHA256, Geometry envelope or structural counts
G | 56003 B | fixtures/large_scale_benchmark/ground_truth/LBM-011_gt.ply | SHA256, Geometry envelope or structural counts
G | 1684 B | fixtures/large_scale_benchmark/ground_truth/LBM-011_slotted_tooling_plate.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-012_counterbored_die_plate.stl | SHA256, Geometry envelope or structural counts
G | 56679 B | fixtures/large_scale_benchmark/ground_truth/LBM-012_gt.ply | SHA256, Geometry envelope or structural counts
G | 57035 B | fixtures/large_scale_benchmark/ground_truth/LBM-013_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-013_stepped_machining_blank.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-014_cross_slide_block.stl | SHA256, Geometry envelope or structural counts
G | 57069 B | fixtures/large_scale_benchmark/ground_truth/LBM-014_gt.ply | SHA256, Geometry envelope or structural counts
G | 1884 B | fixtures/large_scale_benchmark/ground_truth/LBM-015_corner_gusset_prismatic.stl | SHA256, Geometry envelope or structural counts
G | 56756 B | fixtures/large_scale_benchmark/ground_truth/LBM-015_gt.ply | SHA256, Geometry envelope or structural counts
G | 55492 B | fixtures/large_scale_benchmark/ground_truth/LBM-016_gt.ply | SHA256, Geometry envelope or structural counts
G | 126484 B | fixtures/large_scale_benchmark/ground_truth/LBM-016_pillow_block_prismatic.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-017_dovetail_fixture_pad.stl | SHA256, Geometry envelope or structural counts
G | 55876 B | fixtures/large_scale_benchmark/ground_truth/LBM-017_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-018_clamping_yoke_base.stl | SHA256, Geometry envelope or structural counts
G | 57004 B | fixtures/large_scale_benchmark/ground_truth/LBM-018_gt.ply | SHA256, Geometry envelope or structural counts
G | 56170 B | fixtures/large_scale_benchmark/ground_truth/LBM-019_gt.ply | SHA256, Geometry envelope or structural counts
G | 1684 B | fixtures/large_scale_benchmark/ground_truth/LBM-019_motor_mount_plate_nema.stl | SHA256, Geometry envelope or structural counts
G | 56976 B | fixtures/large_scale_benchmark/ground_truth/LBM-020_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-020_manifold_subplate_block.stl | SHA256, Geometry envelope or structural counts
G | 55474 B | fixtures/large_scale_benchmark/ground_truth/LBM-021_gt.ply | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/ground_truth/LBM-021_spacer_pad_machined.stl | SHA256, Geometry envelope or structural counts
G | 56940 B | fixtures/large_scale_benchmark/ground_truth/LBM-022_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-022_stepped_riser_block.stl | SHA256, Geometry envelope or structural counts
G | 56633 B | fixtures/large_scale_benchmark/ground_truth/LBM-023_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-023_guide_way_slide.stl | SHA256, Geometry envelope or structural counts
G | 56542 B | fixtures/large_scale_benchmark/ground_truth/LBM-024_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-024_sensor_boss_mount.stl | SHA256, Geometry envelope or structural counts
G | 55726 B | fixtures/large_scale_benchmark/ground_truth/LBM-025_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-025_t_slot_clamping_nut.stl | SHA256, Geometry envelope or structural counts
G | 20884 B | fixtures/large_scale_benchmark/ground_truth/LBM-026_cylinder.stl | SHA256, Geometry envelope or structural counts
G | 52105 B | fixtures/large_scale_benchmark/ground_truth/LBM-026_gt.ply | SHA256, Geometry envelope or structural counts
G | 54656 B | fixtures/large_scale_benchmark/ground_truth/LBM-027_gt.ply | SHA256, Geometry envelope or structural counts
G | 50284 B | fixtures/large_scale_benchmark/ground_truth/LBM-027_stepped_shaft_2stage.stl | SHA256, Geometry envelope or structural counts
G | 55322 B | fixtures/large_scale_benchmark/ground_truth/LBM-028_gt.ply | SHA256, Geometry envelope or structural counts
G | 75484 B | fixtures/large_scale_benchmark/ground_truth/LBM-028_stepped_shaft_3stage.stl | SHA256, Geometry envelope or structural counts
G | 55818 B | fixtures/large_scale_benchmark/ground_truth/LBM-029_gt.ply | SHA256, Geometry envelope or structural counts
G | 100684 B | fixtures/large_scale_benchmark/ground_truth/LBM-029_stepped_shaft_4stage.stl | SHA256, Geometry envelope or structural counts
G | 54825 B | fixtures/large_scale_benchmark/ground_truth/LBM-030_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-030_stepped_shaft_hollow.stl | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/ground_truth/LBM-031_flanged_cylinder_4bolt.stl | SHA256, Geometry envelope or structural counts
G | 55108 B | fixtures/large_scale_benchmark/ground_truth/LBM-031_gt.ply | SHA256, Geometry envelope or structural counts
G | 228084 B | fixtures/large_scale_benchmark/ground_truth/LBM-032_flanged_cylinder_6bolt.stl | SHA256, Geometry envelope or structural counts
G | 56012 B | fixtures/large_scale_benchmark/ground_truth/LBM-032_gt.ply | SHA256, Geometry envelope or structural counts
G | 278884 B | fixtures/large_scale_benchmark/ground_truth/LBM-033_flanged_cylinder_8bolt.stl | SHA256, Geometry envelope or structural counts
G | 56435 B | fixtures/large_scale_benchmark/ground_truth/LBM-033_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-034_bearing_sleeve_grooved.stl | SHA256, Geometry envelope or structural counts
G | 55553 B | fixtures/large_scale_benchmark/ground_truth/LBM-034_gt.ply | SHA256, Geometry envelope or structural counts
G | 55236 B | fixtures/large_scale_benchmark/ground_truth/LBM-035_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-035_tapered_cone_bushing.stl | SHA256, Geometry envelope or structural counts
G | 55768 B | fixtures/large_scale_benchmark/ground_truth/LBM-036_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-036_v_belt_pulley_single.stl | SHA256, Geometry envelope or structural counts
G | 56112 B | fixtures/large_scale_benchmark/ground_truth/LBM-037_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-037_v_belt_pulley_dual.stl | SHA256, Geometry envelope or structural counts
G | 53335 B | fixtures/large_scale_benchmark/ground_truth/LBM-038_gt.ply | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/ground_truth/LBM-038_hex_bolt_m10.stl | SHA256, Geometry envelope or structural counts
G | 53887 B | fixtures/large_scale_benchmark/ground_truth/LBM-039_gt.ply | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/ground_truth/LBM-039_hex_bolt_m16.stl | SHA256, Geometry envelope or structural counts
G | 55885 B | fixtures/large_scale_benchmark/ground_truth/LBM-040_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-040_spool_drum_cylindrical.stl | SHA256, Geometry envelope or structural counts
G | 56364 B | fixtures/large_scale_benchmark/ground_truth/LBM-041_gt.ply | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/ground_truth/LBM-041_pipe_straight_thick.stl | SHA256, Geometry envelope or structural counts
G | 54593 B | fixtures/large_scale_benchmark/ground_truth/LBM-042_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-042_stepped_bushing_flanged.stl | SHA256, Geometry envelope or structural counts
G | 55875 B | fixtures/large_scale_benchmark/ground_truth/LBM-043_gt.ply | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/ground_truth/LBM-043_roller_sleeve_needle.stl | SHA256, Geometry envelope or structural counts
G | 55705 B | fixtures/large_scale_benchmark/ground_truth/LBM-044_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-044_retaining_ring_housing.stl | SHA256, Geometry envelope or structural counts
G | 53765 B | fixtures/large_scale_benchmark/ground_truth/LBM-045_gt.ply | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/ground_truth/LBM-045_threaded_stud_adapter.stl | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-046_concentric_reducer_pipe.stl | SHA256, Geometry envelope or structural counts
G | 55372 B | fixtures/large_scale_benchmark/ground_truth/LBM-046_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-047_eccentric_shaft_lobe.stl | SHA256, Geometry envelope or structural counts
G | 55542 B | fixtures/large_scale_benchmark/ground_truth/LBM-047_gt.ply | SHA256, Geometry envelope or structural counts
G | 25084 B | fixtures/large_scale_benchmark/ground_truth/LBM-048_drive_pin_cylindrical.stl | SHA256, Geometry envelope or structural counts
G | 53573 B | fixtures/large_scale_benchmark/ground_truth/LBM-048_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-049_flanged_spool_core.stl | SHA256, Geometry envelope or structural counts
G | 55563 B | fixtures/large_scale_benchmark/ground_truth/LBM-049_gt.ply | SHA256, Geometry envelope or structural counts
G | 54419 B | fixtures/large_scale_benchmark/ground_truth/LBM-050_gt.ply | SHA256, Geometry envelope or structural counts
G | 50284 B | fixtures/large_scale_benchmark/ground_truth/LBM-050_hydraulic_piston_rod.stl | SHA256, Geometry envelope or structural counts
G | 50289 B | fixtures/large_scale_benchmark/ground_truth/LBM-051_gt.ply | SHA256, Geometry envelope or structural counts
G | 78684 B | fixtures/large_scale_benchmark/ground_truth/LBM-051_idler_riser.STL | SHA256, Geometry envelope or structural counts
G | 56350 B | fixtures/large_scale_benchmark/ground_truth/LBM-052_gt.ply | SHA256, Geometry envelope or structural counts
G | 1084 B | fixtures/large_scale_benchmark/ground_truth/LBM-052_l_bracket_plain.stl | SHA256, Geometry envelope or structural counts
G | 56621 B | fixtures/large_scale_benchmark/ground_truth/LBM-053_gt.ply | SHA256, Geometry envelope or structural counts
G | 1884 B | fixtures/large_scale_benchmark/ground_truth/LBM-053_l_bracket_reinforced.stl | SHA256, Geometry envelope or structural counts
G | 56781 B | fixtures/large_scale_benchmark/ground_truth/LBM-054_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-054_u_channel_bracket.stl | SHA256, Geometry envelope or structural counts
G | 56236 B | fixtures/large_scale_benchmark/ground_truth/LBM-055_gt.ply | SHA256, Geometry envelope or structural counts
G | 1084 B | fixtures/large_scale_benchmark/ground_truth/LBM-055_z_bracket_offset.stl | SHA256, Geometry envelope or structural counts
G | 57145 B | fixtures/large_scale_benchmark/ground_truth/LBM-056_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-056_thin_walled_chassis_box.stl | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/ground_truth/LBM-057_chassis_cover_plate.stl | SHA256, Geometry envelope or structural counts
G | 55531 B | fixtures/large_scale_benchmark/ground_truth/LBM-057_gt.ply | SHA256, Geometry envelope or structural counts
G | 56179 B | fixtures/large_scale_benchmark/ground_truth/LBM-058_gt.ply | SHA256, Geometry envelope or structural counts
G | 1884 B | fixtures/large_scale_benchmark/ground_truth/LBM-058_stamped_corner_brace.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-059_din_rail_clip_bracket.stl | SHA256, Geometry envelope or structural counts
G | 56051 B | fixtures/large_scale_benchmark/ground_truth/LBM-059_gt.ply | SHA256, Geometry envelope or structural counts
G | 56303 B | fixtures/large_scale_benchmark/ground_truth/LBM-060_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-060_pipe_clamp_half.stl | SHA256, Geometry envelope or structural counts
G | 56301 B | fixtures/large_scale_benchmark/ground_truth/LBM-061_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-061_sensor_shield_hood.stl | SHA256, Geometry envelope or structural counts
G | 57616 B | fixtures/large_scale_benchmark/ground_truth/LBM-062_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-062_ventilation_cover_shroud.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-063_cable_pass_through_bracket.stl | SHA256, Geometry envelope or structural counts
G | 56024 B | fixtures/large_scale_benchmark/ground_truth/LBM-063_gt.ply | SHA256, Geometry envelope or structural counts
G | 56000 B | fixtures/large_scale_benchmark/ground_truth/LBM-064_gt.ply | SHA256, Geometry envelope or structural counts
G | 1084 B | fixtures/large_scale_benchmark/ground_truth/LBM-064_sheet_mounting_foot.stl | SHA256, Geometry envelope or structural counts
G | 56566 B | fixtures/large_scale_benchmark/ground_truth/LBM-065_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-065_stiffener_hat_section.stl | SHA256, Geometry envelope or structural counts
G | 53124 B | fixtures/large_scale_benchmark/ground_truth/LBM-066_gt.ply | SHA256, Geometry envelope or structural counts
G | 435084 B | fixtures/large_scale_benchmark/ground_truth/LBM-066_torus.STL | SHA256, Geometry envelope or structural counts
G | 897371 B | fixtures/large_scale_benchmark/ground_truth/LBM-067_capsule.obj | SHA256, Geometry envelope or structural counts
G | 53080 B | fixtures/large_scale_benchmark/ground_truth/LBM-067_gt.ply | SHA256, Geometry envelope or structural counts
G | 61033 B | fixtures/large_scale_benchmark/ground_truth/LBM-068_gt.ply | SHA256, Geometry envelope or structural counts
G | 201734 B | fixtures/large_scale_benchmark/ground_truth/LBM-068_quadknot.obj | SHA256, Geometry envelope or structural counts
G | 51798 B | fixtures/large_scale_benchmark/ground_truth/LBM-069_gt.ply | SHA256, Geometry envelope or structural counts
G | 76673 B | fixtures/large_scale_benchmark/ground_truth/LBM-069_rabbit.obj | SHA256, Geometry envelope or structural counts
G | 443012 B | fixtures/large_scale_benchmark/ground_truth/LBM-070_elephant.ply | SHA256, Geometry envelope or structural counts
G | 55220 B | fixtures/large_scale_benchmark/ground_truth/LBM-070_gt.ply | SHA256, Geometry envelope or structural counts
G | 55288 B | fixtures/large_scale_benchmark/ground_truth/LBM-071_gt.ply | SHA256, Geometry envelope or structural counts
G | 554780 B | fixtures/large_scale_benchmark/ground_truth/LBM-071_hippo.ply | SHA256, Geometry envelope or structural counts
G | 1095461 B | fixtures/large_scale_benchmark/ground_truth/LBM-072_Laurana50k.ply | SHA256, Geometry envelope or structural counts
G | 66635 B | fixtures/large_scale_benchmark/ground_truth/LBM-072_gt.ply | SHA256, Geometry envelope or structural counts
G | 443924 B | fixtures/large_scale_benchmark/ground_truth/LBM-073_brain.ply | SHA256, Geometry envelope or structural counts
G | 53215 B | fixtures/large_scale_benchmark/ground_truth/LBM-073_gt.ply | SHA256, Geometry envelope or structural counts
G | 58230 B | fixtures/large_scale_benchmark/ground_truth/LBM-074_gt.ply | SHA256, Geometry envelope or structural counts
G | 80084 B | fixtures/large_scale_benchmark/ground_truth/LBM-074_knot_max_simplified.STL | SHA256, Geometry envelope or structural counts
G | 54259 B | fixtures/large_scale_benchmark/ground_truth/LBM-075_gt.ply | SHA256, Geometry envelope or structural counts
G | 52284 B | fixtures/large_scale_benchmark/ground_truth/LBM-075_turbine_impeller_3blade.stl | SHA256, Geometry envelope or structural counts
G | 54240 B | fixtures/large_scale_benchmark/ground_truth/LBM-076_gt.ply | SHA256, Geometry envelope or structural counts
G | 52884 B | fixtures/large_scale_benchmark/ground_truth/LBM-076_turbine_impeller_4blade.stl | SHA256, Geometry envelope or structural counts
G | 55119 B | fixtures/large_scale_benchmark/ground_truth/LBM-077_gt.ply | SHA256, Geometry envelope or structural counts
G | 54084 B | fixtures/large_scale_benchmark/ground_truth/LBM-077_turbine_impeller_6blade.stl | SHA256, Geometry envelope or structural counts
G | 25084 B | fixtures/large_scale_benchmark/ground_truth/LBM-078_aerodynamic_strut_vane.stl | SHA256, Geometry envelope or structural counts
G | 55111 B | fixtures/large_scale_benchmark/ground_truth/LBM-078_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-079_conical_venturi_nozzle.stl | SHA256, Geometry envelope or structural counts
G | 54847 B | fixtures/large_scale_benchmark/ground_truth/LBM-079_gt.ply | SHA256, Geometry envelope or structural counts
G | 105784 B | fixtures/large_scale_benchmark/ground_truth/LBM-080_curved_elbow_duct.stl | SHA256, Geometry envelope or structural counts
G | 55589 B | fixtures/large_scale_benchmark/ground_truth/LBM-080_gt.ply | SHA256, Geometry envelope or structural counts
G | 56719 B | fixtures/large_scale_benchmark/ground_truth/LBM-081_gt.ply | SHA256, Geometry envelope or structural counts
G | 400184 B | fixtures/large_scale_benchmark/ground_truth/LBM-081_spherical_dome_cap.stl | SHA256, Geometry envelope or structural counts
G | 400184 B | fixtures/large_scale_benchmark/ground_truth/LBM-082_ellipsoidal_tank_head.stl | SHA256, Geometry envelope or structural counts
G | 57091 B | fixtures/large_scale_benchmark/ground_truth/LBM-082_gt.ply | SHA256, Geometry envelope or structural counts
G | 54509 B | fixtures/large_scale_benchmark/ground_truth/LBM-083_gt.ply | SHA256, Geometry envelope or structural counts
G | 52284 B | fixtures/large_scale_benchmark/ground_truth/LBM-083_twisted_propeller_blade.stl | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-084_curved_horn_funnel.stl | SHA256, Geometry envelope or structural counts
G | 55583 B | fixtures/large_scale_benchmark/ground_truth/LBM-084_gt.ply | SHA256, Geometry envelope or structural counts
G | 128384 B | fixtures/large_scale_benchmark/ground_truth/LBM-085_freeform_flow_splitter.stl | SHA256, Geometry envelope or structural counts
G | 55998 B | fixtures/large_scale_benchmark/ground_truth/LBM-085_gt.ply | SHA256, Geometry envelope or structural counts
G | 55636 B | fixtures/large_scale_benchmark/ground_truth/LBM-086_gt.ply | SHA256, Geometry envelope or structural counts
G | 172324 B | fixtures/large_scale_benchmark/ground_truth/LBM-086_office_chair.obj | SHA256, Geometry envelope or structural counts
G | 54485 B | fixtures/large_scale_benchmark/ground_truth/LBM-087_gt.ply | SHA256, Geometry envelope or structural counts
G | 59484 B | fixtures/large_scale_benchmark/ground_truth/LBM-087_spur_gear_8t.stl | SHA256, Geometry envelope or structural counts
G | 55165 B | fixtures/large_scale_benchmark/ground_truth/LBM-088_gt.ply | SHA256, Geometry envelope or structural counts
G | 63284 B | fixtures/large_scale_benchmark/ground_truth/LBM-088_spur_gear_12t.stl | SHA256, Geometry envelope or structural counts
G | 55421 B | fixtures/large_scale_benchmark/ground_truth/LBM-089_gt.ply | SHA256, Geometry envelope or structural counts
G | 68584 B | fixtures/large_scale_benchmark/ground_truth/LBM-089_spur_gear_16t.stl | SHA256, Geometry envelope or structural counts
G | 56157 B | fixtures/large_scale_benchmark/ground_truth/LBM-090_gt.ply | SHA256, Geometry envelope or structural counts
G | 78984 B | fixtures/large_scale_benchmark/ground_truth/LBM-090_spur_gear_24t.stl | SHA256, Geometry envelope or structural counts
G | 57384 B | fixtures/large_scale_benchmark/ground_truth/LBM-091_cycloid_disk_6lobe.stl | SHA256, Geometry envelope or structural counts
G | 54883 B | fixtures/large_scale_benchmark/ground_truth/LBM-091_gt.ply | SHA256, Geometry envelope or structural counts
G | 59784 B | fixtures/large_scale_benchmark/ground_truth/LBM-092_cycloid_disk_8lobe.stl | SHA256, Geometry envelope or structural counts
G | 55593 B | fixtures/large_scale_benchmark/ground_truth/LBM-092_gt.ply | SHA256, Geometry envelope or structural counts
G | 55454 B | fixtures/large_scale_benchmark/ground_truth/LBM-093_gt.ply | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/ground_truth/LBM-093_rigid_flange_coupling_half.stl | SHA256, Geometry envelope or structural counts
G | 54953 B | fixtures/large_scale_benchmark/ground_truth/LBM-094_gt.ply | SHA256, Geometry envelope or structural counts
G | 54584 B | fixtures/large_scale_benchmark/ground_truth/LBM-094_jaw_coupling_spider_hub.stl | SHA256, Geometry envelope or structural counts
G | 54955 B | fixtures/large_scale_benchmark/ground_truth/LBM-095_gt.ply | SHA256, Geometry envelope or structural counts
G | 101284 B | fixtures/large_scale_benchmark/ground_truth/LBM-095_split_collar_clamp.stl | SHA256, Geometry envelope or structural counts
G | 54601 B | fixtures/large_scale_benchmark/ground_truth/LBM-096_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-096_machinery_crank_arm.stl | SHA256, Geometry envelope or structural counts
G | 54396 B | fixtures/large_scale_benchmark/ground_truth/LBM-097_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-097_rocker_arm_pivot_bar.stl | SHA256, Geometry envelope or structural counts
G | 56184 B | fixtures/large_scale_benchmark/ground_truth/LBM-098_gt.ply | SHA256, Geometry envelope or structural counts
G | 1084 B | fixtures/large_scale_benchmark/ground_truth/LBM-098_suspension_clevis_fork.stl | SHA256, Geometry envelope or structural counts
G | 54226 B | fixtures/large_scale_benchmark/ground_truth/LBM-099_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-099_rod_end_housing.stl | SHA256, Geometry envelope or structural counts
G | 55172 B | fixtures/large_scale_benchmark/ground_truth/LBM-100_gt.ply | SHA256, Geometry envelope or structural counts
G | 103784 B | fixtures/large_scale_benchmark/ground_truth/LBM-100_pipe_tee_fitting.stl | SHA256, Geometry envelope or structural counts
G | 56058 B | fixtures/large_scale_benchmark/ground_truth/LBM-101_gt.ply | SHA256, Geometry envelope or structural counts
G | 128384 B | fixtures/large_scale_benchmark/ground_truth/LBM-101_pipe_cross_manifold.stl | SHA256, Geometry envelope or structural counts
G | 54723 B | fixtures/large_scale_benchmark/ground_truth/LBM-102_gt.ply | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/ground_truth/LBM-102_lead_screw_flanged_nut.stl | SHA256, Geometry envelope or structural counts
G | 55963 B | fixtures/large_scale_benchmark/ground_truth/LBM-103_gt.ply | SHA256, Geometry envelope or structural counts
G | 1084 B | fixtures/large_scale_benchmark/ground_truth/LBM-103_swivel_fork_clevis.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/ground_truth/LBM-104_cam_follower_stud.stl | SHA256, Geometry envelope or structural counts
G | 53439 B | fixtures/large_scale_benchmark/ground_truth/LBM-104_gt.ply | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/ground_truth/LBM-105_clamping_shaft_hub.stl | SHA256, Geometry envelope or structural counts
G | 54987 B | fixtures/large_scale_benchmark/ground_truth/LBM-105_gt.ply | SHA256, Geometry envelope or structural counts
G | 54861 B | fixtures/large_scale_benchmark/ground_truth/LBM-106_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-106_stepped_shaft_occluded_bore.stl | SHA256, Geometry envelope or structural counts
G | 177284 B | fixtures/large_scale_benchmark/ground_truth/LBM-107_flanged_housing_asymmetric_lug_loss.stl | SHA256, Geometry envelope or structural counts
G | 55167 B | fixtures/large_scale_benchmark/ground_truth/LBM-107_gt.ply | SHA256, Geometry envelope or structural counts
G | 1884 B | fixtures/large_scale_benchmark/ground_truth/LBM-108_bracket_punctured_perforated.stl | SHA256, Geometry envelope or structural counts
G | 56441 B | fixtures/large_scale_benchmark/ground_truth/LBM-108_gt.ply | SHA256, Geometry envelope or structural counts
G | 75684 B | fixtures/large_scale_benchmark/ground_truth/LBM-109_crank_arm_clutter_dust.stl | SHA256, Geometry envelope or structural counts
G | 54486 B | fixtures/large_scale_benchmark/ground_truth/LBM-109_gt.ply | SHA256, Geometry envelope or structural counts
G | 63284 B | fixtures/large_scale_benchmark/ground_truth/LBM-110_gear_chipped_tooth_asymmetry.stl | SHA256, Geometry envelope or structural counts
G | 55013 B | fixtures/large_scale_benchmark/ground_truth/LBM-110_gt.ply | SHA256, Geometry envelope or structural counts
G | 56015 B | fixtures/large_scale_benchmark/ground_truth/LBM-111_gt.ply | SHA256, Geometry envelope or structural counts
G | 4684 B | fixtures/large_scale_benchmark/ground_truth/LBM-111_heatsink_fin_occluded_crevice.stl | SHA256, Geometry envelope or structural counts
G | 55453 B | fixtures/large_scale_benchmark/ground_truth/LBM-112_gt.ply | SHA256, Geometry envelope or structural counts
G | 126484 B | fixtures/large_scale_benchmark/ground_truth/LBM-112_pillow_block_broken_ear.stl | SHA256, Geometry envelope or structural counts
G | 56688 B | fixtures/large_scale_benchmark/ground_truth/LBM-113_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-113_thin_chassis_perforated_tear.stl | SHA256, Geometry envelope or structural counts
G | 54225 B | fixtures/large_scale_benchmark/ground_truth/LBM-114_gt.ply | SHA256, Geometry envelope or structural counts
G | 52884 B | fixtures/large_scale_benchmark/ground_truth/LBM-114_impeller_chipped_blade.stl | SHA256, Geometry envelope or structural counts
G | 55899 B | fixtures/large_scale_benchmark/ground_truth/LBM-115_gt.ply | SHA256, Geometry envelope or structural counts
G | 128384 B | fixtures/large_scale_benchmark/ground_truth/LBM-115_manifold_occluded_port.stl | SHA256, Geometry envelope or structural counts
G | 55758 B | fixtures/large_scale_benchmark/ground_truth/LBM-116_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-116_spool_drum_flange_crack.stl | SHA256, Geometry envelope or structural counts
G | 56291 B | fixtures/large_scale_benchmark/ground_truth/LBM-117_gt.ply | SHA256, Geometry envelope or structural counts
G | 1684 B | fixtures/large_scale_benchmark/ground_truth/LBM-117_motor_mount_raft_clutter.stl | SHA256, Geometry envelope or structural counts
G | 55811 B | fixtures/large_scale_benchmark/ground_truth/LBM-118_gt.ply | SHA256, Geometry envelope or structural counts
G | 100884 B | fixtures/large_scale_benchmark/ground_truth/LBM-118_pulley_groove_occlusion.stl | SHA256, Geometry envelope or structural counts
G | 54986 B | fixtures/large_scale_benchmark/ground_truth/LBM-119_gt.ply | SHA256, Geometry envelope or structural counts
G | 103684 B | fixtures/large_scale_benchmark/ground_truth/LBM-119_pipe_tee_asymmetric_break.stl | SHA256, Geometry envelope or structural counts
G | 56114 B | fixtures/large_scale_benchmark/ground_truth/LBM-120_gt.ply | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/ground_truth/LBM-120_tooling_plate_harsh_dust.stl | SHA256, Geometry envelope or structural counts
G | 1095461 B | fixtures/large_scale_benchmark/ground_truth/Laurana50k.ply | SHA256, Geometry envelope or structural counts
G | 35284 B | fixtures/large_scale_benchmark/ground_truth/angle_block.STL | SHA256, Geometry envelope or structural counts
G | 121723 B | fixtures/large_scale_benchmark/ground_truth/block.off | SHA256, Geometry envelope or structural counts
G | 443924 B | fixtures/large_scale_benchmark/ground_truth/brain.ply | SHA256, Geometry envelope or structural counts
G | 897371 B | fixtures/large_scale_benchmark/ground_truth/capsule.obj | SHA256, Geometry envelope or structural counts
G | 20884 B | fixtures/large_scale_benchmark/ground_truth/cylinder.stl | SHA256, Geometry envelope or structural counts
G | 443012 B | fixtures/large_scale_benchmark/ground_truth/elephant.ply | SHA256, Geometry envelope or structural counts
G | 554780 B | fixtures/large_scale_benchmark/ground_truth/hippo.ply | SHA256, Geometry envelope or structural counts
G | 78684 B | fixtures/large_scale_benchmark/ground_truth/idler_riser.STL | SHA256, Geometry envelope or structural counts
G | 80084 B | fixtures/large_scale_benchmark/ground_truth/knot_max_simplified.STL | SHA256, Geometry envelope or structural counts
G | 172324 B | fixtures/large_scale_benchmark/ground_truth/office_chair.obj | SHA256, Geometry envelope or structural counts
G | 62684 B | fixtures/large_scale_benchmark/ground_truth/plate_holes.STL | SHA256, Geometry envelope or structural counts
G | 201734 B | fixtures/large_scale_benchmark/ground_truth/quadknot.obj | SHA256, Geometry envelope or structural counts
G | 76673 B | fixtures/large_scale_benchmark/ground_truth/rabbit.obj | SHA256, Geometry envelope or structural counts
G | 435084 B | fixtures/large_scale_benchmark/ground_truth/torus.STL | SHA256, Geometry envelope or structural counts
U | 2167 B | fixtures/large_scale_benchmark/gso/ATTRIBUTION.json | SHA256, JSON structure
U | 1316150 B | fixtures/large_scale_benchmark/gso/gso_scanned_dog_mm.obj | SHA256, Geometry envelope or structural counts
U | 490504 B | fixtures/large_scale_benchmark/gso/gso_white_shark_mm.obj | SHA256, Geometry envelope or structural counts
U | 1377198 B | fixtures/large_scale_benchmark/gso/source/gso_scanned_dog_source.obj | SHA256, Geometry envelope or structural counts
U | 511642 B | fixtures/large_scale_benchmark/gso/source/gso_white_shark_source.obj | SHA256, Geometry envelope or structural counts
G | 86196 B | fixtures/large_scale_benchmark/many_small_holes.ply | SHA256, Geometry envelope or structural counts
G | 4573334 B | fixtures/large_scale_benchmark/max-planck.obj | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M10.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M12.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M16.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M20.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M6.stl | SHA256, Geometry envelope or structural counts
G | 26284 B | fixtures/large_scale_benchmark/mechanical_hex_bolt_M8.stl | SHA256, Geometry envelope or structural counts
G | 5649 B | fixtures/large_scale_benchmark/mirror.ply | SHA256, Geometry envelope or structural counts
G | 380 B | fixtures/large_scale_benchmark/multi.ply | SHA256, Geometry envelope or structural counts
G | 15197 B | fixtures/large_scale_benchmark/non_manif_hole.ply | SHA256, Geometry envelope or structural counts
G | 163184 B | fixtures/large_scale_benchmark/octagonal_pocket.stl | SHA256, Geometry envelope or structural counts
G | 3723236 B | fixtures/large_scale_benchmark/ogre.obj | SHA256, Geometry envelope or structural counts
U | 18320 B | fixtures/large_scale_benchmark/organic/ATTRIBUTION.json | SHA256, JSON structure
U | 1064 B | fixtures/large_scale_benchmark/organic/README.md | SHA256, UTF-8, Relative Markdown links
U | 22716 B | fixtures/large_scale_benchmark/organic/SCAN_MANIFEST.json | SHA256, JSON structure
U | 7201887 B | fixtures/large_scale_benchmark/organic/real_scans/acer_palmatum_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 4440683 B | fixtures/large_scale_benchmark/organic/real_scans/adenium_obesum_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 6873233 B | fixtures/large_scale_benchmark/organic/real_scans/dryopteris_erythrosora_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 13399746 B | fixtures/large_scale_benchmark/organic/real_scans/gaillardia_aristata_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 6073458 B | fixtures/large_scale_benchmark/organic/real_scans/iris_germanica_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 12185155 B | fixtures/large_scale_benchmark/organic/real_scans/magnolia_soulangeana_tls.ply | SHA256, Geometry envelope or structural counts
U | 16563120 B | fixtures/large_scale_benchmark/organic/real_scans/neomarica_caerulea_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 206966373 B | fixtures/large_scale_benchmark/organic/real_scans/platanus_occidentalis_large_stress.ply | SHA256, Geometry envelope or structural counts
U | 7339947 B | fixtures/large_scale_benchmark/organic/real_scans/schlumbergera_bridgesii_neural_reconstruction.ply | SHA256, Geometry envelope or structural counts
U | 468053 B | fixtures/large_scale_benchmark/organic/scans/fossil_whale_mpc675/consumer_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 704717 B | fixtures/large_scale_benchmark/organic/scans/fossil_whale_mpc675/precision_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 193061 B | fixtures/large_scale_benchmark/organic/scans/fossil_whale_mpc675/severe_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 523121 B | fixtures/large_scale_benchmark/organic/scans/limulus_polyphemus/consumer_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 714713 B | fixtures/large_scale_benchmark/organic/scans/limulus_polyphemus/precision_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 131177 B | fixtures/large_scale_benchmark/organic/scans/limulus_polyphemus/severe_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 496481 B | fixtures/large_scale_benchmark/organic/scans/mimachlamys_senatoria_crassicostata/consumer_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 714365 B | fixtures/large_scale_benchmark/organic/scans/mimachlamys_senatoria_crassicostata/precision_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 245117 B | fixtures/large_scale_benchmark/organic/scans/mimachlamys_senatoria_crassicostata/severe_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 301757 B | fixtures/large_scale_benchmark/organic/scans/panulirus_longipes/consumer_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 669269 B | fixtures/large_scale_benchmark/organic/scans/panulirus_longipes/precision_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 126101 B | fixtures/large_scale_benchmark/organic/scans/panulirus_longipes/severe_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 486509 B | fixtures/large_scale_benchmark/organic/scans/stylaster_sanguineus/consumer_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 717065 B | fixtures/large_scale_benchmark/organic/scans/stylaster_sanguineus/precision_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
U | 142853 B | fixtures/large_scale_benchmark/organic/scans/stylaster_sanguineus/severe_synthetic_scan.ply | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/prismatic_cube_10mm.stl | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/prismatic_cube_25mm.stl | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/prismatic_cube_50mm.stl | SHA256, Geometry envelope or structural counts
G | 684 B | fixtures/large_scale_benchmark/prismatic_cube_75mm.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_enclosure_1.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_enclosure_2.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_enclosure_3.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_enclosure_4.stl | SHA256, Geometry envelope or structural counts
G | 3284 B | fixtures/large_scale_benchmark/prismatic_finned_heatsink_1.stl | SHA256, Geometry envelope or structural counts
G | 4484 B | fixtures/large_scale_benchmark/prismatic_finned_heatsink_2.stl | SHA256, Geometry envelope or structural counts
G | 4484 B | fixtures/large_scale_benchmark/prismatic_finned_heatsink_3.stl | SHA256, Geometry envelope or structural counts
G | 5684 B | fixtures/large_scale_benchmark/prismatic_finned_heatsink_4.stl | SHA256, Geometry envelope or structural counts
G | 4484 B | fixtures/large_scale_benchmark/prismatic_finned_heatsink_5.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_pocket_block_1.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_pocket_block_2.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_pocket_block_3.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/prismatic_pocket_block_4.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/prismatic_slotted_plate_1.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/prismatic_slotted_plate_2.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/prismatic_slotted_plate_3.stl | SHA256, Geometry envelope or structural counts
G | 665711 B | fixtures/large_scale_benchmark/rocker-arm.obj | SHA256, Geometry envelope or structural counts
G | 53858 B | fixtures/large_scale_benchmark/scans/LBM-001_scan.ply | SHA256, Geometry envelope or structural counts
G | 61339 B | fixtures/large_scale_benchmark/scans/LBM-002_scan.ply | SHA256, Geometry envelope or structural counts
G | 57610 B | fixtures/large_scale_benchmark/scans/LBM-003_scan.ply | SHA256, Geometry envelope or structural counts
G | 57643 B | fixtures/large_scale_benchmark/scans/LBM-004_scan.ply | SHA256, Geometry envelope or structural counts
G | 60628 B | fixtures/large_scale_benchmark/scans/LBM-005_scan.ply | SHA256, Geometry envelope or structural counts
G | 64043 B | fixtures/large_scale_benchmark/scans/LBM-006_scan.ply | SHA256, Geometry envelope or structural counts
G | 56456 B | fixtures/large_scale_benchmark/scans/LBM-007_scan.ply | SHA256, Geometry envelope or structural counts
G | 59518 B | fixtures/large_scale_benchmark/scans/LBM-008_scan.ply | SHA256, Geometry envelope or structural counts
G | 59648 B | fixtures/large_scale_benchmark/scans/LBM-009_scan.ply | SHA256, Geometry envelope or structural counts
G | 63234 B | fixtures/large_scale_benchmark/scans/LBM-010_scan.ply | SHA256, Geometry envelope or structural counts
G | 56864 B | fixtures/large_scale_benchmark/scans/LBM-011_scan.ply | SHA256, Geometry envelope or structural counts
G | 59744 B | fixtures/large_scale_benchmark/scans/LBM-012_scan.ply | SHA256, Geometry envelope or structural counts
G | 57896 B | fixtures/large_scale_benchmark/scans/LBM-013_scan.ply | SHA256, Geometry envelope or structural counts
G | 60492 B | fixtures/large_scale_benchmark/scans/LBM-014_scan.ply | SHA256, Geometry envelope or structural counts
G | 63680 B | fixtures/large_scale_benchmark/scans/LBM-015_scan.ply | SHA256, Geometry envelope or structural counts
G | 59124 B | fixtures/large_scale_benchmark/scans/LBM-016_scan.ply | SHA256, Geometry envelope or structural counts
G | 56750 B | fixtures/large_scale_benchmark/scans/LBM-017_scan.ply | SHA256, Geometry envelope or structural counts
G | 60334 B | fixtures/large_scale_benchmark/scans/LBM-018_scan.ply | SHA256, Geometry envelope or structural counts
G | 57030 B | fixtures/large_scale_benchmark/scans/LBM-019_scan.ply | SHA256, Geometry envelope or structural counts
G | 60430 B | fixtures/large_scale_benchmark/scans/LBM-020_scan.ply | SHA256, Geometry envelope or structural counts
G | 56329 B | fixtures/large_scale_benchmark/scans/LBM-021_scan.ply | SHA256, Geometry envelope or structural counts
G | 63868 B | fixtures/large_scale_benchmark/scans/LBM-022_scan.ply | SHA256, Geometry envelope or structural counts
G | 59625 B | fixtures/large_scale_benchmark/scans/LBM-023_scan.ply | SHA256, Geometry envelope or structural counts
G | 56997 B | fixtures/large_scale_benchmark/scans/LBM-024_scan.ply | SHA256, Geometry envelope or structural counts
G | 59142 B | fixtures/large_scale_benchmark/scans/LBM-025_scan.ply | SHA256, Geometry envelope or structural counts
G | 52963 B | fixtures/large_scale_benchmark/scans/LBM-026_scan.ply | SHA256, Geometry envelope or structural counts
G | 55630 B | fixtures/large_scale_benchmark/scans/LBM-027_scan.ply | SHA256, Geometry envelope or structural counts
G | 58927 B | fixtures/large_scale_benchmark/scans/LBM-028_scan.ply | SHA256, Geometry envelope or structural counts
G | 59413 B | fixtures/large_scale_benchmark/scans/LBM-029_scan.ply | SHA256, Geometry envelope or structural counts
G | 55743 B | fixtures/large_scale_benchmark/scans/LBM-030_scan.ply | SHA256, Geometry envelope or structural counts
G | 56159 B | fixtures/large_scale_benchmark/scans/LBM-031_scan.ply | SHA256, Geometry envelope or structural counts
G | 59513 B | fixtures/large_scale_benchmark/scans/LBM-032_scan.ply | SHA256, Geometry envelope or structural counts
G | 60082 B | fixtures/large_scale_benchmark/scans/LBM-033_scan.ply | SHA256, Geometry envelope or structural counts
G | 56496 B | fixtures/large_scale_benchmark/scans/LBM-034_scan.ply | SHA256, Geometry envelope or structural counts
G | 58770 B | fixtures/large_scale_benchmark/scans/LBM-035_scan.ply | SHA256, Geometry envelope or structural counts
G | 59440 B | fixtures/large_scale_benchmark/scans/LBM-036_scan.ply | SHA256, Geometry envelope or structural counts
G | 63260 B | fixtures/large_scale_benchmark/scans/LBM-037_scan.ply | SHA256, Geometry envelope or structural counts
G | 54283 B | fixtures/large_scale_benchmark/scans/LBM-038_scan.ply | SHA256, Geometry envelope or structural counts
G | 57346 B | fixtures/large_scale_benchmark/scans/LBM-039_scan.ply | SHA256, Geometry envelope or structural counts
G | 59486 B | fixtures/large_scale_benchmark/scans/LBM-040_scan.ply | SHA256, Geometry envelope or structural counts
G | 57264 B | fixtures/large_scale_benchmark/scans/LBM-041_scan.ply | SHA256, Geometry envelope or structural counts
G | 55592 B | fixtures/large_scale_benchmark/scans/LBM-042_scan.ply | SHA256, Geometry envelope or structural counts
G | 56803 B | fixtures/large_scale_benchmark/scans/LBM-043_scan.ply | SHA256, Geometry envelope or structural counts
G | 59242 B | fixtures/large_scale_benchmark/scans/LBM-044_scan.ply | SHA256, Geometry envelope or structural counts
G | 57288 B | fixtures/large_scale_benchmark/scans/LBM-045_scan.ply | SHA256, Geometry envelope or structural counts
G | 62415 B | fixtures/large_scale_benchmark/scans/LBM-046_scan.ply | SHA256, Geometry envelope or structural counts
G | 59056 B | fixtures/large_scale_benchmark/scans/LBM-047_scan.ply | SHA256, Geometry envelope or structural counts
G | 54493 B | fixtures/large_scale_benchmark/scans/LBM-048_scan.ply | SHA256, Geometry envelope or structural counts
G | 59191 B | fixtures/large_scale_benchmark/scans/LBM-049_scan.ply | SHA256, Geometry envelope or structural counts
G | 55437 B | fixtures/large_scale_benchmark/scans/LBM-050_scan.ply | SHA256, Geometry envelope or structural counts
G | 53562 B | fixtures/large_scale_benchmark/scans/LBM-051_scan.ply | SHA256, Geometry envelope or structural counts
G | 57215 B | fixtures/large_scale_benchmark/scans/LBM-052_scan.ply | SHA256, Geometry envelope or structural counts
G | 60087 B | fixtures/large_scale_benchmark/scans/LBM-053_scan.ply | SHA256, Geometry envelope or structural counts
G | 60114 B | fixtures/large_scale_benchmark/scans/LBM-054_scan.ply | SHA256, Geometry envelope or structural counts
G | 57087 B | fixtures/large_scale_benchmark/scans/LBM-055_scan.ply | SHA256, Geometry envelope or structural counts
G | 60619 B | fixtures/large_scale_benchmark/scans/LBM-056_scan.ply | SHA256, Geometry envelope or structural counts
G | 56396 B | fixtures/large_scale_benchmark/scans/LBM-057_scan.ply | SHA256, Geometry envelope or structural counts
G | 59631 B | fixtures/large_scale_benchmark/scans/LBM-058_scan.ply | SHA256, Geometry envelope or structural counts
G | 62950 B | fixtures/large_scale_benchmark/scans/LBM-059_scan.ply | SHA256, Geometry envelope or structural counts
G | 59523 B | fixtures/large_scale_benchmark/scans/LBM-060_scan.ply | SHA256, Geometry envelope or structural counts
G | 57154 B | fixtures/large_scale_benchmark/scans/LBM-061_scan.ply | SHA256, Geometry envelope or structural counts
G | 64570 B | fixtures/large_scale_benchmark/scans/LBM-062_scan.ply | SHA256, Geometry envelope or structural counts
G | 56880 B | fixtures/large_scale_benchmark/scans/LBM-063_scan.ply | SHA256, Geometry envelope or structural counts
G | 59229 B | fixtures/large_scale_benchmark/scans/LBM-064_scan.ply | SHA256, Geometry envelope or structural counts
G | 59803 B | fixtures/large_scale_benchmark/scans/LBM-065_scan.ply | SHA256, Geometry envelope or structural counts
G | 53918 B | fixtures/large_scale_benchmark/scans/LBM-066_scan.ply | SHA256, Geometry envelope or structural counts
G | 53875 B | fixtures/large_scale_benchmark/scans/LBM-067_scan.ply | SHA256, Geometry envelope or structural counts
G | 64707 B | fixtures/large_scale_benchmark/scans/LBM-068_scan.ply | SHA256, Geometry envelope or structural counts
G | 55015 B | fixtures/large_scale_benchmark/scans/LBM-069_scan.ply | SHA256, Geometry envelope or structural counts
G | 58614 B | fixtures/large_scale_benchmark/scans/LBM-070_scan.ply | SHA256, Geometry envelope or structural counts
G | 58714 B | fixtures/large_scale_benchmark/scans/LBM-071_scan.ply | SHA256, Geometry envelope or structural counts
G | 70681 B | fixtures/large_scale_benchmark/scans/LBM-072_scan.ply | SHA256, Geometry envelope or structural counts
G | 59561 B | fixtures/large_scale_benchmark/scans/LBM-073_scan.ply | SHA256, Geometry envelope or structural counts
G | 65407 B | fixtures/large_scale_benchmark/scans/LBM-074_scan.ply | SHA256, Geometry envelope or structural counts
G | 55125 B | fixtures/large_scale_benchmark/scans/LBM-075_scan.ply | SHA256, Geometry envelope or structural counts
G | 55189 B | fixtures/large_scale_benchmark/scans/LBM-076_scan.ply | SHA256, Geometry envelope or structural counts
G | 58675 B | fixtures/large_scale_benchmark/scans/LBM-077_scan.ply | SHA256, Geometry envelope or structural counts
G | 56060 B | fixtures/large_scale_benchmark/scans/LBM-078_scan.ply | SHA256, Geometry envelope or structural counts
G | 55629 B | fixtures/large_scale_benchmark/scans/LBM-079_scan.ply | SHA256, Geometry envelope or structural counts
G | 58973 B | fixtures/large_scale_benchmark/scans/LBM-080_scan.ply | SHA256, Geometry envelope or structural counts
G | 57577 B | fixtures/large_scale_benchmark/scans/LBM-081_scan.ply | SHA256, Geometry envelope or structural counts
G | 60565 B | fixtures/large_scale_benchmark/scans/LBM-082_scan.ply | SHA256, Geometry envelope or structural counts
G | 58016 B | fixtures/large_scale_benchmark/scans/LBM-083_scan.ply | SHA256, Geometry envelope or structural counts
G | 62442 B | fixtures/large_scale_benchmark/scans/LBM-084_scan.ply | SHA256, Geometry envelope or structural counts
G | 59522 B | fixtures/large_scale_benchmark/scans/LBM-085_scan.ply | SHA256, Geometry envelope or structural counts
G | 59069 B | fixtures/large_scale_benchmark/scans/LBM-086_scan.ply | SHA256, Geometry envelope or structural counts
G | 55347 B | fixtures/large_scale_benchmark/scans/LBM-087_scan.ply | SHA256, Geometry envelope or structural counts
G | 56218 B | fixtures/large_scale_benchmark/scans/LBM-088_scan.ply | SHA256, Geometry envelope or structural counts
G | 59083 B | fixtures/large_scale_benchmark/scans/LBM-089_scan.ply | SHA256, Geometry envelope or structural counts
G | 59848 B | fixtures/large_scale_benchmark/scans/LBM-090_scan.ply | SHA256, Geometry envelope or structural counts
G | 55959 B | fixtures/large_scale_benchmark/scans/LBM-091_scan.ply | SHA256, Geometry envelope or structural counts
G | 59052 B | fixtures/large_scale_benchmark/scans/LBM-092_scan.ply | SHA256, Geometry envelope or structural counts
G | 56381 B | fixtures/large_scale_benchmark/scans/LBM-093_scan.ply | SHA256, Geometry envelope or structural counts
G | 58458 B | fixtures/large_scale_benchmark/scans/LBM-094_scan.ply | SHA256, Geometry envelope or structural counts
G | 56008 B | fixtures/large_scale_benchmark/scans/LBM-095_scan.ply | SHA256, Geometry envelope or structural counts
G | 58134 B | fixtures/large_scale_benchmark/scans/LBM-096_scan.ply | SHA256, Geometry envelope or structural counts
G | 57879 B | fixtures/large_scale_benchmark/scans/LBM-097_scan.ply | SHA256, Geometry envelope or structural counts
G | 59621 B | fixtures/large_scale_benchmark/scans/LBM-098_scan.ply | SHA256, Geometry envelope or structural counts
G | 55220 B | fixtures/large_scale_benchmark/scans/LBM-099_scan.ply | SHA256, Geometry envelope or structural counts
G | 58590 B | fixtures/large_scale_benchmark/scans/LBM-100_scan.ply | SHA256, Geometry envelope or structural counts
G | 59574 B | fixtures/large_scale_benchmark/scans/LBM-101_scan.ply | SHA256, Geometry envelope or structural counts
G | 55719 B | fixtures/large_scale_benchmark/scans/LBM-102_scan.ply | SHA256, Geometry envelope or structural counts
G | 62804 B | fixtures/large_scale_benchmark/scans/LBM-103_scan.ply | SHA256, Geometry envelope or structural counts
G | 54339 B | fixtures/large_scale_benchmark/scans/LBM-104_scan.ply | SHA256, Geometry envelope or structural counts
G | 58533 B | fixtures/large_scale_benchmark/scans/LBM-105_scan.ply | SHA256, Geometry envelope or structural counts
G | 44584 B | fixtures/large_scale_benchmark/scans/LBM-106_scan.ply | SHA256, Geometry envelope or structural counts
G | 47440 B | fixtures/large_scale_benchmark/scans/LBM-107_scan.ply | SHA256, Geometry envelope or structural counts
G | 57164 B | fixtures/large_scale_benchmark/scans/LBM-108_scan.ply | SHA256, Geometry envelope or structural counts
G | 65195 B | fixtures/large_scale_benchmark/scans/LBM-109_scan.ply | SHA256, Geometry envelope or structural counts
G | 42060 B | fixtures/large_scale_benchmark/scans/LBM-110_scan.ply | SHA256, Geometry envelope or structural counts
G | 48620 B | fixtures/large_scale_benchmark/scans/LBM-111_scan.ply | SHA256, Geometry envelope or structural counts
G | 46061 B | fixtures/large_scale_benchmark/scans/LBM-112_scan.ply | SHA256, Geometry envelope or structural counts
G | 58723 B | fixtures/large_scale_benchmark/scans/LBM-113_scan.ply | SHA256, Geometry envelope or structural counts
G | 49783 B | fixtures/large_scale_benchmark/scans/LBM-114_scan.ply | SHA256, Geometry envelope or structural counts
G | 35366 B | fixtures/large_scale_benchmark/scans/LBM-115_scan.ply | SHA256, Geometry envelope or structural counts
G | 47382 B | fixtures/large_scale_benchmark/scans/LBM-116_scan.ply | SHA256, Geometry envelope or structural counts
G | 66877 B | fixtures/large_scale_benchmark/scans/LBM-117_scan.ply | SHA256, Geometry envelope or structural counts
G | 43865 B | fixtures/large_scale_benchmark/scans/LBM-118_scan.ply | SHA256, Geometry envelope or structural counts
G | 39480 B | fixtures/large_scale_benchmark/scans/LBM-119_scan.ply | SHA256, Geometry envelope or structural counts
G | 66690 B | fixtures/large_scale_benchmark/scans/LBM-120_scan.ply | SHA256, Geometry envelope or structural counts
G | 285329 B | fixtures/large_scale_benchmark/screwdriver.ply | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/sheet_l_bracket_1.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/sheet_l_bracket_2.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/sheet_l_bracket_3.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/sheet_l_bracket_4.stl | SHA256, Geometry envelope or structural counts
G | 26484 B | fixtures/large_scale_benchmark/sheet_l_bracket_5.stl | SHA256, Geometry envelope or structural counts
G | 51484 B | fixtures/large_scale_benchmark/sheet_stamped_plate_1.stl | SHA256, Geometry envelope or structural counts
G | 51484 B | fixtures/large_scale_benchmark/sheet_stamped_plate_2.stl | SHA256, Geometry envelope or structural counts
G | 51484 B | fixtures/large_scale_benchmark/sheet_stamped_plate_3.stl | SHA256, Geometry envelope or structural counts
G | 76884 B | fixtures/large_scale_benchmark/sheet_stamped_plate_4.stl | SHA256, Geometry envelope or structural counts
G | 61284 B | fixtures/large_scale_benchmark/sheet_stamped_plate_5.stl | SHA256, Geometry envelope or structural counts
G | 51484 B | fixtures/large_scale_benchmark/sheet_stamped_plate_6.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/sheet_u_channel_1.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/sheet_u_channel_2.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/sheet_u_channel_3.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/sheet_u_channel_4.stl | SHA256, Geometry envelope or structural counts
G | 1484 B | fixtures/large_scale_benchmark/sheet_u_channel_5.stl | SHA256, Geometry envelope or structural counts
G | 330624 B | fixtures/large_scale_benchmark/spot.obj | SHA256, Geometry envelope or structural counts
G | 155800 B | fixtures/large_scale_benchmark/suzanne.ply | SHA256, Geometry envelope or structural counts
G | 51884 B | fixtures/large_scale_benchmark/symmetric_bracket_1.stl | SHA256, Geometry envelope or structural counts
G | 51884 B | fixtures/large_scale_benchmark/symmetric_bracket_2.stl | SHA256, Geometry envelope or structural counts
G | 51884 B | fixtures/large_scale_benchmark/symmetric_bracket_3.stl | SHA256, Geometry envelope or structural counts
G | 51884 B | fixtures/large_scale_benchmark/symmetric_bracket_4.stl | SHA256, Geometry envelope or structural counts
G | 51884 B | fixtures/large_scale_benchmark/symmetric_bracket_5.stl | SHA256, Geometry envelope or structural counts
G | 102084 B | fixtures/large_scale_benchmark/symmetric_shaft_clamp_1.stl | SHA256, Geometry envelope or structural counts
G | 105084 B | fixtures/large_scale_benchmark/symmetric_shaft_clamp_2.stl | SHA256, Geometry envelope or structural counts
G | 101084 B | fixtures/large_scale_benchmark/symmetric_shaft_clamp_3.stl | SHA256, Geometry envelope or structural counts
G | 104284 B | fixtures/large_scale_benchmark/symmetric_shaft_clamp_4.stl | SHA256, Geometry envelope or structural counts
G | 101884 B | fixtures/large_scale_benchmark/symmetric_shaft_clamp_5.stl | SHA256, Geometry envelope or structural counts
G | 50284 B | fixtures/large_scale_benchmark/symmetric_spur_gear_1.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/symmetric_spur_gear_2.stl | SHA256, Geometry envelope or structural counts
G | 50284 B | fixtures/large_scale_benchmark/symmetric_spur_gear_3.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/symmetric_spur_gear_4.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/symmetric_spur_gear_5.stl | SHA256, Geometry envelope or structural counts
G | 50484 B | fixtures/large_scale_benchmark/symmetric_spur_gear_6.stl | SHA256, Geometry envelope or structural counts
G | 44784 B | fixtures/large_scale_benchmark/teapot.stl | SHA256, Geometry envelope or structural counts
G | 16007 B | fixtures/large_scale_benchmark/tube.obj | SHA256, Geometry envelope or structural counts
G | 7349 B | fixtures/large_scale_benchmark/wallhole.obj | SHA256, Geometry envelope or structural counts
G | 40046 B | fixtures/large_scale_benchmark/woody.obj | SHA256, Geometry envelope or structural counts
G | 3013 B | fixtures/make_bracket.py | SHA256, Python AST, Python compiler
G | 1194 B | fixtures/make_plate.py | SHA256, Python AST, Python compiler
G | 1401 B | fixtures/make_sleeve.py | SHA256, Python AST, Python compiler
G | 6403 B | fixtures/open_benchmark_scans_registry.json | SHA256, JSON structure
G | 13084 B | fixtures/real_scans/20mm-xyz-cube.stl | SHA256, Geometry envelope or structural counts
G | 3033235 B | fixtures/real_scans/bunny.ply | SHA256, Geometry envelope or structural counts
G | 326682 B | fixtures/real_scans/casting.off | SHA256, Geometry envelope or structural counts
G | 639979 B | fixtures/real_scans/chair_model.obj | SHA256, Geometry envelope or structural counts
G | 322184 B | fixtures/real_scans/conrod.stl | SHA256, Geometry envelope or structural counts
G | 1079764 B | fixtures/real_scans/cycloidal.ply | SHA256, Geometry envelope or structural counts
G | 272180 B | fixtures/real_scans/fandisk.ply | SHA256, Geometry envelope or structural counts
G | 33104156 B | fixtures/real_scans/fandisk.step | SHA256, Geometry envelope or structural counts
G | 173884 B | fixtures/real_scans/featuretype.stl | SHA256, Geometry envelope or structural counts
G | 50463 B | fixtures/real_scans/fuze.ply | SHA256, Geometry envelope or structural counts
G | 252730 B | fixtures/real_scans/greek_helmet.obj | SHA256, Geometry envelope or structural counts
G | 86196 B | fixtures/real_scans/many_small_holes.ply | SHA256, Geometry envelope or structural counts
G | 5649 B | fixtures/real_scans/mirror.ply | SHA256, Geometry envelope or structural counts
G | 380 B | fixtures/real_scans/multi.ply | SHA256, Geometry envelope or structural counts
G | 15197 B | fixtures/real_scans/non_manif_hole.ply | SHA256, Geometry envelope or structural counts
G | 163184 B | fixtures/real_scans/octagonal_pocket.stl | SHA256, Geometry envelope or structural counts
G | 285329 B | fixtures/real_scans/screwdriver.ply | SHA256, Geometry envelope or structural counts
G | 155800 B | fixtures/real_scans/suzanne.ply | SHA256, Geometry envelope or structural counts
G | 44784 B | fixtures/real_scans/teapot.stl | SHA256, Geometry envelope or structural counts
G | 16007 B | fixtures/real_scans/tube.obj | SHA256, Geometry envelope or structural counts
G | 7349 B | fixtures/real_scans/wallhole.obj | SHA256, Geometry envelope or structural counts
G | 677 B | fixtures/sample_cad_ir.json | SHA256, JSON structure
G | 169123 B | fixtures/strict_large_benchmark_registry.json | SHA256, JSON structure
G | 114313 B | fixtures/synthetic_angle_bracket.ply | SHA256, Geometry envelope or structural counts
G | 196481 B | fixtures/synthetic_annular_sleeve.ply | SHA256, Geometry envelope or structural counts
G | 165229 B | fixtures/synthetic_four_hole_plate.ply | SHA256, Geometry envelope or structural counts
```

</details>

<details><summary>installer · 1 souborů</summary>

```text
G | 2305 B | installer/nsis/installer.nsi | SHA256, UTF-8
```

</details>

<details><summary>Kořen repozitáře · 25 souborů</summary>

```text
G | 53248 B | .coverage | SHA256, Presence and byte length
G | 2067 B | .gitignore | SHA256, UTF-8
G | 812 B | .local-ai.toml | SHA256, TOML structure
G | 5981 B | AGENTS.md | SHA256, UTF-8, Relative Markdown links
G | 1016 B | Dockerfile | SHA256, UTF-8
G | 31044 B | PACKAGE_SHA256_MANIFEST.json | SHA256, JSON structure
G | 9244 B | README.md | SHA256, UTF-8, Relative Markdown links
G | 2110 B | README_STAGE6_HANDOFF.md | SHA256, UTF-8, Relative Markdown links
G | 27738 B | SHA256SUMS.txt | SHA256, UTF-8
G | 5848 B | demo_design_around.py | SHA256, Python AST, Python compiler
G | 7298 B | demo_frame_registration.py | SHA256, Python AST, Python compiler
G | 5974 B | demo_sleeve_stage6.py | SHA256, Python AST, Python compiler
G | 5884 B | demo_workspace_backup.py | SHA256, Python AST, Python compiler
G | 602 B | opencode.json | SHA256, JSON structure
G | 732 B | package-lock.json | SHA256, JSON structure
G | 295 B | package.json | SHA256, JSON structure
G | 29955 B | plán.md | SHA256, UTF-8, Relative Markdown links
G | 4491 B | pyproject.toml | SHA256, TOML structure
G | 2547 B | scripts_run_test_shards.py | SHA256, Python AST, Python compiler
G | 2547 B | scripts_run_test_shards_stage5.py | SHA256, Python AST, Python compiler
G | 2547 B | scripts_run_test_shards_stage6.py | SHA256, Python AST, Python compiler
G | 80016 B | specifikace.md | SHA256, UTF-8, Relative Markdown links
G | 337 B | tsconfig.build.json | SHA256, JSON structure
G | 273 B | tsconfig.json | SHA256, JSON structure
G | 144979 B | uv.lock | SHA256, TOML structure
```

</details>

<details><summary>packaging · 1 souborů</summary>

```text
U | 2088 B | packaging/scan2cad-server.spec | SHA256, Python AST, Python compiler
```

</details>

<details><summary>pcvr · 33 souborů</summary>

```text
G | 300 B | pcvr/.gitignore | SHA256, UTF-8
G | 6361 B | pcvr/Assets/Scan2CAD/Editor/QuestPcvrBuild.cs | SHA256, UTF-8
G | 27384 B | pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs | SHA256, UTF-8
G | 9432 B | pcvr/Assets/Scan2CAD/Quest3DCropBox.cs | SHA256, UTF-8
G | 3397 B | pcvr/Assets/Scan2CAD/QuestAlignmentControls.cs | SHA256, UTF-8
G | 1600 B | pcvr/Assets/Scan2CAD/QuestCalibrationSettings.cs | SHA256, UTF-8
G | 29817 B | pcvr/Assets/Scan2CAD/QuestCaptureBridge.cs | SHA256, UTF-8
G | 8079 B | pcvr/Assets/Scan2CAD/QuestCaptureHud.cs | SHA256, UTF-8
G | 4651 B | pcvr/Assets/Scan2CAD/QuestDirectModeler.cs | SHA256, UTF-8
G | 8132 B | pcvr/Assets/Scan2CAD/QuestFeatureLineOverlay.cs | SHA256, UTF-8
G | 10953 B | pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs | SHA256, UTF-8
G | 4732 B | pcvr/Assets/Scan2CAD/QuestInHandCapture.cs | SHA256, UTF-8
G | 1886 B | pcvr/Assets/Scan2CAD/QuestMarkerConfig.cs | SHA256, UTF-8
G | 1403 B | pcvr/Assets/Scan2CAD/QuestPassthroughOcclusion.cs | SHA256, UTF-8
G | 5165 B | pcvr/Assets/Scan2CAD/QuestPointBrush.cs | SHA256, UTF-8
G | 10617 B | pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs | SHA256, UTF-8
G | 21217 B | pcvr/Assets/Scan2CAD/QuestRealtimeStreamer.cs | SHA256, UTF-8
G | 2877 B | pcvr/Assets/Scan2CAD/QuestSessionBootstrap.cs | SHA256, UTF-8
G | 9834 B | pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs | SHA256, UTF-8
G | 5933 B | pcvr/Assets/Scan2CAD/QuestStudioOrchestrator.cs | SHA256, UTF-8
G | 1773 B | pcvr/Assets/Scan2CAD/QuestTaglessAnchor.cs | SHA256, UTF-8
G | 4414 B | pcvr/Assets/Scan2CAD/QuestUndoManager.cs | SHA256, UTF-8
G | 6996 B | pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs | SHA256, UTF-8
G | 6926 B | pcvr/Assets/Scan2CAD/QuestVrHudPointer.cs | SHA256, UTF-8
G | 14774 B | pcvr/Assets/Scan2CAD/QuestVrModelViewport.cs | SHA256, UTF-8
G | 33849 B | pcvr/Assets/Scan2CAD/QuestVrWorkspace.cs | SHA256, UTF-8
G | 4993 B | pcvr/Assets/Scan2CAD/QuestWristMenu.cs | SHA256, UTF-8
G | 2646 B | pcvr/Assets/Scan2CAD/Shaders/DeviationHeatmap.shader | SHA256, Presence and byte length
G | 1539 B | pcvr/Assets/Scan2CAD/Shaders/PointCloud.shader | SHA256, Presence and byte length
G | 1463 B | pcvr/Assets/Scan2CAD/Shaders/Surface.shader | SHA256, Presence and byte length
G | 421 B | pcvr/Packages/manifest.json | SHA256, JSON structure
G | 87 B | pcvr/ProjectSettings/ProjectVersion.txt | SHA256, UTF-8
G | 19707 B | pcvr/README.md | SHA256, UTF-8, Relative Markdown links
```

</details>

<details><summary>reports · 5 souborů</summary>

```text
G | 15015 B | reports/acceptance_report.json | SHA256, JSON structure
G | 3316 B | reports/audit2_release_gate_current.json | SHA256, JSON structure
G | 2601 B | reports/audit3_release_gate.json | SHA256, JSON structure
G | 1189 B | reports/benchmark_16gb_models.json | SHA256, JSON structure
G | 17505 B | reports/geometry_acceptance_report.json | SHA256, JSON structure
```

</details>

<details><summary>scan2cad_recovery · 161 souborů</summary>

```text
G | 101 B | scan2cad_recovery/__init__.py | SHA256, Python AST, Python compiler
G | 17291 B | scan2cad_recovery/acceptance_validator.py | SHA256, Python AST, Python compiler
G | 7067 B | scan2cad_recovery/analysis_worker.py | SHA256, Python AST, Python compiler
G | 188247 B | scan2cad_recovery/api.py | SHA256, Python AST, Python compiler
G | 3366 B | scan2cad_recovery/artifact_registry.py | SHA256, Python AST, Python compiler
G | 4446 B | scan2cad_recovery/assembly_separator.py | SHA256, Python AST, Python compiler
G | 10667 B | scan2cad_recovery/audit.py | SHA256, Python AST, Python compiler
G | 14654 B | scan2cad_recovery/auto_cleaning.py | SHA256, Python AST, Python compiler
G | 11011 B | scan2cad_recovery/auto_family_classifier.py | SHA256, Python AST, Python compiler
G | 15749 B | scan2cad_recovery/auto_surfacing.py | SHA256, Python AST, Python compiler
G | 8617 B | scan2cad_recovery/autotune.py | SHA256, Python AST, Python compiler
G | 2221 B | scan2cad_recovery/bracket_geometry.py | SHA256, Python AST, Python compiler
G | 5535 B | scan2cad_recovery/cad_bridge.py | SHA256, Python AST, Python compiler
G | 34464 B | scan2cad_recovery/cad_compiler.py | SHA256, Python AST, Python compiler
G | 15655 B | scan2cad_recovery/cad_copilot.py | SHA256, Python AST, Python compiler
G | 12586 B | scan2cad_recovery/cad_sketcher.py | SHA256, Python AST, Python compiler
G | 19180 B | scan2cad_recovery/cad_worker.py | SHA256, Python AST, Python compiler
G | 4465 B | scan2cad_recovery/calibration.py | SHA256, Python AST, Python compiler
G | 1174 B | scan2cad_recovery/cam_toolpath_generator.py | SHA256, Python AST, Python compiler
G | 21502 B | scan2cad_recovery/candidate_change.py | SHA256, Python AST, Python compiler
G | 1698 B | scan2cad_recovery/candidate_comparison.py | SHA256, Python AST, Python compiler
G | 5373 B | scan2cad_recovery/class_a_surfacing.py | SHA256, Python AST, Python compiler
G | 1836 B | scan2cad_recovery/cleaning_proposal.py | SHA256, Python AST, Python compiler
G | 11006 B | scan2cad_recovery/cli.py | SHA256, Python AST, Python compiler
G | 6883 B | scan2cad_recovery/cmm_inspector.py | SHA256, Python AST, Python compiler
G | 7417 B | scan2cad_recovery/conpty_terminal.py | SHA256, Python AST, Python compiler
G | 44550 B | scan2cad_recovery/constraint_engine.py | SHA256, Python AST, Python compiler
G | 6894 B | scan2cad_recovery/constraint_graph_solver.py | SHA256, Python AST, Python compiler
G | 14677 B | scan2cad_recovery/contracts.py | SHA256, Python AST, Python compiler
G | 3229 B | scan2cad_recovery/daemon_worker.py | SHA256, Python AST, Python compiler
G | 2236 B | scan2cad_recovery/data_paths.py | SHA256, Python AST, Python compiler
G | 16912 B | scan2cad_recovery/design_api.py | SHA256, Python AST, Python compiler
G | 13558 B | scan2cad_recovery/design_around.py | SHA256, Python AST, Python compiler
G | 3937 B | scan2cad_recovery/design_geometry_worker.py | SHA256, Python AST, Python compiler
G | 9507 B | scan2cad_recovery/design_intent_engine.py | SHA256, Python AST, Python compiler
G | 7045 B | scan2cad_recovery/design_worker.py | SHA256, Python AST, Python compiler
G | 6219 B | scan2cad_recovery/dfm_analyzer.py | SHA256, Python AST, Python compiler
G | 19253 B | scan2cad_recovery/drawing_generator.py | SHA256, Python AST, Python compiler
G | 14276 B | scan2cad_recovery/dxf_exporter.py | SHA256, Python AST, Python compiler
G | 4128 B | scan2cad_recovery/fast_cad_engine.py | SHA256, Python AST, Python compiler
G | 6972 B | scan2cad_recovery/feature_extractor.py | SHA256, Python AST, Python compiler
G | 12944 B | scan2cad_recovery/feature_standardizer.py | SHA256, Python AST, Python compiler
G | 10206 B | scan2cad_recovery/feature_tree_exporter.py | SHA256, Python AST, Python compiler
G | 10505 B | scan2cad_recovery/flange_geometry.py | SHA256, Python AST, Python compiler
G | 7015 B | scan2cad_recovery/frame_registration.py | SHA256, Python AST, Python compiler
G | 15548 B | scan2cad_recovery/gdt_engine.py | SHA256, Python AST, Python compiler
G | 158004 B | scan2cad_recovery/general_reconstruction.py | SHA256, Python AST, Python compiler
G | 11453 B | scan2cad_recovery/generic_brep_reconstruction.py | SHA256, Python AST, Python compiler
G | 9502 B | scan2cad_recovery/geometric_segmenter.py | SHA256, Python AST, Python compiler
G | 13286 B | scan2cad_recovery/geometry.py | SHA256, Python AST, Python compiler
G | 25610 B | scan2cad_recovery/geometry_evidence.py | SHA256, Python AST, Python compiler
G | 5376 B | scan2cad_recovery/gpu_implicit.py | SHA256, Python AST, Python compiler
G | 15297 B | scan2cad_recovery/gpu_metrology.py | SHA256, Python AST, Python compiler
G | 39690 B | scan2cad_recovery/gpu_pointcloud.py | SHA256, Python AST, Python compiler
G | 19845 B | scan2cad_recovery/gpu_ransac.py | SHA256, Python AST, Python compiler
G | 560 B | scan2cad_recovery/gpu_runtime.py | SHA256, Python AST, Python compiler
G | 14996 B | scan2cad_recovery/gpu_scheduler.py | SHA256, Python AST, Python compiler
G | 3534 B | scan2cad_recovery/hand_segmentation.py | SHA256, Python AST, Python compiler
G | 6269 B | scan2cad_recovery/heatmap_generator.py | SHA256, Python AST, Python compiler
G | 37756 B | scan2cad_recovery/importers.py | SHA256, Python AST, Python compiler
G | 6379 B | scan2cad_recovery/job_objects.py | SHA256, Python AST, Python compiler
G | 1212 B | scan2cad_recovery/launcher.py | SHA256, Python AST, Python compiler
G | 3502 B | scan2cad_recovery/learned_denoiser.py | SHA256, Python AST, Python compiler
G | 7903 B | scan2cad_recovery/llm_copilot.py | SHA256, Python AST, Python compiler
G | 1298 B | scan2cad_recovery/mcp_preview.py | SHA256, Python AST, Python compiler
G | 344614 B | scan2cad_recovery/mcp_server.py | SHA256, Python AST, Python compiler
G | 18160 B | scan2cad_recovery/mesh_acceleration.py | SHA256, Python AST, Python compiler
G | 5310 B | scan2cad_recovery/mesh_components.py | SHA256, Python AST, Python compiler
G | 4391 B | scan2cad_recovery/mesh_quality_budget.py | SHA256, Python AST, Python compiler
G | 25781 B | scan2cad_recovery/mesh_sections.py | SHA256, Python AST, Python compiler
G | 8516 B | scan2cad_recovery/metrology.py | SHA256, Python AST, Python compiler
G | 18623 B | scan2cad_recovery/metrology_benchmark.py | SHA256, Python AST, Python compiler
G | 16521 B | scan2cad_recovery/metrology_report.py | SHA256, Python AST, Python compiler
G | 82232 B | scan2cad_recovery/model_manager.py | SHA256, Python AST, Python compiler
G | 22989 B | scan2cad_recovery/multiscan_registration.py | SHA256, Python AST, Python compiler
G | 66995 B | scan2cad_recovery/multiscan_workflow.py | SHA256, Python AST, Python compiler
G | 2650 B | scan2cad_recovery/neural_family_classifier.py | SHA256, Python AST, Python compiler
G | 2152 B | scan2cad_recovery/neural_point_segmenter.py | SHA256, Python AST, Python compiler
G | 6149 B | scan2cad_recovery/neural_sdf_completer.py | SHA256, Python AST, Python compiler
G | 6325 B | scan2cad_recovery/nurbs_fitter.py | SHA256, Python AST, Python compiler
G | 6335 B | scan2cad_recovery/opencode_bridge.py | SHA256, Python AST, Python compiler
G | 3127 B | scan2cad_recovery/orchestrator.py | SHA256, Python AST, Python compiler
U | 998 B | scan2cad_recovery/package_resources.py | SHA256, Python AST, Python compiler
G | 11186 B | scan2cad_recovery/path_policy.py | SHA256, Python AST, Python compiler
G | 10355 B | scan2cad_recovery/photo_annotations.py | SHA256, Python AST, Python compiler
G | 35287 B | scan2cad_recovery/photo_pose.py | SHA256, Python AST, Python compiler
G | 11524 B | scan2cad_recovery/photo_pose_review.py | SHA256, Python AST, Python compiler
G | 57071 B | scan2cad_recovery/photo_projection.py | SHA256, Python AST, Python compiler
G | 5102 B | scan2cad_recovery/pipe_geometry.py | SHA256, Python AST, Python compiler
G | 14200 B | scan2cad_recovery/planar_patches.py | SHA256, Python AST, Python compiler
G | 9922 B | scan2cad_recovery/pointcloud_octree.py | SHA256, Python AST, Python compiler
G | 21597 B | scan2cad_recovery/pointcloud_surface.py | SHA256, Python AST, Python compiler
G | 9895 B | scan2cad_recovery/preview_worker.py | SHA256, Python AST, Python compiler
G | 4337 B | scan2cad_recovery/process_isolation.py | SHA256, Python AST, Python compiler
G | 16213 B | scan2cad_recovery/quest_calibration.py | SHA256, Python AST, Python compiler
G | 20788 B | scan2cad_recovery/quest_capture.py | SHA256, Python AST, Python compiler
G | 4107 B | scan2cad_recovery/quest_capture_api.py | SHA256, Python AST, Python compiler
G | 10772 B | scan2cad_recovery/quest_dense_preview.py | SHA256, Python AST, Python compiler
G | 3600 B | scan2cad_recovery/quest_fusion.py | SHA256, Python AST, Python compiler
G | 23589 B | scan2cad_recovery/quest_live.py | SHA256, Python AST, Python compiler
G | 7503 B | scan2cad_recovery/quest_marker_tracking.py | SHA256, Python AST, Python compiler
G | 4054 B | scan2cad_recovery/quest_observations.py | SHA256, Python AST, Python compiler
G | 9069 B | scan2cad_recovery/quest_stereo_preview.py | SHA256, Python AST, Python compiler
G | 19127 B | scan2cad_recovery/quest_workspace_api.py | SHA256, Python AST, Python compiler
G | 2185 B | scan2cad_recovery/question_contracts.py | SHA256, Python AST, Python compiler
U | 59 B | scan2cad_recovery/reconstruction/__init__.py | SHA256, Python AST, Python compiler
U | 271 B | scan2cad_recovery/reconstruction/errors.py | SHA256, Python AST, Python compiler
U | 35159 B | scan2cad_recovery/reconstruction/geometric_evidence.py | SHA256, Python AST, Python compiler
U | 13501 B | scan2cad_recovery/reconstruction/mesh_conditioning.py | SHA256, Python AST, Python compiler
G | 6369 B | scan2cad_recovery/reconstruction_checkpoints.py | SHA256, Python AST, Python compiler
G | 3560 B | scan2cad_recovery/reference_photos.py | SHA256, Python AST, Python compiler
G | 26112 B | scan2cad_recovery/release_gate.py | SHA256, Python AST, Python compiler
G | 9110 B | scan2cad_recovery/release_manifest.py | SHA256, Python AST, Python compiler
G | 8987 B | scan2cad_recovery/result_quality.py | SHA256, Python AST, Python compiler
U | 71 B | scan2cad_recovery/routes/__init__.py | SHA256, Python AST, Python compiler
U | 649 B | scan2cad_recovery/routes/context.py | SHA256, Python AST, Python compiler
U | 10359 B | scan2cad_recovery/routes/photos.py | SHA256, Python AST, Python compiler
U | 3888 B | scan2cad_recovery/routes/projects.py | SHA256, Python AST, Python compiler
U | 25529 B | scan2cad_recovery/routes/scans.py | SHA256, Python AST, Python compiler
U | 2064 B | scan2cad_recovery/routes/system.py | SHA256, Python AST, Python compiler
G | 867 B | scan2cad_recovery/runtime_identity.py | SHA256, Python AST, Python compiler
G | 25618 B | scan2cad_recovery/rust_geometry.py | SHA256, Python AST, Python compiler
G | 3365 B | scan2cad_recovery/scale_metadata.py | SHA256, Python AST, Python compiler
G | 1604 B | scan2cad_recovery/scale_transfer.py | SHA256, Python AST, Python compiler
G | 145920 B | scan2cad_recovery/scan2cad_geometry_core.dll | SHA256, Presence and byte length
G | 135656 B | scan2cad_recovery/scan_cleaning.py | SHA256, Python AST, Python compiler
G | 2511 B | scan2cad_recovery/scan_units.py | SHA256, Python AST, Python compiler
G | 3751 B | scan2cad_recovery/scanner_noise_model.py | SHA256, Python AST, Python compiler
G | 8166 B | scan2cad_recovery/section_extractor.py | SHA256, Python AST, Python compiler
G | 2433 B | scan2cad_recovery/server.py | SHA256, Python AST, Python compiler
G | 912 B | scan2cad_recovery/services/__init__.py | SHA256, Python AST, Python compiler
G | 2000 B | scan2cad_recovery/services/cad_service.py | SHA256, Python AST, Python compiler
U | 13303 B | scan2cad_recovery/services/candidate_source_service.py | SHA256, Python AST, Python compiler
G | 1955 B | scan2cad_recovery/services/metrology_service.py | SHA256, Python AST, Python compiler
G | 2157 B | scan2cad_recovery/services/project_service.py | SHA256, Python AST, Python compiler
G | 1618 B | scan2cad_recovery/services/scan_service.py | SHA256, Python AST, Python compiler
G | 2227 B | scan2cad_recovery/shaft_fit_evidence.py | SHA256, Python AST, Python compiler
G | 9690 B | scan2cad_recovery/shaft_geometry.py | SHA256, Python AST, Python compiler
G | 6553 B | scan2cad_recovery/sleeve_geometry.py | SHA256, Python AST, Python compiler
G | 5612 B | scan2cad_recovery/slicer_integration.py | SHA256, Python AST, Python compiler
G | 32314 B | scan2cad_recovery/smart_cad_engine.py | SHA256, Python AST, Python compiler
G | 12021 B | scan2cad_recovery/spline_fitting.py | SHA256, Python AST, Python compiler
G | 866 B | scan2cad_recovery/step_canonicalizer.py | SHA256, Python AST, Python compiler
G | 10332 B | scan2cad_recovery/step_pmi_exporter.py | SHA256, Python AST, Python compiler
G | 15078 B | scan2cad_recovery/store.py | SHA256, Python AST, Python compiler
G | 399 B | scan2cad_recovery/studio_security.py | SHA256, Python AST, Python compiler
G | 5462 B | scan2cad_recovery/symmetry_analysis.py | SHA256, Python AST, Python compiler
G | 11556 B | scan2cad_recovery/symmetry_engine.py | SHA256, Python AST, Python compiler
G | 30921 B | scan2cad_recovery/tessellated_step.py | SHA256, Python AST, Python compiler
G | 7720 B | scan2cad_recovery/threemf_export.py | SHA256, Python AST, Python compiler
G | 2817 B | scan2cad_recovery/triangle_distance.py | SHA256, Python AST, Python compiler
G | 2272 B | scan2cad_recovery/unified_pipeline.py | SHA256, Python AST, Python compiler
G | 30406 B | scan2cad_recovery/universal_cad_reconstruction.py | SHA256, Python AST, Python compiler
G | 6725 B | scan2cad_recovery/upload_guard.py | SHA256, Python AST, Python compiler
G | 14459 B | scan2cad_recovery/viewer_preview.py | SHA256, Python AST, Python compiler
G | 13269 B | scan2cad_recovery/vision_assistant.py | SHA256, Python AST, Python compiler
G | 6381 B | scan2cad_recovery/visual_marking_inspector.py | SHA256, Python AST, Python compiler
G | 927 B | scan2cad_recovery/worker_environment.py | SHA256, Python AST, Python compiler
G | 25158 B | scan2cad_recovery/worker_protocol.py | SHA256, Python AST, Python compiler
G | 28593 B | scan2cad_recovery/workspace_backup.py | SHA256, Python AST, Python compiler
G | 1238 B | scan2cad_recovery/world_transform.py | SHA256, Python AST, Python compiler
```

</details>

<details><summary>scripts · 29 souborů</summary>

```text
G | 5180 B | scripts/audit_data_privacy.py | SHA256, Python AST, Python compiler
G | 2642 B | scripts/benchmark_16gb_models.py | SHA256, Python AST, Python compiler
G | 9785 B | scripts/benchmark_performance.py | SHA256, Python AST, Python compiler
G | 4114 B | scripts/build_pcvr_windows.ps1 | SHA256, UTF-8
G | 11840 B | scripts/build_windows_dist.ps1 | SHA256, UTF-8
G | 4887 B | scripts/create_installer.py | SHA256, Python AST, Python compiler
G | 5957 B | scripts/enrich_release_sbom.py | SHA256, Python AST, Python compiler
G | 45308 B | scripts/fetch_and_generate_large_benchmark_suite.py | SHA256, Python AST, Python compiler
G | 11116 B | scripts/fetch_benchmark_scans.py | SHA256, Python AST, Python compiler
G | 1788 B | scripts/freecad_bridge_addon.py | SHA256, Python AST, Python compiler
G | 13790 B | scripts/generate_before_after_visuals.py | SHA256, Python AST, Python compiler
G | 6823 B | scripts/generate_dependency_manifest.py | SHA256, Python AST, Python compiler
G | 28636 B | scripts/generate_large_benchmark_suite.py | SHA256, Python AST, Python compiler
G | 8925 B | scripts/generate_physical_acceptance_dataset.py | SHA256, Python AST, Python compiler
G | 1451 B | scripts/install_pcvr_opencv.ps1 | SHA256, UTF-8
G | 6747 B | scripts/installer_bootstrap.py | SHA256, Python AST, Python compiler
G | 4098 B | scripts/package_windows.py | SHA256, Python AST, Python compiler
G | 2785 B | scripts/release_artifact_integrity.ps1 | SHA256, UTF-8
G | 1220 B | scripts/run_acceptance_validation.py | SHA256, Python AST, Python compiler
G | 11816 B | scripts/run_cleaning_metrology_benchmark.py | SHA256, Python AST, Python compiler
G | 528 B | scripts/run_cli.py | SHA256, Python AST, Python compiler
G | 15142 B | scripts/run_large_scale_metrology_benchmark.py | SHA256, Python AST, Python compiler
G | 8515 B | scripts/run_local_ci.ps1 | SHA256, UTF-8
G | 172 B | scripts/run_server.py | SHA256, Python AST, Python compiler
G | 45992 B | scripts/run_strict_large_benchmark.py | SHA256, Python AST, Python compiler
G | 3134 B | scripts/setup_cuda_llama_server.ps1 | SHA256, UTF-8
G | 4803 B | scripts/verify_pcvr_backend.py | SHA256, Python AST, Python compiler
G | 6860 B | scripts/verify_pcvr_geometry.py | SHA256, Python AST, Python compiler
G | 35955 B | scripts/verify_windows_release_receipts.py | SHA256, Python AST, Python compiler
```

</details>

<details><summary>src-tauri · 23 souborů</summary>

```text
G | 102661 B | src-tauri/Cargo.lock | SHA256, TOML structure
G | 702 B | src-tauri/Cargo.toml | SHA256, TOML structure
G | 12270 B | src-tauri/app-icon.png | SHA256, Image container
G | 6527 B | src-tauri/build.rs | SHA256, UTF-8
G | 6963 B | src-tauri/icons/128x128.png | SHA256, Image container
G | 12232 B | src-tauri/icons/128x128@2x.png | SHA256, Image container
G | 1566 B | src-tauri/icons/32x32.png | SHA256, Image container
G | 5683 B | src-tauri/icons/Square107x107Logo.png | SHA256, Image container
G | 7986 B | src-tauri/icons/Square142x142Logo.png | SHA256, Image container
G | 8497 B | src-tauri/icons/Square150x150Logo.png | SHA256, Image container
G | 17785 B | src-tauri/icons/Square284x284Logo.png | SHA256, Image container
G | 1388 B | src-tauri/icons/Square30x30Logo.png | SHA256, Image container
G | 19682 B | src-tauri/icons/Square310x310Logo.png | SHA256, Image container
G | 2099 B | src-tauri/icons/Square44x44Logo.png | SHA256, Image container
G | 3508 B | src-tauri/icons/Square71x71Logo.png | SHA256, Image container
G | 4618 B | src-tauri/icons/Square89x89Logo.png | SHA256, Image container
G | 2468 B | src-tauri/icons/StoreLogo.png | SHA256, Image container
G | 98312 B | src-tauri/icons/icon.icns | SHA256, Presence and byte length
G | 22436 B | src-tauri/icons/icon.ico | SHA256, Image container
G | 23066 B | src-tauri/icons/icon.png | SHA256, Image container
G | 161 B | src-tauri/resources/sidecar-manifest.json | SHA256, JSON structure
G | 26325 B | src-tauri/src/main.rs | SHA256, UTF-8
G | 1998 B | src-tauri/tauri.conf.json | SHA256, JSON structure
```

</details>

<details><summary>tests · 294 souborů</summary>

```text
G | 7232 B | tests/conftest.py | SHA256, Python AST, Python compiler
U | 20311 B | tests/fixtures/api_route_contract.json | SHA256, JSON structure
U | 77431 B | tests/fixtures/mcp_tool_contract.json | SHA256, JSON structure
G | 2187 B | tests/regression/test_cleaning_history.js | SHA256, Node syntax
G | 478 B | tests/regression/test_cleaning_source.js | SHA256, Node syntax
G | 755 B | tests/regression/test_depth_map_visibility.py | SHA256, Python AST, Python compiler
G | 1968 B | tests/regression/test_fixture_thin_detail_protection.py | SHA256, Python AST, Python compiler
G | 4321 B | tests/regression/test_gpu_cleaning_sampling.py | SHA256, Python AST, Python compiler
G | 3408 B | tests/regression/test_gpu_precision.py | SHA256, Python AST, Python compiler
G | 9047 B | tests/regression/test_local_density_surface.py | SHA256, Python AST, Python compiler
G | 8247 B | tests/regression/test_model_runtime_probe.py | SHA256, Python AST, Python compiler
G | 9988 B | tests/regression/test_multiscan_partial_failure.py | SHA256, Python AST, Python compiler
G | 1798 B | tests/regression/test_nominal_inference.py | SHA256, Python AST, Python compiler
G | 21906 B | tests/regression/test_persisted_surface_questions.py | SHA256, Python AST, Python compiler
G | 5869 B | tests/regression/test_photo_projection_density.py | SHA256, Python AST, Python compiler
G | 7284 B | tests/regression/test_ply_intake.py | SHA256, Python AST, Python compiler
G | 11538 B | tests/regression/test_point_triangle_deviation.py | SHA256, Python AST, Python compiler
G | 4146 B | tests/regression/test_pointcloud_density_profile.py | SHA256, Python AST, Python compiler
G | 12205 B | tests/regression/test_ransac_fit.py | SHA256, Python AST, Python compiler
G | 3376 B | tests/regression/test_scan_unit_normalization.py | SHA256, Python AST, Python compiler
G | 1623 B | tests/regression/test_surface_question_contract.py | SHA256, Python AST, Python compiler
G | 4934 B | tests/regression/test_viewer_camera_projection.js | SHA256, Node syntax
G | 5644 B | tests/regression/test_viewer_lifecycle.js | SHA256, Node syntax
G | 2447 B | tests/regression/test_viewer_picking.js | SHA256, Node syntax
G | 3109 B | tests/regression/test_viewer_visibility.js | SHA256, Node syntax
G | 1912 B | tests/regression/test_viewer_visibility.py | SHA256, Python AST, Python compiler
G | 9321 B | tests/test_acceptance_scans.py | SHA256, Python AST, Python compiler
G | 2680 B | tests/test_adaptive_downsample.py | SHA256, Python AST, Python compiler
G | 5097 B | tests/test_adaptive_mesh_sections.py | SHA256, Python AST, Python compiler
G | 6792 B | tests/test_adversarial_intake.py | SHA256, Python AST, Python compiler
G | 7655 B | tests/test_ai_api.py | SHA256, Python AST, Python compiler
G | 16644 B | tests/test_ai_browser_gui.py | SHA256, Python AST, Python compiler
G | 5082 B | tests/test_ai_identity_verification.py | SHA256, Python AST, Python compiler
G | 5365 B | tests/test_analysis_worker_isolation.py | SHA256, Python AST, Python compiler
G | 23800 B | tests/test_api_flow.py | SHA256, Python AST, Python compiler
U | 2927 B | tests/test_api_route_contract.py | SHA256, Python AST, Python compiler
G | 6618 B | tests/test_architecture_services_and_frame.py | SHA256, Python AST, Python compiler
G | 1730 B | tests/test_assembly_separator.py | SHA256, Python AST, Python compiler
G | 6799 B | tests/test_atomic_store.py | SHA256, Python AST, Python compiler
G | 26039 B | tests/test_audit2_geometry_regressions.py | SHA256, Python AST, Python compiler
G | 9548 B | tests/test_audit_recovery.py | SHA256, Python AST, Python compiler
G | 5857 B | tests/test_auto_cleaning.py | SHA256, Python AST, Python compiler
G | 3845 B | tests/test_auto_family_classifier.py | SHA256, Python AST, Python compiler
G | 4355 B | tests/test_auto_surfacing.py | SHA256, Python AST, Python compiler
G | 4375 B | tests/test_automatic_open_mesh_fit.py | SHA256, Python AST, Python compiler
G | 4857 B | tests/test_backup_browser_gui.py | SHA256, Python AST, Python compiler
G | 5682 B | tests/test_backup_passphrase_transport.py | SHA256, Python AST, Python compiler
G | 5503 B | tests/test_bracket_reconstruction.py | SHA256, Python AST, Python compiler
G | 148418 B | tests/test_browser_gui.py | SHA256, Python AST, Python compiler
G | 921 B | tests/test_browser_tooling.py | SHA256, Python AST, Python compiler
G | 2313 B | tests/test_cad_bridge.py | SHA256, Python AST, Python compiler
G | 32130 B | tests/test_cad_compiler.py | SHA256, Python AST, Python compiler
G | 7582 B | tests/test_cad_copilot.py | SHA256, Python AST, Python compiler
G | 1269 B | tests/test_cad_copilot_partial_llm.py | SHA256, Python AST, Python compiler
G | 1056 B | tests/test_cad_feature_preview.py | SHA256, Python AST, Python compiler
G | 2553 B | tests/test_cad_ir_generator.py | SHA256, Python AST, Python compiler
G | 3672 B | tests/test_cad_sketcher.py | SHA256, Python AST, Python compiler
G | 1017 B | tests/test_caliper_units.cjs | SHA256, Node syntax
G | 946 B | tests/test_cam_toolpath_generator.py | SHA256, Python AST, Python compiler
G | 7637 B | tests/test_candidate_change_races.py | SHA256, Python AST, Python compiler
G | 17502 B | tests/test_candidate_change_service.py | SHA256, Python AST, Python compiler
G | 1980 B | tests/test_candidate_comparison.py | SHA256, Python AST, Python compiler
G | 8280 B | tests/test_candidate_derivation.py | SHA256, Python AST, Python compiler
G | 14853 B | tests/test_candidate_validation_truth.py | SHA256, Python AST, Python compiler
G | 7962 B | tests/test_ci_contract.py | SHA256, Python AST, Python compiler
G | 1208 B | tests/test_class_a_surfacing.py | SHA256, Python AST, Python compiler
G | 1647 B | tests/test_cleaning_proposal_hash.py | SHA256, Python AST, Python compiler
G | 4296 B | tests/test_component_topology_signature.py | SHA256, Python AST, Python compiler
G | 9463 B | tests/test_conpty_terminal.py | SHA256, Python AST, Python compiler
G | 3950 B | tests/test_constraint_and_compiler_browser_gui.py | SHA256, Python AST, Python compiler
G | 33490 B | tests/test_constraint_engine.py | SHA256, Python AST, Python compiler
G | 1834 B | tests/test_constraint_graph_solver.py | SHA256, Python AST, Python compiler
G | 5469 B | tests/test_cpu_open_surface_checkpoints.py | SHA256, Python AST, Python compiler
G | 4046 B | tests/test_cross_consensus.py | SHA256, Python AST, Python compiler
G | 7587 B | tests/test_cross_dense_support.py | SHA256, Python AST, Python compiler
G | 12452 B | tests/test_cross_mesh_candidate.py | SHA256, Python AST, Python compiler
G | 6517 B | tests/test_cross_mesh_evidence.py | SHA256, Python AST, Python compiler
G | 2231 B | tests/test_cross_platform_supervisor.py | SHA256, Python AST, Python compiler
G | 5408 B | tests/test_cross_symmetry.py | SHA256, Python AST, Python compiler
G | 7937 B | tests/test_cross_symmetry_mcp.py | SHA256, Python AST, Python compiler
G | 24450 B | tests/test_cross_symmetry_ui.py | SHA256, Python AST, Python compiler
G | 2110 B | tests/test_data_path_policy.py | SHA256, Python AST, Python compiler
G | 3873 B | tests/test_data_paths.py | SHA256, Python AST, Python compiler
G | 2662 B | tests/test_database_migration_resume.py | SHA256, Python AST, Python compiler
G | 7498 B | tests/test_dataset_registry.py | SHA256, Python AST, Python compiler
G | 4781 B | tests/test_dense_open_scan_preservation.py | SHA256, Python AST, Python compiler
G | 1016 B | tests/test_dependency_manifest.py | SHA256, Python AST, Python compiler
G | 16851 B | tests/test_design_around.py | SHA256, Python AST, Python compiler
G | 8447 B | tests/test_design_browser_gui.py | SHA256, Python AST, Python compiler
G | 3249 B | tests/test_design_intent_engine.py | SHA256, Python AST, Python compiler
G | 4142 B | tests/test_design_live_http.py | SHA256, Python AST, Python compiler
G | 5210 B | tests/test_desktop_e2e_and_manifest.py | SHA256, Python AST, Python compiler
G | 1338 B | tests/test_deviation_heatmap.cjs | SHA256, Node syntax
G | 1132 B | tests/test_dfm_analyzer.py | SHA256, Python AST, Python compiler
G | 5192 B | tests/test_docs_and_product_polish.py | SHA256, Python AST, Python compiler
G | 2032 B | tests/test_domain_contract_schema_version.py | SHA256, Python AST, Python compiler
G | 5584 B | tests/test_domain_contract_validation_edges.py | SHA256, Python AST, Python compiler
G | 1421 B | tests/test_download_integrity.cjs | SHA256, Node syntax
G | 2733 B | tests/test_drawing_generator.py | SHA256, Python AST, Python compiler
G | 11501 B | tests/test_error_copy.cjs | SHA256, Node syntax
G | 856 B | tests/test_explicit_cad_ir_contract.py | SHA256, Python AST, Python compiler
G | 2818 B | tests/test_fast_cad_and_daemon.py | SHA256, Python AST, Python compiler
G | 5141 B | tests/test_feature_aware_preview.py | SHA256, Python AST, Python compiler
G | 3226 B | tests/test_feature_extractor.py | SHA256, Python AST, Python compiler
G | 9306 B | tests/test_feature_graph_extended.py | SHA256, Python AST, Python compiler
G | 3203 B | tests/test_feature_standardizer.py | SHA256, Python AST, Python compiler
G | 1876 B | tests/test_feature_tree_exporter.py | SHA256, Python AST, Python compiler
G | 10361 B | tests/test_fixture_mesh_review.py | SHA256, Python AST, Python compiler
G | 11276 B | tests/test_fixture_mesh_to_step.py | SHA256, Python AST, Python compiler
G | 2132 B | tests/test_fixture_profile_suggestion.py | SHA256, Python AST, Python compiler
G | 9633 B | tests/test_fixture_review_ui.py | SHA256, Python AST, Python compiler
G | 5947 B | tests/test_flange_geometry.py | SHA256, Python AST, Python compiler
G | 5223 B | tests/test_frame_browser_gui.py | SHA256, Python AST, Python compiler
G | 18498 B | tests/test_frame_registration.py | SHA256, Python AST, Python compiler
G | 7913 B | tests/test_gdt_and_autotune.py | SHA256, Python AST, Python compiler
G | 5064 B | tests/test_general_browser_gui.py | SHA256, Python AST, Python compiler
G | 10850 B | tests/test_general_primitive_evidence.py | SHA256, Python AST, Python compiler
G | 31479 B | tests/test_general_reconstruction.py | SHA256, Python AST, Python compiler
G | 2073 B | tests/test_general_reconstruction_boundary_fallback.py | SHA256, Python AST, Python compiler
U | 1068 B | tests/test_general_reconstruction_contract.py | SHA256, Python AST, Python compiler
G | 3553 B | tests/test_generic_brep_reconstruction.py | SHA256, Python AST, Python compiler
G | 2481 B | tests/test_geometric_segmenter.py | SHA256, Python AST, Python compiler
G | 1645 B | tests/test_geometry.py | SHA256, Python AST, Python compiler
G | 4442 B | tests/test_geometry_acceptance_breakdown.py | SHA256, Python AST, Python compiler
G | 31284 B | tests/test_geometry_evidence.py | SHA256, Python AST, Python compiler
G | 1850 B | tests/test_geometry_evidence_validation.py | SHA256, Python AST, Python compiler
G | 17753 B | tests/test_gpu_knn.py | SHA256, Python AST, Python compiler
G | 1309 B | tests/test_gpu_runtime.py | SHA256, Python AST, Python compiler
G | 2984 B | tests/test_guided_gui.py | SHA256, Python AST, Python compiler
G | 1941 B | tests/test_hand_segmentation.py | SHA256, Python AST, Python compiler
G | 1917 B | tests/test_heatmap_generator.py | SHA256, Python AST, Python compiler
G | 14207 B | tests/test_importers.py | SHA256, Python AST, Python compiler
G | 3820 B | tests/test_interface_parity.py | SHA256, Python AST, Python compiler
G | 4133 B | tests/test_large_scale_benchmark.py | SHA256, Python AST, Python compiler
G | 5313 B | tests/test_learned_denoiser.py | SHA256, Python AST, Python compiler
G | 2778 B | tests/test_live_http.py | SHA256, Python AST, Python compiler
G | 5302 B | tests/test_llm_copilot.py | SHA256, Python AST, Python compiler
G | 5235 B | tests/test_manual_fixture_cut.py | SHA256, Python AST, Python compiler
G | 23391 B | tests/test_manual_fixture_flow.py | SHA256, Python AST, Python compiler
G | 10940 B | tests/test_manual_fixture_ui.py | SHA256, Python AST, Python compiler
G | 4820 B | tests/test_manual_region_mask.py | SHA256, Python AST, Python compiler
G | 594 B | tests/test_mcp_file_scope.py | SHA256, Python AST, Python compiler
G | 1980 B | tests/test_mcp_local_ai_tools.py | SHA256, Python AST, Python compiler
G | 1841 B | tests/test_mcp_preview_payload.py | SHA256, Python AST, Python compiler
G | 90121 B | tests/test_mcp_server.py | SHA256, Python AST, Python compiler
U | 808 B | tests/test_mcp_tool_contract.py | SHA256, Python AST, Python compiler
G | 7850 B | tests/test_mesh_acceleration.py | SHA256, Python AST, Python compiler
G | 6034 B | tests/test_mesh_cli.py | SHA256, Python AST, Python compiler
G | 916 B | tests/test_mesh_components.py | SHA256, Python AST, Python compiler
G | 2034 B | tests/test_mesh_deduplication.py | SHA256, Python AST, Python compiler
G | 4126 B | tests/test_mesh_quality_budget.py | SHA256, Python AST, Python compiler
G | 1486 B | tests/test_mesh_section_acceptance.py | SHA256, Python AST, Python compiler
G | 10621 B | tests/test_mesh_sections.py | SHA256, Python AST, Python compiler
G | 6425 B | tests/test_mesh_sections_exact.py | SHA256, Python AST, Python compiler
G | 6999 B | tests/test_mesh_sections_oblique.py | SHA256, Python AST, Python compiler
G | 1460 B | tests/test_mesh_sections_perf.py | SHA256, Python AST, Python compiler
G | 14797 B | tests/test_mesh_topology_preservation.py | SHA256, Python AST, Python compiler
G | 8108 B | tests/test_metrology_and_dxf.py | SHA256, Python AST, Python compiler
G | 6133 B | tests/test_metrology_benchmark.py | SHA256, Python AST, Python compiler
G | 1151 B | tests/test_metrology_csp.py | SHA256, Python AST, Python compiler
G | 4088 B | tests/test_metrology_report.py | SHA256, Python AST, Python compiler
G | 4283 B | tests/test_mirror_mesh.py | SHA256, Python AST, Python compiler
G | 18237 B | tests/test_mirror_mesh_mcp.py | SHA256, Python AST, Python compiler
G | 9335 B | tests/test_model_digest_identity.py | SHA256, Python AST, Python compiler
G | 25863 B | tests/test_model_manager.py | SHA256, Python AST, Python compiler
G | 3515 B | tests/test_multi_closed_solids.py | SHA256, Python AST, Python compiler
G | 7359 B | tests/test_multi_reference_calibration.py | SHA256, Python AST, Python compiler
G | 856 B | tests/test_multiscan_asset_count.py | SHA256, Python AST, Python compiler
G | 2428 B | tests/test_multiscan_float_precision.py | SHA256, Python AST, Python compiler
G | 4144 B | tests/test_multiscan_partial_surface.py | SHA256, Python AST, Python compiler
G | 6384 B | tests/test_multiscan_pgo.py | SHA256, Python AST, Python compiler
G | 8464 B | tests/test_multiscan_registration.py | SHA256, Python AST, Python compiler
G | 7184 B | tests/test_multiscan_resume.cjs | SHA256, Node syntax
G | 3126 B | tests/test_multiscan_surface_equivalence.py | SHA256, Python AST, Python compiler
G | 84264 B | tests/test_multiscan_workflow.py | SHA256, Python AST, Python compiler
G | 2419 B | tests/test_neural_family_classifier.py | SHA256, Python AST, Python compiler
G | 2010 B | tests/test_neural_point_segmenter.py | SHA256, Python AST, Python compiler
G | 1977 B | tests/test_neural_sdf_completer.py | SHA256, Python AST, Python compiler
G | 10884 B | tests/test_new_features_api.py | SHA256, Python AST, Python compiler
G | 3243 B | tests/test_nonmanifold_diagnostics.py | SHA256, Python AST, Python compiler
G | 1783 B | tests/test_nurbs_fitter.py | SHA256, Python AST, Python compiler
G | 2214 B | tests/test_open_boundary_regions.py | SHA256, Python AST, Python compiler
G | 61441 B | tests/test_open_surface_draft.py | SHA256, Python AST, Python compiler
U | 1775 B | tests/test_package_resources.py | SHA256, Python AST, Python compiler
G | 9195 B | tests/test_parametric_rebuild.py | SHA256, Python AST, Python compiler
G | 17075 B | tests/test_path_policy.py | SHA256, Python AST, Python compiler
G | 4250 B | tests/test_pcvr_backend_verifier.py | SHA256, Python AST, Python compiler
G | 22060 B | tests/test_pcvr_static_contracts.py | SHA256, Python AST, Python compiler
G | 15695 B | tests/test_performance_and_scheduling.py | SHA256, Python AST, Python compiler
G | 4468 B | tests/test_photo_annotation_api.py | SHA256, Python AST, Python compiler
G | 14337 B | tests/test_photo_annotations.py | SHA256, Python AST, Python compiler
G | 4381 B | tests/test_photo_multi_asset_offsets.py | SHA256, Python AST, Python compiler
G | 4727 B | tests/test_photo_pose.py | SHA256, Python AST, Python compiler
G | 6128 B | tests/test_photo_pose_optics.py | SHA256, Python AST, Python compiler
G | 4754 B | tests/test_photo_pose_ui.py | SHA256, Python AST, Python compiler
G | 55516 B | tests/test_photo_projection.py | SHA256, Python AST, Python compiler
G | 21354 B | tests/test_photo_topology_roi.py | SHA256, Python AST, Python compiler
G | 4163 B | tests/test_pipe_geometry.py | SHA256, Python AST, Python compiler
G | 1302 B | tests/test_planar_height_levels.py | SHA256, Python AST, Python compiler
G | 12988 B | tests/test_planar_patch_geometry.py | SHA256, Python AST, Python compiler
G | 2616 B | tests/test_point_cloud_geometry.py | SHA256, Python AST, Python compiler
G | 1833 B | tests/test_pointcloud_octree.py | SHA256, Python AST, Python compiler
G | 9320 B | tests/test_pointcloud_surface.py | SHA256, Python AST, Python compiler
G | 1547 B | tests/test_pointcloud_surface_density.py | SHA256, Python AST, Python compiler
G | 2422 B | tests/test_pointcloud_surface_radius.py | SHA256, Python AST, Python compiler
G | 1216 B | tests/test_process_isolation.py | SHA256, Python AST, Python compiler
G | 13122 B | tests/test_project_photo_pose.py | SHA256, Python AST, Python compiler
G | 7393 B | tests/test_quest_calibration.py | SHA256, Python AST, Python compiler
G | 7249 B | tests/test_quest_capture.py | SHA256, Python AST, Python compiler
G | 4138 B | tests/test_quest_dense_preview.py | SHA256, Python AST, Python compiler
G | 2842 B | tests/test_quest_fusion.py | SHA256, Python AST, Python compiler
G | 19156 B | tests/test_quest_geometry.py | SHA256, Python AST, Python compiler
G | 5988 B | tests/test_quest_in_hand.py | SHA256, Python AST, Python compiler
G | 19974 B | tests/test_quest_live.py | SHA256, Python AST, Python compiler
G | 10348 B | tests/test_quest_observations.py | SHA256, Python AST, Python compiler
G | 9551 B | tests/test_quest_workspace.py | SHA256, Python AST, Python compiler
G | 18326 B | tests/test_real_scans_e2e.py | SHA256, Python AST, Python compiler
G | 2890 B | tests/test_reconstruction_checkpoints.py | SHA256, Python AST, Python compiler
G | 12120 B | tests/test_reconstruction_jobs.py | SHA256, Python AST, Python compiler
G | 23676 B | tests/test_reconstruction_result_quality.py | SHA256, Python AST, Python compiler
G | 23136 B | tests/test_reference_comparison_browser.py | SHA256, Python AST, Python compiler
G | 10252 B | tests/test_reference_photos.py | SHA256, Python AST, Python compiler
G | 2526 B | tests/test_release_artifact_freshness.ps1 | SHA256, UTF-8
G | 5940 B | tests/test_release_evidence_truth.py | SHA256, Python AST, Python compiler
G | 21705 B | tests/test_release_gate.py | SHA256, Python AST, Python compiler
G | 16615 B | tests/test_release_installer_verification.py | SHA256, Python AST, Python compiler
G | 4530 B | tests/test_release_sbom.py | SHA256, Python AST, Python compiler
G | 804 B | tests/test_review_only_mesh_artifact.py | SHA256, Python AST, Python compiler
G | 11646 B | tests/test_reviewed_mesh_reduction.py | SHA256, Python AST, Python compiler
G | 15131 B | tests/test_rotational_mesh_candidate.py | SHA256, Python AST, Python compiler
G | 6978 B | tests/test_rotational_mesh_evidence.py | SHA256, Python AST, Python compiler
G | 5722 B | tests/test_rotational_profile_browser.py | SHA256, Python AST, Python compiler
G | 4661 B | tests/test_rotational_profile_mcp.py | SHA256, Python AST, Python compiler
G | 1267 B | tests/test_runtime_dependencies.py | SHA256, Python AST, Python compiler
G | 5397 B | tests/test_runtime_identity.py | SHA256, Python AST, Python compiler
G | 5814 B | tests/test_rust_geometry_engine.py | SHA256, Python AST, Python compiler
G | 1989 B | tests/test_scale_metadata.py | SHA256, Python AST, Python compiler
G | 34238 B | tests/test_scan_cleaning.py | SHA256, Python AST, Python compiler
G | 3394 B | tests/test_scan_cleaning_crop.py | SHA256, Python AST, Python compiler
G | 64496 B | tests/test_scan_cleaning_mcp.py | SHA256, Python AST, Python compiler
G | 32941 B | tests/test_scan_feature_graph.py | SHA256, Python AST, Python compiler
G | 7471 B | tests/test_scan_preview.py | SHA256, Python AST, Python compiler
G | 1409 B | tests/test_scan_sample_provenance.py | SHA256, Python AST, Python compiler
G | 8262 B | tests/test_scan_to_cad_idempotency.py | SHA256, Python AST, Python compiler
G | 2928 B | tests/test_scan_tolerance_policy.py | SHA256, Python AST, Python compiler
G | 4179 B | tests/test_scanner_noise_and_cmm.py | SHA256, Python AST, Python compiler
G | 14685 B | tests/test_server_handshake.py | SHA256, Python AST, Python compiler
G | 672 B | tests/test_server_lifecycle.py | SHA256, Python AST, Python compiler
G | 1796 B | tests/test_shaft_fit_evidence.py | SHA256, Python AST, Python compiler
G | 3457 B | tests/test_shaft_reconstruction.py | SHA256, Python AST, Python compiler
G | 5088 B | tests/test_shared_vram_ollama.py | SHA256, Python AST, Python compiler
G | 5272 B | tests/test_sleeve_browser_gui.py | SHA256, Python AST, Python compiler
G | 3464 B | tests/test_sleeve_feature_graph.py | SHA256, Python AST, Python compiler
G | 15320 B | tests/test_sleeve_reconstruction.py | SHA256, Python AST, Python compiler
G | 5137 B | tests/test_slicer_and_3mf.py | SHA256, Python AST, Python compiler
G | 23992 B | tests/test_smart_gpu_engine.py | SHA256, Python AST, Python compiler
G | 1687 B | tests/test_spline_fitting.py | SHA256, Python AST, Python compiler
G | 4635 B | tests/test_spline_fitting_and_acceptance.py | SHA256, Python AST, Python compiler
G | 3481 B | tests/test_standalone_distribution.py | SHA256, Python AST, Python compiler
G | 2509 B | tests/test_step_pmi_exporter.py | SHA256, Python AST, Python compiler
G | 1360 B | tests/test_step_pmi_llm.py | SHA256, Python AST, Python compiler
G | 4378 B | tests/test_store_migrations.py | SHA256, Python AST, Python compiler
U | 29677 B | tests/test_strict_large_benchmark_runner.py | SHA256, Python AST, Python compiler
G | 12368 B | tests/test_studio_copy.cjs | SHA256, Node syntax
G | 8233 B | tests/test_studio_csp_policy.py | SHA256, Python AST, Python compiler
U | 1744 B | tests/test_studio_layout.cjs | SHA256, Node syntax
G | 3434 B | tests/test_studio_stage_api.py | SHA256, Python AST, Python compiler
G | 3205 B | tests/test_symmetry_analysis.py | SHA256, Python AST, Python compiler
G | 6379 B | tests/test_symmetry_and_sections.py | SHA256, Python AST, Python compiler
G | 4011 B | tests/test_symmetry_arbitration_expansion.py | SHA256, Python AST, Python compiler
G | 2541 B | tests/test_symmetry_heatmap.cjs | SHA256, Node syntax
G | 8720 B | tests/test_tessellated_candidate_validation.py | SHA256, Python AST, Python compiler
G | 10483 B | tests/test_tessellated_step.py | SHA256, Python AST, Python compiler
G | 1779 B | tests/test_torch_cuda_release.py | SHA256, Python AST, Python compiler
G | 1323 B | tests/test_unified_pipeline.py | SHA256, Python AST, Python compiler
G | 6661 B | tests/test_universal_cad_reconstruction.py | SHA256, Python AST, Python compiler
G | 12691 B | tests/test_upload_guard.py | SHA256, Python AST, Python compiler
G | 5111 B | tests/test_validation_methodology.py | SHA256, Python AST, Python compiler
G | 616 B | tests/test_viewer_picking.cjs | SHA256, Node syntax
G | 2220 B | tests/test_viewer_picking_front_face.py | SHA256, Python AST, Python compiler
G | 4120 B | tests/test_viewer_unknown_regions.cjs | SHA256, Node syntax
G | 3423 B | tests/test_visual_marking_inspector.py | SHA256, Python AST, Python compiler
G | 3718 B | tests/test_websocket_host_guard.py | SHA256, Python AST, Python compiler
G | 12707 B | tests/test_windows_packaging.py | SHA256, Python AST, Python compiler
G | 3769 B | tests/test_worker_cpu_budget.py | SHA256, Python AST, Python compiler
G | 1207 B | tests/test_worker_db_recovery.py | SHA256, Python AST, Python compiler
G | 2180 B | tests/test_worker_diagnostics.py | SHA256, Python AST, Python compiler
G | 662 B | tests/test_worker_environment.py | SHA256, Python AST, Python compiler
G | 16409 B | tests/test_worker_lifecycle.py | SHA256, Python AST, Python compiler
G | 10954 B | tests/test_workflow_orchestrator.py | SHA256, Python AST, Python compiler
G | 24645 B | tests/test_workspace_backup.py | SHA256, Python AST, Python compiler
G | 3615 B | tests/test_workspace_backup_http.py | SHA256, Python AST, Python compiler
G | 7209 B | tests/test_workspace_backup_registry.py | SHA256, Python AST, Python compiler
G | 2296 B | tests/test_world_transform.py | SHA256, Python AST, Python compiler
```

</details>

<details><summary>web · 25 souborů</summary>

```text
G | 254321 B | web/app.js | SHA256, Node syntax
U | 2295 B | web/app/layout.mjs | SHA256, Node syntax
G | 4027 B | web/audio_inspection.js | SHA256, Node syntax
G | 4340 B | web/camera-projection.js | SHA256, Node syntax
G | 1775 B | web/certificate.css | SHA256, UTF-8
G | 2387 B | web/cleaning-history.js | SHA256, Node syntax
G | 919 B | web/cleaning-resume.js | SHA256, Node syntax
G | 412 B | web/cleaning-source.js | SHA256, Node syntax
G | 1165 B | web/cleaning-units.js | SHA256, Node syntax
G | 1997 B | web/csp-migration.css | SHA256, UTF-8
G | 2981 B | web/deviation-heatmap.js | SHA256, Node syntax
G | 1329 B | web/download-integrity.js | SHA256, Node syntax
G | 14263 B | web/error-copy.js | SHA256, Node syntax
G | 65221 B | web/index.html | SHA256, UTF-8
G | 4293 B | web/multiscan-review.js | SHA256, Node syntax
G | 538 B | web/safe-render.js | SHA256, Node syntax
G | 25715 B | web/studio.css | SHA256, UTF-8
G | 2158 B | web/symmetry-gizmo.js | SHA256, Node syntax
G | 7538 B | web/symmetry-heatmap.js | SHA256, Node syntax
G | 2798 B | web/ts/deviation-heatmap.ts | SHA256, UTF-8
G | 2846 B | web/types.d.ts | SHA256, UTF-8
G | 1615 B | web/unknown-region-geometry.js | SHA256, Node syntax
G | 1246 B | web/viewer-lifecycle.js | SHA256, Node syntax
G | 6230 B | web/viewer-picking.js | SHA256, Node syntax
G | 67530 B | web/viewer.js | SHA256, Node syntax
```

</details>
