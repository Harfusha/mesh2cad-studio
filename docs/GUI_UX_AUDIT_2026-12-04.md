# Sanitized copy of the independent GUI/UX audit

## Stav integrace na masteru

Původní audit níže zachycuje stav před integrací. Aktuální GUI checkpoint je lokální commit `34c7fca` na větvi `master`, jehož parent je `239d380cff435a39e45dc6578c8b0a87f53e8cd9`; relevantní testy jsou čisté a zahrnují commitnuté změny. Commit `7f3b11e` s opravou MCP fixture je začleněn. GUI patch v3 doplňuje dynamické čtení stavu uložených položek při návratu k otevřenému projektu, zahrnutí obrysů neznámých oblastí do Fit view a opravu zastaralého Python kontraktního testu.

Uzavření předchozích čtyř browser selhání, cílený rerun: 4/4 prošly. Všechny čtyři byly neaktuální nebo křehké testovací předpoklady, ne reprodukovaná chyba produktu:

- `test_chromium_gui_with_same_origin_session`: syntetický klikací bod ležel přesně na hraně CAD trojúhelníku. Fixture přesunuta do vnitřku většího trojúhelníku.
- `test_chromium_guided_wizard_upload_scale_and_step_download`: test volil češtinu, ale hledal anglický text tlačítka. Očekávání změněno na aktuální český popisek.
- `test_cleaning_area_selection_and_undo_are_asset_scoped_in_chromium`: fixture používala `zoom=1` místo projektoru fitujícího body jako viewer. Výběrové souřadnice nyní používají `fitZoomForPointSets`.
- `test_chromium_discards_copilot_results_after_project_switch`: přepsání `window.fetch` po startu aplikace neovlivní API klienta, který si funkci zachytil při inicializaci. Obě odpovědi nyní řídí Playwright `page.route`.

Přesně na stromu později commitnutém jako `34c7fca` prošla celá relevantní sada `tests/test_browser_gui.py tests/test_guided_studio_browser.py tests/test_open_surface_draft.py tests/test_tool_finder_browser.py`: **84 passed**, 1 Starlette deprecation warning, 471,65 s. Cílené čtyři testy: **4 passed**, 1 warning, 119,47 s. `tests/test_open_surface_draft.py::test_open_surface_draft_in_browser`: **1 passed**, 1 warning, 16,02 s. Nová `test_fit_view_keeps_unknown_region_edges_inside_the_overlay`: **1 passed**, 1 warning, 4,89 s; po Fit view ověřuje všechny body neznámého obrysu v rozměrech SVG overlay. Windows, Python 3.11, lokální FastAPI a headless Chromium. Hosted CI neběželo. Nativní desktop balíček, živý VR klient ani fyzický Quest ověřeny nebyly.

OCP vlastník mezitím oznámil zelené shard běhy 16–18 (119 + 117 + 69) na `7f3b11e`; původní adaptive timeout se podařilo zopakovat jako úspěšný ve dvou samostatných bězích, ale příčina původního timeoutu zůstává nevysvětlená. Jde o výsledek jiné revize a nesmí se vydávat za ověření tohoto checkpointu.

## Strict TypeScript migrace

`git ls-files` na tomto checkpointu našel dva sledované JavaScript zdrojové soubory: `web/app.js` a `web/viewer.js`. Ověřený build výstup `web/dist` je generovaný a ignorovaný; nepočítá se jako ručně udržovaný JavaScript zdroj. Přísná diagnostika bez emitování (`node node_modules/typescript/bin/tsc --allowJs --checkJs --strict --noEmit --target ES2022 --module ESNext --moduleResolution bundler --lib ES2022,DOM,DOM.Iterable --skipLibCheck web/types.d.ts web/app.js web/viewer.js`) hlásí 2 147 chyb: app 1 627, viewer 520. Tato diagnostika je sizing, nikoli úspěšný statický gate. Migrace zdrojů do `.ts`/`.mts` a odstranění těchto chyb zůstává otevřené; bez `any` či vypnutí strict checks.

