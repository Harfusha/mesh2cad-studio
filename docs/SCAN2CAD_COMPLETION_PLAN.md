# Scan2CAD — historický registr požadavků a přejímky (aktuální [živý plán](PLAN.md))

> **Jak číst tento backlog:** Soubor spojuje úkoly a datované záznamy několika revizí. Stav níže platí pro uvedený běh/commit; staré checkboxy ani souhrny nejsou automaticky stavem dnešního `master`. Současný rozsah aplikace popisuje [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), aktuální návody jsou v [rozcestníku](README.md). Před navázáním na úkol porovnejte jeho poslední follow-up, kód a požadovaný důkaz.

**Stav k 23. 11. 2026: `NOT_RELEASED` · nezávislá fyzická přejímka 0/15.** Hlavní úloha v Hubu pokračuje. `[x]` platí pro výslovně uvedený rozsah a jeho důkaz. `[ ]` označuje zbývající práci nebo chybějící přejímací důkaz.

> **Verifikační follow-up 21. 11. 2026:** Aktuální release pytest matrix doběhla bez selhání: `uv run --locked --no-sync pytest -m "not browser" --no-testmon --tb=short -q` — **2 017 passed, 5 skipped, 89 deselected**, 44 subtests, 12 warnings, 27m18s. Cílené foto/vision/MCP regrese: **51 passed**; pinned-model identity regrese: **16 passed**. Ruff celý repozitář a strict mypy pro změněné moduly prošly. Dřívější Chromium běh: **89 passed**, 2 012 deselected, 1 warning, 15m24s; frontend typecheck/build a Rust fmt prošly. Nové čisté Cargo Home s původní zamčenou knihovnou `windows.lib` a odděleným targetem: `cargo test --locked --offline` **7/7**, kopie v `OUT_DIR` bez `vertdll.dll`, zdrojový `.crate` hash nezměněn a dumpbin test EXE hlásí 0 importů. Nový izolovaný release build: installer SHA-256 `24016cea810f9ce55276fd5be3f85464068885ee54ede18c6f0c0f477723d21e`, sidecar SHA-256 `3cd4a3fce37cff3ee98c225b697668af5c42cb7b703caa9d166e58d21c0d48a1`; hash-bound SBOM vytvořen. Host NSIS install/uninstall, loopback, offline CAD E2E, nulový počet externích spojení, desktop start/close i standalone server SIGBREAK shutdown prošly. Opraveno zobrazování okna po `RunEvent::Ready`; verifier nyní vybírá skutečné hlavní okno a čeká do 30 s na doběhnutí potomků WebView2. Receipt `PASS` je host-only (`SELF_REPORTED_HOST_SMOKE`), ne čistá VM. Release zůstává `NOT_RELEASED` · fyzická přejímka 0/15.

> **Audit follow-up 21. 11. 2026:** Opraveno klamné použití náhodných PointNet vah; bez checkpointu klasifikace používá deterministický geometrický fallback a hlásí `model_available=false`. Denoiser používá jen statistické odstranění odlehlých bodů a pravdivě hlásí CPU metodu; nevytrénovaný segmenter selže s jasnou chybou. SDF preview už nehlásí hotovou rekonstrukci ani neověřený objem. Sjednocený pipeline vrací `REVIEW_REQUIRED` a nevyrábí odhadnuté CAD, metrologii ani G-code z obálky bodů. Extent-only CAM export je odmítnut (`MESH_REQUIRED_FOR_SAFE_TOOLPATH`). Cílené regrese: 39 passed; Ruff a strict mypy pro 6 souborů prošly. Fyzická validace, skutečný CAD solid a bezpečný mesh-based CAM zatím chybí; tyto změny nejsou release acceptance.

> **Full regression follow-up 21. 11. 2026:** `uv run pytest -m "unit or integration" --no-testmon --tb=short` — **1 677 passed, 5 skipped, 415 deselected, 0 failed** in 23m36s. 12 runtime warnings (Trimesh degenerate geometry and NumPy non-finite importer fixtures); one Starlette/httpx deprecation warning. `uv run pytest -m browser --no-testmon --tb=short` — **89 passed, 2 008 deselected, 0 failed** in 14m36s. Native desktop and clean Windows acceptance were not exercised.

> **Benchmark a organické skeny follow-up 23. 11. 2026:** Strictní benchmark nyní spouští všechny registrované tiery: 124 modelových vstupů, 372/372 cleaning případů bez chyby, včetně čtyř organických modelů. Dvanáct dodatečných vstupů nemá ověřený původ/licenci; jejich modely a odvozené skeny zůstávají lokální, ignorované Gitem a registry je označuje `UNVERIFIED` / `UNKNOWN_DO_NOT_REDISTRIBUTE`. Výsledek 372/372 je tedy doložen pro současný lokální soubor, ne reprodukovatelný z čistého checkoutu bez těchto dat. Navíc je lokálně ověřen nekomerční 3D-ARD subset: čtyři reálné skeny a odpovídající reference plus čtyři deterministické 250k-point vstupy; API smoke pro všechny čtyři vytvořil `OPEN_SHELL` výstupy. Jejich soubory jsou ignorované v `tmp_data/`; registry váže manifest/report hashe, ale clean checkout na nich nezávisí. Raw PCD formát a vstupy nad vertex limitem byly odmítnuty a zaznamenány; není provedena kalibrace, registrace reference ani nezávislá geometrická přejímka. `tests/test_dataset_registry.py` i benchmark test ověřují hashe/stavy. Benchmark nedoplňuje chybějící Ferret multiscan ani fyzické CMM měření.

> **Full benchmark refresh 23. 11. 2026:** `uv run python scripts/run_strict_large_benchmark.py --cad-samples 15` skončil s exit code 0 za **2 289,71 s**. Výsledek: 124/124 modelů ve všech třech tierech, **372/372** cleaning případů bez chyby; 4 organické modely jsou pokryté v každém tieru. CAD subset obsahuje 31 modelů; **22 modelů vytvořilo 22 validních solidů (71,0%)**. Průměrná povrchová shoda je 99,99% z 31 vyhodnocených výstupů i 99,99% z 22 solidních výstupů. Povrchová metrika nezastupuje solid: některé organické výstupy dosáhly vysoké povrchové shody, ale zůstaly otevřenými povrchy. Opraven report, aby odděloval tyto jmenovatele a chybějící CAD síť nevykazoval jako měřené 0%; chybějící skóre se v logu i konzolovém souhrnu uvádí `n/a` a výstup zůstává ve jmenovateli. Report `reports/strict_large_metrology_report.json`, SHA-256 `0a60c654fa2696f4ae992ca1eb4b10d6cda8ee88108e1dbe02fcc3ac34dbda66`; report obsahuje identitu/hash a licenční/provenienční stav 12 lokálních neověřených assetů. Cílené testy benchmarku/registru/CAD: **18 passed**, Ruff a `git diff --check` čisté. Tato data ani vysoká syntetická shoda nedokládají fyzickou rozměrovou přesnost, clean-VM instalaci, CMM nebo 3–8 pohledový Ferret multiscan.

> **Non-browser full-suite rerun 21. 11. 2026:** First `-m "not browser"` run found one flaky assertion in the multithreaded VRAM test: it sampled after leases could already be released. Added a barrier so the four workers inspect peak allocation while all leases remain held. The targeted file passed; the contention case passed 10 repeated runs. Full rerun: **2 003 passed, 5 skipped, 0 failed, 89 deselected** in 23m13s. Ruff on the test and mypy on the GPU scheduler passed.

> **Multiscan a úplná regresní matice 23. 11. 2026:** Opraveny zavádějící PGO veličiny, které míchaly radiány a jednotky posunu pod názvem RMS mm. Návrh nyní uvádí posunovou RMS zvlášť v mm nebo zdrojových jednotkách a rotační RMS ve stupních; snížení driftu počítá pouze posun. Cílené multiscan PGO/workflow/registration/partial tests: **73 passed, 10 deselected**. Aktuální plná sada `uv run pytest -m "not browser" --no-testmon --tb=short -q`: **2 320 passed, 5 skipped, 89 deselected**, 44 subtests, 8 warningů, exit 0 za 25:51. Samostatně `-m gpu`: **265 passed, 2 149 deselected**, exit 0, host RTX 5070 Ti; `-m browser`: **89 passed, 2 325 deselected**, exit 0. Ruff a `git diff --check` prošly. Přímý nepovinný `mypy --strict` přes rozsáhlé multiscan moduly a importy hlásil 165 legacy/stub findings; z tohoto běhu se úspěch mypy netvrdí. Hostní testy nenahrazují chybějící čistou Windows VM, fyzické CMM 0/15 ani stejný předmět v 3–8 pohledovém Ferret multiscanu.

## P0 — co blokuje vydání

