# Scan2CAD: zbývající mezery a důkazy k uzavření

> Aktuální backlog je v [živém plánu](PLAN.md); [hlavní stavový dokument](SCAN2CAD_MASTER_STATUS.md) mapuje implementaci. Tento datovaný audit zůstává detailním zdrojem akceptačních podmínek a historických měřicích důkazů.

**Stav k 2. 12. 2026 · větev `master` · výchozí HEAD `d92272df0b9ce1107f2da7504892059edecb2dec`**

## Účel a hranice tohoto auditu

Tento dokument převádí otevřené položky aktivního plánu Scan2CAD a dosud doložené technické výsledky na konkrétní seznam práce a akceptačních důkazů. Zachycuje také důležité opravy dřívějších výkonnostních tvrzení, aby se neoptimalizovalo podle neplatných měření.

Základem je aktivní plán `.local-ai-hub/plans/plan_scan2cad-completion-2026-11.plan.json` (revize `4a58489c18ea2907081262de617101516d0d2fa52cdf3a34c0239b3fec97194e`), jeho přehled pro `master` a plán měření [historical 2026-11-29-exhaustive-runtime-optimization.md](https://github.com/Harfusha/mesh2cad-studio/blob/3d3105e48587472d38ddb6c67c6afc9be902bbc1/docs/superpowers/plans/2026-11-29-exhaustive-runtime-optimization.md) (883 řádků; SHA-256 `744b5977719455397e8bc7c84b68c132feec7af468737123fd717ed46fe64181`). Jde o soupis mezer doložených těmito podklady, nikoli o nové úplné čtení každé funkce a souboru repozitáře. U oblastí bez čerstvého, reprodukovatelného důkazu je stav výslovně **neověřeno**; neznamená to automaticky, že implementace chybí.

Uživatel stanovil, že se nemají spouštět full testy. Audit proto nepouští testy, buildy ani benchmarky. Přehled zachovává výsledky již zaznamenané v plánu a stanovuje, co je třeba cíleně provést dál.

## Stav plánu

| Stav | Počet | Význam |
|---|---:|---|
| Hotovo | 21 | Plán eviduje dokončené implementační/auditní položky; neznamená to automaticky splnění fyzických nebo release bran. |
| Probíhá | 2 | Detailní audit požadavků a nezávislá multiscan recovery. |
| Blokováno | 2 | Lokální model runtime a integrační důkaz na cílovém hostu. |
| Připraveno / plánováno | 0 | V plánu nyní nejsou další samostatné položky v těchto stavech. |

Souhrn pochází z `plan_board_view` pro plán `plan_scan2cad-completion-2026-11`, na `master` a uvedeném HEAD. Plán dál požaduje, aby rozhodující toky prošly skutečným ověřením v aplikaci, MCP, browseru a Computer Use. Samotné počty hotových položek nejsou důkazem této koncové akceptace.

## Blokované release a host brány

### Čistá instalace a vypnutí backendu — blokováno

Nejnovější kandidátní host receipt **neprošel**: vypnutí stromu backend procesu bylo `false`, zůstal potomkovský proces a Windows hlásil Application Error 1000, `0xc0000005` v `vertdll.dll`. Neexistuje nezávisle ověřený receipt z čisté Windows VM; dřívější host smoke byl označen `SELF_REPORTED_HOST_SMOKE` a `vm_attestation_verified=false`.

**K uzavření:** reprodukovat chybu na nezávisle attested čistém Windows hostu; opravit spuštění, zrušení a korektní ukončení celého stromu procesů; zopakovat instalaci přesně toho kandidáta a uložit receipt se skutečnou identitou instalátoru, hostu a výstupu. Do té doby zůstává release `NOT_RELEASED`. Úspěšná instalace/loopback nebo offline CAD scénář tuto bránu nenahrazuje.

### Fyzická metrologie — blokováno

Fyzické CMM přejímací měření je **0/15**. Chybí důkaz pro sadu 15 samostatně změřených a důvěryhodně podepsaných dílů, navázaných na reálný scan, fyzické měřítko, kalibraci a CMM záznamy. Syntetická geometrie, fotografie, simulované tolerance ani uživatelsky nahlášený výsledek tento důkaz nenahrazují.

**K uzavření:** definovat/použít kalibrovaný fyzický měřicí protokol, zachovat provenienci každého vstupního scanu a vyhodnocení, dodat 15/15 nezávislých podepsaných výsledků a fail-closed odmítnutí kandidáta při neúplných nebo nekonzistentních záznamech.

### Celý koncový tok a akcelerátor — neověřeno

Není doložen jediný nezávislý kandidátní receipt pokrývající celý tok: import → kalibrace/měřítko → registrace → rekonstrukce → review/validace → STEP export → potvrzení kandidáta. Není doložen end-to-end běh s reálnou RTX 5070 Ti včetně časů jednotlivých etap a současně s živou aplikací, MCP, browserem a Tauri/PCVR rozhraním. Oddělené lokální testy, syntetický browser a samostatné reálné dílčí kroky nejsou jeden takový receipt.

**K uzavření:** přesně připnout verzi/hashe kandidáta, hostu, vstupních dat a modelu; uložit časy, GPU/VRAM, CPU fallback, logy, stav UI/MCP a výsledný artefakt do jednoho dohledatelného integračního důkazu.

## Otevřené implementační a produktové požadavky

Otevřené položky odpovídají taskům `task_01cb5907cc52`, `task_audit2_pr01`, `task_audit2_pr12` a `task_audit2_pr16` v aktivním plánu. Priorita níže zachovává plánované pořadí a rozlišuje funkci od jejího ověření.

| Oblast | Co zbývá | Akceptační důkaz |
|---|---|---|
| PCVR passthrough | Opravit diagnostiku stavu při prázdném nebo černém passthrough obrazu. | Cílené GUI/VR regresní scénáře pro funkční, vypnutý, prázdný a chybový passthrough; viditelná a pravdivá rada uživateli; běh v cílovém headsetu. |
| Samostatný Windows/PCVR výstup | Dokončit výstupní artefakty/metadatový tok samostatného buildu. | Čistá instalace exact buildu, ověřená metadata a import/export v PC aplikaci; žádné závislosti na vývojovém prostředí. |
| Technický výkres PDF | Dokončit generování technického ISO výkresu do PDF. | Cílené testy geometrie, jednotek, pohledů, kót a tolerancí; otevření a vizuální kontrola výsledného PDF na známých fyzicky měřených dílech. |
| CAM postprocesory | Umožnit volbu postprocesoru CNC a správně serializovat výstup. | Golden/regresní soubory pro podporované postprocesory, jednotky a bezpečné odmítnutí nepodporované kombinace; simulace/ověření výstupu v cílovém CAM toku. |
| Příjem reálných scanů a CMM | Přidat proveniencí podmíněný intake reálných dat. | Zachovat původní data a hash, kalibraci, fyzické měřítko, CMM vazbu, oprávnění a auditní stopu; bez těchto údajů neoznačit kandidáta za metrologicky potvrzený. |
| Multiscan recovery | Uzavřít nezávislé snímky 2–8 pohledů; současná doložená data jsou hlavně syntetická nebo dvojice check-in fixture. | Nezávisle zachycené scany v kalibrovaném měřítku; CPU/CUDA porovnání transformací; cyklická konzistence a graf překryvu; zachování neměnného zdrojového hashe; žádný skrytý fit měřítka. |
| Nejednoznačná registrace | Zachovat review-only rozhodnutí, nepřijímat nejednoznačné/spurious zarovnání automaticky. | Případy s nízkým překryvem, symetrií a falešným párem musí dát `REVIEW_REQUIRED`; potvrzení vyžaduje explicitní uživatelský krok a vytvoří neměnný záznam zdrojů/hashů. |
| Lokální modely | Uzavřít start/stop/cancel llama-server/Ollama, detekci instalovaných GGUF, integritu a runtime limity. | Čistý host receipt bez orphan procesů; měřené VRAM a dynamický rozpočet; OOM/GPU konflikt nesmí poškodit deterministické CAD; model poskytuje jen radu, ne blokující či skrytě potvrzenou geometrii. |
| Širší geometrie a kvalita | Není doložena fyzická přesnost napříč třídami dílů, zakrytím, záměrnými asymetriemi, více nezávislými scany a uživatelovým dílem. | Reálné scany/fotky s referenčním měřením, explicitní nejistotou a neznámými oblastmi; výsledky po třídách geometrie, nikoli pouze jeden referenční objekt. |

## Rust a GPU: co lze přijmout a co zůstává otevřené

### Opravené tvrzení o Rust ICP

Dřívější obecné tvrzení o shodě Rust ICP se SciPy bylo příliš silné. Na seeded celočíselných mřížkách Rust a SciPy volily rozdílné nejbližší indexy u **90/500**, **149/500** a **287/500** dotazů při velikosti reference 20, 100 a 1 000; vzdálenosti přitom souhlasily. Jiný index může změnit celý ICP průběh. Proto je Rust ICP dispatch vypnutý, dokud nebude vyřešena detekce shodných vzdáleností a SciPy-kompatibilní výběr indexu.

Experiment s dodatečným SciPy `k=2` tie-checkem obnovil regresní paritu, ale celé zarovnání zpomalil na **0,54–0,62×** v devíti párových bězích. Nejde tedy o přijatelný produkční zisk. Starší speedupy na datech bez tie se nesmí vydávat za obecný přínos. Důkaz: `docs/superpowers/evidence/multiscan-registration-rust-nn-2026-11-30.json`; po vypnutí dispatch bylo cíleně ověřeno 13 testů a Ruff, nikoli celý suite.

### Již změřený Rust zisk s úzkým rozsahem

Produkční Rust voxel sampling pro multiscan má doložené párové měření na Bunny (35 947 bodů) a Fandisk (6 475 bodů), limit 8 000 bodů: NumPy median/p95 **93,38/101,12 ms**, Rust **12,57/14,91 ms**, **7,43×** mediánový zisk, výstupní body a metadata shodná. Cílená regrese měla 2 testy. Receipt: `docs/superpowers/evidence/multiscan-voxel-real-fixtures-2026-12-01.json`.

Tento výsledek potvrzuje pouze daný sampling na dvou check-in fixturech a CPU cestě. Nepotvrzuje pairwise registraci, fyzickou přesnost, GPU přínos ani výkon celé rekonstrukce. Výsledek se nemá znovu implementovat; zbývá pokrýt jej v širším multiscan a end-to-end důkazu.

### Další měření, která nejsou sama o sobě produkčním rozhodnutím

- Rust EvidenceMap/Welford: zaznamenaný zisk **1,65×** na Bunny fixture a shoda podle existujících tolerancí. Zbývá rozšířit na různé reálné scany, GPU/CPU a celý zabalený runtime; cílené testy balíčku/DLL neprokazují fyzickou přesnost.
- CPU KNN workers: syntetických 100k bodů/dotazů, `k=6`, přesná shoda indexů i vzdáleností; medián 338,03 ms při 1 workeru, 146,75 ms při 4 (**2,30×**) a 112,10 ms při 8 (**3,02×**). Je to jediný workload bez měření souběžné zátěže; zavedení musí respektovat manifest `cpu_threads`/OMP a nezhoršit celkovou propustnost.
- API cold import: pět nových procesů, median/p95 **13,56/27,47 s**; Torch kumulativně 8,04 s, rekonstrukce 4,59 s, CadQuery 3,12 s. Lazy import nebyl zaveden, protože `/version` hlásí živé capability. Nejdřív rozhodnout a otestovat API kontrakt, startup aplikace a end-to-end běh; samotná mikrooptimalizace importu není přijatá změna.
- Quest gzip: UnityWebRequest a JsonUtility přijaly payload se 120 000 floaty; 587 950 B → 175 122 B. V TestClientu gzip snížil payload, ale zhoršil latenci: test CAD 184/200 ms → 305/317 ms median/p95. Nezapínat plošně bez měření na fyzickém Quest/Wi-Fi a bez vyčíslení CPU/latence.
- Stereo matcher, foto-hashování a další screeny: výsledky jsou smíšené, syntetické nebo obcházejí produkční manifest/side effects; neproměňovat je v produkční dispatch bez parity celého toku a opakovaného měření.

### GPU stav

Projekt uvádí CUDA cesty pro point-cloud KNN, deduplikaci meshe, RANSAC a metrologickou distance matrix s CPU fallbackem. Samotná přítomnost těchto cest není důkazem, že se v daném běhu použila CUDA ani že zrychlila celý workflow. CadQuery/OpenCASCADE zůstává CPU-only; spline fitting používá SciPy CPU cestu. Pro každou vhodnou etapu je stále třeba doložit: skutečné zařízení a kernel/dispatch, warm-up a synchronizaci, medián/p95, VRAM/peak memory, CPU fallback, přesnou numerickou/paritní toleranci a dopad na celou pipeline. Zvlášť zůstává neověřený výkon CUDA na nezávislých 2–8 skenech a RTX 5070 Ti.

## Testování a benchmarky, které chybí k obhajitelnému „vše ověřeno“

### Coverage a mapování kódu

Není platný aktuální celkový coverage report. Dřívější coverage běh byl přerušen na pokyn nespouštět full testy; jeho výstup není výsledkem. Dosavadních **13** cílených testů po vypnutí Rust ICP a dalších malé cílené sady (např. 2 voxel fixture testy) jsou lokální evidence, nikoli coverage celého projektu. Neexistuje zde ověřené procento pokrytí všech Python modulů, Rust exportů, VR/Unity skriptů, PC UI a processing cest.

Zbývá vytvořit/udržovat mapu `funkce/modul → jednotkové testy → integrační scénář → UI/VR/E2E → benchmark nebo výslovný důvod, proč se netestuje`. U každé větve zapsat nepokryté hrany, chybové stavy, cancellation, fallback a hranice důvěry. Coverage se později měří cíleným během bez testmon selekce podle projektových pravidel, ale až samostatně povoleným a rozsahem přiměřeným krokem; v tomto dokumentačním tasku se suite nespouštěl.

### Konkrétní chybějící ověřovací vrstvy

1. **Unit/regrese:** tie-breaky nearest-neighbor; validace rigidního SE(3), jednotek/měřítka a degenerovaných vstupů; zachování identity zdrojů/hashů; checkpoint obnova a výměna referencí; serializers STEP/PDF/CAM; všechny nové UI error states.
2. **Integration/API/MCP:** import→calibrace→registrace→reconstruction→review→export→confirm přes skutečné lokální API a registry; restart/cancel procesů; MCP nástroje se správnou autorizací a chybami; ověření neměnných artefaktů.
3. **Browser/desktop/Quest:** reálné Tauri GUI a browserové toky, žádné jen syntetické screenshoty; výběr/undo/review; prázdný/černý passthrough; kabelové i bezdrátové Quest spojení, přenos a export; fyzické ovladače a cílové rozlišení.
4. **GPU/CPU parity:** stejné zaznamenané vstupy na GPU i CPU, včetně no-GPU fallbacku, shodné transformace/metrologie v definované toleranci, doložené skutečné CUDA dispatch a peak VRAM; u nesupportovaných etap deklarovat CPU-only stav.
5. **Stress/odolnost:** opakované velké scany a více souběžných úloh, limit CPU threadů, GPU contention/OOM, rušení práce, pád a restart procesu, plný disk/částečný artefakt, vadný vstup a korektní recover bez orphan procesu nebo ztráty původních dat. Chybí jednotná sada receiptů a měřených limitů pro tyto případy.
6. **Benchmarky:** stabilní párový harness s warm-up, několika opakováními, median/p95, peak RAM/VRAM, verzí hardware/driveru, velikostí a hash vstupů; profily od malé fixture po reálný velký scan; měřit dílčí etapy i celý uživatelský tok. Jediný syntetický workload nebo jednorázový speedup nestačí.
7. **Fyzická akceptace:** 15/15 CMM a kalibrovaná měřítka, viz výše. Do dodání zůstává fyzická přesnost nepřijata bez ohledu na zelené syntetické testy.

Projektové markery pro selektivní smyčku jsou `unit`, `integration`, `gpu`, `browser`, `e2e`, `slow` a `distribution`. Každý pozdější běh musí vybrat jen dotčené markery; žádný full suite nebyl v rámci tohoto auditu spuštěn.

## Doporučené pořadí práce

1. **Uzavřít host crash a čisté vypnutí procesu.** Bez toho nelze věřit instalaci ani lokálnímu model runtime.
2. **Zpřesnit scope a stav položek v auditním plánu.** Zachovat hranici mezi dokončenými Audit3 úkoly, otevřenými multiscan/PCVR položkami a dvěma blokovanými host/physical gates.
3. **Dokončit multiscan na nezávislých reálných vstupech.** Nejprve korektní graf překryvu, cyklická konzistence, měřítko, review-only ambiguity a CPU/CUDA shoda; Rust ICP neaktivovat, dokud neprojde SciPy tie parity a nepřinese měřený zisk celé registraci.
4. **Dodat otevřené uživatelské výstupy a GUI stavové chyby.** Passthrough diagnostika, samostatný PCVR build/metadata, PDF, CAM postprocesor a provenienční real-scan/CMM intake.
5. **Dopsat mapu testů a targeted stress/performance profily.** Každé tvrzení spojit s konkrétním příkazem, vstupním hashem, verzí buildu a receipt souborem; full suite vyhradit samostatnému oprávněnému release kroku.
6. **Prokázat celý kandidátový tok v aplikaci/MCP/browseru/Questu a na GPU, potom fyzickou metrologii 15/15.** Release zůstává `NOT_RELEASED`, dokud není každá příslušná brána doložena.

## Důležité receipts a zdroje, které se nemají zaměňovat

- Rust nearest-neighbor tie correction: `docs/superpowers/evidence/multiscan-registration-rust-nn-2026-11-30.json`.
- Rust multiscan voxel fixture win: `docs/superpowers/evidence/multiscan-voxel-real-fixtures-2026-12-01.json`.
- API import/startup: `docs/superpowers/evidence/api-import-startup-2026-12-01.json`.
- Quest gzip: `docs/superpowers/evidence/quest-unity-gzip-2026-12-01.json`.
- CPU KNN workers: `docs/superpowers/evidence/gpu-knn-workers-100k-2026-12-01.json`.
- Nezávislé cílené výsledky, fixy checkpointu a další screeny jsou rozebrány v [historical 2026-11-29-exhaustive-runtime-optimization.md](https://github.com/Harfusha/mesh2cad-studio/blob/3d3105e48587472d38ddb6c67c6afc9be902bbc1/docs/superpowers/plans/2026-11-29-exhaustive-runtime-optimization.md); syntetický prototyp nebo receipt historické chyby se nesmí vydávat za produkční akceptaci.

## Rozhodovací pravidlo

Výkonové změny přijímat pouze tehdy, když současně zachovají geometrii, jednotky, provenienci, nejistotu a bezpečné CPU fallbacky; projdou relevantními cílenými regresními testy; a přinesou měřitelný přínos v celém skutečném uživatelském toku. Kde důkaz chybí, zůstává výsledek **neověřený** a release brána zavřená.