### Fit view TypeScript slice

Strict helper `web/viewer-fit.ts` now selects visible scan/CAD/proposal/uncertainty/unknown-region points and delegates zoom math to the existing camera projection. `web/viewer.js` remains the runtime shell; compiled `/studio/dist/viewer-fit.js` loads before it. Direct-viewer benchmark/browser fixtures now load that required helper. The fit fixture in `test_viewer_heatmap_browser.py` computes the expected projection with the viewer's fitted zoom instead of assuming zoom 1.

Verification on the candidate tree: `npm run build`, `npm run typecheck`, `npm run test:typescript` (**330 passed**), and browser suites `tests/test_browser_gui.py tests/test_guided_studio_browser.py tests/test_open_surface_draft.py tests/test_tool_finder_browser.py tests/test_viewer_heatmap_browser.py` (**85 passed**, one Starlette deprecation warning, 426.25 s). Fit-specific unit and clipping checks passed. This slice changes no Rust and makes no performance claim.

# Scan2CAD Studio – nezávislý GUI/UX audit (4. 12. 2026)

Základ: čistý master f17930bb1e7ad0ae524bbfe15a3b29834341f0e4, samostatný již existující neaktivní ověřovací checkout. V živých checkoutech agentů nebyly změněny žádné soubory, žádný push/merge/deploy. Patch v3: `GUI patch v3`, SHA256 57F2222556F9B3AE99F55DB4F31E7E2F502F4B192A78E2FA4D9DC43648CFF591; reverse apply check proti ověřovacímu checkoutu prošel. Patch nelze bez předchozí integrace masteru aplikovat do zastaralé aktivní audit větve: chybějí jí moduly oddělené na masteru.

Testy běžely proti skutečnému lokálnímu FastAPI/Uvicorn a headless Chromiu se syntetickými skeny. Síťové chyby/queue stavy byly řízeně simulované, nikoliv skutečná porucha provozu. Browser NENÍ akceptace nativního balíčku Windows/macOS/Linux nebo fyzického Quest/PCVR.

## Evidence a nálezy