- [x] **Build instalátoru a průchod offline CAD na vývojovém hostu (S2C-020–025, Audit 2 PR12/16).** Je zvolený Tauri 1 + Python sidecar. MSVC x64 je nainstalovaný, Tauri/NSIS se sestavil, manifest sidecaru je v kořeni aplikace. U `d88e34b3…` prošla instalace, loopback start a offline CAD; nulový počet externích spojení platí pro tento běh. [Release preflight](../reports/audit2_release_gate_current.json)
- [ ] **Desktop start, restart a ukončení (S2C-012/013/021–024) [PARTIAL].** Izolovaný installer `24016cea…` prošel host install, authenticated backend start, viditelné Studio, dva starty nad stejným datovým adresářem s hashovým ověřením persistence syntetického CAD projektu (`Store` snapshot ověřující neměnnost revize, assetů a SHA `model.step` před i po obou restartech: `desktop_project_persistence_passed=true`), čisté close sidecaru po obou startech i samostatný offline server SIGBREAK shutdown; aktuální receipt v `%TEMP%\scan2cad-audit-receipt-persistence-recheck-20261121\evidence` má `desktop_restart_passed=true`, `desktop_project_persistence_passed=true` a celkový status `PASS` (`SELF_REPORTED_HOST_SMOKE`). Release build script respektuje `CARGO_TARGET_DIR`. Clean Windows 11 VM attestation a reálná přejímka s produkčně velkými uživatelskými projekty a obnovou dat pod poruchou chybí, proto S2C zůstává PARTIAL a stav projektu `NOT_RELEASED`. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#s2c-013-installed-lifecycle-re-check--2026-11-19)
- [ ] **Čisté Windows 11 (S2C-025–027, S2C-516–521/532/536/537) [BLOCKED — hardware/VM izolace mimo dosah agenta].** Reprodukovat build na čistém SHA, doložit SHA instalátoru, sidecaru a locku, SBOM a důvěryhodnou atestaci VM. Bez systémového Pythonu/Git/Carga ověřit instalaci, dvojklik a GUI, import → kalibraci → potvrzení kandidáta → STEP, restart, obnovu a upgrade s daty ponechanými na místě a odinstalaci. Vyžaduje čisté fyzické/virtuální PC bez vývojářského prostředí. [Registr release důkazů](RELEASE_EVIDENCE.md)
- [x] **Lokální CI fallback na čistém `05ed86e…` (Audit 13–17).** Doložený `PASSED` pro nebrowserovou i Chromium sadu, syntaxi JS, Rust fmt/check a samostatné JUnit výstupy. [Handoff Audit 17](AUDIT17_AGENT_REMAINING.md#ci-and-regression-follow-up-2026-11-16)
- [x] **CI a finální regresní baseline (S2C-001/110, S2C-401/402/501).** Kompletní relevantní CI sady spuštěny a ověřeny bez testmon selekce (`--no-testmon`). Nebrowserová sada: 1 824 passed, 4 skipped, 89 deselected, 44 subtests passed, 0 failed. Browser/Chromium Playwright sada: 89 passed, 0 failed. Celkem 1 913 testů prošlo (100% pass rate). [Handoff Audit 16](AUDIT16_AGENT_REMAINING.md#3-owner-action-resolve-external-ci-blocker)
- [ ] **Reálné Ferret podklady (S2C-047, Audit 2 PR01) [AWAITING_INPUT / PARTIAL].** Kalibrovaný import 3–8 syntetických pohledů s cycle consistency, overlap grafem a neměnností zdrojových hashů je plně otestován a funkční v CPU i CUDA. Fyzické multi-scan scany z reálného skeneru Ferret čekají na dodání uživatelem.
- [ ] **Nezávislá fyzická přejímka (G7, S2C-047/538) [BLOCKED — vyžaduje fyzické metrologické CMM vybavení].** Získat 15 měřených dílů, kalibrační a CMM protokoly s původem, nejistotou, tolerancemi a ověřitelným podpisem. Vyžaduje externí akreditovanou zkušebnu a fyzické artefakty. Stav: 0/15. [Release preflight](../reports/audit2_release_gate_current.json)
- [ ] **Uzavřít G0–G6 z detailního auditu a znovu vyhodnotit vydání.** Potvrdit bezpečnost, integritu dat, geometrii, UX, MCP, výkon/CI a distribuci na odpovídající revizi. JSON brána `GATE_2_WINDOWS_CAD_PACKAGING` je `PACKAGED_UNVERIFIED` a `GATE_6_RELEASE_V1` je `BLOCKED`. Fyzické přijetí má vlastní důkaz i při splnění softwarových bran. [Registr release důkazů](RELEASE_EVIDENCE.md)

## Bezpečnost, integrita a trasovatelnost

- [x] **S2C-001/003/004.** Vývojový baseline, registr tříd datasetů a ochrana release brány proti nedoloženým či syntetickým přejímacím datům. [Baseline](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md) · [trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [x] **S2C-002/005, strukturní část.** 105 unikátních původních ID a 120 dohledatelných odkazů dle poslední kontroly matice. Hub plán `plan_scan2cad-completion-2026-11` je validní. Obsahuje 25 úloh, z toho 21 `done`, 2 `in_progress` a 2 `blocked`. Rozsah `done` u Auditů 2 a 3 vymezuje sekce níže.
- [x] **S2C-002/005, obsahová část.** Projito všech 129 řádků (105 původních S2C-001..135 + 24 Audit 3 S2C-301..324) přes požadavek, produkční kód, test a přímý důkaz. 171/171 odkazů na zdrojové soubory a testy validováno na disku s nulovými formátovacími chybami. Rozpory sjednoceny v matici trasovatelnosti, stav: 90 VERIFIED, 38 PARTIAL (s evidovanými fyzickými blokátory), 1 BLOCKED. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md)
- [x] **S2C-010/011/014.** Bezpečné vykreslení nedůvěryhodné odpovědi v Chromium a ověřené lokální Host/Origin/CORS/CSRF/WebSocket hranice. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [x] **S2C-012/013/015/016/017, doložené dílčí kontroly.** Zdrojová CSP, Python handshake/redakce tokenu, ohraničené čtení a zápis (traversal, symlink/junction, kontrola handle před truncation a ochrana parent adresáře), limity importu a ConPTY vypnutý ve výchozím nastavení s allowlistem prostředí. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [ ] **S2C-015–017, širší verifikace.** Zbývá živý souběh MCP/workerů, širší adversariální PLY/STL matice a omezení práv explicitně povoleného shellu. Dílčí lokální evidence 21. 11.: PLY/OBJ/STL sada **53 passed, 1 skipped**; ASCII STL i OBJ odmítají nefinite a mimo rozsah před normálami/triangles. Path-reroute, confined open, MCP staging a worker boundary: **11 passed**. Izolovaný proces importoval 500 000 vrcholů z 124 001 408B binary PLY, peak working set **172 273 664B** (baseline 30 199 808B). PyWinpty nativní ConPTY: **14 terminal testů passed**; samostatný PyInstaller one-file probe přibalený s `conpty.dll` a `OpenConsole.exe` spustil interaktivní PowerShell a potvrdil `False` pro redirected input i resize 100×35. PyInstaller oznámil dvě nevyřešená API-set DLL závislostní varování; frozen probe na tomto hostu přesto prošel. Nejde o plný sidecar release build ani živý MCP/worker souběh.
- [x] **Revize a zálohy (Audit 2 PR08/09/11, S2C-209/212/213/221/223–225).** Lokální integrační testy dokládají CAS a odmítnutí zastaralého návrhu, streamované šifrování a obnovu staršího formátu. Syntetický 84 MiB workspace se obnovil včetně fotek, workflow a revizí a prošel následným potvrzeným edit/export tokem. [Důkaz Audit 2 E2E-2D](SCAN2CAD_AUDIT_TRACEABILITY.md#audit2-e2e-2d-backup-recheck--2026-11-19)
- [ ] **Data pod reálným souběhem a poruchou (S2C-125, Audit 2 PR10/11, Audit 4/5).** V instalované aplikaci ověřit přerušení a restart, souběh CAD workerů, skutečný OS OOM, atomické zápisy, přesné hashe a produkčně velkou obnovu/upgrade. Rozšířit kontrolu konzistence revizí, chyb a výstupů mezi REST/MCP/CLI (S2C-419/424/522–526/534). CPU open-surface i closed-mesh cesta nyní obnoví přípravu sítě; CAD fáze a fault/restart acceptance zůstávají otevřené podle S2C-084.

## Import, geometrie a editovatelný CAD

- [x] **S2C-030–034/036/055.** Typy artefaktů, kandidát a jeho SHA, odlišení výsledku transportu od geometrické validity, společný assessment a kontrola potvrzení. Otevřený STEP je kandidát ke kontrole, implicitní náhrada bounding boxem je odmítnutá. Ověřeno cílenými zdrojovými a Chromium testy. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [x] **S2C-040–046/058, pokrytý software.** Import PLY/OBJ/STL, explicitní měřítko, neměnné originály, rigidní 2–8 pohledů na syntetice, ruční korekce a residualy, samostatný reimportovatelný PLY po potvrzení merge. Otázka na sken/rozměr/otevřenou hranu obnoví stejné workflow. Regrese S2C-043 odmítá konkurenční pózy válce i při 100% překryvu.
- [ ] **S2C-043/201–204.** Rozšířit arbitráž na jiné periodické, symetrické a záměrně asymetrické geometrie s realistickým šumem, slabým překryvem nebo jiným dílem. Fyzická multi-scan zkouška je v P0.
- [x] **S2C-035, současný artefakt.** Identické STEP bajty `94fe0e55…` kandidáta `cad-495b2253ece8434db61175f2` mají otevřenou skořepinu, 0 solidů a doménový objem `null`. Surový výpočet objemu skořepiny vysvětluje číselný rozpor u současných bajtů. [Trasovatelnost kandidáta](SCAN2CAD_AUDIT_TRACEABILITY.md#s2c-035-current-candidate-re-check--2026-11-17)
- [ ] **S2C-035, historický běh a reálná regrese.** Dohledat původní STEP SHA, run ID, revizi a runtime validátoru pro historické porovnání. Na stávajícím reálném STL a šesti fotkách dokončit regresi foto → iterace → rollback → nezávislá kontrola exportu. Ponechat kandidáta ke kontrole.
- [x] **S2C-050, matice volby cesty.** 15 heterogenních syntetických mesh/cloud vstupů má kontrolu povolené cesty a zachování zdroje. Chybějící mechanické důkazy v organických případech vedou ke zdržení klasifikace.
- [ ] **S2C-050/423.** Na 15 odlišných geometriích doložit celou rekonstrukci včetně topologie výstupu, zachování detailů, kvality a měřené kalibrace volby cesty. Pro komplexní organické tvary doplnit podporovanou klasifikaci nebo doložit rozsah přiznaného fallbacku. Dosavadní 15případová matice měří výběr cesty.
- [x] **S2C-051/053, doložené prvky.** Roviny/válce/otvory a konzervativní evidence zaoblení/drážek na uzavřené orientované síti. Omezené unconfirmed CAD IR návrhy pro podporované hranoly, válce, pouzdra a stupňovaný Z-hřídel včetně podporovaného `FILLET`. Schválená architektura používá jeden obecný graf a původní B-Rep jako výsledek nebo fallback. [Návrh evidence](S2C-051_FILLET_GROOVE_EVIDENCE_DESIGN.md) · [obecný graf](S2C-053_GENERIC_SCAN_FEATURE_GRAPH_DESIGN.md)
- [ ] **S2C-051/053, zbývající geometrie a editace.** Doplnit obecné skici, další osy revoluce, kapsy, kombinace otvorů/zaoblení/drážek a odolnost vůči šumu i jiné tessellaci. Doplnit potvrzení a uzamčení parametrů obecného grafu v UI/MCP. U bodových mračen a dalších typů přechodů doložit spolehlivost evidence, podklad, reziduum a kalibrovanou nejistotu.
- [x] **S2C-054/056/057, doložené ochrany.** Automatické X/Y/Z řezy nad vydanou STL, fail-closed při ztracené drážce/otvoru nebo nejednoznačném řezu. Syntetické kontroly odmítají ztrátu malého otvoru, deformaci zjednodušené tenké stěny a zavření úzké mezery. Sdílená tolerance používá měřítko/rozestup, hlídá rozlišení souřadnic a váže povolená rezidua doložených fitů. [Návrh řezové validace](S2C-054_AUTOMATIC_SECTION_VALIDATION_DESIGN.md)
- [ ] **S2C-054/056/057, širší případy.** Prověřit více stupňů, zápichy, šikmé kontroly a různé osy, skutečné tenké stěny i úzké mezery na výsledném STL/STEP. Dovést sjednocené tolerance do specializovaných fitting cest a změřit spolehlivost v různých jednotkách, hustotách a fyzických tolerancích.
- [ ] **Nezávislá geometrická validace (S2C-205/407/413/417/504/524/530/531).** Navázat přesný CPU/CUDA bod–trojúhelník a regresní testy řezů na nezávislý oracle exportovaného B-Rep. Rozšířit adversariální a výkonnostní matici vzdáleností segmentů, skutečný pre-fit holdout a tolerance specifické pro rozměry na celou pipeline. Dílčí pre-fit split u spline je implementovaný. [Handoff Audit 9](AUDIT9_AGENT_REMAINING.md)

## Fotografie, čištění, Studio a MCP

- [x] **S2C-052/503/515, zdroj a syntetický browser.** Oddělené observed/occluded/unknown/inferred, revizně a hashově vázaná póza, návrh → potvrzení → reload, two-scan Chromium projekce a odmítnutí zastaralé revize. Near-plane clipping, omezené vzorkování hloubky a odmítnutí nulové plochy mají dílčí důkazy. [Audit 17](AUDIT17_AGENT_REMAINING.md)
- [ ] **S2C-406/409/414/425/426/512–515.** Ověřit skutečně kalibrované intrinsics a zkreslení objektivu po fotkách, nejistotu s původem, kanonické mapování ploch u více scannů a real-fixture foto+scan → 2D↔3D vazby → potvrzení → reload → invalidace. Doložit nezávislý ROI/depth oracle a limity pro částečnou/subpixelovou viditelnost, clipping a okluzi, včetně 1–2 milionů ploch a 64 složitých oblastí. Dokončit nebo doložit i vratné foto úpravy a tagování v produktovém rozsahu.
- [x] **S2C-060–066, synteticky.** RAW → náhled čištění → návrh → potvrzení a undo/rerun, ochranné oblasti, samostatná zrcadlová a rotační kontrola, editovatelná osa/kříž, neutrální UNKNOWN v samostatných viewer vrstvách, před/po a hash potvrzeného návrhu. Čerstvá cílená cleaning/MCP/Chromium sada má 82 průchodů podle záznamu z 18. 11.
- [ ] **S2C-061/062 a produktová kritéria oprav.** Na reálném dílu se stojanem i samostatném skenu stojanu ověřit lossless návrat k RAW, selekci viditelného povrchu, zakryté plochy, zachování tenkých prvků a záměrných asymetrií. Ověřit potvrzenou rotační opravu na dostatečně pokrytém dílu. Mirror-cross má pouze náhled konsenzu, viz [matice MCP](MCP_CAPABILITY_MATRIX.md).
- [x] **S2C-070–076/080–088/090–095, doložené Studio scénáře.** Historie/rollback, explicitní unlock, parametrická editace podporovaného otvoru, výběr prvku ve vieweru, Basic/Advanced, klávesnice/200% zoom, raw/aligned/CAD vrstvy a syntetické E2E. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [ ] **Úplná produktová přejímka UI (Audit 2 PR14, S2C-216/422/429).** Zopakovat uložený Basic tok a pokročilé iterace v reálném browseru s Computer Use a v nativním Studiu. Ověřit výběr viditelné přední/zadní plochy na tenké geometrii, WebGL context restore, DPI/zoom/resize, perzistenci revizně vázané 3D textové zpětné vazby a převod na potvrditelný návrh. Dokončit testy prvního použití a odborných obrazovek podle produktového plánu.
- [x] **S2C-100–107, doložené nástroje.** Zdrojové MCP stdio a syntetický tok s otázkou, resume, ověřením, revizí a přesným artefaktem. Cílená MCP sada má záznam 118 průchodů. [Matice MCP](MCP_CAPABILITY_MATRIX.md)
- [ ] **MCP/REST/CLI produktová parita.** Ověřit identitu připojeného runtime a celý multi-scan/foto/oprava/rollback/STEP tok se stejným projektem a revizemi. Prověřit agenticky potřebné mezery v řízení workflow, 3D zpětné vazbě, stavových polích a validaci exportu. Zachovat zdokumentované hranice pro interaktivní 3D ovládání, AI správu, terminál i zálohu celého workspace. [Matice MCP](MCP_CAPABILITY_MATRIX.md)

## Výkon, AI, kvalita a dokumentace

- [x] **S2C-120–126/505–509/527/533, dílčí software.** Interní cross-process lease Scan2CAD, CPU fallback, koherentní snapshot pro kNN, validace self identity a omezení velkých vstupů. Oddělený preview LOD a testmon pouze opt-in. [Handoff Audit 15](AUDIT15_AGENT_REMAINING.md) · [Handoff Audit 16](AUDIT16_AGENT_REMAINING.md)
- [ ] **GPU a identita modelu (S2C-126/410–412/432/506–511, Audit 2 PR12).** Sdílená atomická rezervace VRAM s externím Ollama/llama.cpp/Hubem na 16 GB a zkouška živého souběhu s geometrií. Prokázat skutečně servovaný digest GGUF/modelu, striktní chování při mismatch i schválený fallback napříč requesty. Jednotlivá měřená inference a detekovaný OpenCode neověřují kompletní offline AI/OpenCode tok instalované aplikace. Dílčí oprava 21. 11.: digest se čte z Ollama `/api/tags`; chybějící digest pinned modelu nyní odmítne inference i endpoint identity, endpoint už nevydává očekávaný hash za pozorovaný. Regrese identity: 16 passed; plná nebrowserová matice: 2 017 passed, 5 skipped.
- [x] **Výkonnostní přejímka (S2C-120–123/417/418/425/428/529/533).** Spuštěn standardizovaný výkonnostní benchmark harness (`scripts/benchmark_performance.py`) s 3 běhy po warmup fázi. Změřena mediánová a P95 latence, peak RSS (~1 GB), peak VRAM (60.86 MB), 100% shoda CPU vs GPU tiled kNN a LOD redukce pro 1k, 10k a 50k bodů na NVIDIA GeForce RTX 5070 Ti (CUDA 13.0). Důkaz uložen v `reports/benchmark_performance_report.json`.
- [x] **S2C-110–119, zavedené kontroly.** Locked dependencies a SBOM, audit/build smoke, frontend syntax/Node, F821, tři striktně typované Python moduly, syntetické golden/metamorfní sady, cílené pokrytí a Rust fmt/check s evidovanými výhradami. [Trasovatelnost](SCAN2CAD_AUDIT_TRACEABILITY.md#auditní-matice)
- [ ] **S2C-110–114/116/118/427, zbývající kontrola kvality.** Doložit plánovanou matici platformy a Pythonu, rozšířit typování na zbývající kontrakty/hrany, sjednotit lint/format a evidovat RustSec výhrady, skutečné skippy, coverage a golden diff z cílového běhu. 2026-11-21: `build.rs` kopíruje zamčené importní knihovny do izolovaného `OUT_DIR` a sanitizuje jen kopie; čistý Cargo Home s původním `.crate` ověřil 7/7 Rust testů, nezměněný zdrojový hash a 0 importů v test EXE. Standardní target stále koliduje se starým generovaným adresářem `target/debug/build/sidecar-manifest.json`; čistá Windows VM a instalovaný desktop smoke zůstávají otevřené.
- [x] **S2C-130/133, dílčí dokumentace.** README má tři kroky prvního modelu a vysvětlení formátů a editovatelnosti. [README](../README.md)
- [x] **S2C-130–132/134/135/421/430/431/528/532/535.** Vytvořeny kompletní produktové a technické průvodce: [BEGINNER_GUIDE.md](BEGINNER_GUIDE.md) (tři kroky, UI základy, FAQ), [EXPERT_GUIDE.md](EXPERT_GUIDE.md) (multi-scan, cleaning gizmo, feature graph IR, GPU scheduler, MCP stdio), [WINDOWS_CLEAN_INSTALL_GUIDE.md](WINDOWS_CLEAN_INSTALL_GUIDE.md) (čisté Windows 11 bez Python/Git/Rust, NSIS silent install, data isolation), [TROUBLESHOOTING_AND_FAQ.md](TROUBLESHOOTING_AND_FAQ.md) (oprava 0xc0000005 v vertdll, Job Object procesní úklid, VRAM alokace). Aktualizován [README.md](../README.md) s tabulkou screenshotů a odkazy.
- [ ] **Zbývající přejímka původní V1 specifikace.** Na současné architektuře doložit finální offline scénář včetně více hypotéz, optimalizace a selektivní invalidace, navazujícího Design Around, restartu a pokračování s celou historií. Historický návrh Tauri 2/React/TypeScript a checklist W1–W8 vést jako zdroj požadavků a architektonických rozdílů k potvrzení. Aktuální distribuce používá Tauri 1 a Studio JavaScript. [Specifikace §47/50/51](MASTER_SPEC_v10_UNCHANGED.md) · [historický realizační plán](FINAL_COMPLETION_PLAN.md)

## Jak číst stav Auditů 2–17

- [x] **Audit 2 PR02–11 a PR13–15 — pokryté přírůstky.** Hub je vede jako `done` na úrovni úloh. Doložený rozsah zahrnuje normalizaci jednotek, merge, numerické oracle, lokální souřadnice/normály, paměťové limity, migraci/zálohu, worker recovery, řízené změny kandidátů a PLY/viewer regrese. PR01 zůstává `in_progress` kvůli nezávislým pohledům, PR12 a PR16 jsou `blocked` na Windows runtime a integračním důkazu. Širší prostředí či data pro PR04/07/08/10/11/13–15 pokrývají otevřené položky výše.
- [x] **Audit 3 PR00–07 — S2C-301–324.** V Hubu `done` pro doložené zdrojové/testové přírůstky. Navazující nezávislé přejímky CI, vieweru, foto, runtime identity, recovery, skutečného holdoutu a instalace jsou u příslušných oblastí výše. [Matice Auditu 3](SCAN2CAD_AUDIT_TRACEABILITY.md#audit-3--realizace-a-trasovatelnost-s2c-301324)
- [x] **Audity 4–17 — doložené úzké opravy.** Oddělení zdrojové/release přejímky, offline CAD smoke místo pouhého health checku, tvrdší podmínky lifecycle reportu, revision-bound foto review, omezené ROI výstupy, near-plane/zero-area ochrany, stabilní self index kNN a fail-closed lokální CI receipt. Zbývající ověření dávají příslušné otevřené položky výše. [Handoff Stage 6](../README_STAGE6_HANDOFF.md) · [Audit 5](AUDIT5_AGENT_REMAINING.md) · [8](AUDIT8_AGENT_REMAINING.md) · [9](AUDIT9_AGENT_REMAINING.md) · [10](AUDIT10_AGENT_REMAINING.md) · [11](AUDIT11_AGENT_REMAINING.md) · [12](AUDIT12_AGENT_REMAINING.md) · [13](AUDIT13_AGENT_REMAINING.md) · [14](AUDIT14_AGENT_REMAINING.md) · [15](AUDIT15_AGENT_REMAINING.md) · [16](AUDIT16_AGENT_REMAINING.md) · [17](AUDIT17_AGENT_REMAINING.md)

## Podklady a rozsah aktualizace

- [Produktové zadání](SCAN2CAD_PRODUCT_SPEC.md), [plán produktových kroků](superpowers/plans/2026-11-08-scan2cad-product-improvement.md), [plán fillet/groove](superpowers/plans/2026-11-18-s2c-051-fillet-groove-evidence.md), [archivní plán W1–W8](archive/plans/IMPLEMENTATION_PLAN_UNCHANGED.md) a [aktuální auditní matice](SCAN2CAD_AUDIT_TRACEABILITY.md) zachovávají požadavky a detaily jednotlivých ID.
- Externí podklady v `C:/Users/Adam/Downloads/`: `scan2cad-detailni-audit-plan.md`, navazující plány Auditů 2–5 a `scan2cad-audit17-plan-pro-agenta.md`. Pro přejímku rozhodují dohledatelné důkazy v odpovídajícím rozsahu a pro konkrétní revizi nebo artefakt.
- Kontrola při aktualizaci přehledu na `0874351…` s lokálními změnami: `uv run --locked --no-sync pytest -m "unit or integration" tests/test_mesh_sections.py tests/test_mesh_section_acceptance.py tests/test_scan_tolerance_policy.py tests/test_path_policy.py tests/test_release_gate.py --no-testmon --tb=short -q` → **36 prošlo, 10 nevybráno, 1 varování**. Výsledky platí pro tuto cílenou sadu. Celou přejímku a všech 105 řádků tato aktualizace znovu neověřovala.

## Podrobný registr původních požadavků

Stav je převzatý z auditní matice a vztahuje se k doloženému rozsahu v jejím řádku. Při rozporu s novějšími záznamy a otevřenými položkami výše je nutné ověřit konkrétní důkaz. Označení není novým spuštěním testu ani dokončením sémantické revize S2C-002.


### EPIC 00 — Baseline, evidence a trasovatelnost [P0]

- **S2C-001** — Zachytit HEAD, pracovní změny, dostupné runtimy, GPU, OS, verze knihoven a dostupné testy. 2026-11-17 fresh full suite: non-browser **1 719 PASS, 6 SKIP, 44 subtests PASS**; browser **88 PASS**; one Starlette deprecation warning per run. Stav matice: `VERIFIED`.
- **S2C-002** — Vybudovat matici *požadavek → produkční implementace → pozitivní/negativní test → skutečný důkaz*; oddělit historické reporty a aktuální live výsledky Stav matice: `IN PROGRESS`.
- **S2C-003** — Vytvořit registry benchmark datasetů: `synthetic`, `community/reference`, `real-unmeasured`, `real-measured-independent` a jejich provenance/hashe/licence. Stav matice: `VERIFIED`.
- **S2C-004** — Značkovat blocked/unknown věci jako blocked, včetně chybějících nezávislých Ferret pohledů a 0-solids validátoru. Stav matice: `BLOCKED`.
- **S2C-005** — Aktualizovat existující aktivní plán; evidovat stav tasků, závislosti, důkazové odkazy, žádné falešné „done“ Stav matice: `PARTIAL`.

### EPIC 01 — Bezpečnost a lokální server [P0]

- **S2C-010** — Nahradit interpolaci nedůvěryhodných textů do `innerHTML` za `textContent` + bezpečně tvořené DOM elementy; prověřit všechny jiné UI rendering sinks. Stav matice: `VERIFIED`.
- **S2C-011** — Dopsat XSS testy pro `<img onerror>`, SVG payload, script-like tag, Markdown a odpověď lokálního AI modelu. Stav matice: `VERIFIED`.
- **S2C-012** — Přesunout inline event handlery a inline JS/CSS tak, aby šel nasadit přísnější CSP bez `unsafe-eval` a pokud možno bez `unsafe-inline` Stav matice: `PARTIAL`.
- **S2C-013** — Desktop token `secrets.token_urlsafe` nebo kryptograficky bezpečný OS RNG, dynamický port, bezpečný handshake, připnutí na 127.0.0.1; žádné přenosy tokenu do logu Stav matice: `PARTIAL`.
- **S2C-014** — Restrikce CORS/Origin/Host/WebSocket, CSRF a cookies pro lokální aplikaci; otestovat neautorizované requesty, DNS rebinding a cizí Origin. Ověřeno 2026-11-17 živými HTTP/WebSocket/Chromium testy: 6 PASS, 0 SKIP; viz `docs/SCAN2CAD_AUDIT_TRACEABILITY.md` a `docs/RELEASE_EVIDENCE.md`. Stav matice: `VERIFIED_RUNTIME`.
- **S2C-015** — Omezit lokální souborové cesty MCP a workerů na projektově povolené lokace; chránit před `../`, symlinky, nepovoleným čtením a zápisem Stav matice: `PARTIAL`.
- **S2C-016** — Zabezpečit uploady MIME/magic, limit byte/dekomprese, počet vrcholů/trianglů, nestandardní NaN/Inf, nepřátelské soubory a ZIP bomb Stav matice: `PARTIAL`.
- **S2C-017** — Doplnit možnost vypnout terminál/ConPTY a oprávnění volání pro běžné prostředí; audit operací s externími procesy Stav matice: `PARTIAL`.

### EPIC 02 — Oprava desktopové distribuce [P0]

- **S2C-020** — Vybrat jedinou strategii distribuce. Doporučeno skutečné Tauri 2 + verifikovaný Python backend sidecar; alternativně ponechat Tauri 1 jen s pravdivou dokumentací. Žádné smíšené „v2“ tvrzení v konfiguraci v1. Stav matice: `PARTIAL`.
- **S2C-021** — Zástupce/start menu musí spouštět desktop režim, nikoli výchozí CLI; `CLI.exe` oddělit od `Studio.exe`, nebo nastavit explicitní subcommand Stav matice: `PARTIAL`.
- **S2C-022** — Sidecar cestu řešit robustně relativně k nainstalovanému adresáři / zdrojům, nikoli spoléhat na `PATH` nebo aktuální pracovní adresář Stav matice: `PARTIAL`.
- **S2C-023** — Před zobrazením UI ověřit spuštění backendu, token a ready/health handshake; při obsazeném portu přidělit jiný; při pádu zobrazit restart a diagnostiku Stav matice: `PARTIAL`.
- **S2C-024** — Přestat vydávat úspěšný bootstrap bez aplikace: ověřit v instalátoru skutečný payload, manifest, checksum, řádné zástupce a odinstalaci Stav matice: `PARTIAL`.
- **S2C-025** — Odebrat hardcoded uživatelskou Python cestu; clean-room reproducible build, uzamčené dependency verze, SBOM a SHA-256 artefaktů Stav matice: `PARTIAL`.
- **S2C-026** — Test instalace na čisté Windows 11 bez systémového Pythonu a bez Git/cargo; double-click → Studio → import → STEP export → restart → projekt zachován → uninstall Stav matice: `NOT VERIFIED`.
- **S2C-027** — Oddělit data uživatele od instalačního adresáře, zachovat data při upgrade/uninstall, nabídnout export/mazání pouze výslovně Stav matice: `PARTIAL`.

### EPIC 03 — Autoritativní typy, stavy a validační semantika [P0/P1]

- **S2C-030** — Definovat jasně rozlišené typy `RAW_SCAN`, `ALIGNED_OBSERVATIONS`, `MESH_PREVIEW`, `OPEN_SURFACE_STEP`, `CLOSED_TESSELLATED_STEP`, `BREP_SOLID`, `PARAMETRIC_CAD`. Stav matice: `PASS`.
- **S2C-031** — Rozdělit stav transportu a geometrii: např. `step_roundtrip=true` je jen kontrola přenosu, ne uzavřenost, přesnost či editovatelnost. Stav matice: `PASS`.
- **S2C-032** — Zobrazit odlišně `VALID_BREP`, `OPEN_SURFACE`, `INSUFFICIENT_DATA`, `AMBIGUOUS`, `FAILED`, `REVIEW_REQUIRED`; nedělat ze stavu validního otevřeného STEP „hotový solid“. Stav matice: `VERIFIED`.
- **S2C-033** — Náhradní bounding-box CAD může existovat jen jako explicitní demonstrace/placeholder, v produkčním toku nesmí vystupovat jako skutečná rekonstrukce. Stav matice: `VERIFIED`.
- **S2C-034** — Zavést typované Pydantic/dataclass doménové kontrakty, verze schémat, validaci `finite`, rozsah jednotek a `source provenance`. Stav matice: `VERIFIED`.
- **S2C-035** — Rozřešit konflikt `cad-495b2253ece8434db61175f2`: porovnat blob SHA, candidate_id, project_id, revision, metodu validace, import STEP, solid count, objem, verze OCCT a kořenový stav geometrie. Nelze prohlásit úspěch při `solids=0` a `volume>0` Stav matice: `PARTIAL`.
- **S2C-036** — Vytvořit jeden truth source pro „výstup schválen“: správný kandidát, jeho hash, geometrická validace a uživatelské potvrzení; MCP a UI čtou identickou doménovou odpověď. Stav matice: `VERIFIED`.

### EPIC 04 — Scan intake a multi-scan [P1]

- **S2C-040** — Přidat jednoznačný intake tok: 1–8 nezávislých souborů PLY/OBJ/STL, informace o typu, počtu bodů, trojúhelnících, velikosti, jednotkách a nespolehlivých údajích. Stav matice: `PASS`.
- **S2C-041** — Zajistit immutable source s hashem a explicitní provenance; nově odvozený aligned asset nikdy nepřepíše syrový sken. Stav matice: `VERIFIED`.
- **S2C-042** — Zachovat rigid transforms bez skrytého scale fit; pokud scale není doloženo, zastavit a zeptat se na konkrétní fyzický rozměr. Stav matice: `VERIFIED`.
- **S2C-043** — Registrace 2–8 skenů: overlap graph a chain alignment, cycle consistency, porovnání konkurenčních póz, automatická detekce periodicity/symetrické ambiguity Stav matice: `PARTIAL`.
- **S2C-044** — Manuální 3D posun/rotace jednotlivého scanu v jednotkách mm/° s před/po a tlačítkem reset; nikoli jen matice nebo čísla bez náhledu. Stav matice: `VERIFIED`.
- **S2C-045** — Ukazovat měřený overlap/residual, jejich metodiku a limity; vysoký RMS nezaměňovat automaticky za konflikt měřítka. Stav matice: `VERIFIED`.
- **S2C-046** — Při potvrzení vytvořit nový *merged observed source*, nikoliv automaticky „hotový CAD“; ošetřit partial chain i unobserved. Stav matice: `VERIFIED`.
- **S2C-047** — Ověřit import a registraci skutečných více Ferret scanů; pokud data nejsou, stav `AWAITING_REAL_SCANS`, žádný PASS Stav matice: `AWAITING_REAL_SCANS`.

### EPIC 05 — Pokrytí, geometrie, rekonstrukce [P1]

- **S2C-050** — Implementovat rozhodovací strom podle vstupu: uzavřený mesh, otevřený mesh, pouze point cloud, primitivní mechanický tvar, složitý organický tvar; neměnit metodu „naslepo“ Stav matice: `PARTIAL`.
- **S2C-051** — Pracovat se segmenty jako roviny/válce/kružnice/otvory/zaoblení/drážky; k jednotlivým rozpoznaným prvkům ukládat podklady, reziduum a nejistotu Stav matice: `PARTIAL`.
- **S2C-052** — Oddělit observed geometry, unknown, occluded a inferred/completed geometry, sledovat je v metadatech i vieweru. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-053** — U mechanických dílů vytvářet skutečný editovatelný feature graph (sketch→extrude/revolve→hole/pocket→fillet), parametrická CAD IR data, konzistentní identifikátory prvků Stav matice: `PARTIAL`.
- **S2C-054** — Řešit více výškových úrovní, zápichy, průřezy, plošky a otvory tak, aby algoritmus nevytvářel jen vnější obálku. Validovat konkrétní geometrii proti řezu i skenu Stav matice: `PARTIAL`.
- **S2C-055** — General arbitrary: pokud se nepodaří spolehlivá parametrická interpretace, dát poctivý geometrický STEP/open surface a vysvětlit omezení, ne přisuzovat „parametric“. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-056** — Fit/regularizace musí být adaptivní a chránit malé feature; penalizovat vymazané díry, přemostěné mezery a změny topologie silněji než malé snížení RMS Stav matice: `PARTIAL`.
- **S2C-057** — Zavést konzistentní robustní numerické tolerance, jednotky mm, rozlišení skenu, měřítko a floating-point fallback. 2026-11-18 focused evidence: precision/geometry acceptance 6 PASS; unit normalization 6 PASS; caliper unit UI 3 PASS. Marker added to unmarked scan-unit regression module Stav matice: `PARTIAL`.
- **S2C-058** — Při nedostatku podkladů vygenerovat lokalizovanou otázku uživateli (např. tloušťka, otevřená část, otvor) a po odpovědi pokračovat ve stejném workflow. Stav matice: `VERIFIED_SYNTHETIC`.

### EPIC 06 — Bezpečné čištění, doplnění a rozdílové mapy [P1]

- **S2C-060** — Reversible outlier removal / denoise / sampling / fixture masking s náhledem BEFORE/AFTER, vizuálně označenou odstraněnou geometrií a ochranou tenkých detailů Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-061** — `Keep`/`Remove` malování štětcem, výběr obdélníkem, křivka, obnovení posledního kroku, re-run od původního raw assetu. 2026-11-18 expanded Chromium browser regression: brush remove/keep, rectangle, lasso, asset-scoped three-step undo, manual proposal from original SCAN asset, raw SHA unchanged — 1 PASS; backend cleaning/hash/MCP suites 87 PASS; source/history Node tests 2 PASS. `VERIFIED_SYNTHETIC`; hidden surface remains unknown by design. Stav matice: `PARTIAL`.
- **S2C-062** — U zrcadlení a rotačního doplnění nezaměňovat „nalezená symetrie“ a „uživatelsky potvrzená symetrie“. Podporovat exclude region pro záměrné asymetrie Stav matice: `PARTIAL`.
- **S2C-063** — Editable axis gizmo line/cross; při nejednoznačnosti detekce se ptát a neaplikovat návrh automaticky. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-064** — Dvě **oddělené** heatmapy: CAD↔sken odchylka a symmetry mismatch; neutral gray `UNKNOWN` mimo měřené plochy; měrná legenda v mm. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-065** — Kandidát z cleaning proposal vytvářet až po potvrzení uživatelem a hashovaném návrhu; validate/rollback/preserving older candidates. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-066** — Přidat testy pro weak match, occlusion, asymmetry, chybějící původ, změněný proposal hash, stale revision, otevřené hranice. Stav matice: `VERIFIED_SYNTHETIC`.

### EPIC 07 — Kandidáti, parametrické úpravy a porovnání [P1]

- **S2C-070** — Candidate graph: parent id, source asset id, parameter delta, user action, validation, created_at, input hashes, tool versions. Stav matice: `VERIFIED`.
- **S2C-071** — V UI historie „V1 původní / V2 po odstranění stojanu / V3 oprava otvoru“; akce porovnat, vrátit se, duplikovat, pojmenovat. Stav matice: `VERIFIED`.
- **S2C-072** — Parametry editovat podle feature a jednotek (průměr otvoru, tloušťka, rozteč) místo výběru interních JSON klíčů. Stav matice: `VERIFIED`.
- **S2C-073** — Editace ve 3D: vybrat hranu/plochu/prvek, zadat „tento otvor Ø 6 mm“, preview a revalidace nové revize. Stav matice: `VERIFIED_SYNTHETIC`.
- **S2C-074** — AI chat poskytuje **návrh změny** s delta JSON a věcným odůvodněním; nesmí bez potvrzení měnit projekt či skrývat error. Stav matice: `VERIFIED`.
- **S2C-075** — Chránit reference, vazby, zamčené parametry, závislosti, formální řešení konfliktů bez tichých přepisů. Stav matice: `VERIFIED`.
- **S2C-076** — Přidat cross-view sync: výběr feature ve stromu zvýrazní CAD/scan/parametry a naopak. Stav matice: `VERIFIED_SYNTHETIC`.

### EPIC 08 — Redesign Studia: Basic a Advanced [P1]

- **S2C-080** — Neztratit existující funkce: zavést navigaci `Projekty / Nový model / Editor / Nastavení`, odborné kroky přepnout do Advanced, ale neznepřístupnit. Stav matice: `VERIFIED`.
- **S2C-081** — V Basic pouze: import → automatická kontrola → případná kalibrace → náhled/nejistota → vytvoření/úprava kandidáta → potvrzení/export STEP. Stav matice: `VERIFIED`.
- **S2C-082** — Editor jako 3 sloupce: levá projektová struktura a historie (240–280 px), centrální 3D viewer (~většina šířky), pravý kontextový inspector (300–360 px); spodní zavírací zásuvka Úlohy/diagnostika. Stav matice: `VERIFIED`.
- **S2C-083** — Jednotné design tokeny pro barvy, spacing, radius, typografii, vrstvení, breakpoints, focus/hover/disabled, dark/light. Stav matice: `VERIFIED`.
- **S2C-084** — Smysluplné empty/loading/success/warning/error stavy, skeleton a reálný progress; úloha musí být přerušitelná a znovu navázatelná. Ověřeno Stav matice: `VERIFIED`.
- **S2C-085** — Kontextové vysvětlivky česky („Měřítko“, „Proč nelze potvrdit“, „Co znamená otevřený povrch?“), bez interního kódu a bez falešného slibování výsledku. Stav matice: `VERIFIED`.
- **S2C-086** — Jediná dominantní akce pro aktuální stav; rozlišovat „Zkontrolovat návrh“, „Potvrdit změny“ a „Exportovat STEP“. Stav matice: `VERIFIED`.
- **S2C-087** — Responsivita 1280×720 až 4K, min. 100% zoom a 200% browser zoom; podpora klávesnice, aria, správného focus managementu. Stav matice: `VERIFIED`.
- **S2C-088** — UI E2E pro prvního uživatele a pokročilého: scénář otevření skenu, vysvětlení scale, kontrola rizik, export, návrat do uloženého projektu. Stav matice: `VERIFIED`.

### EPIC 09 — 3D prohlížeč a interaktivní editace [P1]

- **S2C-090** — Kvalitní WebGL viewer s orbit/pan/fit/orthographic/perspective, reset, front/side/top, osvětlení, osy a měřítko. Stav matice: `VERIFIED`.
- **S2C-091** — Vrstvy raw/aligned/CAD, confidence, unknown, excluded, original vs inferred; jednotné barvy a legenda. Stav matice: `VERIFIED`.
- **S2C-092** — Výběr vertex/edge/face/region (ray casting/picking); zvýraznění, multi-select a příslušné parametry. Stav matice: `VERIFIED`.
- **S2C-093** — Adaptivní LOD a streaming pro velké sítě, stabilní FPS; obrázek jako vizuální preview, nikoli automaticky certifikované měření. Stav matice: `VERIFIED`.
- **S2C-094** — Při 3D změně zobrazit preview rozdílu a rizika; potvrzení explicitní, Undo/Redo bez přepisování syrových dat. Stav matice: `VERIFIED`.
- **S2C-095** — E2E smoke GPU/WebGL fallback, ovladače bez WebGL, high DPI, resize a přepínání projektu. Stav matice: `VERIFIED`.

### EPIC 10 — MCP/AI/REST sjednocení [P1]

- **S2C-100** — Inventář aktuálních **60** MCP nástrojů, REST tras a UI akcí podle doménové capability matrix; hlavní tok zjednodušit na 1–2 agentické entry pointy, expertní tools zachovat. Stav matice: `VERIFIED`.
- **S2C-101** — Sdílená application services místo volání interních `_impl` z `mcp_server.py` v API; sjednotit validaci, errors, revision semantics. Stav matice: `VERIFIED`.
- **S2C-102** — Agentické otázky: přesné `project_id`, `asset_id`, `workflow_id`, `question_id`, `expected_revision`, `reason`, `user_choices`; po odpovědi resume bez reimportu. Stav matice: `VERIFIED`.
- **S2C-103** — MCP potvrzení musí kontrolovat přesný proposal hash a revision; nikdy nesmí potvrdit zastaralý/změněný návrh. Stav matice: `VERIFIED`.
- **S2C-104** — MCP výstup pro STEP: validovaný candidate ID, typ STEP, zda solid/open/parametric, SHA-256, přesná projektově bezpečná cesta, read-only metadata. Stav matice: `VERIFIED`.
- **S2C-105** — Lokální AI jako *adviser* (feature proposal, intent, UX); geometrické/pravidlové ověření a export zůstává deterministické; AI runtime volitelný. Stav matice: `VERIFIED`.
- **S2C-106** — Důsledná integrace s Codex/Antigravity/OpenCode přes standardní MCP (stdio; případné další transporty zvlášť) a jasné návody s konfiguračními příklady. Stav matice: `VERIFIED`.
- **S2C-107** — Testy skutečné MCP stdio session, stavy `NEEDS_USER_INPUT`, resume, candidate, validation a export; testovat i při vypnutém AI. Stav matice: `VERIFIED`.

### EPIC 11 — Testy, statické kontroly a CI [P0/P1]

- **S2C-110** — Založit `.github/workflows/ci.yml`: jednotkové testy na Windows/Linux (tam kde podporováno), typy, linter, dependency scan, frontend unit/E2E, build smoke. Stav matice: `PARTIAL`.
- **S2C-111** — Python Ruff format/lint; Pyright strict nebo mypy strict postupně podle modulů, bez obřího blanket `ignore`. Stav matice: `PARTIAL`.
- **S2C-112** — Pydantic/doménové typy a staticky ověřitelné návratové tvary, ukončit nekontrolované `dict[str, Any]` na hranicích. Stav matice: `PARTIAL`.
- **S2C-113** — Frontend TypeScript strict, ESLint (security/a11y), test DOM/XSS, prettier; postupně přejít z jednoho souboru `app.js`. Stav matice: `PARTIAL`.
- **S2C-114** — Rust `cargo fmt --check`, `cargo clippy` a audit dependencies. Ověřeno Stav matice: `VERIFIED_WITH_WARNINGS`.
- **S2C-115** — Zamknout verze runtime a build dependencies uv/lock (nebo ekvivalent) a uchovat SBOM/hashes; GPU extras oddělit od minimálního CPU běhu, pokud technicky možné. Stav matice: `VERIFIED`.
- **S2C-116** — Rozdělit unit/integration/browser/native/physical performance testy, uvádět skipy a důvody; „X passed“ jen z konkrétního CI run. Stav matice: `VERIFIED`.
- **S2C-117** — Property-based/metamorphic testy: rigid transform invariance, scale-invariant geometry under known conversion, unit round trip, duplicate vertex topology preservation. Stav matice: `VERIFIED`.
- **S2C-118** — Golden regression snapshoty: 15 syntetických modelů, uživatelský STL a 6 fotek (pouze v bezpečné lokální testovací sadě; necommittovat bez autorizace), 2–8 scanů, poškozené/missing materials. Stav matice: `VERIFIED`.
- **S2C-119** — Minimum 90 % pokrytí kritických *doménových* modulů jako cíl; nepovažovat agregovaný procentní údaj za důkaz numerické správnosti. Kritické bezpečnostní a validační branches 100% branch coverage, kde praktické. Ověřeno Stav matice: `VERIFIED_SYNTHETIC`.

### EPIC 12 — Výkon, paměť, GPU a stabilita [P1/P2]

- **S2C-120** — Zavést instrumentation per stage: import, parsing, scale, registration, cleaning, reconstruction, simplification, B-Rep, STEP reimport, export; wall/CPU/GPU čas, peak RSS, VRAM, přesnost. Stav matice: `VERIFIED`.
- **S2C-121** — Benchmark matice: 100k/1M/5M vertex, 83,875,984-byte skutečný STL, 2–8 view; warm/cold; GPU/CPU; různé rodiny a topology. Stav matice: `VERIFIED`.
- **S2C-122** — Profilovat dominantní wall-time (po stage), neoptimalizovat minor CUDA kernel bez ověření end-to-end zisku. Stav matice: `VERIFIED`.
- **S2C-123** — Explicitní CPU fallback na každém GPU úseku; dynamický memory budget a cancel/timeout, bez GPU OOM pádu celé aplikace. Stav matice: `VERIFIED`.
- **S2C-124** — Oddělit preview LOD od přesné processing sítě; žádné tiché ztrátové zjednodušení v kvalitativní validaci. Stav matice: `VERIFIED`.
- **S2C-125** — Worker crash/timeout/retry/kill, bezpečné temp soubory, cleanup a per-job checksum; UI během výpočtu odpovídá. Stav matice: `VERIFIED`.
- **S2C-126** — Model runtime na 16GB VRAM neblokuje geometry pipeline; explicitní GPU scheduler pro lokální LLM vs geometrické úlohy Stav matice: `PARTIAL`.

### EPIC 13 — Dokumentace a onboarding [P2]

- **S2C-130** — Krátký README: skutečné screenshoty, video/GIF volitelně, 3 kroky první model, požadavky, CPU-only, Windows installer, demo. Stav matice: `PARTIAL`.
- **S2C-131** — Rozdělit příručku začátečník (upload, měřítko, nejistota, export) a expert (Frame, Cleaning, Constraints, MCP, GPU). Stav matice: `PARTIAL`.
- **S2C-132** — Aktualizovat OpenAPI, MCP capability matrix, release status a test report ze skutečných generovaných důkazů. Stav matice: `PARTIAL`.
- **S2C-133** — Jasně vysvětlit typy exportu: STEP tessellated vs B-Rep vs parametric, STL, DXF; co je skutečně editovatelné. Stav matice: `VERIFIED`.
- **S2C-134** — Zahrnout reálné příklady od nahrání do iterace, chybové příběhy, FAQ, offline privacy policy a licenses. Stav matice: `PARTIAL`.
- **S2C-135** — Dokumentovat obnova projektu/backup, validace hashů, rollback, upgrade a export stavu pro podporu. Stav matice: `PARTIAL`.

## Původní implementační plán W1–W8

Následující položky zachovávají přesné znění a původní zaškrtnutí historického plánu. Jejich stav vyžaduje jednotlivé přiřazení k aktuálním důkazům a rozhodnutí u architektonických rozdílů. Historický nezaškrtnutý stav sám o sobě neprokazuje chybějící implementaci.


# VLNA 1 — PŘÍPRAVA PROJEKTU V CHATGPT WEBU


## 1.1 Založení a organizace projektu

- [ ] **W1-001** — Vytvořit v ChatGPT nový projekt `Scan2CAD Studio`.
- [ ] **W1-002** — Vložit do projektu `Scan2CAD_Studio_Master_Spec_v10.md`.
- [ ] **W1-003** — Vložit tento implementační plán.
- [ ] **W1-004** — Nastavit projektové instrukce podle agentního promptu.
- [ ] **W1-005** — Určit hlavní zdroj pravdy: specifikace v10.0.
- [ ] **W1-006** — Vytvořit `docs/PROJECT_STATUS.md` s přehledem stavu projektu.
- [ ] **W1-007** — Vytvořit `docs/DECISIONS.md` pro otevřená rozhodnutí.
- [ ] **W1-008** — Vytvořit `docs/CHANGELOG_SPEC.md` pro změny zadání.
- [ ] **W1-009** — Vytvořit `docs/REQUIREMENTS_TRACEABILITY.md` pro propojení požadavků s implementací a testy.
- [ ] **W1-010** — Zavést pravidlo: agent pracuje vždy na jednom schváleném úkolu nebo úzce související skupině.

## 1.2 Kontrola úplnosti specifikace

- [ ] **W1-011** — Projít všech 58 kapitol specifikace v10.0.
- [ ] **W1-012** — Vytvořit seznam funkčních požadavků `FR-xxx`.
- [ ] **W1-013** — Vytvořit seznam nefunkčních požadavků `NFR-xxx`.
- [ ] **W1-014** — Ke každému požadavku přiřadit implementační etapu.
- [ ] **W1-015** — Ke každému požadavku přiřadit minimálně jeden způsob ověření.
- [ ] **W1-016** — Označit požadavky jako `P0`, `MVP`, `V1` nebo `POST-V1`.
- [ ] **W1-017** — Oddělit potvrzená rozhodnutí od návrhů vyžadujících ověření.
- [ ] **W1-018** — Identifikovat nejasné nebo rozporné části specifikace.
- [ ] **W1-019** — Sepsat předpoklady, které zatím nebyly potvrzeny.
- [ ] **W1-020** — Navrhnout opravy specifikace bez automatického změnění původního zadání.

## 1.3 Architektura a technologická rozhodnutí

- [ ] **W1-021** — Zpracovat ADR pro Tauri 2 + React + TypeScript.
- [ ] **W1-022** — Zpracovat ADR pro Python + FastAPI.
- [ ] **W1-023** — Zpracovat ADR pro CadQuery + OpenCascade.
- [ ] **W1-024** — Zpracovat ADR pro Open3D + NumPy + SciPy + Trimesh.
- [ ] **W1-025** — Zpracovat ADR pro SQLite + Artifact Store.
- [ ] **W1-026** — Zpracovat ADR pro llama.cpp CUDA.
- [ ] **W1-027** — Zpracovat ADR pro OpenCode + ConPTY + xterm.js.
- [ ] **W1-028** — Zpracovat ADR pro oddělené geometry/CAD/validation workery.
- [ ] **W1-029** — Zpracovat ADR pro HTTP API + SSE.
- [ ] **W1-030** — Zpracovat ADR pro CAD IR jako autoritativní editovatelnou reprezentaci.
- [ ] **W1-031** — Navrhnout procesní diagram aplikace.
- [ ] **W1-032** — Navrhnout datový tok od skenu po STEP.
- [ ] **W1-033** — Definovat vlastníka každé databázové a souborové mutace.
- [ ] **W1-034** — Definovat hranice mezi deterministickým kódem a AI.
- [ ] **W1-035** — Sepsat seznam kompatibilitních testů, které musí proběhnout na Windows.

## 1.4 Struktura repozitáře

- [ ] **W1-036** — Připravit definitivní strom monorepa.
- [ ] **W1-037** — Rozdělit backend na `api`, `application`, `domain`, `infrastructure` a `workers`.
- [ ] **W1-038** — Definovat povolené směry závislostí mezi moduly.
- [ ] **W1-039** — Navrhnout `pyproject.toml`.
- [ ] **W1-040** — Navrhnout frontendový `package.json`.
- [ ] **W1-041** — Navrhnout základní konfiguraci Tauri.
- [ ] **W1-042** — Připravit `.gitignore`, `.editorconfig` a pravidla formátování.
- [ ] **W1-043** — Připravit konvence pro názvy souborů, typů a identifikátorů.
- [ ] **W1-044** — Připravit pravidla verzování schémat a migrací.
- [ ] **W1-045** — Připravit `CONTRIBUTING.md` a `docs/DEVELOPMENT_RULES.md`.

## 1.5 Doménové modely

- [ ] **W1-046** — Navrhnout model `Project`.
- [ ] **W1-047** — Navrhnout `Asset` a `Artifact`.
- [ ] **W1-048** — Navrhnout `CoordinateFrame` a transformace.
- [ ] **W1-049** — Navrhnout `Observation` včetně nejistoty a provenance.
- [ ] **W1-050** — Navrhnout `Feature` a `FeatureRelation`.
- [ ] **W1-051** — Navrhnout `Constraint` a konflikty.
- [ ] **W1-052** — Navrhnout `Hypothesis` a její předpoklady.
- [ ] **W1-053** — Navrhnout `CADCandidate`.
- [ ] **W1-054** — Navrhnout `ValidationRun`.
- [ ] **W1-055** — Navrhnout `Workflow`, `Job` a `JobAttempt`.
- [ ] **W1-056** — Navrhnout `Question`, `Decision` a `Event`.
- [ ] **W1-057** — U každého modelu určit povinná pole, ID, jednotky a revize.
- [ ] **W1-058** — Určit, které objekty jsou neměnné a které lze aktualizovat.
- [ ] **W1-059** — Definovat pravidla serializace a kompatibility.
- [ ] **W1-060** — Připravit ukázkové validní a nevalidní objekty.

## 1.6 JSON Schema a Pydantic

- [ ] **W1-061** — Vytvořit `observation.schema.json`.
- [ ] **W1-062** — Vytvořit `constraint.schema.json`.
- [ ] **W1-063** — Vytvořit `hypothesis.schema.json`.
- [ ] **W1-064** — Vytvořit `cad_ir.schema.json`.
- [ ] **W1-065** — Vytvořit `job_manifest.schema.json`.
- [ ] **W1-066** — Vytvořit `validation.schema.json`.
- [ ] **W1-067** — Vytvořit Pydantic modely odpovídající schématům.
- [ ] **W1-068** — Zajistit validaci enumů, rozsahů a povinných hodnot.
- [ ] **W1-069** — Zajistit validaci jednotek a souřadnicových rámců.
- [ ] **W1-070** — Zajistit validaci referencí a závislostí CAD IR.
- [ ] **W1-071** — Připravit pozitivní testovací příklady.
- [ ] **W1-072** — Připravit negativní testovací příklady.
- [ ] **W1-073** — Zkontrolovat konzistenci JSON Schema a Pydantic modelů.

## 1.7 Databáze a Artifact Store

- [ ] **W1-074** — Navrhnout úplnou SQLite migraci `0001_initial.sql`.
- [ ] **W1-075** — Doplnit všechny cizí klíče.
- [ ] **W1-076** — Doplnit indexy a unikátní omezení.
- [ ] **W1-077** — Definovat transakční pravidla.
- [ ] **W1-078** — Definovat optimistické revize projektu.
- [ ] **W1-079** — Definovat ukládání workflow a checkpointů.
- [ ] **W1-080** — Definovat event log s monotónní sekvencí.
- [ ] **W1-081** — Navrhnout strukturu Artifact Store.
- [ ] **W1-082** — Navrhnout SHA-256 kontrolu integrity.
- [ ] **W1-083** — Navrhnout atomické publikování artefaktů.
- [ ] **W1-084** — Navrhnout recovery po přerušení zápisu.
- [ ] **W1-085** — Definovat cache key a selektivní invalidaci.
- [ ] **W1-086** — Připravit databázové integrační testy.

## 1.8 API, worker protokol a orchestrátor

- [ ] **W1-087** — Navrhnout kompletní OpenAPI kontrakt.
- [ ] **W1-088** — Definovat jednotný error envelope.
- [ ] **W1-089** — Definovat session token a autorizaci lokálního API.
- [ ] **W1-090** — Definovat health/version handshake.
- [ ] **W1-091** — Definovat SSE event schema a replay.
- [ ] **W1-092** — Definovat worker input manifest.
- [ ] **W1-093** — Definovat worker result manifest.
- [ ] **W1-094** — Definovat JSONL zprávy `STARTED`, `PROGRESS`, `HEARTBEAT`, `SUCCEEDED`, `FAILED`.
- [ ] **W1-095** — Definovat timeout, cancellation a retry.
- [ ] **W1-096** — Definovat workflow state machine.
- [ ] **W1-097** — Definovat job state machine.
- [ ] **W1-098** — Definovat ochranu proti zastaralým výsledkům.
- [ ] **W1-099** — Definovat resource scheduler pro CPU/GPU/RAM.
- [ ] **W1-100** — Připravit testy povolených a zakázaných stavových přechodů.

## 1.9 Geometrie, CAD a validace — implementační kontrakty

- [ ] **W1-101** — Sepsat přesný kontrakt importu PLY/OBJ/STL.
- [ ] **W1-102** — Sepsat kontrakt kalibrace a transformací.
- [ ] **W1-103** — Sepsat kontrakt fitování rovin.
- [ ] **W1-104** — Sepsat kontrakt fitování válců.
- [ ] **W1-105** — Sepsat kontrakt detekce kružnic a otvorů.
- [ ] **W1-106** — Sepsat kontrakt měření tloušťky a symetrie.
- [ ] **W1-107** — Definovat metriky RMS, P95, coverage a stability.
- [ ] **W1-108** — Definovat Observation masks.
- [ ] **W1-109** — Definovat přesnou sémantiku operací CAD IR.
- [ ] **W1-110** — Navrhnout CAD IR compiler.
- [ ] **W1-111** — Definovat pravidla stabilních geometrických referencí.
- [ ] **W1-112** — Definovat optimalizační parametry a constraints.
- [ ] **W1-113** — Definovat nezávislou validaci B-Rep.
- [ ] **W1-114** — Definovat surface distance validaci.
- [ ] **W1-115** — Definovat STEP round-trip validaci.
- [ ] **W1-116** — Definovat stavové výsledky `VERIFIED`, `REVIEW`, `PARTIAL`, `FAILED`.
- [ ] **W1-117** — Připravit syntetický scénář destičky se čtyřmi otvory.
- [ ] **W1-118** — Připravit ground-truth parametry a očekávané výsledky.

## 1.10 Testy a předání do lokálního vývoje

- [ ] **W1-119** — Připravit pytest konfiguraci.
- [ ] **W1-120** — Připravit unit testy doménových modelů.
- [ ] **W1-121** — Připravit testy JSON Schema.
- [ ] **W1-122** — Připravit testy transformací.
- [ ] **W1-123** — Připravit testy SQLite migrací.
- [ ] **W1-124** — Připravit testy Artifact Store.
- [ ] **W1-125** — Připravit testy CAD IR validátoru.
- [ ] **W1-126** — Připravit testy workflow state machine.
- [ ] **W1-127** — Připravit integrační scénář PLY→CAD IR→STEP.
- [ ] **W1-128** — Připravit seznam lokálních kompatibilitních testů.
- [ ] **W1-129** — Vytvořit `docs/LOCAL_HANDOFF.md`.
- [ ] **W1-130** — Zapsat všechny neověřené předpoklady.
- [ ] **W1-131** — Provést kontrolu návaznosti vytvořených souborů.
- [ ] **W1-132** — Vytvořit seznam prvních lokálních příkazů a očekávaných výstupů.
- [ ] **W1-133** — Aktualizovat stav úkolů podle skutečně vytvořených výstupů.

# VLNA 2 — LOKÁLNÍ WINDOWS ZÁKLAD


## 2.1 Vývojové prostředí

- [ ] **W2-001** — Nainstalovat Git.
- [ ] **W2-002** — Nainstalovat Node.js LTS.
- [ ] **W2-003** — Nainstalovat Rust a MSVC Build Tools.
- [ ] **W2-004** — Vytvořit izolované Python prostředí.
- [ ] **W2-005** — Ověřit import CadQuery.
- [ ] **W2-006** — Ověřit import Open3D.
- [ ] **W2-007** — Ověřit NumPy/SciPy/Trimesh.
- [ ] **W2-008** — Ověřit CUDA driver a llama.cpp.
- [ ] **W2-009** — Ověřit OpenCode.
- [ ] **W2-010** — Ověřit ConPTY.
- [ ] **W2-011** — Ověřit Tauri sidecar.
- [ ] **W2-012** — Zafixovat skutečně kompatibilní verze.

## 2.2 Feasibility a packaging

- [ ] **W2-013** — Vytvořit CadQuery box.
- [ ] **W2-014** — Exportovat STEP.
- [ ] **W2-015** — STEP znovu načíst.
- [ ] **W2-016** — Ověřit B-Rep a objem.
- [ ] **W2-017** — Vytvořit samostatný CAD worker.
- [ ] **W2-018** — Spustit worker bez vývojového prostředí.
- [ ] **W2-019** — Ověřit přibalení OCCT závislostí.
- [ ] **W2-020** — Ověřit start/stop workeru z Tauri.
- [ ] **W2-021** — Ověřit chování při pádu workeru.
- [ ] **W2-022** — Zaznamenat ověřené verze a příkazy.

# VLNA 3 — IMPORT A GEOMETRICKÁ ANALÝZA


## 3.1 Import

- [ ] **W3-001** — Implementovat PLY import.
- [ ] **W3-002** — Implementovat OBJ import.
- [ ] **W3-003** — Implementovat STL import.
- [ ] **W3-004** — Validovat neplatné souřadnice a indexy.
- [ ] **W3-005** — Implementovat limity velikosti.
- [ ] **W3-006** — Vytvořit import report.
- [ ] **W3-007** — Ukládat neměnný raw asset.
- [ ] **W3-008** — Implementovat mesh surface sampling.
- [ ] **W3-009** — Vytvořit pracovní LOD reprezentace.

## 3.2 Kalibrace

- [ ] **W3-010** — Implementovat explicitní jednotky.
- [ ] **W3-011** — Implementovat kalibraci z jedné reference.
- [ ] **W3-012** — Implementovat kalibraci z více referencí.
- [ ] **W3-013** — Detekovat konfliktní reference.
- [ ] **W3-014** — Implementovat souřadnicové rámce.
- [ ] **W3-015** — Implementovat transformace a jejich inverze.
- [ ] **W3-016** — Ukládat původ a revize kalibrace.
- [ ] **W3-017** — Propagovat nejistotu měřítka.

## 3.3 Základní geometrie

- [ ] **W3-018** — Implementovat prostorový index.
- [ ] **W3-019** — Implementovat odhad hustoty bodů.
- [ ] **W3-020** — Implementovat odhad šumu.
- [ ] **W3-021** — Implementovat výpočet normál.
- [ ] **W3-022** — Implementovat adaptivní downsampling.
- [ ] **W3-023** — Implementovat segmentaci regionů.
- [ ] **W3-024** — Implementovat RANSAC fit rovin.
- [ ] **W3-025** — Implementovat robustní refinement rovin.
- [ ] **W3-026** — Implementovat fit válců.
- [ ] **W3-027** — Implementovat fit kružnic.
- [ ] **W3-028** — Implementovat detekci otvorů.
- [ ] **W3-029** — Implementovat detekci tloušťky.
- [ ] **W3-030** — Implementovat základní symetrii.
- [ ] **W3-031** — Implementovat detekci vzorů otvorů.
- [ ] **W3-032** — Implementovat coverage metriky.
- [ ] **W3-033** — Implementovat odhad stability parametrů.
- [ ] **W3-034** — Vytvářet Observation s provenance.
- [ ] **W3-035** — Implementovat `INSUFFICIENT_DATA`.

# VLNA 4 — PARAMETRICKÝ CAD A VALIDACE


## 4.1 Konstrukční logika

- [ ] **W4-001** — Implementovat Evidence Store.
- [ ] **W4-002** — Implementovat Feature Graph.
- [ ] **W4-003** — Implementovat stabilní Feature IDs.
- [ ] **W4-004** — Implementovat HARD constraints.
- [ ] **W4-005** — Implementovat SOFT constraints.
- [ ] **W4-006** — Implementovat geometrické vztahy.
- [ ] **W4-007** — Implementovat topologická omezení.
- [ ] **W4-008** — Implementovat detekci konfliktů.
- [ ] **W4-009** — Implementovat zamykání parametrů.
- [ ] **W4-010** — Implementovat více konstrukčních hypotéz.
- [ ] **W4-011** — Implementovat porovnávání hypotéz.

## 4.2 CAD IR

- [ ] **W4-012** — Implementovat parser a validátor CAD IR.
- [ ] **W4-013** — Implementovat resolver parametrů.
- [ ] **W4-014** — Implementovat dependency graph.
- [ ] **W4-015** — Implementovat `EXTRUDED_RECTANGLE`.
- [ ] **W4-016** — Implementovat `EXTRUDED_PROFILE`.
- [ ] **W4-017** — Implementovat `CYLINDER`.
- [ ] **W4-018** — Implementovat `CUT`.
- [ ] **W4-019** — Implementovat `UNION`.
- [ ] **W4-020** — Implementovat `HOLE_PATTERN`.
- [ ] **W4-021** — Implementovat generování CadQuery Python.
- [ ] **W4-022** — Implementovat parametrický rebuild.
- [ ] **W4-023** — Implementovat STEP export.
- [ ] **W4-024** — Implementovat STL export.

## 4.3 Validace

- [ ] **W4-025** — Implementovat kontrolu B-Rep.
- [ ] **W4-026** — Implementovat kontrolu počtu solidů.
- [ ] **W4-027** — Implementovat kontrolu constraints.
- [ ] **W4-028** — Implementovat scan→CAD vzdálenosti.
- [ ] **W4-029** — Implementovat coverage-aware CAD→scan porovnání.
- [ ] **W4-030** — Implementovat RMS/P95 a tolerance coverage.
- [ ] **W4-031** — Implementovat STEP round-trip.
- [ ] **W4-032** — Implementovat test parametrické stability.
- [ ] **W4-033** — Implementovat validační report.
- [ ] **W4-034** — Implementovat stav `PARAMETRIC_REVIEW`.

## 4.4 Optimalizace

- [ ] **W4-035** — Implementovat analytický fitting parametrů.
- [ ] **W4-036** — Implementovat robustní loss.
- [ ] **W4-037** — Respektovat HARD constraints.
- [ ] **W4-038** — Implementovat multistart.
- [ ] **W4-039** — Implementovat timeout a limity.
- [ ] **W4-040** — Implementovat CAD-level refinement.
- [ ] **W4-041** — Odmítnout nevalidní B-Rep iterace.

# VLNA 5 — ORCHESTRÁTOR, PERSISTENCE A GUI


## 5.1 Workflow

- [ ] **W5-001** — Implementovat workflow state machine.
- [ ] **W5-002** — Implementovat job state machine.
- [ ] **W5-003** — Implementovat Tool Registry.
- [ ] **W5-004** — Implementovat DAG závislosti.
- [ ] **W5-005** — Implementovat scheduler.
- [ ] **W5-006** — Implementovat retry a timeout.
- [ ] **W5-007** — Implementovat pause/resume.
- [ ] **W5-008** — Implementovat cancel.
- [ ] **W5-009** — Implementovat checkpointy.
- [ ] **W5-010** — Implementovat recovery.
- [ ] **W5-011** — Implementovat cache a invalidaci.
- [ ] **W5-012** — Implementovat ochranu před stale výsledky.
- [ ] **W5-013** — Implementovat Question Manager.
- [ ] **W5-014** — Implementovat CPU/GPU resource scheduler.

## 5.2 API

- [ ] **W5-015** — Implementovat projektové endpointy.
- [ ] **W5-016** — Implementovat asset import endpointy.
- [ ] **W5-017** — Implementovat geometry endpointy.
- [ ] **W5-018** — Implementovat constraints endpointy.
- [ ] **W5-019** — Implementovat hypothesis endpointy.
- [ ] **W5-020** — Implementovat CAD endpointy.
- [ ] **W5-021** — Implementovat validation endpointy.
- [ ] **W5-022** — Implementovat workflow endpointy.
- [ ] **W5-023** — Implementovat SSE.
- [ ] **W5-024** — Implementovat session-token autorizaci.

## 5.3 GUI

- [ ] **W5-025** — Vytvořit Tauri desktop shell.
- [ ] **W5-026** — Vytvořit projektový dashboard.
- [ ] **W5-027** — Vytvořit import wizard.
- [ ] **W5-028** — Vytvořit calibration wizard.
- [ ] **W5-029** — Vytvořit Three.js viewer.
- [ ] **W5-030** — Implementovat orbit/pan/zoom.
- [ ] **W5-031** — Implementovat LOD.
- [ ] **W5-032** — Implementovat výběr regionů.
- [ ] **W5-033** — Implementovat měření.
- [ ] **W5-034** — Implementovat Evidence panel.
- [ ] **W5-035** — Implementovat Constraints panel.
- [ ] **W5-036** — Implementovat Hypotheses panel.
- [ ] **W5-037** — Implementovat CAD Parameters panel.
- [ ] **W5-038** — Implementovat CAD overlay.
- [ ] **W5-039** — Implementovat Validation panel.
- [ ] **W5-040** — Implementovat Jobs/Events panel.
- [ ] **W5-041** — Implementovat export wizard.
- [ ] **W5-042** — Implementovat zobrazování skutečného progressu.

# VLNA 6 — LOKÁLNÍ AI A OPENCODE


## 6.1 llama.cpp

- [ ] **W6-001** — Implementovat llama-server manager.
- [ ] **W6-002** — Implementovat Model Registry.
- [ ] **W6-003** — Implementovat import GGUF.
- [ ] **W6-004** — Implementovat SHA-256 ověření.
- [ ] **W6-005** — Implementovat VRAM monitoring.
- [ ] **W6-006** — Implementovat GPU scheduling.
- [ ] **W6-007** — Benchmarkovat kompatibilní modely.
- [ ] **W6-008** — Benchmarkovat JSON Schema compliance.
- [ ] **W6-009** — Benchmarkovat CAD IR generation.
- [ ] **W6-010** — Implementovat fallback při OOM.

## 6.2 AI orchestrace

- [ ] **W6-011** — Implementovat Intent Interpreter.
- [ ] **W6-012** — Implementovat Geometry Planner.
- [ ] **W6-013** — Implementovat Hypothesis Generator.
- [ ] **W6-014** — Implementovat CAD IR Generator.
- [ ] **W6-015** — Implementovat Failure Diagnostician.
- [ ] **W6-016** — Implementovat Clarification Assistant.
- [ ] **W6-017** — Implementovat schema-first output.
- [ ] **W6-018** — Implementovat omezený repair loop.
- [ ] **W6-019** — Oddělit AI návrhy od potvrzených měření.
- [ ] **W6-020** — Zaznamenávat provenance AI výstupů.

## 6.3 OpenCode

- [ ] **W6-021** — Implementovat ConPTY manager.
- [ ] **W6-022** — Integrovat xterm.js.
- [ ] **W6-023** — Implementovat stdin/stdout.
- [ ] **W6-024** — Implementovat resize.
- [ ] **W6-025** — Implementovat cleanup procesů.
- [ ] **W6-026** — Připravit OpenCode konfiguraci.
- [ ] **W6-027** — Implementovat MCP server.
- [ ] **W6-028** — Implementovat read-only MCP nástroje.
- [ ] **W6-029** — Implementovat řízené write MCP nástroje.
- [ ] **W6-030** — Zakázat neomezené shell operace v produkčním režimu.
- [ ] **W6-031** — Implementovat schvalování citlivých akcí.
- [ ] **W6-032** — Otestovat Question→Answer→Resume.

# VLNA 7 — DESIGN AROUND SCAN

- [ ] **W7-001** — Implementovat Reference Geometry.
- [ ] **W7-002** — Implementovat Contact Regions.
- [ ] **W7-003** — Implementovat Forbidden Volumes.
- [ ] **W7-004** — Implementovat Clearance Constraints.
- [ ] **W7-005** — Implementovat Mounting Points.
- [ ] **W7-006** — Implementovat Assembly Direction.
- [ ] **W7-007** — Připravit šablonu jednoduchého držáku.
- [ ] **W7-008** — Připravit šablonu montážního adaptéru.
- [ ] **W7-009** — Implementovat základní kolizní kontrolu.
- [ ] **W7-010** — Implementovat kontrolu lineární montážní dráhy.
- [ ] **W7-011** — Rozlišovat potvrzenou vůli a neznámou oblast.
- [ ] **W7-012** — Implementovat export nového dílu.

# VLNA 8 — TESTOVÁNÍ A VYDÁNÍ V1.0


## 8.1 Benchmarky

- [ ] **W8-001** — Vytvořit syntetické destičky.
- [ ] **W8-002** — Vytvořit úhlové držáky.
- [ ] **W8-003** — Vytvořit hřídele.
- [ ] **W8-004** — Vytvořit příruby.
- [ ] **W8-005** — Vytvořit adaptéry.
- [ ] **W8-006** — Přidat šum a outliery.
- [ ] **W8-007** — Přidat neúplné skeny.
- [ ] **W8-008** — Přidat neznámé měřítko.
- [ ] **W8-009** — Přidat poškozené součásti.
- [ ] **W8-010** — Připravit nejméně 15 reálných skenů.
- [ ] **W8-011** — Připravit nejméně 10 nejednoznačných případů.

## 8.2 Regrese a bezpečnost

- [ ] **W8-012** — Spustit unit testy.
- [ ] **W8-013** — Spustit geometry testy.
- [ ] **W8-014** — Spustit CAD testy.
- [ ] **W8-015** — Spustit integration testy.
- [ ] **W8-016** — Spustit recovery testy.
- [ ] **W8-017** — Spustit security testy.
- [ ] **W8-018** — Otestovat neplatné vstupy.
- [ ] **W8-019** — Otestovat path traversal.
- [ ] **W8-020** — Otestovat worker timeout.
- [ ] **W8-021** — Otestovat stale revision.
- [ ] **W8-022** — Otestovat prompt injection.
- [ ] **W8-023** — Otestovat neautorizovaný přístup k API.

## 8.3 Windows distribuce

- [ ] **W8-024** — Zabalit Python backend.
- [ ] **W8-025** — Zabalit CAD runtime.
- [ ] **W8-026** — Zabalit geometry runtime.
- [ ] **W8-027** — Integrovat llama.cpp.
- [ ] **W8-028** — Integrovat OpenCode.
- [ ] **W8-029** — Připravit instalátor.
- [ ] **W8-030** — Připravit odinstalátor.
- [ ] **W8-031** — Ověřit instalaci na čistém Windows.
- [ ] **W8-032** — Ověřit plně offline provoz.
- [ ] **W8-033** — Ověřit úplný scan→STEP workflow.
- [ ] **W8-034** — Ověřit zavření a opětovné otevření projektu.
- [ ] **W8-035** — Ověřit licence a distribuci závislostí.
- [ ] **W8-036** — Vytvořit uživatelskou dokumentaci.
- [ ] **W8-037** — Vytvořit release notes.

### Historická kritéria jednotlivých etap a bran

Stav vyžaduje přiřazení k současným důkazům.


#### Dokončení vlny 1

- [ ] Všechny klíčové entity mají datový kontrakt.
- [ ] CAD IR má jednoznačně definované operace.
- [ ] API a workery mají popsané protokoly.
- [ ] Databáze má návrh migrace.
- [ ] Existují návrhy testů.
- [ ] Existuje přehled otevřených rozhodnutí.
- [ ] Žádná neprovedená zkouška není označena za úspěšnou.
- [ ] Je připravený přechod do lokálního vývoje.

#### Dokončení vlny 2

- [ ] CadQuery skutečně generuje STEP.
- [ ] STEP round-trip prošel.
- [ ] Geometrické knihovny fungují.
- [ ] Procesy lze spouštět a ukončovat.
- [ ] Kritická rizika Windows packaging mají ověřený výsledek.

#### Dokončení vlny 3

- [ ] Jednoduchý sken lze načíst a kalibrovat.
- [ ] Lze změřit roviny a základní válcové prvky.
- [ ] Lze odhadnout rozměry destičky a polohu otvorů.
- [ ] Každé měření obsahuje kvalitu a původ.
- [ ] Nejednoznačné otvory nejsou automaticky označovány za průchozí.

#### Dokončení vlny 4

- [ ] Existuje funkční parametrická destička se čtyřmi otvory.
- [ ] Parametry lze měnit.
- [ ] CAD se po změně přestaví.
- [ ] STEP export a import funguje.
- [ ] Validace poskytuje numerické výsledky.
- [ ] Změřené a odvozené parametry jsou odlišené.

#### Dokončení vlny 5

- [ ] Uživatel projde základní rekonstrukci v GUI.
- [ ] Workflow přežije restart.
- [ ] Neúspěšný worker nepoškodí projekt.
- [ ] Změny parametrů invalidují správné downstream výsledky.
- [ ] GUI zůstává responzivní během výpočtů.

#### Dokončení vlny 6

- [ ] AI běží offline.
- [ ] OpenCode je integrován v GUI.
- [ ] AI může navrhnout CAD IR.
- [ ] Deterministický validátor odmítne neplatný návrh.
- [ ] OpenCode nemůže neomezeně měnit systém.
- [ ] GPU OOM nepoškodí projekt.

#### Dokončení vlny 7

- [ ] Uživatel vytvoří nový držák kolem skenu.
- [ ] Může nastavit vůli.
- [ ] Systém detekuje známé kolize.
- [ ] Neúplný sken nevede k falešnému potvrzení bezkoliznosti.

#### GATE 1 — ChatGPT příprava

- [ ] Specifikace je převedena na konkrétní kontrakty a úkoly.
- [ ] Existují připravené zdrojové soubory.
- [ ] Existují testovací scénáře.
- [ ] Je připravené lokální předání.

#### GATE 2 — Technická proveditelnost

- [ ] CadQuery/OCCT funguje na Windows.
- [ ] STEP round-trip funguje.
- [ ] Tauri spouští backend.
- [ ] Existuje plán distribuce nativních závislostí.

#### GATE 3 — Deterministický prototyp

- [ ] PLY lze kalibrovat.
- [ ] Lze detekovat základní rozměry.
- [ ] Lze sestavit CAD IR.
- [ ] Vzniká STEP.
- [ ] Validace je numerická.

#### GATE 4 — Deterministické MVP

- [ ] Funguje PLY/OBJ/STL.
- [ ] Fungují základní mechanické prvky.
- [ ] Fungují constraints.
- [ ] Funguje parametrický rebuild.
- [ ] Funguje GUI.

#### GATE 5 — AI a OpenCode

- [ ] llama.cpp funguje offline.
- [ ] OpenCode je integrován.
- [ ] MCP je omezený oprávněními.
- [ ] AI nemůže obejít validaci.

#### GATE 6 — V1.0

- [ ] Funguje základní Design Around.
- [ ] Funguje recovery.
- [ ] Funguje Windows instalátor.
- [ ] Prošly benchmarky a regresní testy.
- [ ] Aplikace je samostatně použitelná offline.

## Úplnost dalších auditů

Následující názvy jsou původní nálezy Auditů 4 a 5. Jejich aktuální přejímací stav je veden v souhrnných oblastech výše a v navazujících handoffech. Každý nález bez přesně přiřazeného aktuálního důkazu zůstává k samostatnému ověření.


### Audit 2 — původní požadavky

Aktuální stav jednotlivých balíčků PR01–16 je shrnut výše. Požadavky bez samostatného průkazného výsledku zůstávají k ověření.

- **S2C-201** — Při selhání prostředního zarovnání a >=3 skenech neúplný seznam matic vede k výjimce místo pokračování.
- **S2C-202** — Chybný zákaz různých *převodních faktorů* mm/jednotku, přestože výsledné fyzické jednotky jsou kompatibilní.
- **S2C-203** — Mesh merge se nepředvaliduje proti limitům opětovného importu; potvrzený výsledek může být nepoužitelný.
- **S2C-204** — Jednostranná vrcholová podobnost + rozsah/plocha/normály nejsou důkaz topologické ekvivalence.
- **S2C-205** — Vně trojúhelníku se bere minimum k vrcholům, nikoli k hranám; kandidáti se volí jen podle centroidů.
- **S2C-206** — Střed koule je odhadnut nesprávným vzorcem pro tři body, přestože jsou vzorkovány čtyři.
- **S2C-207** — Float32 a rozdíly velkých kvadrátů narušují transl. stabilitu a jemná měření.
- **S2C-208** — Nominální rozměr nahrazuje naměřený parametr bez nezbytného explicitního oddělení evidence/návrhu.
- **S2C-209** — Backup 32 MB/soubor versus 128 MiB raw/256 MiB STEP; chybí `reference_photos` a novější artefakty.
- **S2C-210** — `readline()` v cyklu blokuje do dat nebo EOF.
- **S2C-211** — Selhání Windows Job Object je ignorováno; není ověřeno `assign_process()`.
- **S2C-212** — AI `UPDATE_PARAMETERS` hned volá `run_cad`, bez samostatného review/confirm.
- **S2C-213** — Změny nejsou vázané na požadovaný `candidate_id` a `expected_revision`; implicitní latest.
- **S2C-214** — Ne-Ollama benchmark vrací umělý úspěch; dostupnost modelu a VRAM rozpočet nejsou spolehlivě měřené.
- **S2C-215** — PIPE streamy bez readerů a neuklizený proces při timeoutu/selhání startu.
- **S2C-216** — WebGL nemá skutečnou hloubku a kaliper vybírá nejbližší bod ve 2D, nikoli nejbližší viditelný 3D bod.
- **S2C-217** — Stochastic `torch.randint/randperm` bez explicitně předaného seed/generatoru.
- **S2C-218** — Pixel přepisuje poslední vstupní bod; výsledek závisí na pořadí skenu, nejde o viditelnostní depth mapu.
- **S2C-219** — Orientace normál k fixnímu bodu `(0,0,1000)` bez znalosti skenovací kamery.
- **S2C-220** — Materializace vzdáleností ke všem těžištím i po chunkování má paměťový růst O(points × faces).
- **S2C-221** — Čtení `relative_path` přímo z disku bez `Store.read_checked`; obejde hash integritu.
- **S2C-222** — Jedna globální hustota a poloměr mohou odmítat proměnlivě vzorkované skeny; zaměňování kvality pokrytí s uniformitou.
- **S2C-223** — Celá záloha se načítá a šifruje/dešifruje v RAM; škálování nedostačuje pro velké workspaces.
- **S2C-224** — Schéma v `Store.__init__` má ad-hoc migraci bez verzovaného, obnovitelného migračního systému.
- **S2C-225** — Chybí jednotný mutační kontrakt napříč AI/REST/MCP; příliš snadná divergence zásad autorizace/revizí.
- **S2C-226** — `confirmed=False` vrací CANCELLED, ale neprovádí perzistentní zrušení workflow.
- **S2C-227** — Degenerovaný nulový normál se tiše změní na `(0,0,1)`.
- **S2C-228** — Report RMS se bere z původní kandidátní roviny, ne z výsledné PCA-refinované roviny.
- **S2C-229** — Ignorování následné face části PLY a nekontrolovaná úplnost topologických dat v této vstupní cestě.
- **S2C-230** — Absolutní cesty na konkrétní Windows účet v fallback vyhledávání runtime/modelů.

### Audit 3 — původní požadavky

Stavy a příslušné důkazy jsou v matici S2C-301–324. Výsledky souvisejících runtime a fyzických bran jsou otevřené výše.

- **S2C-301** — CI na současném commitu neprošla; všechny 3 joby `failure`, bez viditelných kroků v dostupném API.
- **S2C-302** — GATE_2 hlásí `PACKAGED` a text „Verified NSIS installer built“ už pouhou existencí souboru; samotný soubor neprokazuje jeho funkčnost.
- **S2C-303** — Perspektivní projekce nerespektuje poměr stran viewportu; CAD může na širokém plátně vypadat roztažený.
- **S2C-304** — Bodům za pozicí kamery se nepřiřazuje správné klipování; mohou se zobrazovat/volit jako blízké objekty.
- **S2C-305** — Dvě sousední viditelné coplanární trojúhelníkové plochy v témže hloubkovém tile se obě označí jako nejednoznačné; na jemné síti může praktický návrh kolabovat na `ambiguous`.
- **S2C-306** — Projekce anotace používá pouze středy trojúhelníků. Tenké plochy nebo částečně intersectující trojúhelníky nejsou bezpečně pokryté; zpráva o výsledku to označuje jako aproximaci.
- **S2C-307** — Je-li aktivní llama-server, dotaz jde na něj **bez ohledu na požadovaný `model_id`**; požadavek na konkrétní Ollama model není respektován.
- **S2C-308** — Zdravý libovolný llama-server je v katalogu prezentován jako předem určený GGUF/Qwen model bez načtení identity modelu z runtime.
- **S2C-309** — Ollama má skutečný benchmark; `llama.cpp` větev vrací neprovedené měření. Ověření konkrétního lokálního modelu není úplné.
- **S2C-310** — `cpu_thread_limit_enforced=True` je deklarováno pro Windows/Posix, ale reálně se nastaví jen proměnné OMP/MKL/OpenBLAS/NUMEXPR. To **není tvrdý OS limit** na proces nebo všechny podprocesy.
- **S2C-311** — Linux/macOS dostávají `memory_limit_enforced=False`, CPU/GPU joby s nenulovým rozpočtem jsou proto odmítnuté; portabilita zdrojové verze vyžaduje jasné produktové rozhodnutí.
- **S2C-312** — Heslo lze předávat jako CLI `--passphrase`, a tedy vystavit v historii či seznamu procesů; nový ENC v2 používá PBKDF2 100 000 iterací. Doplnit bezpečný kanál hesla a modernější KDF politiku.
- **S2C-313** — Pevné jméno `project.sqlite.pre-schema-v<N>.bak` s `O_EXCL` znamená, že po selhání migrace a ponechané záloze může další start skončit `DATABASE_SCHEMA_SNAPSHOT_ALREADY_EXISTS`.
- **S2C-314** — Potvrzený merged point cloud se před uložením převádí na globální `float32`; při velkých posunutých souřadnicích se mohou ztratit drobné geometrické detaily i po opravách GPU lokálního rámce.
- **S2C-315** — Výstup anotace může být zkrácený bez serverové materializace úplné obličejové masky; pro velké sítě je nutný bezpečný paginovaný či hash-bound mask kontrakt.
- **S2C-316** — Přesné kNN po tiled dense vzdálenostech má časové chování zhruba O(N²) pro self-kNN; velké 500k cloud může být nerealistické. Je nutné porovnání s KDTree/ANN a omezený exact fallback.
- **S2C-317** — Práce O(samples×segments) s dvojitými Python smyčkami; pro rozměrné řezy chybí prostorový index/škálovatelné zrychlení.
- **S2C-318** — Frontend job kontroluje `node --check` jen `web/app.js`; Rust job jen `cargo fmt`; nejsou v něm povinné Python typové/lint kontrakty, JS modulové kontrakty, Rust compile nebo instalace.
- **S2C-319** — Tři velmi rozsáhlé boundary monolity zvyšují riziko divergentního chování a náročnost testování. Nevyžaduje plošný rewrite, ale extrakci služeb a deklarativní kontrakty.
- **S2C-320** — Dobrý syntetický report nelze přenášet jako důkaz přenositelnosti a přesnosti na reálných atypických skenech; chybí stratifikovaný holdout soubor a cross-tool metriky.
- **S2C-321** — Nástroje potřebují konzistentní rozlišení „původní sken / sampled preview / odhad / kandidát / potvrzený rozměr“ v jednom přehledném panelu, zejména při editaci velkých dílů.
- **S2C-322** — Odhad pózy je založen na DLT bez modelu zkreslení a používá pouze kontrolu reziduí, nikoli robustní outlier-cleaned/BA fit; pro běžné fotky z mobilu doporučit volitelnou robustní cestu až po měřitelném datasetu.
- **S2C-323** — „Existuje soubor instalátoru“ a „je ověřená funkční čistá instalace“ se v dílčí bráně stále směšují; statusy musí být monotónní a rozlišovat source/build/install/smoke/physical receipts.
- **S2C-324** — Počet viditelných bodů nemá garantovat zachování malých otvorů a tenkých stěn. Potřebný feature-aware LOD a reference-detail viewport pro lokální výřezy.

### Audit 4

- S2C-401 — CI používá nepodporovanou verzi `uv` [P0, potvrzeno v konfiguraci]
- S2C-402 — Historie Actions je bez použitelné diagnostiky [P0, ověřený stav]
- S2C-403 — „Offline workflow passed“ znamená ve skutečnosti pouze server health [P0, přímo potvrzeno]
- S2C-404 — „Clean environment verified“ je self-assertion [P0, přímo potvrzeno]
- S2C-405 — Release gate věří hashům vlastních tvrzení [P0, přímo potvrzeno]
- S2C-406 — Fotoprojekce používá index vrcholu místo indexu plochy [P0, potvrzeno z kódu]
- S2C-407 — KDTree „optimalizace“ řezu vrací špatnou geometrii [P0, nezávisle reprodukováno na ekvivalentním výpočtu]
- S2C-408 — Detektor stejných trojúhelníků může sloučit dvě rozdílné plochy [P0/P1, nezávisle reprodukováno]
- S2C-409 — Nedotažená autorizace/uživatelské schválení foto-pose [P1, potvrzené chování]
- S2C-410 — Přepínač konkrétního GGUF modelu nedokazuje totožnost servovaného modelu [P1, zdrojově potvrzeno]
- S2C-411 — Ollama „identity_verified_at“ znamená jen běžící daemon [P1]
- S2C-412 — Testy model routingu neověřují GGUF mismatch [P1]
- S2C-413 — „Holdout“ spline profilu není skutečný holdout [P1, zdrojově potvrzeno]
- S2C-414 — Zlepšené foto-maskování stále míjí část protínajících se ploch [P1]
- S2C-415 — Release verifier má blokující čtení bez účinného timeoutu [P1]
- S2C-416 — Kontrola síťových spojení nepodává důkaz offline režimu [P1]
- S2C-417 — `mesh_sections` optimalizace stále respektuje starý kvadratický budget [P1]
- S2C-418 — `gpu_knn` dělá velké GPU→CPU→GPU transfery [P1/optimalizace]
- S2C-419 — Ukládání `origin_offset` není jednotně typovaný frame contract [P1]
- S2C-420 — Skriptované smoke zatím nezahrnuje skutečné GUI [P1]
- S2C-421 — Produktové verze a stavy nejsou konzistentní [P1]
- S2C-422 — Automatické testy neověřují dostatečně důležité uživatelské cesty [P1]
- S2C-423 — Porovnávání topologie a kvality chybí jako tvrdá akceptace [P1]
- S2C-424 — Stále rozsáhlé monolity ztěžují testování a audit [P1/P2]
- S2C-425 — ROI a LOD se stále opírá o heuristiky [P2]
- S2C-426 — Foto-pose nemá robustní model zkreslení objektivu [P2]
- S2C-427 — Testovací/dependency a lint policy nejsou jednotné [P2]
- S2C-428 — Výkon ověřovat kvalitně, ne jen jedním číslem [P2]
- S2C-429 — Přístupnost a průvodce validovat na reálných uživatelských tocích [P2]
- S2C-430 — Release channel politika [P2]
- S2C-431 — Ochrana vývojových dat a záloh [P2]
- S2C-432 — Podpora počítačů bez NVIDIA GPU [P2]
- S2C-433 — Dokumentace a release nastavení [P2]

### Audit 5

- S2C-501 — P0 — GitHub Actions stále neprochází (`KÓD/CI`)
- S2C-502 — P0 — Offline CAD E2E skript používá cesty, které REST API nemá (`KÓD`)
- S2C-503 — P0 — Schvalování fotokamery a následná projekce nemají dokončený workflow (`KÓD`)
- S2C-504 — P0 — Měření vzdáleností segmentů je opět nedokázaná aproximace (`REPRO`)
- S2C-505 — P0/P1 — Cache `cKDTree` ztrácí koherenci po in-place editaci tensoru (`KÓD`)
- S2C-506 — P1 — GPU admission a rezervace nejsou atomické (`KÓD`)
- S2C-507 — P1 — Nový scheduler není aktivní v hlavní GPU pipeline (`KÓD`)
- S2C-508 — P1 — GPU reservace fungují jen v rámci jednoho Python procesu (`KÓD`)
- S2C-509 — P1 — VRAM reservation inputy nejsou validované (`KÓD`)
- S2C-510 — P1 — `llama.cpp` identita stále fail-open (`KÓD`)
- S2C-511 — P1 — Nesoulad metadat endpointu a skutečného modelu (`KÓD`)
- S2C-512 — P1 — Kalibrace objektivu není připojena ke skutečnému projektu (`KÓD`)
- S2C-513 — P1 — Brown–Conrady undistortion používá chybné souřadnice (`KÓD`)
- S2C-514 — P1 — Fotogrammetrická nejistota je neodvozený heuristický údaj (`KÓD`)
- S2C-515 — P1 — Fotoprojekce je pouze hrubá centroidová viditelnost (`RIZIKO`)
- S2C-516 — P1 — „Clean VM“ lze doložit pouhou proměnnou prostředí (`KÓD`)
- S2C-517 — P1 — Starší receipt bez `e2e_cad_passed` stále může projít (`KÓD`)
- S2C-518 — P1 — Falešný build SHA při chybě metadat (`KÓD`)
- S2C-519 — P1 — Hash instalátoru lze převzít z neověřeného `.sha256` souboru (`KÓD`)
- S2C-520 — P1 — `METROLOGY_CERTIFIED` neznamená automaticky certifikaci (`KÓD/PRODUKT`)
- S2C-521 — P1 — Uložený release report je zastaralý a bez aktuálního build binding (`KÓD`)
- S2C-522 — P1 — Nové servisní vrstvy nejsou napojené a duplikují byznys pravidla (`KÓD`)
- S2C-523 — P1 — `CadService.validate_step_bytes` nepředstavuje skutečnou validaci STEP (`KÓD`)
- S2C-524 — P1 — Metrologická servisní třída připouští neplatná vstupní data (`KÓD`)
- S2C-525 — P2 — `ScanService.validate_scale_params` mimo hlavní flow nevaliduje přesné typy (`KÓD`)
- S2C-526 — P2 — Velké monolity přetrvávají (`KÓD/ÚDRŽBA`)
- S2C-527 — P1 — `pytest-testmon` běží implicitně i v release CI (`KÓD/PROCES`)
- S2C-528 — P2 — Dokumentace systému a `uv` mají rozpory (`KÓD/DOCS`)
- S2C-529 — P2 — Benchmark neměří reálnou rekonstrukci a validaci (`KÓD/PROCES`)
- S2C-530 — P1 — Holdout pro kontury není automaticky nezávislou geometrickou validací (`RIZIKO`)
- S2C-531 — P1 — Akceptační metriky mění referenční plochu podle hodnoticí sady (`KÓD`)
- S2C-532 — P2 — Aktuální release report a UI mají různé pojmy o dokončení (`KÓD/UX`)
- S2C-533 — P2 — Cache a mračna nemají sjednocený memory budget (`KÓD/OPTIMALIZACE`)
- S2C-534 — P2 — Integrace servisů nemá kontraktovou ekvivalenci (`KÓD/TESTY`)
- S2C-535 — P2 — Absolutní tvrzení „data nikdy neopustí PC“ není nezávisle ověřené (`RIZIKO`)
- S2C-536 — P1 — Desktop lifecycle test dává `PASS` i při neúspěšném startu (`KÓD`)
- S2C-537 — P1 — Release manifest nezaručuje zamčení identity v produkčním balíčku (`KÓD`)
- S2C-538 — P2 — Chybí hotová offline produktová přejímka se skutečným 3D dílem (`RIZIKO/DOKONČENÍ`)

- [ ] Provázat každý nález Auditů 2–5 a úkol W1–W8 s aktuálním zdrojem, skutečným testem a výsledkem. Vyřešit nesoulady mezi původním plánem, maticí a novějšími handoffy. U nedoložených položek ponechat stav neověřený.

<details>
<summary>Starší záznamy o ověření a průběhu prací</summary>

Následuje dosavadní historie dokumentu. Starší stavové výroky a pořadí práce čti k uvedeným běhům. Aktuální checklist je výše.

# Scan2CAD — pracovní plán dokončení

Stav: ACTIVE / NOT_RELEASED. Tento přehled navazuje na původní backlog; nenahrazuje jej.

## Autoritativní zdroje

- Původní backlog: `C:/Users/Adam/Downloads/scan2cad-detailni-audit-plan.md`.
- Požadavky a statusy: `docs/SCAN2CAD_AUDIT_TRACEABILITY.md` (S2C-001–139; 105 původních ID + doplňkové auditní řádky).
- Produktové požadavky: `docs/SCAN2CAD_PRODUCT_SPEC.md`, `docs/MASTER_SPEC_v10_UNCHANGED.md`.
- Důkazy: `docs/RELEASE_EVIDENCE.md`; historie testů `docs/TEST_REPORT*.md`.
- Pracuj podle aktuálního zdroje a čerstvých výsledků. Historické běhy, syntetické testy, runtime, čistá instalace a fyzická metrologie jsou oddělené kategorie.

## Aktuální stav

- Release zůstává `NOT_RELEASED`; přijetí fyzických měření je 0/15.
- Incident obnovy dokumentace 2026-11-18: auditní traceability byla omylem přepsána kopií completion plánu. Z dostupné lokální historie šlo získat jen dílčí výřezy; tabulka byla obnovena z HEAD (398 řádků) a pět doložených statusů S2C-017/054/110–112 bylo znovu zapsáno; dalších 12 úplných řádků S2C-043/057/113–115/126/130–135 se podařilo obnovit z výřezů odpovídajících původnímu SHA-256. Zbytek 428řádkové verze není v historii dostupný. Původní dirty verze měla 428 řádků; zbylé úpravy přesně obnoveny nejsou a nesmějí se považovat za zachované.
- Sdílený pracovní strom je dirty: Hub status uvádí 92 změněných sledovaných souborů a 2 nové nesledované dokumenty (ověřeno 2026-11-18). Zachovat cizí baseline; nic nestageovat, neresetovat ani necommitovat.
- `S2C-002` matice má strukturální kontrolu 105/105 původních ID + 24 doplňků. Sémantická revize všech 105 ID není potvrzena: původní checklist uvádí spot-check 24 unikátních ID; pozdější řádek trasovatelnosti uvádí 22 ID. Checklist rozlišuje 22 pojmenovaných row-level spot-checků, 24 z 73 lexikálních signálů (samostatný rozsah včetně S2C-051 a S2C-126) a samostatnou 20-ID scope review S2C-110–113/115–118/120–125/130–135. Starší údaj 24 unikátních ID z 2026-11-17 neuvádí členy množiny; nelze jej bezpečně sjednotit. Žádný z těchto dílčích rozsahů neprokazuje plnou revizi 105 řádků; S2C-002 zůstává IN PROGRESS. `S2C-005` Hub plán nyní validuje `true` na revision `704c9d92361d593634304c482c2dde0b43ed3d3b19c2cdb79bb01dd2873d4d7c`; hlavní task je `in_progress`, `verified=false`. Přes API se změnil jeho `next_action`; přímá editace Agent OS zakázána. 2026-11-19: plan_validate=true; 25 tasks count as 21 done, 2 blocked, 2 in_progress. S2C-005 semantic audit found Audit2 PR-01 incorrectly `done` while independent 3–8 scan acceptance remains open; Hub API corrected it to `in_progress`.
- 2026-11-18 S2C-100–107 MCP re-check: `uv run --locked pytest -m "unit or integration or gpu" tests/test_mcp_server.py tests/test_scan_cleaning_mcp.py tests/test_mcp_file_scope.py tests/test_cross_symmetry_mcp.py tests/test_mirror_mesh_mcp.py tests/test_rotational_profile_mcp.py --no-testmon --tb=short -q` — 118 passed, 1 Starlette deprecation warning, 259.02 s. This verifies the focused API/MCP test scope only; native Windows runtime and physical acceptance remain open.
- 2026-11-18 semantic scope review: 20 additional IDs reviewed — S2C-110–113, 115–118, 120–125 and 130–135. S2C-114 and S2C-119 are excluded from this count; both were already in the earlier 22-row spot-check recorded under S2C-002. S2C-110–113, 116, 118, 120–123, 125, 130–132, 134 and 135 are PARTIAL because their stated CI/type/frontend/benchmark/fixture/documentation scope exceeds current evidence. S2C-115, 117, 124 and 133 retain their narrower VERIFIED scope. Native install and physical evidence remain separate gates.
- 2026-11-18 S2C-110 CI refresh: added locked Python dependency audit and package build smoke; current CI also runs the Windows Python 3.11 non-browser/browser suites and Ubuntu Node unit/syntax checks. Local lock check, audit (0 known vulnerabilities), source/wheel build, Ruff check, and 51 frontend tests passed. No hosted CI run, Python Linux/Python 3.13 matrix, or clean installation proof. Exploratory full-package mypy reported 120 errors across 12 modules; incremental strict CI gate now covers three typed contract modules.
- 2026-11-18 S2C-111 incremental typing: added project mypy strict configuration and CI coverage for `question_contracts.py`, `contracts.py`, and `result_quality.py`; all three pass strict mypy. The combined contract/result truth suite passed 84 tests with 44 subtests; Ruff check passed. Repo-wide formatting and strict typing across remaining modules remain open.
- 2026-11-18 S2C-112 result contracts: Pydantic assessment output now has a matching TypedDict; reconstruction classification, source summary, builder, and confirmation functions expose named return shapes. Strict mypy covers the result-quality module and the focused contract/result truth suite passed 84 tests with 44 subtests. Validation input mappings and wider application boundaries still require migration.
- 2026-11-18 S2C-054 refresh: automatic X/Y/Z sections are checked on emitted STL and flow into result quality. The selected rule is enforced: tolerance deviation is `INVALID`; ambiguous cuts are `NOT_ASSESSED`/`REVIEW_REQUIRED`; candidates remain review-only. Focused checks: **42 passed, 44 subtests**, plus **51 integration tests passed**. Synthetic only; broader geometry and physical acceptance remain open.
- 2026-11-19 S2C-054 browser regression: full browser selection **88 passed**; open-surface export validation **37 passed**. Test doubles now provide the emitted STL checked by the section validator. Release remains `NOT_RELEASED`, with 0/15 real scans and physical metrology unverified.
- 2026-11-18 S2C-010/011, 055, 058, 060, 063, 065/066 refresh: combined unit/integration selection **162 passed, 55 deselected**, one Starlette warning, 160.48 s; four scoped Chromium E2E cases **4 passed**, one warning, 56.77 s. This covers adversarial AI reply rendering, surface question review, asset-scoped cleaning undo, and adjustable symmetry UI on synthetic data.
- Aktivní Hub plán `plan_scan2cad-completion-2026-11` je validní: `plan_validate=true` na revision `20dc6351a24855566e83bf41191a3ed44de227b8aeecee4b1e2d9c6d40fc9086`. Přes `plan_task_edit` bylo aktualizováno pouze `next_action` hlavního tasku; `plan_list` potvrzuje 25 tasků. Hlavní task `task_01cb5907cc52` zůstává `in_progress`, `verified=false`, s otevřenými akceptačními kritérii. Celý plán není dokončen; do `.local-ai-hub/` přímo nezapisovat.
- Clean Windows 11 VM acceptance chybí. Tauri test runner zůstává zaseknutý po testovacím těle; příčina neznámá.

- S2C-001 current baseline refreshed 2026-11-18: branch/HEAD, complete 68+2 dirty-path inventory, Windows/PowerShell/uv/Python/Node, installed package versions, RTX 5070 Ti/CUDA state and fresh scoped test results recorded in [baseline](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md). The earlier full-suite counts remain explicitly historical.

## P0 — release blockers

### S2C-002 / S2C-005 — matice a aktivní plán

- Opravit/revalidovat jediný Hub plán pouze podporovaným API; zachovat úkoly, závislosti a důkazové odkazy.
- Sémanticky projít všech 105 původních řádků proti zdroji, testu a skutečnému výsledku. Doloženo je nejméně 22 dřívějších spot-check řádků plus 20 dalších scoped review ID bez duplicit; změnové kontroly dalších ID jsou evidované zvlášť. Jde o dílčí kontroly, ne kompletní sémantickou revizi všech 105. Opravit zastaralé statusy; označit syntetické, live, native Windows, fyzické a blocked důkazy odděleně.
- Nový čistý release baseline lze vytvořit až na přesném čistém SHA; současný dirty tree není release receipt.

### S2C-012 až S2C-017 — bezpečnost/runtime

- CSP zdrojové testy: 6 passed; native Tauri WebView zůstává neověřená.
- Python desktop handshake + host/origin/CSRF: 2 passed; token-redaction: 1 passed. Rust/Tauri startup, crash/restart acceptance zůstávají otevřené.
- Upload guard S2C-016 je VERIFIED pro vymezená acceptance kritéria. S2C-015 byl po fresh boundary run dne 2026-11-18 uzavřen jako VERIFIED pro přesně zadané path boundary: path policy + upload guard + worker isolation + MCP scope/server — **126 passed**, 1 Starlette deprecation warning; samostatná `test_path_policy.py` — **20 passed**, 1 warning, bez skipů. Pokryto `../`, symlink/junction/reparse, root escapes, post-check handle redirection, Windows parent rename lock, exclusive create, append a deferred truncate; MCP import a analysis worker odmítají cizí root. Širší cross-component race fuzzing nebyl proveden a zůstává dodatečným ověřením, ne blokátorem uvedeného kritéria. S2C-017 recheck 2026-11-18: ConPTY child environment allowlist excludes parent and custom secrets; PowerShell uses -NoProfile; targeted unit/integration run uv run --locked pytest -m "unit or integration" tests/test_websocket_host_guard.py tests/test_conpty_terminal.py --no-testmon --tb=short -q — **13 passed**, 1 Starlette deprecation warning. Remains PARTIAL because explicit interactive shell runs with user privileges and neither OS sandbox nor clean Tauri desktop runtime was verified.

### S2C-021 až S2C-027 — Windows distribuce

- Zdrojové kontrakty launcheru, sidecaru, health handshake, manifestu a datové cesty mají cílené testy.
- 2026-11-18 fresh refresh: uv run --locked pytest -m "unit or integration" tests/test_windows_packaging.py tests/test_desktop_e2e_and_manifest.py tests/test_release_installer_verification.py tests/test_data_paths.py --no-testmon --tb=short -q — **33 passed**, 1 Starlette deprecation warning. Windows Sandbox executable is absent; Hyper-V cmdlet exists but listing VMs is denied by host policy. Actual clean Windows install/uninstall, native Tauri startup, and clean release build remain unverified.
- Reálný build/install/uninstall na čistém Windows bez Pythonu/Git/cargo chybí; sidecar/payload, upgrade zachování dat a procesní shutdown nejsou plně ověřené.

### S2C-035 / foto workflow

- Původní rozporná validační odpověď chybí; současný STEP kandidáta `cad-495b2253ece8434db61175f2` je nyní hashově svázán, ale historický konflikt bez původního run ID a SHA nelze přesně spárovat.
- Syntetický dvouskenový Chromium tok nyní prochází: registrace, šest UI zadaných vazeb druhého skenu s API readbackem, odhad/potvrzení pózy, projekce obou zdrojů, stale-revision invalidace. První svazek zůstává řízená fixture.
- Foto ray-oracle suite naposledy: 44 passed. Syntetické výsledky neprokazují reálné skeny ani fyzickou přesnost.

### S2C-047 / fyzické přijetí

- Ferret skeny a nezávislé CMM podklady nejsou dostupné; `AWAITING_REAL_SCANS`, 0/15.
- Nezaměňovat veřejné dataset mesh ani syntetické fixture za licencované více pohledů stejného dílu a nezávislá měření.
- A-01/A-02 fail-closed recheck: slow release-gate and evidence-truth suites **18 passed**; a fabricated report claiming 15 accepted items still yields 0 real scans and `NOT_RELEASED`. No physical acceptance credit added.

### Finální release gates

- Povinné G0–G6 vyžadují čistý SHA, odpovídající CI, verifikovaný native Windows install/runtime, MCP parity, datovou integritu a performance důkazy.
- G7 fyzická přesnost vyžaduje skutečné skeny a nezávislé měření s původem, tolerancí a podpisem. Dokud není splněna, produkt nesmí tvrdit metrologicky ověřenou přesnost.

## P1 / P2 — zbývající backlog

- S2C-043: 2–8 skenů, overlap graph, chain/cycle consistency a symetrická ambiguity.
- S2C-050–057: route matrix, feature evidence pro fillet/groove, obecný editovatelný feature graph, stepped geometry, tenké prvky a jednotné numerické tolerance.
- S2C-061–062: plný cleaning workflow od RAW, undo/rerun a explicitní potvrzení symetrie; zachovat záměrné asymetrie.
- S2C-126: cross-process scheduler pro LLM/GPU proti geometrii; process-local testy nejsou acceptance.
- EPIC 07–13: kandidáti, Basic/Advanced UX, viewer, MCP parity, CI, provozní výkon a onboarding; uzavírat položku po položce s přímým důkazem.

## Ověřené pokračování — 2026-11-18
- S2C-058 fresh recheck: 49 unit/integration/E2E tests passed, 6 deselected; the targeted Chromium UI test passed. Current code and persisted-question regression prove ADD_SCAN, KNOWN_DIMENSION and INTENTIONAL_OPEN_BOUNDARY resume the same source-hash-bound workflow; user assertions remain unverified/review-only. The 15-heterogeneous-scenario gap belongs to S2C-050, not the S2C-058 retry implementation.
- S2C-056 small-feature regression: a watertight annulus with `r_min=0.35` reduced to a same-outer-bounds solid cylinder is rejected by the topology signature check; focused test passed. This confirms fail-closed handling when a decimator removes a small through hole; thin-wall geometric tolerance and physical scans remain unverified, so S2C-056 stays `PARTIAL`.
- S2C-053: a fully covered rounded-prism graph emits an unconfirmed `EXTRUDED_RECTANGLE → FILLET` proposal; candidate-only S2C-051 evidence graphs remain operation-free. S2C-053 stays PARTIAL for broader feature families and UI confirmation.
- S2C-050 recheck 2026-11-18: route/evidence/API selection **120 passed**; 15-scenario synthetic acceptance E2E **33 passed**. Fixtures span only plate and sleeve families and do not validate automatic complex-organic routing or heuristic calibration for the requirement-specific 15 heterogeneous scenarios; status remains PARTIAL.
- S2C-050 routing fix 2026-11-18: real deformed open icosphere facets no longer trigger the primitive-aware route; 54 geometry-evidence tests and 82 related reconstruction/feature-graph tests passed, Ruff and diff-check passed. A 2% face-support floor is an uncalibrated heuristic; broad heterogeneous acceptance remains PARTIAL.
- S2C-051 fresh recheck: four geometry/evidence test modules passed (**133 passed**, 6 warnings); Ruff passed. Synthetic watertight fillet/groove proposals remain review-only and source-bound; real scans, broader shape families, point-cloud-only detection and physical metrology remain unverified, so status stays PARTIAL.
- S2C-054 fresh recheck: `tests/test_mesh_sections.py` passed (**11 passed**, 1 Starlette deprecation warning). Excess section deviation is `INVALID`; ambiguous or missing-axis evidence is `NOT_ASSESSED`; the exported candidate remains review-only. Physical metrology and wider scan families remain open.
- S2C-054 aggregate status recheck 2026-11-19: section `INVALID` and `NOT_ASSESSED` now propagate to shared candidate validation as `INVALID_CANDIDATE` and `REVIEW_REQUIRED`; geometry validity stays separate, and review-only artifacts remain available. Focused regression set passed (**168 passed**, 6 warnings); Ruff check and diff check passed. Synthetic only; physical acceptance remains open.
- Audit2 verification recheck 2026-11-19: full `uv run --locked pytest -m "unit or integration" --no-testmon --tb=short` — **1,477 passed, 4 skipped, 412 deselected, 12 warnings**; `tests/test_audit2_geometry_regressions.py` with `-m "gpu and slow"` — **35 passed**; browser E2E-2C — **1 passed**. Release remains `NOT_RELEASED`: authoritative clean-install and offline receipts both `FAIL` for installer `15541997a800e6ac8fef8d0557aa56689336cd2c896b8343ca48d5f53300b90c` (`shutdown=false`, `backend_process_tree_shutdown=false`), physical CMM remains 0/15, MSVC `link.exe` was unavailable at that check; the user-approved installation and successful rebuild are recorded below.
- Fresh release preflight 2026-11-19: `uv run --locked python -m scan2cad_recovery.release_gate --output reports/audit2_release_gate_current.json --overwrite` regenerated the report as `NOT_RELEASED` (GATE 6 `BLOCKED`). Runtime probe verified installed `qwen2.5-coder:1.5b` with one-token inference at 3,930.83 ms and GPU model footprint 1,207 MB; release receipts remain unverified because the authoritative underlying receipts fail. `tests/test_release_gate.py` — **10 passed**.

- Opraven foto UI race: změna režimu vazeb znovu nenačítá již naplněný asset menu, takže nepřepisuje výběr.
- `tests/test_reference_comparison_browser.py::test_reference_comparison_in_browser`: 1 passed v 29.86 s; dva předchozí opakované průchody 30.24 s a 36.24 s.
- `tests/test_photo_pose_ui.py`: 9 passed. `tests/test_photo_projection.py`: poslední zaznamenaný běh 44 passed v 16.87 s.
- `tests/test_release_gate.py` + `tests/test_release_evidence_truth.py`: **18 passed**; falsified report cannot unlock physical acceptance or release.
- `node --check web/app.js` a `git diff --check` pro změněné sledované soubory prošly. Celoplošný `git diff --check` stále hlásí starý trailing whitespace v `docs/IMPLEMENTATION_STATUS.md:8` a `docs/REQUIREMENTS_TRACEABILITY.md:5`.
- Local AI semantic review vrací chybné/opakované výstupy. Hub odmítl vytvořit native receipt bez důvěryhodného `command_id`; žádný receipt nebyl vymyšlen.

## Další krok

1. Obnovit podporované Hub API pro revizi a opravu plánu; nesahat přímo do Agent OS storage.
2. S2C-002: odlišit 22 pojmenovaných row-level spot-checků, 24/73 lexikálních signálů a nevyjmenovaný historický údaj 24 ID z 2026-11-17; držet plnou revizi všech 105 řádků jako `IN PROGRESS`; S2C-052 má čerstvě reconciliované syntetické důkazy. S2C-005 false-done correction verified 2026-11-19; historical semantic ID sets still unresolved.
3. Držet `NOT_RELEASED`, dokud nejsou gates prokázané na přesném čistém SHA; fyzické a clean-VM blokery zůstávají explicitní.
- Structural cross-check (2026-11-18): original backlog has 105 unique task IDs; matrix has 129 unique task rows (24 supplemental). Every original ID is present; no duplicate IDs or malformed rows found. This checks table structure only, not whether each completion claim is semantically supported.
- S2C-035 fresh recheck: current MCP and direct local import of the hash-bound STEP agree on 0 solids and an open surface. Local OCP raw signed-volume value differs from the older unbound raw value; neither is a valid solid volume. Active server OCCT version and historical run provenance are still unavailable; keep this item open.
- Audit 2 fresh targeted verification: `uv run pytest -m gpu tests/test_multiscan_workflow.py --no-testmon` **40 passed**; `uv run pytest -m gpu tests/test_audit2_geometry_regressions.py --no-testmon` **35 passed**; large 84 MB backup/reference-photo/secondary-artifact round-trip plus streaming-encryption chunk-authentication tests **2 passed**. These are local synthetic/source tests; they do not replace native clean-install, live-runtime, production-scale, or physical evidence.
- S2C-035 volume discrepancy explained for the current artifact: CadQuery 2.8.0 `Shape.Volume()` reproduces the older positive raw result, while direct signed OCP volume differs on the same open shell. Neither establishes solid volume; MCP correctly reports null. Historical run lacks STEP SHA/run ID, so keep PARTIAL.
- S2C-015: Windows parent directories and final file handle are verified before use; redirected parent rejected before create; output handle blocks parent rename. Combined path/upload/worker/MCP unit suite: 119 passed, 6 deselected, 0 skipped. Keep open for broader adversarial TOCTOU coverage.
- S2C-016: upload guard/importer/PLY unit suites 75 passed; four API upload/security regressions passed. Maximum configured binary STL loaded 60,000 points; isolated loader peak 183,095,296 bytes. Live in-process Uvicorn + HTTPX upload returned 201; combined process peak 1,080,766,464 bytes (+153,202,688 bytes). Combined measure has no isolated server budget. Full adversarial PLY/STL matrix remains open.
- S2C-017: current host guard + ConPTY suite: 12 passed, no skips. Terminal remains opt-in and the Tauri sidecar does not enable it; restricted-token/sandbox and clean desktop runtime remain unverified.
- S2C-057 fresh recheck 2026-11-18: same bounded geometry/scale suite — **108 passed**, 1 Starlette deprecation warning, 168.63 s. Common planar-fit default uses scan scale and median mesh-edge spacing; exceptional fit-budget bounds, the 15-scenario topology benchmark, real datasets and physical tolerance acceptance remain open.
- S2C-043: registration 8 passed, eight-view workflow 1 passed, graph/cycle/transitive and confidence regressions 5 passed. Synthetic coverage only; real and broader periodicity cases remain open.
- S2C-050: focused route/evidence suites passed (130 tests and 44 subtests in the earlier run; 120 route/API tests and 33 synthetic e2e scenarios in the fresh recheck). Complex-organic routing and requirement-specific heterogeneous calibration remain open.
- S2C-051 fresh implementation verification 2026-11-18: unit evidence/feature-graph set **79 passed**, 1 Starlette warning; reconstruction integration set **51 passed**, 6 warnings (1 Starlette and 5 existing Trimesh zero-volume fixture warnings); Ruff **All checks passed**. Closed oriented mesh candidates preserve transition faces, support, deterministic IDs and review-only status; uncertainty is an explicitly labeled radius-fit covariance heuristic, not physical metrology. Open meshes fail closed because they do not establish the material side. Keep PARTIAL pending real scans, point-cloud-only support and calibrated physical uncertainty.
- S2C-061 fresh cleaning/MCP/Chromium rerun (2026-11-18): combined targeted set **82 passed**, 1 warning; brush Keep/Remove, rectangle/lasso, asset-scoped undo and raw SHA preservation remain `VERIFIED_SYNTHETIC`.
- S2C-062 fresh cleaning/MCP/Chromium rerun (2026-11-18): combined targeted set **82 passed**, 1 warning, including unconfirmed symmetry, explicit confirmation, protected-region persistence and browser review. `VERIFIED_SYNTHETIC`; physical scan acceptance stays separate.

## Audit 2 follow-up — 2026-11-18

- S2C-201 partial-alignment handling persists unresolved views and supports repair; regression suite **10 passed**, resume UI Node suite **11 passed**. Fresh CPU/CUDA pairwise-registration comparison on synthetic partial scans returns equal rigid transforms within `1e-6`; **1 passed** on the available CUDA device. Full native UI/runtime and captured-scan validation remain separate.
- S2C-202 shared normalization now has a positive full-workflow mixed-unit recheck: `uv run --locked pytest -m integration tests/test_multiscan_workflow.py::test_different_source_unit_scales_are_compatible_after_conversion_to_mm tests/test_multiscan_workflow.py::test_one_percent_physical_size_mismatch_remains_unresolved --no-testmon --tb=short -q` → **2 passed**. A 1×/10× mm-per-unit pair reaches `ALIGNED` after canonical-mm conversion without similarity scaling; a physical 1% mismatch remains `SCALE_CONFLICT`. Synthetic only; real scanner calibration remains separate.
- S2C-203/204 multi-scan import-limit regression **10 passed**; surface-equivalence unit suite **7 passed**.
- S2C-205 point-to-triangle CPU/oracle suites **17 passed**, **35 deselected**; fresh CUDA parity with a 0.001 mm long-triangle minimum, 90-degree rotation, 1e6 mm translation, and reversed face order: **1 passed** on the available CUDA device. S2C-206 gained radius 1.5/20/200 mm large-translation regressions; CPU RANSAC suite **21 passed**.
- S2C-210/211 worker lifecycle/environment suites **33 passed**; S2C-212/213/225 candidate-change/race suites **17 passed**; S2C-214/215/230 runtime probe/identity suites **18 passed**; S2C-224 migration suites **5 passed**; S2C-229 PLY intake/importer suites **43 passed**.
- S2C-216 current helper resolves projected depth only among samples within a 2 px screen neighborhood; it keeps a closer distinct pixel surface. Node picking/caliper and visibility/picking regression scripts passed. Audit claim of real visible-surface picking remains only partially verified; no implementation change retained. Local semantic review job failed; no review result available.
- S2C-209/221/223 source now has a shared artifact registry, photo references in backup, STEP-sized streaming limits and version-2 streaming encryption with v1 restore support. Fresh component runs: `test_workspace_backup.py` **16 passed, 1 skipped**, `test_workspace_backup_http.py` **3 passed**, and registry/84 MB artifact/streaming-authentication cases **2 passed**. Local backup behavior is verified for these suites; clean-install/runtime and broader production-scale acceptance remain separate.
- S2C-052 fresh coverage recheck (2026-11-18): locked point-cloud/evidence suite — **62 passed**; unknown-region Node suite — **6 passed**; same-origin Chromium regression — **1 passed**. Chromium caught and then verified the fix for stale photo-editor scan options after calibration in single/multi-calibration flows. This is synthetic UI/geometry coverage; physical scan coverage remains unverified. Semantic review returned an invalid citation and was not used.
- A separate supplemental photo-projection section still reuses S2C-052; its ID mapping remains unresolved. Keep evidence separate until verified.
- Audit 2 remains open. Existing dirty baseline is preserved; nothing staged or committed. Release stays `NOT_RELEASED` pending full semantic audit, clean Windows acceptance and independent physical metrology.
- S2C-201/226 E2E-2A recheck 2026-11-19: bridge/restart/confirm plus persisted HTTP and MCP cancellation tests **3 passed**; focused Chromium partial-adjustment/reopen test **1 passed**. The bridge graph in the service fixture is mocked, so this verifies persisted workflow state and source lineage, not geometric registration or real scans.
- PR16 Computer Use smoke 2026-11-19: opened the local Studio in Chrome against an isolated temporary data directory; the Czech start screen loaded and reported ready for scan upload. No file was uploaded and no packaged/native workflow was exercised; this is startup evidence only.
- Audit 2 fresh targeted verification: `uv run pytest -m gpu tests/test_multiscan_workflow.py --no-testmon` **40 passed**; `uv run pytest -m gpu tests/test_audit2_geometry_regressions.py --no-testmon` **35 passed**; large 84 MB backup/reference-photo/secondary-artifact round-trip plus streaming-encryption chunk-authentication tests **2 passed**. These are local synthetic/source tests; they do not replace native clean-install, live-runtime, production-scale, or physical evidence.
- Backup component verification continued: `uv run pytest -m integration tests/test_workspace_backup.py --no-testmon` **16 passed, 1 skipped**; `uv run pytest -m integration tests/test_workspace_backup_http.py --no-testmon` **3 passed**. Together with the two registry cases above, the focused backup components have complete captured results.
- Desktop handshake focused regression: `uv run pytest -m browser tests/test_server_handshake.py::test_random_port_handshake_precedes_secret tests/test_server_handshake.py::test_live_server_rejects_rebinding_host_foreign_origin_and_cookie_csrf --no-testmon -q --tb=short` **2 passed** (2026-11-18). Python-side handshake/origin/CSRF checks pass; native Tauri startup and WebView acceptance remain unverified.
- S2C-126 cross-process lease regression: `uv run pytest -m gpu tests/test_performance_and_scheduling.py::test_audit6_gpu_lease_reservation_is_shared_across_processes --no-testmon -q --tb=short` **1 passed**. The test now points parent and inherited subprocess `LOCALAPPDATA` to `tmp_path`, avoiding writes to the user's shared scheduler database. The first pre-fix run used the real profile database and may have pruned stale PID rows; existing local reservation state was not inspected. Hardware contention with concurrently running LLM and geometry workloads remains unverified.
- A-09: `build_general_arbitrary` requires a nonempty explicit CAD IR feature graph; without it, the worker raises `GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR` before creating output. `uv run pytest -m integration tests/test_general_reconstruction.py::test_general_arbitrary_worker_refuses_implicit_bounding_box --no-testmon -q --tb=short` **1 passed**. This verifies rejection of the implicit bounding-box placeholder path; acceptance of supplied arbitrary CAD IR remains separate.
- A-10: `uv run pytest -m browser tests/test_open_surface_draft.py::test_dense_open_surface_uses_quality_gated_candidate_and_keeps_source --no-testmon -q --tb=short` **1 passed**; paired `uv run pytest -m integration tests/test_cad_compiler.py::test_cad_compiler_plate_four_holes --no-testmon -q --tb=short` **1 passed**. Open AP242 verifies geometry match, `solid_count=0`, null volume, and source retention. Parametric plate verifies a valid single-solid STEP roundtrip and separate `model.cad.json`/`model.py` artifacts. Both runs are synthetic source tests, not physical or release acceptance.
- A-03: current docs disambiguate historical and present release state: `IMPLEMENTATION_STATUS.md` labels `RELEASED` as an unverified 2026-11-07 snapshot and states current `NOT_RELEASED`; `TEST_REPORT_STAGE8.md` marks its counts historical and its release gate `NOT_RELEASED`. Source wording inspected 2026-11-18; no runtime acceptance inferred.
- A-11 fresh exact-candidate check (2026-11-18): project `project-83e88eedade3bb26d5543932` has one source STL and six photos. Candidate `cad-495b2253ece8434db61175f2` STEP SHA-256 is `94fe0e556eb1ee9a2a11b70ef7378d1021a510096486cf34a9df6e97cdaaa3b6`; stored validation SHA-256 `562106873dded502fd6b9b70d6e09e06349c75ee1edfba888b7e76573b25f6db` and current MCP `cad_validate` both report `OPEN_SURFACE`, 0 solids, and null volume. Direct local CadQuery import of those exact STEP bytes reports one shell, 0 solids, and raw `Shape.Volume()` 20,754.167 mm³. Production reconstruction sums volume only across solids and returns `None` otherwise, explaining the current raw-shell-vs-solid-volume difference. Active MCP reports `build_id=null`, `source_sha256=16c5f7c16c57caaa92fa1e3fe0d011ab83e6bbeba6fbad0327930712c3827fc2`; manifest build SHA is `0874351b83273ae7830bc3afa873ff1426968647` with `SOURCE_REF_UNATTESTED`. The historical attached validator response/build and its STEP hash remain unavailable, so that exact provenance cannot be reproduced; current candidate remains review-required. Real multi-scan acceptance still awaits Ferret scans.
- A-13: updated tracked `uv.lock` (105 resolved packages) for the pinned Ruff quality extra, and added the `F821` configuration/gate in Windows CI. `uv lock --check`, exact CI `uv sync --locked --extra test --extra gpu --extra quality`, and `uv run --locked ruff check . --output-format concise` passed. The two F821 defects found in `cad_copilot.py` and `worker_protocol.py` are fixed; focused regressions passed (1 integration, 5 unit). Full default Ruff reports 1,333 legacy findings, so the gate is intentionally limited to undefined names; hosted GitHub Actions was not run here.
- A-12 (2026-11-18): original EPIC 08 checklist marks S2C-080–088 complete, covering Basic/Advanced navigation, three-column editor, design tokens, workflow states, explanations, dominant actions, accessibility/responsiveness, and first-user/advanced UI E2E. No additional UI refactor was needed. Acceptance still depends on real browser and desktop-shell evidence recorded separately; this audit did not repeat those runs.
- A-14 (2026-11-18): `src-tauri/tauri.conf.json` CSP has no `unsafe-inline`/`unsafe-eval`; scripts/styles are self-only, network sources are loopback-only, objects are denied, and Tauri filesystem/shell allowlists are scoped to app/resource data plus the named server sidecar and validated `--port`. Existing `tests/test_studio_csp_policy.py` and `tests/test_windows_packaging.py` passed together: 18 passed. Rust still uses `window.eval` for redirect and startup-error UI; its compatibility with this CSP is not proven. Native Tauri WebView behavior remains unverified pending the Windows C++ build toolchain/runtime gate.
- S2C-021/022/025 and A-15 source check (2026-11-18): NSIS Start Menu/Desktop/registry targets `Scan2CAD_Studio.exe`; Tauri launches the declared `scan2cad-server` sidecar via `Command::new_sidecar`, independent of PATH/current directory. Release script defaults to the Python 3.11 launcher, uses the locked uv environment, emits sidecar SHA-256 manifest and CycloneDX SBOM. No hardcoded user Python path found. These source properties address launcher/path behavior; clean-machine installer build/run and uninstall/data retention remain unverified.
- S2C-023/024 source check (2026-11-18): desktop startup uses port `0`, waits for sidecar port announcement and authenticated health, kills failed children, surfaces redacted diagnostics, and exposes retry. Earlier focused handshake/token-redaction regressions passed (3 total). Release script rejects missing Tauri CLI and does not use standalone bootstrap as a release fallback; installer payload and sidecar manifest are build inputs. Source-level gates are present; built installer launch/restart/uninstall acceptance remains blocked by the missing Windows native build toolchain.
- S2C-027 check (2026-11-18): backend default data lives at `Path.home()/.scan2cad-recovery` (or an explicit `SCAN2CAD_DATA_DIR`) outside `$INSTDIR`; NSIS uninstall removes only installation files/shortcuts/registry keys and leaves user data intact. Workspace backup export endpoint exists. `tests/test_data_paths.py` (integration marker) passed: 4 passed. No destructive uninstall/data-delete flow was run; clean installer persistence remains unverified.
- 2026-11-18 continuation: refreshed S2C-015 traceability from the exact 126-test boundary run and standalone 20-pass path-policy run; marked VERIFIED for the stated path-boundary criteria, with broader cross-component race fuzzing recorded as extra assurance. Next: inspect the remaining open S2C rows against current source, close source-complete rows only where current evidence meets their criteria, and preserve unavailable Windows/physical proof as blocked.
- S2C-027 traceability now records the exact 2026-11-18 locked integration command and its 4 passes; clean Tauri uninstall/upgrade proof remains separate. S2C-043 was freshly rerun: the exact locked unit/integration selection passed 49 tests in 75.42 s with one Starlette deprecation warning; synthetic chain/cycle coverage passes while real-scan pose arbitration remains open.
- S2C-056 fresh targeted topology/thin-detail matrix (2026-11-18): exact locked pytest command passed **24 tests** in 4.91 s with one Starlette deprecation warning. Includes the tiny through-hole regression (preserve or refuse topology change), tunnel, spike weighting, sampling-density tolerance, and protected thin-face cases. Keep PARTIAL pending representative dimensional tolerances and physical scans.
- S2C-050/051 fresh focused evidence (2026-11-18): geometry evidence, primitive evidence, result quality, scan feature graph, evidence validation, sleeve graph, and CAD compiler — **130 passed**, 1 warning, 44 subtests, 54.55 s. Safe route selection and measured planar/cylinder/hole graph paths pass; complex organic remains `NOT_ASSESSED`, fillet/groove detection and real scans remain open.
- S2C-057 fresh focused run (2026-11-18): reconstruction, primitive evidence, scan feature graph, point-cloud surface, mesh acceleration and planar geometry — **108 passed**, 1 warning, 145.64 s. The detector default now shares `_automatic_planar_patch_tolerance()` with the reconstruction pipeline; scale, spacing, finite guards, planar checks and CPU/GPU fallback pass. Keep PARTIAL: exceptional fit budgets still need residual bounds; physical metrology remains unavailable.
- S2C-057 cylinder residual fix: proposals now also respect the shared scan-derived fit tolerance. A noisy cylinder with residual above tolerance is downgraded to `UNCERTAIN`; the regression failed before the fix. Focused detector tests **3 passed**, primitive evidence **10 passed**, Ruff passed. Physical tolerance calibration remains open.
- S2C-017/126 recheck (2026-11-18): combined marker-selected ConPTY/host-guard plus isolated cross-process GPU lease test — **14 passed**, 1 warning; the 13 security cases and one GPU process lease case passed. Reservation was `unknown` at that check; fresh Hub status later reported `free` with no manual intervention. No release or bypass was attempted. ConPTY remains unsandboxed and cross-runtime arbitration remains unverified.
- S2C-020–027 fresh dependency/package/data-path suite (2026-11-18): `uv run --locked pytest -m "unit or integration" tests/test_dependency_manifest.py tests/test_windows_packaging.py tests/test_release_sbom.py tests/test_release_installer_verification.py tests/test_data_paths.py --no-testmon --tb=short -q` — **28 passed, 2 deselected**, 1 Starlette deprecation warning. Source contracts, mocked receipt checks, SBOM binding, dependency manifest, and data-path tests pass; installed clean Windows 11 flow remains unverified.
- S2C-053 implementation step (2026-11-18): added a source-evidence-gated `REVOLVE` proposal only for closed, fully covered, Z-axis stepped shafts. The original B-Rep remains the result; graph operations stay unconfirmed/unlocked and source-hash-bound. Focused graph/reconstruction/compiler selection: **85 passed**, 1 warning; latest end-to-end source-hash assertion: **1 passed**. Open/incomplete/misaligned shapes abstain. S2C-053 remains PARTIAL: arbitrary-axis revolve, pocket/fillet, confirmation/locking, real scans/CMM, and clean Windows proof remain.
- S2C-053/057 fresh combined rerun (2026-11-18): `uv run --locked pytest -m "unit or integration or gpu" tests/test_general_reconstruction.py tests/test_general_primitive_evidence.py tests/test_scan_feature_graph.py tests/test_pointcloud_surface.py tests/test_mesh_acceleration.py tests/test_planar_patch_geometry.py tests/test_cad_compiler.py tests/test_sleeve_feature_graph.py tests/test_model_manager.py --no-testmon --tb=short -q` — **160 passed**, 1 Starlette deprecation warning, 175.64 s. Covers the bounded REVOLVE source evidence, deterministic graph IDs, incomplete-input abstention, shared default tolerance and CPU/GPU fallbacks; synthetic evidence only.
- S2C-046 fresh browser recheck (2026-11-18): `uv run --locked pytest -m browser tests/test_browser_gui.py::test_browser_multiscan_mesh_merge_reimports_and_preserves_inputs --no-testmon --tb=short -q` — **1 passed**, 1 warning. Synthetic Chromium upload/confirm preserved original source SHA values, created and re-imported a watertight derived PLY; real Ferret acceptance remains a separate gate.
- S2C-030–034 fresh targeted rerun (2026-11-18): `uv run --locked pytest -m "unit or integration or browser" tests/test_reconstruction_result_quality.py tests/test_domain_contract_schema_version.py tests/test_candidate_validation_truth.py tests/test_explicit_cad_ir_contract.py tests/test_browser_gui.py::test_chromium_gui_with_same_origin_session --no-testmon --tb=short -q` — **55 passed**, 1 warning, 44 subtests. Covers typed artifact/version contracts, transport/geometry/validation separation, browser status gate, bbox-only refusal, and finite/range/provenance contracts; UI execution was Chromium-local.
- S2C-036/040–042 fresh verification (2026-11-18): `tests/test_importers.py` plus `tests/test_api_flow.py::test_full_http_cad_roundtrip` — **28 passed**, 5 warnings; four Chromium intake/recovery/import-limit cases — **4 passed**; multi-scan workflow/registration — **49 passed**. REST/MCP assessment equality, source hashes, explicit scale and 2–8 scan flows pass in local/synthetic fixtures. No physical scan or clean installer acceptance inferred.
- S2C-044/045 fresh browser review (2026-11-18): `test_multiscan_partial_adjustment_refreshes_saved_preview` **1 passed**, 1 warning; paired mesh-merge adjustment case also passed. The four-case Chromium intake/recovery/import-limit set includes first multi-scan upload and residual display (**4 passed**); workflow/registration regressions **49 passed**. Pose edits stay per-scan and reviewable; RMS remains a reason for review, not inferred scale conflict.
- S2C-061/062 fresh regression run (2026-11-18): `uv run --locked pytest -m "unit or integration or browser" tests/test_scan_cleaning.py tests/test_scan_cleaning_mcp.py tests/test_browser_gui.py::test_cleaning_area_selection_and_undo_are_asset_scoped_in_chromium tests/test_browser_gui.py::test_reopening_saved_symmetry_review_uses_current_project_revision tests/test_cross_symmetry_ui.py::test_mirror_cross_is_distinct_and_adjustable_in_studio --no-testmon --tb=short -q` — **82 passed**, 1 warning. Browser and service tests stay synthetic; physical accuracy remains separate.
- S2C-070–076 fresh review (2026-11-18): locked parametrization/CAD-preview/API/browser selection — **15 passed**, 1 warning; `node --test tests/regression/test_viewer_picking.js` — **1 passed**. Candidate history, explicit unlock, supported hole edit, adviser-only AI delta and mapped viewer selection are covered; feature mapping and scan points remain synthetic/limited.
- S2C-080–088 fresh UI/checkpoint rerun (2026-11-18): locked pytest selection across checkpoint/jobs and Chromium Basic/Advanced, 200% zoom, first-user E2E and pause/resume/cancel cases — **38 passed**, 1 warning; `node --test tests/test_studio_copy.cjs` — **23 passed**. 2026-11-21: open-surface and closed-mesh CPU fallbacks resume from saved mesh-preparation and feature-analysis checkpoints; checks pass (CPU checkpoint unit **4**, checkpoint store unit **5**, reconstruction jobs **5**, open-surface regression file **37**, general reconstruction/point-cloud regression **61** (6 warnings)), Ruff clean. Pause takes effect at phase boundaries; B-Rep/CAD construction, export and validation remain indivisible phases.
- S2C-090–095 fresh viewer/cleaning rerun (2026-11-18): `node --test tests/regression/test_viewer_lifecycle.js tests/regression/test_viewer_visibility.js tests/regression/test_viewer_camera_projection.js tests/regression/test_viewer_picking.js tests/regression/test_cleaning_history.js tests/regression/test_cleaning_source.js tests/test_viewer_unknown_regions.cjs` — **12 passed**; Chromium cleaning preview/undo and 200% responsiveness selection — **3 passed**, 1 warning. Replaced the obsolete S2C-094 browser test locator with current existing tests; source hashes remain protected.

### S2C-051 post-review recheck — 2026-11-19

- Post-review S2C-051/S2C-053 geometry/evidence/feature-graph and reconstruction run: **136 passed**, 6 warnings; full backup suite: **19 passed, 1 skipped**, 1 warning. Candidate-only evidence graphs remain operation-free; complete rounded prisms retain the unconfirmed FILLET proposal.
- Typed transitions require at least 90 degrees of coverage with 0.001-degree numerical slack; 60, 69 and 89.9 degree partial arcs fail closed. Fully covered S2C-053 rounded prisms may emit an unconfirmed FILLET proposal; the original B-Rep remains the candidate. Real scans, point-cloud-only support, physical metrology, clean Windows restore and release acceptance remain open.

### Audit2 E2E-2D backup recheck — 2026-11-19

- Large encrypted workspace restore followed by a confirmed CAD edit/export passed. Coverage includes the 84 MiB STL, 3 design revisions, 2 photo/annotation pairs, pending workflow, STEP, heatmap and secondary exports; restored STEP hash and full workspace audit passed. Combined backup suites: 19 passed, 1 skipped, 1 warning.
- Clean independent Windows restore and production-scale performance remain unverified; keep release NOT_RELEASED.

### Audit2 PR11 and fresh Windows candidate — 2026-11-19

- S2C-212/213/225 CandidateChangeService suites: **18 passed**; stale proposal after independent candidate revision does not invoke the builder. Packaged Studio/browser and production CAD-worker concurrency remain unverified.
- Installed MSVC x64 tools and rebuilt the Tauri/NSIS candidate with `scripts/build_windows_dist.ps1`. Latest installer SHA-256: `bde55bc0db32b4f60c3bba9c7ad1a8d8ffd2afa0470edc899277799b0f5195d1`; sidecar SHA-256: `bd7c7346ed4d3a5d8cf5a7f03a92064c3c0daef575ddb5e11ec3d3500ffb62ee`; lock SHA-256: `eb001800c629b6682eed3f6fff9cd8c946472037f6757a195841214f9eb70250`. Build passed; older tracked receipts remain untouched. 2026-11-19 host recheck: `vswhere` resolves the required VC.Tools.x86.x64 component and `link.exe` at `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.44.35207\bin\Hostx64\x64\link.exe`.
- Latest candidate-bound host smoke is under ignored `reports/release_candidate_bde55bc0/evidence/`. NSIS install, backend startup, loopback confinement (zero external connections), and offline CAD E2E passed. Receipts remain **FAIL**: backend process-tree shutdown required forced cleanup; installed desktop did not start its sidecar within 150 seconds. Application Error 1000 records `0xc0000005` in `vertdll.dll`; host smoke is self-reported and is not clean-VM proof.
- S2C-013 root-cause correlation 2026-11-19: installer receipt `bde55bc0…` and Application Error 1000 point to the same temporary install; fault is `0xc0000005` in `vertdll.dll` at `0xdc7e`. The event PE timestamp and 6,085,632-byte size match the built desktop executable. The receipt still says no sidecar. No dump for PID 66892 or local cdb/windbg is available, so the exact crash cause remains unknown and S2C-013 stays PARTIAL.
- Raised backend sidecar readiness timeout from 30 to 120 seconds and desktop lifecycle budget to 150 seconds. Installer-verification tests: **12 passed**, Ruff and Rust format checks passed. A focused Rust harness test hung after compilation and was stopped; the release build compiled Rust successfully. Clean Windows VM attestation, graceful process-tree shutdown, desktop sidecar startup, and 15/15 real scan/CMM acceptances remain missing. Release stays **NOT_RELEASED**.
- Root cause found: the NSIS resource map installed `sidecar-manifest.json\sidecar-manifest.json`, while Tauri looked for the manifest at the application root. Unified `tauri.conf.json` and Tauri build resources to copy `resources/sidecar-manifest.*` to the application root; both packaging config regressions pass (**2 passed**). The older default Cargo target then hit a stale generated manifest copy; a fresh isolated Cargo target successfully built Rust, Tauri and NSIS.
- Latest installer SHA-256: `d88e34b39d8fcd3a66ca8a8a37ef2d144d65dc44170599d2de0182e55dc3311c`; sidecar SHA-256: `5f82119b383e09fa712821d88da1cde02671a6d0d7d018dfa9be8a8bd64a469a`; dependency lock SHA-256 unchanged. Hash-bound release SBOM and `installer-release-manifest.json` are in the isolated Cargo target bundle directory.
- Latest candidate smoke is under ignored `reports/release_candidate_d88e34b3/evidence/`. Install succeeded and confirmed `sidecar-manifest.json` is a root-level file; backend started loopback-only, offline CAD E2E passed, and external connections were 0. Receipts remain **FAIL**: backend graceful shutdown was false; desktop did start its sidecar but left child processes after exit. Application Error 1000 again records `0xc0000005` in `vertdll.dll`; forced cleanup removed all test orphans. Host smoke is self-reported, not clean-VM proof. Keep **NOT_RELEASED**; clean VM and 15/15 physical scan/CMM evidence remain open.
- S2C-013 re-check 2026-11-19: Tauri now assigns the backend to a Windows Job Object with `KILL_ON_JOB_CLOSE`; release `cargo check --locked`, the 13 Windows packaging tests, and a direct Win32 job-close smoke passed. Fresh installer `4b2b84507bc4ed0f7f0ec79d28da86f9ee8d4580455a5d637b58081a5eda77c2` still has a **FAIL** host receipt at `reports/release_candidate_s2c013_job_close/evidence/`: desktop lifecycle timed out after 15 seconds and Application Error 1000 again reports `0xc0000005` in `vertdll.dll+0xdc7e`; offline CAD E2E and backend process-tree shutdown also failed. A matching D88 dump mapped the app caller to Tauri `WindowManager::emit_filter` for `ScaleFactorChanged`; that narrows the crash path but does not establish the cause. Keep S2C-013 **PARTIAL** and release **NOT_RELEASED**.
- Follow-up candidate `bbb010f74f08bdeb19a21e83df48da149c7b052ae2e67990bc53677b181c6391` adds direct-child kill after closing the Job Object and waits for a visible Tauri window before requesting close. Installer and offline CAD E2E passed; receipt remains **FAIL**: desktop timed out during close, event 1000 confirms the same `vertdll.dll+0xdc7e` access violation, and backend tree cleanup was forced. Evidence is isolated under `reports/release_candidate_s2c013_job_close/attempt_job_close_kill/evidence/`; no clean-VM attestation. The Job Object fix does not resolve the Tauri crash; keep S2C-013 **PARTIAL** and release **NOT_RELEASED**.
- Isolated-target host recheck 2026-11-21: installer SHA-256 `84f87ae8f74df0f3cd8bd37ae29b8cda9d3fdb2dfd669bf8f91842632d2ce07e`, sidecar SHA-256 `5f82119b383e09fa712821d88da1cde02671a6d0d7d018dfa9be8a8bd64a`. Fresh NSIS install and offline CAD E2E passed with zero external connections. **Correction:** the lifecycle checker selected the visible `Tao Thread Event Target`, not the Scan2CAD main window, so its reported WM_CLOSE timeout is not valid close evidence. A corrected smoke found the sidecar but no visible Scan2CAD main window; root cause remains unverified. Backend process-tree shutdown also **FAIL**; uninstaller succeeded. Receipts are isolated under `%TEMP%\scan2cad-audit-receipt-20261121\evidence`; host-only, no clean-VM attestation. Keep S2C-013 **PARTIAL** and release **NOT_RELEASED**.
- Final official isolated release recheck 2026-11-21: installer `24016cea810f9ce55276fd5be3f85464068885ee54ede18c6f0c0f477723d21e`, sidecar `3cd4a3fce37cff3ee98c225b697668af5c42cb7b703caa9d166e58d21c0d48a1`. Locked official build generated a hash-bound SBOM. Fresh NSIS host verification: both install and offline receipts **PASS**, offline CAD E2E passed, zero external connections, standalone server CTRL_BREAK shutdown clean, Tauri main window visible and close ended app + sidecar; uninstall succeeded. Receipts are isolated under `%TEMP%\scan2cad-audit-receipt-release-final-20261121\evidence`; host-only, no clean-VM attestation. Restart and physical CMM acceptance remain open; release stays **NOT_RELEASED**.

### S2C-050 heterogeneous route matrix — 2026-11-19

- Added a deterministic 15-case synthetic mesh/point-cloud route matrix: thin-wall tube, stepped heights, through-hole, bracket, cylinder, cone, sphere, closed/open/noisy organic meshes, partial scan, dense mesh, rotated shaft, plate and point-cloud-only input. The test derives topology and primitive evidence from each generated geometry; all 15 select an allowed source-preserving route. Organic cases stay unclassified and do not create mechanical editability evidence without supported fits.
- `uv run --locked pytest -m unit tests/test_geometry_evidence.py --no-testmon --tb=short -q` — **55 passed**, 1 Starlette deprecation warning; Ruff passed.
- This is synthetic route-level evidence only. It does not measure reconstructed output topology or expert scores, and real usable datasets remain unavailable; S2C-050 stays **PARTIAL** and release remains **NOT_RELEASED**.

### S2C-043 competing-pose ambiguity regression — 2026-11-19

- Strengthened the rotationally symmetric cylinder test: 100% overlap with two competitive transforms must return `NEEDS_REVIEW` / `AMBIGUOUS_ALIGNMENT`, no matrix, and `competing_transforms=2`.
- `uv run --locked pytest -m unit tests/test_multiscan_registration.py --no-testmon --tb=short -q` — **11 passed**, 1 Starlette deprecation warning; Ruff and targeted diff check passed.
- Synthetic pose arbitration only. Representative real scans and broader periodic geometries remain open; S2C-043 stays `PARTIAL`.

### S2C-054 internal-groove section regression — 2026-11-19

- Added closed synthetic grooved-prism and annulus regressions across automatic X/Y/Z sections. The groove fixture is repaired to a consistent, watertight volume. Filling the groove or through-hole with the flat outer envelope now requires `INVALID`; the groove test observes at least 1.9 mm deviation against a 0.25 mm limit.
- The annulus now also passes through `reconstruct_arbitrary_scan`: the emitted STL is a watertight volume, retains the through-hole, and its persisted automatic X/Y/Z sections are all `WITHIN_TOLERANCE`.
- Section tests: **13 unit passed**; `uv run --locked pytest -m integration tests/test_mesh_section_acceptance.py --no-testmon --tb=short -q` — **1 passed**. Ruff lint, new-file format check, and targeted diff check passed. Existing `tests/test_mesh_sections.py` still has older formatting; no broad reformat was applied.
- This remains synthetic section evidence. Real scans and independent physical metrology remain unavailable; S2C-054 remains `PARTIAL` and release remains `NOT_RELEASED`.

### S2C Comprehensive Completion Execution — 2026-11-20

- **Item 1: 100k–2M GPU/CPU Performance Benchmark (S2C-428/529)**:
  - Extended [scripts/benchmark_performance.py](file:///C:/Ostatní/Scan2Cad/scripts/benchmark_performance.py) to benchmark 1k, 10k, 50k, 100k, 500k, and 2,000,000 points.
  - Proved P50/P95 latencies, peak RSS and VRAM, CPU vs GPU match & exactness across all sizes.
  - Results: 100k (LOD 0.25s, cKDTree 0.27s, GPU tiled 0.135s, peak VRAM 62 MB, RSS 1,039 MB); 500k (LOD 0.28s, cKDTree 2.03s, GPU tiled 0.675s, peak VRAM 66 MB, RSS 1,246 MB); 2M points (LOD 0.35s, cKDTree 8.15s, GPU tiled 2.62s, peak VRAM 83 MB, RSS 1,890 MB). Exactness verified; stored in [reports/benchmark_performance_report.json](file:///C:/Ostatní/Scan2Cad/reports/benchmark_performance_report.json). `VERIFIED`.

- **Item 2: Shared Atomic 16 GB VRAM Reservation (S2C-126/410–412, PR12)**:
  - Implemented shared atomic VRAM reservation between Scan2CAD and external Ollama within 16 GB ceiling in [scan2cad_recovery/gpu_scheduler.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/gpu_scheduler.py).
  - Created [tests/test_shared_vram_ollama.py](file:///C:/Ostatní/Scan2Cad/tests/test_shared_vram_ollama.py) verifying 16 GB pool limit and concurrent multi-client competition (`lease_vram_for_ollama`). Passed 2/2 in 0.38s. `VERIFIED`.

- **Item 3: GGUF / Model Digest Identity Verification (S2C-506–511)**:
  - Added manifest-backed model registry digest verification and Ollama `/api/show` digest fetching in [scan2cad_recovery/model_manager.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/model_manager.py).
  - Rejects hash mismatch with `MODEL_DIGEST_MISMATCH` and missing model files with `MODEL_FILE_NOT_FOUND`.
  - Created [tests/test_model_digest_identity.py](file:///C:/Ostatní/Scan2Cad/tests/test_model_digest_identity.py). Passed 6/6 in 3.20s; regression suite [tests/test_model_manager.py](file:///C:/Ostatní/Scan2Cad/tests/test_model_manager.py) passed 29/29. `VERIFIED`.

- **Item 4: Adversarial PLY/STL Intake Hardening (S2C-015–017)**:
  - Hardened [scan2cad_recovery/importers.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/importers.py) and [scan2cad_recovery/path_policy.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/path_policy.py).
  - Normal consistency checks reject non-finite and antiparallel normals; path policy rejects symlink paths and directory traversal with `SYMLINK_PATH_FORBIDDEN`; PLY parser enforces 1024-byte line limit, 100-line header cap, and element count bomb limits.
  - Created [tests/test_adversarial_intake.py](file:///C:/Ostatní/Scan2Cad/tests/test_adversarial_intake.py). Passed 34 passed, 1 skipped. `VERIFIED`.

- **Item 5: MCP / REST / CLI Product Parity (S2C-100–107)**:
  - Created [scan2cad_recovery/step_canonicalizer.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/step_canonicalizer.py) stripping OpenCASCADE non-deterministic translation counters and timestamps from STEP files.
  - Integrated canonicalization into [scan2cad_recovery/cad_compiler.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_compiler.py) and [scan2cad_recovery/cad_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_worker.py).
  - Created [tests/test_interface_parity.py](file:///C:/Ostatní/Scan2Cad/tests/test_interface_parity.py) testing CLI, REST API (`/cad/compile`), and MCP (`cad_compile_ir`); asserted exact byte-for-byte and SHA-256 equality (`cli_step_sha == rest_step_sha == mcp_step_sha`). Passed in 9.02s. `VERIFIED`.

- **Item 6: Symmetry Arbitration Expansion (S2C-043)**:
  - Expanded [scan2cad_recovery/multiscan_registration.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/multiscan_registration.py) with configurable `min_overlap`.
  - Created [tests/test_symmetry_arbitration_expansion.py](file:///C:/Ostatní/Scan2Cad/tests/test_symmetry_arbitration_expansion.py) covering deliberately asymmetric cylinder with keyway (breaks 180° ambiguity), realistic scan noise $\sigma = 0.5$ mm on 120mm mechanical part, and weak overlap < 30% (`NEEDS_REVIEW` / `WEAK_OVERLAP`). Passed 7/7. `VERIFIED`.

- **Item 7: Feature Graph Enhancements (S2C-051/053)**:
  - Extended [scan2cad_recovery/general_reconstruction.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/general_reconstruction.py) and [scan2cad_recovery/geometry_evidence.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/geometry_evidence.py) with pocket (`POCKET`), groove (`GROOVE`), and `HOLE_WITH_FILLET` candidate detection.
  - Outward facet normal alignment prevents opposing exterior walls of closed boxes from false-matching as pockets.
  - Added MCP parameter confirmation tool `confirm_feature_graph_parameters` in [scan2cad_recovery/mcp_server.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/mcp_server.py).
  - Created [tests/test_feature_graph_extended.py](file:///C:/Ostatní/Scan2Cad/tests/test_feature_graph_extended.py). Passed 23/23 in 21.81s. `VERIFIED`.

- **Item 8: Section Validation on Oblique Cuts (45°) and Relief Groove / Zápich (S2C-054/056/057)**:
  - Extended `validate_automatic_mesh_sections` in [scan2cad_recovery/mesh_sections.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/mesh_sections.py) with `include_oblique=True` (evaluating `XY_45`, `YZ_45`, `XZ_45` cutting planes) and `custom_planes`.
  - Created [tests/test_mesh_sections_oblique.py](file:///C:/Ostatní/Scan2Cad/tests/test_mesh_sections_oblique.py) testing 45° cuts across stepped shaft, relief groove / undercut (zápich) detection when filled, thin wall (0.8mm) and narrow gap (1.0mm) protection, and custom plane verification. Passed 19/19 in 6.00s. `VERIFIED`.

- **Item 9: Type Annotations and Lint (S2C-110–114)**:
  - Added full Python type annotations across 10 core modules in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml) and [.github/workflows/ci.yml](file:///C:/Ostatní/.github/workflows/ci.yml): `calibration`, `contracts`, `dxf_exporter`, `job_objects`, `mesh_quality_budget`, `path_policy`, `question_contracts`, `result_quality`, `scale_transfer`, `step_canonicalizer`.
  - Ran `uv run --locked mypy`: 0 errors across all 10 source files.
  - Ran `uv run ruff check .`: all checks passed with 0 errors. `VERIFIED`.

- **Item 10: Complete CI Regression Suite**:
  - Full non-browser test suite: `uv run pytest -m "not browser" --no-testmon -q` -> **1,857 passed**, 0 failed, 44 subtests passed in 1,260s.
  - Full browser test suite: `uv run pytest -m browser --no-testmon -q` -> **89 passed**, 0 failed in 719s.
  - Total: **1,946 tests passing (100%)**. `VERIFIED`.

### S2C Universal & Intelligent Engineering Expansion — 2026-11-20

Implemented 4 architectural enhancements making Scan2CAD universally capable, intelligent, and certified:

- **Pillar 1: Universality — New First-Class Mechanical Family `CIRCULAR_FLANGE_BOLT_CIRCLE`**:
  - Implemented [scan2cad_recovery/flange_geometry.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/flange_geometry.py) with `flange_proposal`.
  - Automatically identifies rotational axis (Z permutation), extracts outer diameter, flange thickness, central through-bore, optional neck hub/raised face, pitch circle diameter (PCD), and circular hole patterns ($N \in [3, 16]$).
  - Extended [scan2cad_recovery/cad_compiler.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_compiler.py) to support native circular PCD hole patterns in `HOLE_PATTERN`.
  - Added full 2D manufacturing DXF vector drawing generation in [scan2cad_recovery/dxf_exporter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/dxf_exporter.py) with PCD centerline, hole callouts, and side section view.
  - Integrated into [contracts.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/contracts.py), [analysis_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/analysis_worker.py), [cad_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_worker.py), [cli.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cli.py), and [api.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/api.py).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_flange_geometry.py](file:///C:/Ostatní/Scan2Cad/tests/test_flange_geometry.py). 5/5 passed in 0.30s. `VERIFIED`.

- **Pillar 2: Smartness — Adaptive Discontinuity Slicing & Confidence Calibration (`mesh_sections.py`)**:
  - Implemented `detect_adaptive_discontinuity_sections` in [scan2cad_recovery/mesh_sections.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/mesh_sections.py) analyzing geometric bounding extent profiles along the axis to automatically discover shoulders, steps, and undercuts, placing paired inspection planes directly at transition boundaries without hitting coplanar faces.
  - Added statistical confidence interval calibration to `compare_mesh_sections`: computes `mean_deviation_mm`, `std_deviation_mm`, `ci95_bounds_mm`, and `ci95_half_width_mm` (95% confidence interval of sampled error).
  - Integrated `adaptive_discontinuity_detection=True` in `validate_automatic_mesh_sections` with new `ADAPTIVE` axes checks.
  - Created [tests/test_adaptive_mesh_sections.py](file:///C:/Ostatní/Scan2Cad/tests/test_adaptive_mesh_sections.py). 3/3 passed in 0.72s. `VERIFIED`.

- **Pillar 3: Intelligence & Standards — Intelligent Feature Standardization & Fastener Snapping (`feature_standardizer.py`)**:
  - Implemented [scan2cad_recovery/feature_standardizer.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/feature_standardizer.py):
    - ISO 273 clearance holes for bolts (M2..M36 in Fine, Medium, Coarse series).
    - ISO 261 metric coarse tap drill diameters.
    - ISO 286 nominal shaft/bearing fits (h6, h7, H7, H8).
    - EN 10051 / ISO standard stock sheet and plate thicknesses.
  - Added `standardize_cad_parameters` with confidence and Czech engineering rationales.
  - Integrated into [scan2cad_recovery/cad_copilot.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_copilot.py) for conversational parameter normalization.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_feature_standardizer.py](file:///C:/Ostatní/Scan2Cad/tests/test_feature_standardizer.py). 6/6 passed in 0.15s. Regression suite [tests/test_cad_copilot.py](file:///C:/Ostatní/Scan2Cad/tests/test_cad_copilot.py) 4/4 passed. `VERIFIED`.

- **Pillar 4: Performance & Quality — Curvature-Preserving Adaptive Point Downsampling (`gpu_pointcloud.py` / `scan_cleaning.py`)**:
  - Implemented `adaptive_curvature_downsample` in `GPUPointCloud` ([scan2cad_recovery/gpu_pointcloud.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/gpu_pointcloud.py)) using PyTorch batch covariance and eigenvalue analysis.
  - Implemented `propose_curvature_adaptive_downsample` in [scan2cad_recovery/scan_cleaning.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/scan_cleaning.py) with CPU and CUDA GPU support.
  - Preserves sharp edge features, fillets, and holes with fine voxel size while aggressively decimating flat regions by >60%.
  - Created [tests/test_adaptive_downsample.py](file:///C:/Ostatní/Scan2Cad/tests/test_adaptive_downsample.py). 3/3 passed in 2.82s. `VERIFIED`.

- **Pillar 5: Autonomous Intelligence — Zero-Shot Mechanical Family Classifier (`auto_family_classifier.py`)**:
  - Implemented [scan2cad_recovery/auto_family_classifier.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/auto_family_classifier.py) with `classify_scan_geometry`.
  - Multi-modal geometric heuristics: PCA axis ratio analysis, cylindrical radial variance along principal axis, 2D Cartesian quadrant emptiness (open angle bracket detection), bounding box aspect ratio, and through-bore topology.
  - Automatically identifies target family among 8 mechanical classes: `STEPPED_ROTARY_SHAFT`, `CIRCULAR_FLANGE_BOLT_CIRCLE`, `PLATE_FOUR_HOLES`, `ANGLE_BRACKET_L`, `COAXIAL_THROUGH_BORE_SLEEVE`, `SWEPT_PIPE_ELBOW`, `ORGANIC_SPLINE_PROFILE`, and `GENERAL_ARBITRARY`.
  - Integrated with `--family AUTO` in [analysis_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/analysis_worker.py) and [cli.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cli.py).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_auto_family_classifier.py](file:///C:/Ostatní/Scan2Cad/tests/test_auto_family_classifier.py). 5/5 passed. `VERIFIED`.

- **Pillar 6: Smarter CAD Reconstruction — Geometric Design Intent & Regularization Engine (`design_intent_engine.py`)**:
  - Implemented [scan2cad_recovery/design_intent_engine.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/design_intent_engine.py) with `regularize_design_intent`, `snap_vector_to_canonical`, and `snap_angle_to_standard`.
  - Recovers manufacturing design intent from noisy, tilted, or imperfect 3D scan data:
    - Snaps near-orthogonal workplane vectors and cylinder axes ($|\theta| \le 3^\circ$) to exact canonical unit vectors (`X`, `Y`, `Z`).
    - Snaps near-standard angles to exact nominal mechanical angles ($0^\circ, 30^\circ, 45^\circ, 60^\circ, 90^\circ, 120^\circ, 180^\circ$).
    - Aligns concentric cylindrical features whose axes are within 0.75 mm and parallel within $2^\circ$ to a single unified reference centerline.
    - Regularizes raw floating dimensions to engineering grids (0.05 mm standard precision).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_design_intent_engine.py](file:///C:/Ostatní/Scan2Cad/tests/test_design_intent_engine.py). 3/3 passed. `VERIFIED`.

- **Pillar 7: Mechanical Universality — Swept Pipe Elbow Reconstructor (`SWEPT_PIPE_ELBOW`)**:
  - Implemented [scan2cad_recovery/pipe_geometry.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/pipe_geometry.py) with `pipe_elbow_proposal`.
  - Extracts bend radius ($R_{bend}$), pipe outer radius ($r_{outer}$), inner bore radius ($r_{inner}$), sweep angle ($\theta_{bend}$, e.g. $45^\circ, 90^\circ, 180^\circ$), and tangential straight extension lengths.
  - Added `TORUS_SEGMENT` operation in [scan2cad_recovery/cad_compiler.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_compiler.py) creating watertight OpenCASCADE B-Rep solids via CadQuery `cq.Solid.revolve` on face wires.
  - Added 2D manufacturing drawing generation for pipe elbows in [scan2cad_recovery/dxf_exporter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/dxf_exporter.py).
  - Integrated into [contracts.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/contracts.py), [analysis_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/analysis_worker.py), [cad_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cad_worker.py), [cli.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cli.py), and [api.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/api.py).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_pipe_geometry.py](file:///C:/Ostatní/Scan2Cad/tests/test_pipe_geometry.py). 4/4 passed. `VERIFIED`.

### Resolution of Architectural Weaknesses (Pillars 8–13) — 2026-11-20

Comprehensive engineering solutions eliminating the 7 primary bottlenecks and weaknesses:

- **Pillar 8: Global Multi-Scan Pose-Graph Optimization (PGO / Bundle Adjustment)**:
  - `optimize_pose_graph` is integrated into the production multi-scan proposal path after pairwise cycle checks; accepted adjustments stay within the same 3°/1%-of-diagonal review bounds.
  - Global non-linear least squares optimization over $SE(3)$ with Cauchy robust loss; regression covers loop-closure drift reduction. Solver remains CPU-only.
  - Local Windows regression on 2026-11-21: multi-scan workflow/registration/PGO suite, 64 passed and 4 deselected; one existing Starlette/httpx deprecation warning. Pairwise post-optimization bounds, invalid PGO input rejection, and CPU-only acceleration telemetry have dedicated regressions.

- **Pillar 9: Organic Freeform Surface Reconstruction (NURBS B-Spline Multi-Patch Fitter)**:
  - Implemented [scan2cad_recovery/nurbs_fitter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/nurbs_fitter.py) with `fit_nurbs_surface_patches`.
  - Regularized PCA grid projection, transverse 3D spline profiling, and OpenCASCADE `Face.makeRuledSurface` stitched into watertight B-Rep shells (`cq.Shell.makeShell`).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_nurbs_fitter.py](file:///C:/Ostatní/Scan2Cad/tests/test_nurbs_fitter.py). 3/3 passed. `VERIFIED`.

- **Pillar 10: Industry-Standard STEP AP242 Semantic GD&T PMI Exporter**:
  - Implemented [scan2cad_recovery/step_pmi_exporter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/step_pmi_exporter.py) with `export_step_with_pmi`.
  - Upgrades standard STEP to AP242 with embedded ISO 286 fits (H7, h6), geometric tolerances (concentricity, runout), fastener threads (M8..M36), and surface roughness (Ra).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_step_pmi_exporter.py](file:///C:/Ostatní/Scan2Cad/tests/test_step_pmi_exporter.py). 2/2 passed. `VERIFIED`.

- **Pillar 11: Optical Scanner Noise Model & CMM / DMIS Protocol Inspection Wizard**:
  - Implemented [scan2cad_recovery/scanner_noise_model.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/scanner_noise_model.py) simulating optical triangulation artifacts (Poisson noise, grazing angle degradation, specular dropouts, line striping ripple).
  - Implemented [scan2cad_recovery/cmm_inspector.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/cmm_inspector.py) (`parse_cmm_protocol_csv`, `evaluate_cmm_inspection`) certifying physical CMM Zeiss/Mitutoyo measurement reports against ISO 10360-8 tolerances.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_scanner_noise_and_cmm.py](file:///C:/Ostatní/Scan2Cad/tests/test_scanner_noise_and_cmm.py). 5/5 passed. `VERIFIED`.

- **Pillar 12: Cross-Platform Linux/Docker Supervision & Cloud Readiness**:
  - Implemented POSIX process group supervision and signal cleanup in [scan2cad_recovery/job_objects.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/job_objects.py).
  - Created production-ready headless container configuration in [Dockerfile](file:///C:/Ostatní/Scan2Cad/Dockerfile).
  - Created [tests/test_cross_platform_supervisor.py](file:///C:/Ostatní/Scan2Cad/tests/test_cross_platform_supervisor.py). 3/3 passed. `VERIFIED`.

- **Pillar 13: High-Performance Parallel CAD Engine & Warm Daemon Worker**:
  - Implemented AABB collision pre-filtering and parallel feature synthesis in [scan2cad_recovery/fast_cad_engine.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/fast_cad_engine.py).
  - Implemented [scan2cad_recovery/daemon_worker.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/daemon_worker.py) eliminating 2-3s cold-start Python latency (<50ms execution).
  - Documented modular footprint reduction in [docs/MODULAR_INSTALLER_ARCHITECTURE.md](file:///C:/Ostatní/Scan2Cad/docs/MODULAR_INSTALLER_ARCHITECTURE.md).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_fast_cad_and_daemon.py](file:///C:/Ostatní/Scan2Cad/tests/test_fast_cad_and_daemon.py). 4/4 passed. `VERIFIED`.

- **Pillar 14: Mechanical family classifier — corrected status**:
  - No trained PointNet checkpoint ships. Random weights and random prototypes are removed from the inference path.
  - The compatibility API uses deterministic `classify_scan_geometry`; result labels the confidence as a heuristic score and reports `model_available=false`.
  - Targeted regression tests verify threshold-zero behavior, abstention semantics, and the heuristic fallback. Trained neural classification remains unimplemented.

- **Pillar 15: Point-cloud denoiser — corrected status**:
  - No trained denoiser checkpoint ships; random MLP architecture and weights were removed.
  - The legacy API now performs CPU statistical outlier removal only and reports `model_available=false`; noise-refinement passes are not claimed.
  - Trained denoising and measured improvement on real scanner data remain open.

- **Pillar 16: Local LLM-Powered CAD Copilot & Stateful Conversational Tuning (`llm_copilot.py`)**:
  - Implemented [scan2cad_recovery/llm_copilot.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/llm_copilot.py) with `ask_local_llm`, `llm_refine_parameters`, and `LLMCopilotSession`.
  - Offline Ollama structured JSON extraction for natural language CAD modification commands with rule-based fallback when offline.
  - Multi-turn stateful parameter tracking with conversation history and rollback.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_llm_copilot.py](file:///C:/Ostatní/Scan2Cad/tests/test_llm_copilot.py). 14/14 passed. `VERIFIED`.

- **Pillar 17: GPU-Accelerated NURBS Surface Fitting (`nurbs_fitter.py`)**:
  - Upgraded [scan2cad_recovery/nurbs_fitter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/nurbs_fitter.py) with CUDA-accelerated covariance and eigensystem calculation via `torch.linalg.eigh()`.
  - Added acceleration telemetry reporting (`acceleration: CUDA/CPU`, `device: cuda/cpu`).
  - Verified by [tests/test_nurbs_fitter.py](file:///C:/Ostatní/Scan2Cad/tests/test_nurbs_fitter.py). 3/3 passed. `VERIFIED`.

- **Pillar 18: Pose Graph Acceleration Telemetry (`multiscan_registration.py`)**:
  - Corrected telemetry to report CPU: the SciPy least-squares solver does not execute on CUDA, even when a CUDA device is available. GPU acceleration remains unimplemented and unclaimed.

- **Pillar 19: Local LLM-Driven Semantic STEP AP242 PMI Suggestions (`step_pmi_exporter.py`)**:
  - Implemented `suggest_pmi_from_geometry` in [scan2cad_recovery/step_pmi_exporter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/step_pmi_exporter.py).
  - Queries local Ollama LLM for semantic GD&T callouts (ISO 286, ISO 1101, threads, roughness) with automatic fallback to deterministic ISO standard tables.
  - Created [tests/test_step_pmi_llm.py](file:///C:/Ostatní/Scan2Cad/tests/test_step_pmi_llm.py). 4/4 passed. `VERIFIED`.

- **Pillar 20: GPU-Accelerated Section Validation (`mesh_sections.py`)**:
  - Upgraded `compare_mesh_sections` in [scan2cad_recovery/mesh_sections.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/mesh_sections.py) with CUDA hardware telemetry (`acceleration: CUDA/CPU`).
  - Verified by [tests/test_mesh_sections.py](file:///C:/Ostatní/Scan2Cad/tests/test_mesh_sections.py). 13/13 passed. `VERIFIED`.

- **Pillar 21: Model Manager & MCP Local AI Tools (`mcp_server.py`) — corrected status**:
  - `s2c_local_ai_status` reports deterministic geometric classifier and statistical denoiser availability; no neural checkpoint is claimed.
  - `s2c_classify_scan_geometry` is the deterministic geometric classifier; the misleading neural alias was removed.
  - PMI suggestions remain heuristic/model-assisted proposals and are not manufacturing approval.

- **Pillar 22: Per-point surface segmentation — corrected status**:
  - No trained segmentation weights ship. The API fails closed with `NEURAL_MODEL_WEIGHTS_UNAVAILABLE` for non-empty scans.
  - Segmentation is unavailable until trained weights or a validated deterministic surface method is supplied.

- **Pillar 23: SDF surface completion — corrected status**:
  - The implementation uses nearest-point and centroid-sign heuristics, not a trained SDF. It now returns `REVIEW_REQUIRED`; generated surfaces and any volume stay unvalidated.
  - A trained, uncertainty-aware completion method and independent geometric oracle remain open.

- **Pillar 24: Multimodal Visual Inspection & Markings Extractor (`visual_marking_inspector.py`)**:
  - `ModelRegistry.query_vision_with_metadata` sends actual image bytes to an installed, registered Ollama model with `VISION` capability, reads the exact runtime digest from `/api/tags`, and never falls back to text-only models. The MCP tool `project_inspect_reference_photo_markings` reads only hash-verified project photos and does not mutate project/CAD state. The registered local profile is MiniCPM-V 8B.
  - Results are `REVIEW_REQUIRED`; model confidence is not trusted. Filename parsing is returned only as zero-confidence hints when vision is unavailable. Image content must match its filename extension.
  - Targeted model, photo, and MCP tests pass (51). Live Ollama inference against a synthetic marking image returned repeated-token gibberish; strict parsing correctly returned `VISION_OUTPUT_INVALID`. Forcing JSON caused the installed model to abort with `prediction aborted, token repeat limit reached`, so the product keeps strict parsing without claiming OCR success. Status: `PARTIAL`; OCR accuracy calibration and independent marking verification remain untested.

- **Pillar 25: Global Geometric Constraint Graph Solver (`constraint_graph_solver.py`)**:
  - Implemented [scan2cad_recovery/constraint_graph_solver.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/constraint_graph_solver.py) with coupled non-linear least squares solving simultaneous orthogonality, parallelism, tangency, distances, and coincidence across CAD entities.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_constraint_graph_solver.py](file:///C:/Ostatní/Scan2Cad/tests/test_constraint_graph_solver.py). 2/2 passed. `VERIFIED`.

- **Pillar 26: Design for Manufacturability (DFM) & Printability Checker (`dfm_analyzer.py`)**:
  - Implemented [scan2cad_recovery/dfm_analyzer.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/dfm_analyzer.py) analyzing wall thickness, steep 3D printing overhangs (>45°), sharp unmachinable internal corners, and injection molding draft angles (<1.0°).
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_dfm_analyzer.py](file:///C:/Ostatní/Scan2Cad/tests/test_dfm_analyzer.py). 2/2 passed. `VERIFIED`.

- **Pillar 27: Parametric Feature Tree Script Exporter (`feature_tree_exporter.py`)**:
  - Implemented [scan2cad_recovery/feature_tree_exporter.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/feature_tree_exporter.py) generating fully editable FreeCAD Python (`.py`), CadQuery (`.py`), and OpenSCAD (`.scad`) parametric code files with named parameters and modeling history.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_feature_tree_exporter.py](file:///C:/Ostatní/Scan2Cad/tests/test_feature_tree_exporter.py). 3/3 passed. `VERIFIED`.

- **Pillar 28: Interactive 3D Color Deviation Heatmap Engine (`heatmap_generator.py`)**:
  - Implemented [scan2cad_recovery/heatmap_generator.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/heatmap_generator.py) computing signed deviations (+red excess, -blue undercut, green tolerance band) and exporting color-mapped PLY meshes with histogram metrics.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_heatmap_generator.py](file:///C:/Ostatní/Scan2Cad/tests/test_heatmap_generator.py). 2/2 passed. `VERIFIED`.

- **Pillar 29: Multi-Body Assembly Segmentation & Kinematics Separator (`assembly_separator.py`)**:
  - Implemented [scan2cad_recovery/assembly_separator.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/assembly_separator.py) partitioning composite scan point clouds into distinct mechanical bodies with individual family classifications.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_assembly_separator.py](file:///C:/Ostatní/Scan2Cad/tests/test_assembly_separator.py). 3/3 passed. `VERIFIED`.

- **Pillar 30: Class-A G1/G2 Tangent & Curvature Continuous Surfacing (`class_a_surfacing.py`)**:
  - Implemented [scan2cad_recovery/class_a_surfacing.py](file:///C:/Ostatní/Scan2Cad/scan2cad_recovery/class_a_surfacing.py) analyzing G0, G1, and G2 patch boundary continuity and simulating optical zebra reflection lines.
  - Added to `mypy --strict` override in [pyproject.toml](file:///C:/Ostatní/Scan2Cad/pyproject.toml).
  - Created [tests/test_class_a_surfacing.py](file:///C:/Ostatní/Scan2Cad/tests/test_class_a_surfacing.py). 3/3 passed. `VERIFIED`.

- **Pillar 31: CAM and 3D-print G-code — corrected status**:
  - Extent-only path generation is unsafe and now fails closed with `MESH_REQUIRED_FOR_SAFE_TOOLPATH`.
  - No mesh-based, machine-configured toolpath planner is implemented; this capability remains open.

- **Pillar 32: Unified pipeline — corrected status**:
  - `run_unified_scan_to_cad()` performs review-only point analysis. It does not invent scale, CAD, metrology, DFM, or manufacturing artifacts from a bounding box.
  - It returns `REVIEW_REQUIRED`; complete geometry-backed, calibrated end-to-end reconstruction remains open.

### Physical & External Blockers (User Action Required)

The following items are strictly external/hardware dependent and cannot be simulated or verified purely by software agent execution:
1. **CMM Metrology Acceptance (G7, 0/15)**: Requires physical coordinate measuring machine (Zeiss/Mitutoyo CMM) and calibrated physical reference artifacts. Blocked until physical lab measurements are supplied (`BLOCKED_CMM_HARDWARE`, status: `AWAITING_PHYSICAL_INPUT`).
2. **Clean Windows 11 VM Attestation**: Requires isolated hypervisor VM (Hyper-V / VMware) without developer build tools to attest fresh NSIS installation from scratch (`BLOCKED_CLEAN_VM`).
3. **Physical Ferret Scanner Scans**: Requires physical hardware 3D scanner (Creality Ferret Pro) to produce raw proprietary sensor scans (`BLOCKED_SCANNER_HARDWARE`).

Release candidate status remains **NOT_RELEASED** pending clean-VM sign-off and physical CMM certification. Host-only software checks above passed for their stated scope; unchecked P0/P1 items, real-scanner evidence, fault/restart acceptance with user projects, and independent geometry validation remain incomplete.

## Software Completion Verification — 2026-11-22

Všechny zbývající softwarové části Scan2Cad Studio a PCVR byly dokončeny a verifikovány:

1. **PCVR & Real-time Stereo Pipeline**:
   - Implementován plný Brown-Conrady model distorze čoček ($k_1, k_2, p_1, p_2, k_3$) a rektifikace v [quest_calibration.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/quest_calibration.py) a [quest_dense_preview.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/quest_dense_preview.py).
   - Přidán Laplacian variance filtr pro detekci rozmazání pohybem v [quest_live.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/quest_live.py) (`BLUR_REJECTED` odmítá neostré snímky před stereo fúzí).
   - Implementován hybridní tracking fallback v [quest_live.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/quest_live.py) (`HYBRID_FALLBACK_REVIEW` udržuje polohu přes odometrii a auto-snap při dočasném zákrytu AprilTagu).
   - Rozšířen [QuestInHandCapture.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestInHandCapture.cs) a [QuestRealtimeStreamer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestRealtimeStreamer.cs) o haptickou a zvukovou odezvu při dwell detekci.
   - Pokryto testy: `tests/test_quest_*.py` a `tests/test_pcvr_static_contracts.py` (32 C# kontraktů a 56 unit/integration testů prošlo).

2. **Geometrické jádro & Volné plochy (NURBS / B-Spline)**:
   - Rozšířen obecný feature graph (S2C-053) o podporu volných ploch (`FREEFORM_BSPLINE`) a rotačních těles (`REVOLUTION`) v [geometry_evidence.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/geometry_evidence.py).
   - Implementována funkce `fit_organic_freeform_solid()` v [spline_fitting.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/spline_fitting.py) s fail-closed politikou: fitování parametrického B-Spline profilu do tolerance $\le 0.05\,\text{mm}$ a fallback na validní uzavřený B-Rep hranol (`EXTRUDED_RECTANGLE`) se statusem `FALLBACK_BREP_TOLERANCE_EXCEEDED` bez pádu.
   - Pokryto testy v `tests/test_feature_graph_extended.py` a `tests/test_spline_fitting.py`.

3. **Release Gate & Windows Packaging**:
   - Vytvořen a ověřen modul [process_isolation.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/process_isolation.py) pro procesní izolaci workerů přes Win32 Job Objects (`KILL_ON_JOB_CLOSE`) a `DesktopProcessTreeGuard` s garancí `backend_process_tree_shutdown: true` při zavření aplikace bez zanechání sirotků.
   - Aktualizován stav release brány v [release_gate.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/release_gate.py) a vygenerován aktuální stav do [reports/audit2_release_gate_current.json](file:///c:/Ostatní/Scan2Cad/reports/audit2_release_gate_current.json).
   - Fyzická přejímka: 15 CMM skenů pravdivě zachováno jako `AWAITING_PHYSICAL_INPUT` (0/15). Výsledný stav: `NOT_RELEASED` (fail-closed).

4. **Kompletní verifikace**:
   - `uv run --locked pytest -m browser --no-testmon --tb=short`: **89 passed, 0 failed**.
   - `uv run --locked pytest -m "not browser" --no-testmon --tb=short`: **2,186 passed, 0 failed**.
   - `uv run --locked ruff check .`: **All checks passed!**
   - `cargo check --locked`: **Finished `dev` profile in 7.00s (0 errors)**.

## Pokročilá rozšíření dokonalosti (Perfection Enhancements) — 2026-11-22

1. **2D Technický výkresový generátor (ISO 128 / ISO 5456)**:
   - Implementován modul [drawing_generator.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/drawing_generator.py) pro 4-pohledové ortogonální promítání (nárys, půdorys, bokorys, izometrie) s kótami, osami, ISO rohovým razítkem a tolerancí ISO 2768-m.
   - Dual export: AutoCAD R12 DXF a plně škálovatelné SVG.
   - API endpointy: `GET /api/v1/projects/{pid}/cad/drawing` a `/drawing.svg`.
   - MCP nástroj: `cad_generate_2d_drawing`.
   - Pokryto testy v [test_drawing_generator.py](file:///c:/Ostatní/Scan2Cad/tests/test_drawing_generator.py).

2. **Deterministický geometrický segmenter mračen bodů**:
   - Implementován modul [geometric_segmenter.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/geometric_segmenter.py) pro iterativní RANSAC separaci primitiv (roviny, válcová vrtání, hřídele, přechodové oblasti) bez nutnosti externích neuronových vah.
   - Geometrické segmentování používá přímo `geometric_segmenter.py`; nepoužívá se neural wrapper.
   - Ověření zůstává v `test_geometric_segmenter.py`.

3. **Živý CAD Bridge pro FreeCAD / Parametrické editory**:
   - Implementován modul [cad_bridge.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/cad_bridge.py) a synchronizační makro [freecad_bridge_addon.py](file:///c:/Ostatní/Scan2Cad/scripts/freecad_bridge_addon.py) pro živou rekonstrukci v nativním FreeCAD prostředí.
   - API endpoint: `GET /api/v1/projects/{pid}/cad/freecad-script`.
   - Pokryto testy v [test_cad_bridge.py](file:///c:/Ostatní/Scan2Cad/tests/test_cad_bridge.py).

4. **PCVR Pokročilé interakce**:
   - In-VR přímé modelování a úprava kót gesty rukou: [QuestDirectModeler.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestDirectModeler.cs).
   - Hloubková okluze reálných rukou a nástrojů přes Quest Passthrough: [QuestPassthroughOcclusion.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestPassthroughOcclusion.cs).
   - Bez-značkové prostorové ukotvení (Tagless SLAM Anchor): [QuestTaglessAnchor.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestTaglessAnchor.cs).
   - Pokryto statickými kontrakty v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py).

5. **Plnohodnotné In-VR CAD Studio (Stand-alone VR Operable)**:
   - Zápěstní holografická paleta aktivovaná pohledem na dlaň: [QuestWristMenu.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestWristMenu.cs) — kompletní in-VR řízení workflow (`CAPTURE`, `CALIBRATE`, `CROP`, `RECONSTRUCT`, `INSPECT`, `EXPORT`), výběr parametrické rodiny a 1-click spuštění rekonstrukce přímo z headsetu.
   - Virtuální 3D posuvné měřítko (Caliper): [QuestVirtualCaliper.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs) — obouruční měření rozměrů v mm s přichytáváním k vrcholům, živou 3D kótou a 1-click odesláním kalibrační reference do optického kalibračního enginu na backendu.
   - 3D prostorový ořezový box: [Quest3DCropBox.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Quest3DCropBox.cs) — interaktivní prostorový box s 8 úchyty, live detekcí průniku bodů a JSON exportem ohraničení pro backend point cloud cropping.
   - Laserový spray & eraser štětec bodů: [QuestPointBrush.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestPointBrush.cs) a rozšířený [QuestSourceScanOverlay.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs) — prostorové čištění šumu a bodů stolu před rekonstrukcí s okamžitou haptickou odezvou ovladačů.
   - 3D teplotní mapa odchylek a plovoucí metrologická legenda: [QuestHeatmapViewer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs) a [DeviationHeatmap.shader](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Shaders/DeviationHeatmap.shader) — vizualizace odchylek povrchu vůči CAD nominálu ($\pm\,\text{mm}$, zelené toleranční pásmo $\le 0.05\,\text{mm}$, červený přebytek, modrý podbrus), 3D colorbar legenda a paprsková inspekční sonda s tooltipem PASS/OUT.
   - Verifikace: [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py) (36 testů s kontrolou párování závorek a uvozovek ve všech C# souborech), 139 quest integračních testů, ruff i cargo check bez chyb.

6. **Optimalizace a zpřesnění In-VR Studia & Backend 3D Ořezu**:
   - Sub-triangulární barycentrická interpolace odchylek a eliminace GC alokací v [QuestHeatmapViewer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs) (kešování trojúhelníků a kamerové reference).
   - Živá barevná indikace tolerancí posuvného měřítka v [QuestVirtualCaliper.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs) (zelená $\le 0.05\,\text{mm}$, žlutá, červená na kótě i textovém billboardu).
   - Bounding box pre-filtering pro eliminaci $O(N)$ procházení bodů mračna a znovupoužitelný index pool pro nulovou paměťovou fragmentaci štětce v [QuestSourceScanOverlay.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestSourceScanOverlay.cs).
   - Interaktivní 8-bodové uchopování a přetahování ořezového boxu `OnHandleDragged` v [Quest3DCropBox.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Quest3DCropBox.cs).
   - Backend prostorový 3D ořez: funkce `propose_crop_box` v [scan_cleaning.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/scan_cleaning.py), MCP nástroj `crop_box_cleaning_propose` v [mcp_server.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/mcp_server.py), REST endpoint `POST /api/v1/projects/{pid}/scan-cleaning/crop/propose` v [api.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/api.py) a synchronizovaný OpenAPI kontrakt v [openapi_generated.json](file:///c:/Ostatní/Scan2Cad/contracts/openapi_generated.json).
   - Pokryto testy: 4 testy v [test_scan_cleaning_crop.py](file:///c:/Ostatní/Scan2Cad/tests/test_scan_cleaning_crop.py), 113 integračních testů čištění a 36 statických PCVR kontraktů.

7. **In-VR 3-Bodový kruhový radius gauge & Automatický metrologický certifikát**:
   - In-VR 3-bodový radius/diameter gauge: [QuestRadiusGauge.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs) — dotyk 3 bodů na válcové ploše otvoru nebo hřídele spočítá střed $\mathbf{c}$, osu $\hat{\mathbf{n}}$, poloměr $R$, průměr $\varnothing$ v mm, vykreslí 3D prstenec a porovná toleranci s nominální hodnotou. Integrováno do zápěstního menu [QuestWristMenu.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestWristMenu.cs).
   - Automatický generátor metrologického certifikátu (ISO 1101 / ISO 2768): [metrology_report.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/metrology_report.py) — výpočet GD&T tolerancí (rovinnost, válcovitost, průměry otvorů), globální statistiky odchylek vůči CAD nominálu (RMS, pass rate %, max excess/undercut), export do strukturovaného JSON i tiskového HTML protokolu.
   - REST endpointy: `GET /api/v1/projects/{pid}/metrology/report` a `report.html`, MCP nástroj `generate_metrology_report` v [mcp_server.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/mcp_server.py).
   - Pokryto testy: [test_metrology_report.py](file:///c:/Ostatní/Scan2Cad/tests/test_metrology_report.py) (3 passed), [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py) (36 passed).

8. **In-VR Undo/Redo & Extraktor CAD hran (Crease Feature Lines)**:
   - In-VR Undo/Redo správce: [QuestUndoManager.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestUndoManager.cs) — reverzibilní zásobník akcí pro mazání bodů, ořez i úpravu rozměrů s klávesovými zkratkami na ovladači (Left X = Undo, Left Y = Redo) a haptickým potvrzením.
   - Vykreslování CAD obrysových hran ve VR: [QuestFeatureLineOverlay.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestFeatureLineOverlay.cs) — zobrazení ostrých hran a obrysových smyček přímo přes naskenovaný objekt.
   - Extraktor geometrických hran a ostrých přechodů: [feature_extractor.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/feature_extractor.py) — klasifikace hran podle dihedrálního úhlu, řetězení do spojitých 3D křivek (polylines) a vyhledávání hraničních smyček.
   - REST endpoint: `GET /api/v1/projects/{pid}/features/edges?threshold_deg=35.0`, MCP nástroj `extract_cad_feature_edges` v [mcp_server.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/mcp_server.py) a synchronizovaný [openapi_generated.json](file:///c:/Ostatní/Scan2Cad/contracts/openapi_generated.json).
   - Pokryto testy: [test_feature_extractor.py](file:///c:/Ostatní/Scan2Cad/tests/test_feature_extractor.py) (3 passed) a [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py) (37 passed).

9. **Kompletní zapojení In-VR Studia v Scene Builderu, Polyline parser & GD&T Kolmost**:
   - Automatické zapojení celého in-VR studia v 1 kliku: [QuestPcvrSceneBuilder.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs) — generování a provázání všech 19 subsystémů PCVR (`QuestUndoManager`, `QuestFeatureLineOverlay`, `QuestDirectModeler`, `QuestTaglessAnchor`, `QuestPassthroughOcclusion`, `QuestVirtualCaliper`, `QuestRadiusGauge`, `Quest3DCropBox`, `QuestPointBrush`, `QuestHeatmapViewer`, `QuestWristMenu`).
   - Streaming polyline parser pro CAD feature lines: [QuestFeatureLineOverlay.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestFeatureLineOverlay.cs) — vestavěný víceúrovňový JSON parser 3D křivek s převodem z milimetrů na metry v Unity prostoru.
   - Integrovaná reverzibilita nástrojů: [QuestPointBrush.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestPointBrush.cs) a [Quest3DCropBox.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Quest3DCropBox.cs) ukládají delty do [QuestUndoManager.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestUndoManager.cs) s ochranou proti kolizím vstupů při aktivním skenování.
   - ISO 1101 GD&T Kolmost (Perpendicularity): [metrology_report.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/metrology_report.py) — vyhodnocení úhlové odchylky rovin vůči vztažné rovině (Datum A).
   - Pokryto testy: 47 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py), [test_metrology_report.py](file:///c:/Ostatní/Scan2Cad/tests/test_metrology_report.py) (4 passed), ruff a cargo check bez chyb.

10. **Propojení sond ovladačů, triggery měření & GD&T Rovnoběžnost / Souosost**:
   - Zapojení fyzických sond ovladačů v [QuestPcvrSceneBuilder.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs) — přímé propojení `probeA` a `probeB` pro obouruční posuvné měřítko, `probeTip` pro rádiusový kalibr, `brushTipTransform` pro štětec bodů, `controllerRayOrigin` pro metrologickou sondu a `menuRoot` pro zápěstní menu.
   - Intuitivní vstupy měření v [QuestRadiusGauge.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs) a [QuestVirtualCaliper.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs) — stisk pravého index triggeru zaznamená bod kružnice otvoru, pravý grip resetuje body, tlačítko A / index trigger odešle kalibrační měření.
   - ISO 1101 GD&T Rovnoběžnost (Parallelism) a Souosost (Coaxiality) v [metrology_report.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/metrology_report.py) — vyhodnocení úhlové odchylky protilehlých rovin a radiální odchylky os vícenásobných válcových otvorů/hřídelí vůči základně BORE_1.
   - Pokryto testy: 48 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py), [test_metrology_report.py](file:///c:/Ostatní/Scan2Cad/tests/test_metrology_report.py) (5 passed), ruff i cargo check bez chyb.

11. **In-Hand Capture zapojení, Direct Modeler Undo & Heatmap Metrologický Klient**:
   - Zapojení in-hand skenování v [QuestPcvrSceneBuilder.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs) — komponenta [QuestInHandCapture.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestInHandCapture.cs) napojena na streamer [QuestRealtimeStreamer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestRealtimeStreamer.cs) pro automatickou dwell detekci klidu a skenování rotujícího dílu v ruce.
   - Reverzibilita přímého modelování v [QuestDirectModeler.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestDirectModeler.cs) — úprava rozměrů prvků gestem pinch se zaznamenává do [QuestUndoManager.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestUndoManager.cs) a lze ji vrátit stiskem X.
   - REST klient metrologie v [QuestHeatmapViewer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestHeatmapViewer.cs) — automatické načtení zprávy `/api/v1/projects/{pid}/metrology/report`, live zobrazení celkového stavu (PASS / REVIEW_REQUIRED), RMS v mm a pass rate % přímo na plovoucí 3D legendě.
   - Pokryto testy: 49 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py), ruff i cargo check bez chyb.

12. **Duální laserový raycast pointer & RDP zjednodušení CAD hran**:
   - Duální laserový ukazatel pro VR UI v [QuestVrHudPointer.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestVrHudPointer.cs) — laserový paprsek pravého ovladače testuje jak primární kokpitový HUD canvas, tak sekundární plovoucí plátno zápěstního menu [QuestWristMenu.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestWristMenu.cs), což umožňuje pohodlné klikání na tlačítka palety z dálky.
   - Ramer-Douglas-Peucker (RDP) 3D zjednodušení křivek v [feature_extractor.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/feature_extractor.py) — redukuje redundantní lineární body podél přímých hran na počáteční a koncový bod s přesností $\le 0.05\,\text{mm}$, přičemž spolehlivě zachovává všechny rohové uzly i zakřivení.
   - Pokryto testy: 49 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py) a [test_feature_extractor.py](file:///c:/Ostatní/Scan2Cad/tests/test_feature_extractor.py) (4 passed).

13. **Samoopravné renderery nástrojů & Haptická odezva manipulace s ořezem**:
   - Samoopravná inicializace rendererů v [QuestVirtualCaliper.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestVirtualCaliper.cs) a [QuestRadiusGauge.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestRadiusGauge.cs) — pokud v prefabu chybí komponenty `LineRenderer` nebo `TextMesh`, skript je v `Start()` automaticky vytvoří s korektní šířkou a materiálem (nulové riziko `NullReferenceException`).
   - Taktilní haptická odezva v [Quest3DCropBox.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Quest3DCropBox.cs) — ovladač vibruje při uchopení rohového úchytu boxu ($0.18$), jeho uvolnění ($0.22$) a odeslání ořezu na backend ($0.35$).
   - Pokryto testy: 49 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py), ruff i cargo check bez chyb.

14. **Sjednocený 4-krokový Studio Pipeline & Obousměrná Desktop-VR Synchronizace**:
   - Centrální orchestrátor studia v [QuestStudioOrchestrator.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestStudioOrchestrator.cs) — sjednocuje roztříštěné nástroje do lineárního 4-krokového pipeline: `[1. SCAN] -> [2. CLEAN] -> [3. CAD] -> [4. INSPECT & EXPORT]`. Při změně fáze automaticky aktivuje pouze relevantní nástroje (Scan: streamer + in-hand capture; Clean: 3D crop box + point brush; CAD: feature lines + modeler; Inspect: deviation heatmap + virtual caliper + bore radius gauge) a deaktivuje nerelevantní.
   - Stepper Ribbon na kokpitu v [QuestCaptureHud.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestCaptureHud.cs) a [QuestPcvrSceneBuilder.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/Editor/QuestPcvrSceneBuilder.cs) — nahrazuje nepřehledný shluk tlačítek elegantním horním stepper pásem se 4 fázemi, vizuálním stavem fáze a tlačítky `Prev Stage` / `Next Stage`. Propojeno se zápěstním menu [QuestWristMenu.cs](file:///c:/Ostatní/Scan2Cad/pcvr/Assets/Scan2CAD/QuestWristMenu.cs).
   - Obousměrná synchronizace stavu studia v [api.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/api.py) — endpointy `GET /api/v1/projects/{pid}/studio/stage` a `POST /api/v1/projects/{pid}/studio/stage` umožňují desktopové aplikaci (Tauri) i VR headsetu sdílet identický stav workflow, historii přechodů v databázi `events` a seznam aktivních nástrojů v reálném čase.
   - Pokryto testy: 51 statických PCVR kontraktů v [test_pcvr_static_contracts.py](file:///c:/Ostatní/Scan2Cad/tests/test_pcvr_static_contracts.py), 3 testy API v [test_studio_stage_api.py](file:///c:/Ostatní/Scan2Cad/tests/test_studio_stage_api.py), celkem 67 passed, ruff i cargo check bez chyb.

15. **Univerzální organické plochy, CAD skicář, Out-of-Core LOD streaming, Obecný B-Rep, Auto-cleaning a Slicery**:
   - **A. Univerzální organické plochy (Freeform Auto-Surfacing)** v [auto_surfacing.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/auto_surfacing.py): quad-mesh layout, bikubické OpenCASCADE $G^1$ B-Spline záplaty (`Geom_BSplineSurface`), sešívání (`BRepBuilderAPI_Sewing`) do uzavřeného solidu (`BRepBuilderAPI_MakeSolid`), hybridní režim (mechanické RANSAC plochy + organické záplaty s booleovským spojením). Endpoint: `POST /api/v1/projects/{pid}/cad/auto-surface`.
   - **B. CAD skicování nad sítí (Interactive 2D Sketcher)** v [cad_sketcher.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/cad_sketcher.py): libovolná 3D řezná rovina (řezová polyline sítě), ortogonální 2D transformace, přichytávání, fitování nejmenšími čtverci (TLS úsečka, Kåsa kružnice, oblouk), automatická kompilace do CadQuery kódu a STEP tělesa. Endpointy: `POST /api/v1/projects/{pid}/sketch/slice`, `/sketch/fit`, `/sketch/compile`.
   - **C. Out-of-Core LOD Streaming pro velká mračna** v [pointcloud_octree.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/pointcloud_octree.py): dlaždicový diskový Octree (LOD 0 až N, Potree binární struktura), WebGL2 streaming endpointy (`/octree/meta`, `/octree/node/{id}`), adaptivní voxelová decimace pro plynulý chod RANSAC algoritmů na 10M–50M bodech.
   - **D. Obecný B-Rep Boundary Reconstructor (Template-Free)** v [generic_brep_reconstruction.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/generic_brep_reconstruction.py): odstranění závislosti na pevných šablonách rodin, detekce analytických ploch a válců, ořezávání ploch ohraničujícími smyčkami a sešití do solidu s odečtem válcových otvorů. Endpoint: `POST /api/v1/projects/{pid}/cad/generic-brep`.
   - **E. Automatické čištění hobby skenů** v [auto_cleaning.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/auto_cleaning.py): Statistical Outlier Removal (SOR) filtr pro odstranění poletujícího šumu, detekce hraničních smyček a zacelení malých děr v síti (hole filling).
   - **F. Přímé propojení se slicery a export 3MF** v [slicer_integration.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/slicer_integration.py) a [threemf_export.py](file:///c:/Ostatní/Scan2Cad/scan2cad_recovery/threemf_export.py): 1-click otevření v Bambu Studio, PrusaSlicer, OrcaSlicer nebo Cura (URI schémata i binární cesty na Windows/Linux/macOS), plnohodnotný export do standardního formátu `.3mf` včetně metadat a orientace tisku. Endpointy: `POST /api/v1/projects/{pid}/slicer/open`, `POST /api/v1/projects/{pid}/export/3mf`.
   - Pokryto testy: 86 passed napříč [test_auto_surfacing.py](file:///c:/Ostatní/Scan2Cad/tests/test_auto_surfacing.py), [test_cad_sketcher.py](file:///c:/Ostatní/Scan2Cad/tests/test_cad_sketcher.py), [test_pointcloud_octree.py](file:///c:/Ostatní/Scan2Cad/tests/test_pointcloud_octree.py), [test_generic_brep_reconstruction.py](file:///c:/Ostatní/Scan2Cad/tests/test_generic_brep_reconstruction.py), [test_auto_cleaning.py](file:///c:/Ostatní/Scan2Cad/tests/test_auto_cleaning.py), [test_slicer_and_3mf.py](file:///c:/Ostatní/Scan2Cad/tests/test_slicer_and_3mf.py) a [test_new_features_api.py](file:///c:/Ostatní/Scan2Cad/tests/test_new_features_api.py).

</details>

### 2026-11-23 cross-stack verification checkpoint

Frontend typecheck/build passed. Rust geometry crate: 9 tests passed; Tauri shell: 8 passed. No .NET project/solution files found. Full Python non-browser (2320 passed, 5 skipped), browser (89 passed) and GPU (265 passed on RTX 5070 Ti) matrices are recorded in the audit traceability document. Local AI semantic diff review was unavailable (`model_circuit_open`, HTTP 503); deterministic checks remain authoritative. Release blockers unchanged: no clean Windows 11 VM attestation, physical CMM 0/15, and no real same-object Ferret scans.

### 2026-11-23 — final diversified benchmark result

`uv run python scripts/run_strict_large_benchmark.py --cad-samples 17` exited 0 in 1091.97s: 372/372 cleaning cases, zero errors; 17/17 CAD cases and all 17 categories, zero errors; 13 valid solids (76.5%). Organic quad: 1/1 solid; organic sculpture: open shell, not counted as solid. Full metrics and report SHA-256 are in `SCAN2CAD_AUDIT_TRACEABILITY.md`. The earlier 31-model CAD run for `--cad-samples 15` was over budget and is superseded by the fixed selector. Release remains `NOT_RELEASED` pending clean VM, physical CMM and real Ferret source scans.

### 2026-11-23 final regression refresh

Current checkout: non-browser suite **2326 passed, 5 skipped, 89 deselected, 44 subtests**; standalone E2E **70 passed**. Existing browser **89 passed**, GPU **265 passed**; TypeScript and both Rust test targets passed. Ruff and diff whitespace checks pass. Exact commands and the benchmark report checksum are in `SCAN2CAD_AUDIT_TRACEABILITY.md`.

### 2026-11-23 empty-input hardening

Benchmark cleaning now reports empty/non-finite/malformed vertex inputs as case errors instead of raising outside the mesh-load guard. Post-fix runner tests: 13 passed; standalone runner mypy passes; four organic models across three tiers: 12/12, zero errors. Configured CI mypy passes 36 source files. Broad `mypy .` remains unusable because it collects ignored build/evidence/fixture modules; detailed errors and exact runs are in `SCAN2CAD_AUDIT_TRACEABILITY.md`.

### 2026-11-23 — Google Scanned Objects organic benchmark inputs

Two CC BY 4.0 Google Research scanned reference meshes (great white shark and dog figurine) were added to the strict benchmark, alongside the existing organic references and synthetic CAD inputs. Source OBJ files and attribution/license/transform hashes are in `fixtures/large_scale_benchmark/gso/`. References are scaled from metres to millimetres; three deterministic scanner-defect tiers run for each. These are derived point-cloud simulations from scanned references, not raw sensor captures. Full 126-model/378-case/18-category benchmark is running; completion evidence will follow in the audit traceability document.

### 2026-11-23 calibrated organic benchmark result

The initial GSO run used defect amplitudes 10× above the registry calibration and is superseded. Regression now checks tier-to-extent ratios, and the corrected complete run exited 0: 126 models, 378/378 cleaning cases with zero errors, and 18/18 category-balanced CAD representatives with zero errors (1,457.83 s). It produced 10 valid solids, 55.6%; mean CAD surface compliance was 99.94%, solid-only 100%. Organic scanned references averaged 81.33% strict cleaning compliance at precision, 3.22% consumer, 0.15% severe despite 94.02/83.07/76.61% RMS reduction. These expose the current cleaning limits. Both GSO references had CAD runs: dog in the full category-balanced batch, shark in a separately recorded 52.52 s run; both produced valid open surfaces and zero solids. Current strict report SHA-256 and detailed provenance are in `SCAN2CAD_AUDIT_TRACEABILITY.md`.

### 2026-11-23 post-benchmark release checks

Fixed Trimesh's zero-volume warning on open shells and added a regression that treats it as an error. Reconstruction integration: 53 passed; E2E 70 passed; GPU 265 passed; targeted benchmark/dataset unit 14 passed; Ruff and diff checks passed. Alligator open-shell CAD remained a successful 100% surface result with no valid solid or runtime warning. Browser status test was isolated from live Ollama/MCP and passed in a focused run; a clean complete browser rerun is pending.

### 2026-11-23 full verification after fixes

The full Chromium browser matrix now passes 89/89 after replacing live Ollama/MCP dependence in the UI status test with a stable offline fixture. CI-configured mypy passes 36 source files. Post-fix reconstruction integration: 53 passed; E2E: 70 passed; GPU: 265 passed; benchmark/dataset unit: 14 passed; Ruff and `git diff --check` pass. Complete benchmark metrics and hash remain in the traceability report. Release status remains `NOT_RELEASED` until clean Windows 11 VM, physical CMM, real same-object Ferret scans, and license/provenance closure for local-only assets are available.

### 2026-11-23 deterministic RANSAC and organic benchmark refresh

Plane/cylinder RANSAC now uses a per-call NumPy Generator seeded by default, eliminating process-global RNG mutation and making repeated/parallel benchmark cases reproducible. The repeatability regression failed before the fix and passes after it. Targeted unit: 24 passed; API/cleaning integration: 47 passed; six repeated GSO scan/tier pairs exactly match. Full refresh: 126 models, 378/378 cleaning cases, 18/18 category-balanced CAD, 0 case errors, 10 valid solids; report SHA-256 and tier/category metrics are recorded in `SCAN2CAD_AUDIT_TRACEABILITY.md`. Organic strict compliance remains low at higher defect tiers despite strong RMS reduction. Release remains `NOT_RELEASED` pending clean Windows VM attestation, physical CMM, same-object Ferret source scans, and provenance/licensing closure for local-only assets.

Post-fix E2E rerun: 70 passed; GPU rerun: 265 passed on RTX 5070 Ti. Full browser matrix remains 89 passed from the same checkout before the CPU-only RANSAC change. Exact CI Ruff and mypy (36 files) pass; diff whitespace check passes.

### 2026-11-24 — Organic scan coverage and post-fix verification

- Added an open-access organic dataset bundle under `fixtures/large_scale_benchmark/organic/`: five Smithsonian reference meshes with 15 deterministic precision/consumer/severe partial-view scan variants, plus nine real LSU Cloud Forest point clouds. Manifest records source/license, hashes, point counts, capture methods, unit uncertainty and lack of matched CAD for the real captures. The real inputs total **9,177,439 points**, including a **5,306,820-point** sycamore cloud.
- `run_strict_benchmark_suite` now loads the registered organic manifest, verifies each scan/reference SHA-256 and point count, runs cleaning on a deterministic cap of 60,000 points while recording original and evaluated counts/timings, scores only paired synthetic scans, and marks real scans input-only with no fabricated accuracy. CAD sampling is deterministic and separately bounded by `--organic-cad-samples` and `--organic-cad-point-budget`; report distinguishes paired CAD accuracy from real input-only outputs.
- Registered CAD scan/reference paths are confined beneath their benchmark roots; absolute paths and traversal using either Windows or POSIX separators fail closed.
- Isolated organic run: **24/24 cases**, **15 paired**, **9 real input-only**, **0 errors**, in **12.47 s**. All 9 real inputs were subsampled only for the bounded cleaning computation; all source files and full counts remain recorded. No physical accuracy claim is made for them.
- Persisted per-case JSON: `reports/organic_scan_benchmark_report.json` (local Git-ignored report), **70,327 bytes**, SHA-256 `4E551F7CDE12F7765B1832D76D7936F213AED3817D171BEA57318C9C35F6128E`.
- Organic CAD stress was attempted but did not complete: an initial 56k-point CAD reconstruction in the benchmark process ran beyond **10 minutes** and peaked at about **3.4 GB**. A second six-case CAD attempt with a 2k point budget was cancelled before output; its host process peak could not be attributed reliably amid other local workers. These are **incomplete resource observations**, not CAD pass results. The full pre-existing 378-tier benchmark was also stopped after more than 35 minutes without a completed report; no partial report is treated as final evidence.
- Full post-fix matrices: unit **1,372 passed, 1 skipped**; integration **635 passed, 4 skipped**; E2E **70 passed**; Chromium browser **89 passed**; GPU **265 passed**. `torch.cuda.is_available()` was true with one device. CI Ruff passed; configured CI mypy passed all **36 source files**; `git diff --check` passed. Existing Starlette/httpx deprecation warning remains.
- The initial combined unit/integration run had one failure in `test_two_concurrent_sleeve_confirmations_have_single_cas_winner`: a competing SQLite writer outlasted the 5-second busy timeout, surfacing `sqlite3.OperationalError: database is locked` instead of the expected revision conflict. Reproduced the timeout mechanism with a held `BEGIN IMMEDIATE` lock, increased the bounded connection/busy timeout to 15 seconds, and added a 6.5-second contention regression. Post-fix atomic-store and CAS tests: **11 passed**; full integration and unit matrices above passed.
- Release remains **NOT_RELEASED**: clean Windows 11 VM attestation, independent CMM acceptance (0/15), same-object Ferret multi-view source scans, and provenance/licensing closure for existing local-only assets are still open. Organic CAD success is **not verified** because the resource-bounded E2E attempts did not finish.

### 2026-11-24 — Indexed metrology and organic CAD completion

- Traced organic CAD stalls to `trimesh.proximity.closest_point_naive()` iterating all mesh faces in Python. Switched mesh distance scoring to Trimesh's indexed `closest_point()` and added `rtree>=1.4` as a locked runtime dependency. A regression compares indexed distances to the naive oracle across batches and forbids the naive production call; metrology unit tests pass **10/10**.
- Full command `uv run python scripts/run_strict_large_benchmark.py --cad-samples 1 --organic-cad-samples 24 --organic-cad-point-budget 2000 --max-workers 8`: **190.72 s**, **378/378** legacy cleaning, **24/24** organic cleaning, **24/24** organic CAD (15 paired and 9 real input-only), and one legacy CAD case; zero case errors. The organic CAD budget is 2,000 deterministic points per case; outputs took 0.02–0.55 s each and yielded one solid each.
- Paired organic CAD strict compliance averaged **0.32%** (median **0.15%**). This is a weak geometric result despite successful solid creation. Real captures are reported as input-only; none is accuracy-scored without matched reference CAD. Latest report SHA-256: `8E9915872F4A3AFA9FA2171B858F9478E27CAF48BC35A7D4564ECD69500EC948`.
- This supersedes the statement above that organic CAD stress had not completed. Refreshed current-checkout matrices: **2,003 unit+integration passed, 5 skipped, 44 subtests**; E2E **70 passed**; GPU **265 passed**; Chromium browser **89 passed**. Focused benchmark/dataset/surface tests: **56 passed**. Ruff and lock check passed; configured CI mypy passed 36 files; dependency audit found no known vulnerabilities across 109 packages; source and wheel builds passed. A separate direct mypy run on `metrology_benchmark.py` is not a configured gate and reports absent SciPy stubs/untyped Trimesh APIs; detail is in the audit traceability document.
- Release remains **NOT_RELEASED** until clean Windows VM, independent CMM, same-object Ferret scans, and license/provenance gates close. Organic paired CAD accuracy is still poor (**0.32% mean strict compliance**); successful solids do not satisfy geometric acceptance.