| ID | Reprodukce / problém | Závažnost | Oprava / stav |
|---|---|---|---|
| UX-01 | První spuštění: prázdný seznam a neoznačené pole, žádný zřejmý proces | Střední | Viditelný název projektu a pomoc, 4 krokové karty EN/CZ, neaktivní vyhledávání pro prázdnou knihovnu. Hotovo v patchi, prokázáno screenshotem. |
| UX-02 | Příprava: nezávislé scrollování ztrácelo nadpis; obsah u spodního tlačítka byl částečně ořezán bez vodítka | Střední | Sticky orientace/krok jen pro desktop, scroll padding + reálný dynamický indikátor dalšího obsahu s ResizeObserver, bez ovlivnění celé stránky na krátkém displeji. Hotovo. |
| UX-03 | Selhání tvorby: slabá Retry akce, nadbytečné texty, bez numerického progress | Vysoká | Primární Retry před rozbaleným seznamem, 0/7 či skutečný počet kroků, manuálně zavíratelné detaily, jedna srozumitelná zpráva u neúspěšného startu. Hotovo. |
| UX-04 | Při reálném terminálním selhání poller znal aktuální a poslední uloženou fázi, ale catch je přepsal syntetickým FAILED_TERMINAL | Vysoká | Zachovat skutečný job a progress, známý důvod, poslední uložený krok a fázi při chybě; označit neúspěšný krok barevně, nevymýšlet nedostupné údaje. Hotovo, řízený job 4/7 a známý důvod ověřen. |
| UX-05 | 3D sken v náhledu byl přibližně 265×205 px na plátně 940×495 a tlačítko Fit view jen resetovalo zoom=1 | Střední | Skutečné matematické ohraničení viditelných scan/CAD/proposal/uncertainty bodů s 12 % okrajem vzhledem k rozměrům plátna, bez změny měřítka/transformace; Fit zachovává orientaci a ruší běžící animaci. Větší přibližně 420×320 px sken na stejné ploše. Matematické testy i nový pixelový browser test. |
| UX-06 | Před Build uživatel neviděl potvrzená data | Střední | Skutečný zdrojový název, potvrzené mm/jednotku (pokud hodnotu poskytuje stav), automatický režim a standardní rozměry. Nepředstírá detekovaný backendový engine. Hotovo. |
| UX-07 | Revize a export: hlavní tlačítko Open surface (STEP) pojmenovávalo typ geometrie, ne akci | Nízká | Download open surface (STEP) / Stáhnout otevřený povrch (STEP), pro uzavřený model Download model (STEP); zachováno důrazné varování o otevřeném povrchu. Hotovo, cílený browser test čeká na výsledek. |
| UX-08 | Vysvětlení ovládání 3D skryté až za View & navigation | Nízká | Obvyklá nápověda otáčení, zoom, mezerník viditelná až po načtení geometrie; ověřeno vzhledem k prázdnému náhledu. Hotovo. |
| UX-09 | Tool finder dlouhý scroll seznam bez viditelného počtu výsledků | Nízká | Zviditelnit již existující lokalizovaný ARIA count a styl scrollbar; klávesové ovládání zachováno. Hotovo. |
| UX-10 | Cíle disclosure summary 18–20 px, obtížněji klikatelné | Nízká | Min. 24 px pro skutečně interaktivní disclosure, checkboxy posouzeny podle celého labelu, resizery zůstávají úzké z podstaty účelu. Hotovo, matrix repeat čeká. |
| UX-11 | Stará CZ browser smoke aserce očekávala příslib zastavení vždy po aktuální fázi, aktuální poctivá copy mluví o bezpečném zastavení a uloženém průběhu, je-li k dispozici | Nízká | Synchronizována zastaralá aserce; samostatný smoke rerun po integraci. |

## Coverage matrix a hranice

| Oblast | Ověřená vrstva a stavy | Stav |
|---|---|---|
| Library/start | EN/CZ, empty, populated, loading/failed/retry, create/open/search, zachování rozepsaného názvu, navigace | 27/27 guided/library/narrow před druhým patchem; finální cílený rerun |
| 4 kroky | Import, potvrzení jednotek/změřeného rozměru, nenastartuje job implicitně, změna vstupu, disabled stavy, krokové klávesy | Stejný reálný browser + API, cílený rerun |
| Multi-scan a foto | Mockované/degraded i skutečné lokální fixture historicky; nové kompletní specializované browser testy nebyly dokončené | Otevřené; další kolo po integraci |
| 3D viewer | Scan, model, compare, Fit, orientation, zoom/keyboard, overlays a částečně geometrické hranice | Math test všech bodů bez ořezu, actual pixelová kontrola. Specializované heatmap/cleansing interakce zůstávají v následném kompletním rerunu. |
| Build queue | Ready, 503 fail, terminal fail, 4/7 skutečný stav z řízeného jobu, paused/queued podle fixture | Browser / syntetická odpověď API; PC GPU engine neověřen |
| Review/export | Skutečný CPU draft s otevřenou geometrií, STEP download/reopen a varování | Baseline guided test prokazatelně prošel; cílený finální rerun |
| Settings | AI inventory unknown, degradace 503, assistant disclosures, backup warning, terminal disconnected, diagnostics | Locale/width screenshoty a ARIA. AI online, složité terminálové session a reálný ZIP roundtrip ještě vyžadují kompletní rerun. |
| Všechny viditelné ovládací prvky | 71 route/state/viewport záznamů, 70 screenshotů, 71 aria snapshots, 3 323 DOM viditelných prvků před v2, bez horizontálního přesahu, chybějícího odvozeného jména či aria-labelledby ID | V2/v3 nová opakovaná matrix; jedná se o inventuru, nikoli důkaz, že se provedla každá mutační operace. |
| Rozměry a lokalizace | EN/CZ, 320×720, 390×768, 640×360, 768, 1024, 1366, 1920/1080; focus/klávesnice, žádný theme switch nabízen | Browser fixture a matrix; 200% zoom samostatný existující scénář neprošel celým v tomto kole |
| Packaged Windows/macOS/Linux, Quest/PCVR | Bez spuštění balíčku ani fyzického headsetu; žádné tvrzení o akceptaci | Otevřené: vyžaduje zařízení, nativní runtime a fyzické skeny |

## Testy
- Čistý base f17930bb: 20/20 guided browser testů, 137,63 s.
- Iterace 1: 27/27 guided/library/narrow, 337,77 s; 35/35 cílených Node; TS build/typecheck a diff --check prošly.
- Iterace 2: 15/15 Node včetně matematiky a projekcí, build/typecheck prošly. 7/8 browser; jedna falešně pozitivní pixelová kontrola započítala barevnou osu náhledu. Test upraven na robustní percentily bodových pixelů; přesné geometrické hranice ověřuje matematický test.
- Iterace 3: TS build, striktní TS typecheck, 41/41 Node, git diff --check a reverse patch check prošly. Finální cílený Chromium + nová matrix probíhají.
- Specializovaný browser marker má 127 scénářů celkem. První pokus zbylé sady zastaven po dvou průchodech a třech chybách, protože následoval nový patch. Přesně reprodukována zastaralá smoke aserce CZ textu pozastavení. Zbývající shardy/selhání NEJSOU potvrzené jako opravené, navázat po integraci.

## Cesty důkazů
- Baseline: `[lokální TEMP cesta]`
- První oprava: `[lokální TEMP cesta]`
- Druhá oprava: `[lokální TEMP cesta]`
- Finální v3: `[lokální TEMP cesta]`
- Ovládací prvky před v2: `[lokální TEMP cesta]` a jednotlivé screenshoty/ARIA
- Finální matrix: `[lokální TEMP cesta]`

## Finální v3 matrix
PASS 43,74 s; 71 záznamů, 70 screenshotů, 71 browser ARIA stromů a 3 323 DOM výskytů. Nula horizontálních přesahů stránky i měřených prvků, nula odvozených chybějících názvů nebo neplatných aria-labelledby ID a nula měřených button/summary prvků pod 24 px. Checkboxy a záměrně úzké resizery se neposuzují podle samotné vizuální šířky. Test skutečného ovládání vyžaduje každá příslušná funkční fixture.

## Finální v3 funkční rerun
10 prošlo, 1 selhal, 52 deselected (157,94 s). Úspěšné byly cílené first-run EN/CZ, potvrzení skutečného měřítka a preflight summary, request failure/retry, terminální stav 4/7 a poslední skutečně uložená fáze, fit renderovaných bodů na všech 4 šířkách, skutečný CPU review/download/reopen, 3 úzké viewport scénáře a lokalizovaný viditelný tool finder count. Selhal test_open_surface_draft_in_browser na 30s timeout při obnovení uloženého projektu v select_saved_project_in_browser (tests/conftest.py:159), **před** ověřením nového export popisku; není ověřeno, zda jde o starší chybu či regresi. Samostatný guided real build/open-surface download a reopen prošel, screenshot zobrazuje nový CZ popisek i stažený model.step. Neklasifikovat v3 jako celoplošně green. Druhé kolo po integraci: diagnostikovat timeout uloženého projektu, starší specializované shardy a rozšířit fit o hranice dashed unknown háčků; model samotný je v záběru, orientační overlay občas sahá až k okraji.

Během práce se master posunul na e752403e36bca281580c30d78f658dd4561530cc, pouze +4 řádky docs/ARCHITECTURE.md mimo všechny testované GUI soubory. Výchozí f17930bb je jeho předek, reverse check finálního patch na aktuálním checkoutu stále prošel. Žádný commit ani push tohoto GUI patch nebyl proveden.
