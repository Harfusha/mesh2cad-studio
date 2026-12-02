# Scan2CAD Studio — hlavní stav projektu

**Stav k 2. 12. 2026. Výchozí zdrojový commit dokumentační konsolidace: `d92272df0b9ce1107f2da7504892059edecb2dec`; checkout při konsolidaci: `09108b919987ed0fbc1f0fb88612bd5069c17dfc` (navazující dokumentační commit).** Tento dokument je jediný aktuální souhrn stavu plánů, specifikací, auditů a handoffů. Dílčí uživatelské návody, technické reference a původní testovací důkazy zůstávají na svých místech.

## Jak číst stav

- **Hotovo** — práce a uvedené cílené ověření jsou doložené v citovaném rozsahu.
- **Částečně hotovo** — implementace nebo dílčí ověření existuje, ale přijetí vyžaduje další uvedený důkaz.
- **Otevřeno** — požadovaná práce nebo ověření chybí.
- **Blokováno** — uzavření vyžaduje nedostupný host, hardware nebo nezávislé fyzické podklady.
- **Historické** — záznam platí pro svou uvedenou revizi; jeho checkbox ani výsledek se nepřenáší na dnešní checkout.

„Hotovo“ u implementace nikdy samo o sobě neznamená fyzickou přesnost, certifikaci nebo připravené vydání. Stav release zůstává **NOT_RELEASED**.

## Aktuální plán a přejímka

Poslední plánový přehled zaznamenaný v [aktuálním soupisu mezer](SCAN2CAD_REMAINING_GAPS_2026-12-02.md) uvádí 21 položek hotových, 2 probíhající, 2 blokované a 0 připravených/plánovaných. Přehled se vztahuje k plánu `plan_scan2cad-completion-2026-11` na `master` při výše uvedeném zdrojovém commitu. Následující commit `09108b9` zaznamenal dokumentaci. Navazující ověření oprav PR #5 je uvedeno níže.

| Stav | Oblast | Co je doloženo / co zbývá |
|---|---|---|
| **Částečně hotovo** | Audit požadavků S2C | Existují rozsáhlé implementační, testovací a trasovací záznamy. Sémantické uzavření všech požadavků s aktuálním důkazem stále probíhá. |
| **Částečně hotovo** | Multiscan recovery | Sampling má úzce vymezenou Rust/NumPy paritu a výkonové receipt-y na Bunny/Fandisk fixtures. Nezávislé kalibrované snímky 2–8 pohledů, registrace a celý tok nejsou uzavřené. |
| **Blokováno** | Modelový runtime / čistý host | Chybí nezávisle ověřený čistý Windows receipt; poslední kandidátní evidence hlásí orphan proces a chybu `0xc0000005` v `vertdll.dll`. Je nutné doložit start, zrušení a ukončení celého stromu procesů na čistém hostu. |
| **Blokováno** | Nezávislá fyzická metrologie | Stav je **0/15**. Chybí 15 autentických nezávislých CMM měření spojených s reálnými scany, kalibrací, měřítkem a proveniencí. Syntetická data ani neověřené CMM soubory tuto bránu nesplňují. |
| **Otevřeno** | Integrační přejímka | Není doložen jediný nezávislý receipt pro import → měřítko/kalibraci → registraci → rekonstrukci → review/validaci → STEP export → potvrzení kandidáta napříč cílovými rozhraními. |
| **Otevřeno** | GPU a celý výkonový tok | Jednotlivé CPU/Rust/CUDA měření je nutné držet v jejich skutečném rozsahu. Chybí nezávisle ověřený celý tok na RTX 5070 Ti s identitou vstupů, reálným dispatch, CPU fallbackem, časy etap a spotřebou paměti. |

Podrobné akceptační podmínky, blokátory, korekce benchmarkových tvrzení a seznam chybějících ověření zůstávají v [aktuálním soupisu mezer](SCAN2CAD_REMAINING_GAPS_2026-12-02.md). Ten je zdrojovým detailním auditem; tento dokument je jeho rozcestník a konsolidovaný stav.

## Hotové a částečně hotové cíle

### Cíle z plánu 27. listopadu

| Cíl | Stav | Důkaz a hranice |
|---|---|---|
| Diagnostika prázdného/černého passthrough | **Částečně hotovo** | Implementace a cílené statické/regresní testy jsou označené hotové. Skutečný Quest/headset běh není doložen. |
| Samostatný Windows/PCVR balík | **Částečně hotovo** | Plán uvádí úspěšný Unity standalone build, metadata, hashování a 172 souborů. Quest 3 a cílový runtime zůstávají neověřené. |
| ISO technický výkres PDF | **Hotovo v rozsahu plánu** | Vektorové PDF, pole razítka, kóty a řez mají cílené testy a vykreslený vzorek byl vizuálně zkontrolován. Fyzické rozměrové přijetí dílu je samostatná brána. |
| Volitelné CNC postprocesory | **Hotovo v rozsahu plánu** | GRBL, LinuxCNC, Heidenhain a Fanuc mají cílené testy validace a serializace. Tím není potvrzen bezpečný výstup na reálném stroji ani obecné DFM. |
| Intake reálných scanů s proveniencí/CMM | **Částečně hotovo** | Proveniencí podmíněný intake a integrita mají cílené testy; dodané CMM hodnoty/soubory nejsou autentizované a fyzické přijetí zůstává blokované. |
| Cílená validace pěti cílů | **Hotovo v zaznamenaném rozsahu** | Plán uvádí cílené pytest/Ruff/PowerShell ověření a zaznamenané blokátory Unity/headsetu a fyzických měření. Nešlo o úplnou regresi ani release acceptance. |

Zdroj: [specifikace cíle](superpowers/specs/scan2cad-goal-objective-2026-11-27-design.md) a [implementační plán](superpowers/plans/2026-11-27-scan2cad-goal-objective.md).

### Výkon, guided Studio a PCVR

| Oblast | Stav | Co skutečně platí |
|---|---|---|
| Rust/CUDA hotpaths | **Částečně hotovo** | Doložené úzké zisky a shoda existují, včetně Rust voxel samplingu na dvou check-in fixtures (**7,43×** medián, přesná shoda bodů/metadat; cílené 2 testy) a EvidenceMap/Welford na Bunny (**1,65×**, omezená fixture). To není fyzická přesnost, celý multiscan ani GPU přínos. |
| KNN/ICP parity | **Otevřeno pro Rust dispatch** | Neshodné tie-break indexy Rust/SciPy byly reprodukovány; produkční Rust ICP dispatch je vypnutý. Tie-check varianta byla pomalejší (**0,54–0,62×**), proto nebyla přijata. |
| Runtime optimalizace | **Částečně hotovo** | Profilování a řada bezpečných měřených dílčích změn jsou zaznamenány; inventura není dynamickým profilem všech cest. Zbývají další kandidáti, ověření release DLL a hardwarové/integrační acceptance. |
| Guided Studio EN/CS | **Částečně hotovo** | Plán uvádí dokončený browserový tok a 15 snímků; 37 publikovaných souborů odpovídalo kontrolovanému zdroji. Nativní Windows/script execution, Unity/Quest a zabalený desktop nejsou tímto důkazem uzavřené. |
| PCVR HUD Polish | **Otevřeno** | Plán z 28. listopadu má všechny pracovní kroky dosud nezaškrtnuté; žádné Unity Editor, Meta XR Simulator ani headset přijetí zde není doloženo. |

Podklady: [plán Rust/CUDA hotpaths](superpowers/plans/2026-11-29-rust-cuda-hotpaths.md), [plán úplné runtime optimalizace](superpowers/plans/2026-11-29-exhaustive-runtime-optimization.md), [plán GPU auditu](superpowers/plans/2026-11-29-hotpath-gpu-audit.md), [guided Studio](superpowers/plans/2026-11-29-guided-studio-en-cs.md) a [PCVR HUD](superpowers/plans/2026-11-28-pcvr-hud-polish.md).

## Stav ostatních plánů, specifikací a handoffů

| Zdroj | Konsolidovaný stav | Použití |
|---|---|---|
| `SCAN2CAD_COMPLETION_PLAN.md` | **Historické, částečně hotovo** | Kumulativní backlog s posledními datovanými follow-upy do 23. 11.; staré checkboxy nepřebírají dnešní stav. |
| `FINAL_COMPLETION_PLAN.md` | **Historické** | Starší souhrn a release/Agent OS stav. Nahrazen pro aktuální priority tabulkou výše a detailním auditem z 2. 12. |
| `AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md` a `.json` | **Historické, částečně hotovo** | Registr nálezů a navazujících experimentů. Zachovat jako evidenci; release gates zůstávají otevřené. |
| `SCAN2CAD_AUDIT_TRACEABILITY.md`, `REQUIREMENTS_TRACEABILITY.md`, `SCAN2CAD_COVERAGE_MATRIX_2026-11-24.md` | **Částečně hotovo / historické** | Trasování a matice pokrytí obsahují hotové i otevřené řádky z dřívější revize. Vyžadují řádkové ověření proti aktuálnímu zdroji, ne přenos souhrnného PASS. |
| `SCAN2CAD_AUDIT_2026-11-24.md`, `SCAN2CAD_FULL_AUDIT_2026-11-24.md`, `SCAN2CAD_SCOPE_AUDIT_2026-11-24.md`, `SCAN2CAD_AUDIT_BASELINE_2026-11-16.md`, `SCAN2CAD_CLEANUP_DESIGN_2026-11-24.md` | **Historické; opravy částečně hotové** | Audity a návrh úklidu popisují konkrétní snapshoty. Novější opravy existují, ale instalační, fyzická a release přejímka není uzavřená. |
| `AUDIT5_AGENT_REMAINING.md`, `AUDIT8_AGENT_REMAINING.md` až `AUDIT17_AGENT_REMAINING.md` | **Historické handoffy; implementace částečná** | Každý handoff zachovává vlastní scope, revizi a blokátory. Není samostatným aktuálním backlogem; jeho otevřené požadavky se musí převést přes aktuální trasování. |
| `superpowers/plans/2026-11-24-scan2cad-{api,mcp,ui,reconstruction,packaging}.md` | **Historické; částečně hotovo** | Implementační plány mají smíšené checkboxy a starší rozsah. Nepovažovat za úplné jen proto, že následná práce existuje; nové acceptance patří do aktuálního plánu. |
| `superpowers/plans/2026-11-21-visual-marking-vision.md`, `2026-11-21-in-hand-scanning.md`, `2026-11-18-s2c-051-fillet-groove-evidence.md`, `2026-11-08-scan2cad-product-improvement.md` | **Historické; stav jednotlivých požadavků podle aktuální traceability** | Zachovat původní návrhy a důkazy. Žádné datum ani plan checkbox samo o sobě neuzavírá současný požadavek. |
| `superpowers/specs/scan2cad-goal-objective-2026-11-27-design.md` | **Částečně splněná specifikace** | Pět implementačních cílů má cílenou práci; headset a fyzické CMM přijetí zůstávají odděleně otevřené. |
| `superpowers/specs/rust-cuda-hotpaths-design.md`, `exhaustive-runtime-optimization-design.md` | **Částečně splněné specifikace** | Některé optimalizace jsou změřené a přijaté; inventura, širší parity a cílové runtime důkazy pokračují. |
| `superpowers/specs/2026-11-28-pcvr-gui-polish-design.md` | **Návrh / otevřeno** | Plán přijetí nebyl dokončen; simulator i skutečný headset zůstávají neověřené. |
| `SCAN2CAD_PRODUCT_SPEC.md` | **Aktuální požadavkový zdroj, ne stav implementace** | Použít s `IMPLEMENTATION_STATUS.md` a aktuální traceability. Požadavek není důkaz hotové funkce. |
| `MASTER_SPEC_v10_UNCHANGED.md`, `archive/specifikace.md`, `archive/plans/IMPLEMENTATION_PLAN_UNCHANGED.md` | **Historické specifikace/plány** | Ponechat beze změny jako původní vstupy. Nepoužívat staré architektury, checkboxy ani pokyny jako současný kontrakt. |
| `README_STAGE6_HANDOFF.md`, `DESIGN_AROUND_STAGE3.md`, `*_STAGE*.md`, `TEST_REPORT*.md`, `TEST_COVERAGE_REPORT_2026-11-28.md`, `RELEASE_EVIDENCE.md`, `evidence/**/README.md` | **Historické důkazy / předání** | Výsledky platí pouze pro uvedený commit, data, host a přesný příkaz. Neukazují automaticky aktuální suite, release ani fyzické přijetí. |

## Dokumenty, které zůstávají samostatné

Uživatelské návody a zdrojové technické reference nejsou backlogy a jejich sloučení by zhoršilo použití. Nadále se udržují samostatně: `BEGINNER_GUIDE.md`, `EXPERT_GUIDE.md`, `WINDOWS_CLEAN_INSTALL_GUIDE.md`, `TROUBLESHOOTING_AND_FAQ.md`, `DEVELOPMENT.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_STATUS.md`, `INTEGRATION_GUIDE.md`, `MCP_CAPABILITY_MATRIX.md`, `QUEST_PCVR_REALTIME.md`, `QUEST_PCVR_ACCEPTANCE.md`, manifesty, copy guide a samostatná README PCVR. Platí, že zdrojový kód, lockfiles, schémata a CI určují aktuální chování.

`docs/README.md` je rozcestník. Všechny starší plány, specifikace, handoffy a reporty zůstávají dohledatelné a nezměněné; aktuální stav se odteď opravuje pouze zde a podrobné otevřené akceptační podmínky v `SCAN2CAD_REMAINING_GAPS_2026-12-02.md`. Tím se zachovají hashe, původní rozsah a historie bez soupeřících současných seznamů práce.

## Pracovní stav PR #5 po synchronizaci masteru (2. 12. 2026)

Tato část zaznamenává **dosud nesloučené** změny v [PR #5](https://github.com/Harfusha/mesh2cad-studio/pull/5). Master `8150aa7bca201f10090de800ba77334736837e7e` byl začleněn merge commitem `1180f0034c85f31780cebcc8629a1b3870abcc1b`; předchozí konsolidace, výsledky a počty položek nadále platí pouze pro svůj uvedený rozsah. Posouzená pracovní revize kódu je `46f5dfbc87c19f07f937722f59fc388d84904131`.

| Oblast | Implementační posun | Zbývající ověření / mezera |
|---|---|---|
| Windows lifecycle | Sidecar a vlastněné llama procesy vznikají suspendované a vstupují do Job Object před spuštěním; doplněno koordinované ukončení přes EOF, omezené čekání, typované Win32 handly a shutdown fronty. | Skutečný Windows instalátor a čistý host, žádné orphan procesy ani reprodukce pádu `vertdll.dll` dosud neověřeny. |
| Multiscan | Graf párových překryvů, ukotvený maximálně důvěryhodný strom, registrace přes pozdější přemosťující pohled, cyklická kontrola, explicitní nevyřešené transformace a nezávislé ruční úpravy. | Regresní sada a nezávislé kalibrované reálné skeny; Rust ICP zůstává deaktivován kvůli nevyřešené paritě tie-breaků. |
| CPU/GPU zdroje | Živé rozpočty RAM/VRAM, vnořená CPU politika, kontrola identity vlastníka GPU rezervace proti znovupoužití PID a oddělení skutečného dispatch od přiděleného zařízení. | Cílová GPU měření, zátěžové testy, kompletní koordinace všech úloh a validace telemetry. |
| STEP AP242 PMI | Nativní XCAF místo textového dopisování PMI; vazby na konkrétní plochy a hash vstupního STEP, číselné tolerance poloměru/průměru, rovinnosti, válcovitosti a kruhovitosti; atomický zápis po kontrole opětovného importu. | Rozšířené datumové tolerance, závity, drsnost a ověřené ISO třídy uložení; nepodporované anotace jsou explicitně odmítnuty. Bez fyzické certifikace. |
| Dřívější opravy PR | Obnovení Rust ABI, řešení geometrických omezení, NURBS/Class A/DFM kontrakty, výběr a validace adaptivních kandidátů, predictor, kalibrace, fronta, rušení, SSE a polling. | Kompletní integrovaná regrese a širší zbývající body auditu. |

**Cílený důkaz:** izolované lokální spuštění přesných verzí nového PMI modulu a testů na Linuxu, CadQuery 2.8.0 / OCP 7.9.3.1.1: `python -m pytest -q -o 'markers=unit: unit tests' test_step_pmi_exporter.py` — 7 prošlo. Git blob kódu `232411239c937888608221ce7d6cb263e7f671f0` a testů `a42eb55d98863fa2764a1e3bb20549b6accbb29c` odpovídají lokálně testovaným souborům. Experiment odhalil chybu jednotek samostatné GD&T tolerance v OCCT (mm vs. m) a nesprávný roundtrip třídy H7 na H9. První problém je řešen vazbou na skutečnou milimetrovou jednotku STEP modelu, druhý explicitním odmítnutím neověřené třídy. Výsledek neprokazuje plnou interoperabilitu, celý test suite, instalátor ani fyzickou přesnost.

### Opravy po ověření předchozího headu

[GitHub Actions pro `c98ae8d14f404908a084fb56043ff07bf310a0ca`](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46781303232) dokončil joby `frontend` a `rust-check` úspěšně. Job `python-windows` selhal v sadě bez browseru. Hromadné selhání startu API způsoboval chybějící callback Quest preview. Další selhání se týkala mimo jiné dostupnosti nativní Rust knihovny, konců řádků v hashovaných testovacích datech a očekávání v testech dostupnosti GPU, procesů a release dokladů.

Navazující opravy vracejí start API, sjednocují stav a náhled multiscan podle revize a zachovávají přesnost souřadnic při kalibraci, registraci a práci s měřenými daty. Testy rozlišují skutečný přístup k zařízení od synteticky řízeného výběru zařízení. Přejímací pravidla pro čistou instalaci zůstávají v platnosti.

Adaptivní CAD hledá tenké díly v jejich měřeném rámci. Editovatelný model i exportovaný Python zachovávají orientaci pomocí operace `TRANSFORM`. Hodnocení používá obousměrné RMS a p95 nad vzorky; vzdálenost bodů se počítá k trojúhelníkům CAD teselace. U husté teselace může omezená procedura zachovat konzervativní horní odhad. U STEP exportu se navíc odmítají nejednoznačné vazby na plochu a ověřuje se identifikátor dílu. Potvrzení o exportu výslovně uvádí, že OCP nepřenáší vlastní názvy PMI prvků.

Lokálně sestavená DLL pro Windows x64, rustc 1.100.0, cíl `x86_64-pc-windows-msvc`, zdrojový checkout `3c0620e23e674172b36b7af2ba1bc7193fcb3e7f`: `cargo build --locked --release --manifest-path crates/scan2cad-geometry-core/Cargo.toml`. Výstup má SHA-256 `3557d3d02d2ac5dbd6b495f7f20ebc65ae60e2517181c65feb0e66c9023915b0` a exportuje `s2c_rust_stl_areas`. Cílené adapterové testy načetly tuto DLL v izolovaném testovacím procesu. CI sestavuje vlastní DLL z aktuálního zdroje, takže hash lokální DLL není identitou CI výstupu ani instalátoru.

Čistý checkout `15cdc7ed07f8ce3d27bc82e1ff9805a52a8cc66e` s připnutým Pythonem 3.11.9 a touto DLL odhalil rozdíl v zaokrouhlení odvozených voxelových průměrů a čtyři problémy s integritou checkoutu v cíleném běhu (370 průchodů, 5 selhání). Opravy zachovávají kontrolu hodnot Rust/Python v numerické toleranci a původní SHA-256 testovacích dat. Windows CI hydratuje LFS pro sadu bez browseru. Browser sada běží samostatně.

Na stejném checkoutu a Windows x64 s RTX 5070 Ti a PyTorch 2.13.0+cu130 prošlo devět cílených testů. Po kontrole skutečné tenzorové operace na CUDA byly spuštěny `pytest -q --no-testmon tests/test_smart_gpu_engine.py::test_gpu_pointcloud_processing tests/test_smart_gpu_engine.py::test_gpu_ransac_plane_and_cylinder tests/test_smart_gpu_engine.py::test_smart_gpu_pipeline_fandisk tests/regression/test_gpu_precision.py`. Rozsah zahrnuje CUDA operace, rekonstrukci jednoho repozitářového skenu a numerické regresní testy. Celý akceptační tok na cílových rozhraních zůstává otevřený.

Další opravy obnovují název vstupního skenu v detailu kandidáta a souhrn odchylek v hlavičce PLY pro PCVR, aktualizují OpenAPI podle běžícího routeru a zamezují obnově živé úlohy druhým serverem stejného workspace. Kubická interpolace NURBS zlepšuje vzdálenost k vytvořené ploše v syntetické regresi. Ta nadále hodnotí vstupy použité pro fit.

### Stav ověřování kandidáta PR #5

- Na čistém checkoutu `5575815f12ad5d44149ff5e1387e0e63beab90ea` (Windows x64, Python 3.11.9, uv 0.11.30) prošlo **465 cílených testů** příkazem `uv run --locked pytest -q --no-testmon` s výběrem regresí multiscan, PMI, CAD, API, nativních vrstev a release evidence. Součástí je ověření skutečného ukončení procesu držícího zámek workspace. Čtyři samostatně vybrané Chromium scénáře prošly na stejném commitu. `uv build` vytvořil Windows wheel s očekávanou nativní DLL. [GitHub Actions](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46861948170) dokončil joby `frontend` a `rust-check` před dalším pushem.
- Na revizi `c43e1bc64b98b6ad1dd22918b5a72828bff0ccbc` ve stejném Windows prostředí prošly tři cílené testy balení, Ruff, výběr 33 modulů Mypy, audit 112 zamčených závislostí, TypeScript a kontrola syntaxe, 167 Node testů, Rust fmt/Clippy, 61 testů Rust a Tauri `cargo check`. Sestavení tvoří metadata podle čistého zdroje a kontroluje shodu SHA-256 sestavené a přibalené DLL. [GitHub Actions](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46864164857) odmítl spustit všechny čtyři joby kvůli platbě nebo limitu útraty. Obnovení běhů vyžaduje zásah správce účtu v GitHub Billing & plans.
- Zabalený `scan2cad-server.exe` z `c43e1bc` na stejném Windows hostu prošel smoke testem `server --data-dir <izolovaný-adresář> --port 0 --shutdown-on-stdin-eof`. `/health` vrátil `ok`, autentizované `/api/v1/version` potvrdilo správný build SHA a po zavření stdin skončil parent s kódem 0. Proces dítěte po 4,16 s už neběžel. Čistý Windows host a běh přes instalovaný desktop vyžadují vlastní ověření.
- `scripts/build_windows_dist.ps1` sestavil z `c43e1bc` lokální instalátor NSIS a SBOM. Metadata mají `source_dirty=false`. SHA-256 instalátoru je `17cc9b65561e93bbd2edd687c5f48f3394d5850063588d9323741b1c027c9af8`. Tento artefakt patří k uvedené revizi a přejímka musí používat artefakt své vlastní připnuté revize.
- `61eb242c038fde032d14ce45fc0e05b670f94bc5` upravuje testovací životní cyklus API pro výhradní vlastnictví workspace. V restartovacích testech nejdřív končí první server a souběžné potvrzení revize obsluhuje jeden server. Cílených pět testů prošlo.
- `89dbb9b146378f2f554b41b557ef656a1d47d007` a `7fe9a9a6991cd8e154e4e630f2163120e54cf9b7` aktualizují Chromium testy podle současných ovládacích prvků a URL s query parametrem. Cíleně prošlo šest případů pro ovládání, obnovu po chybě, opakování rekonstrukce a izolaci čištění podle skenu. Průchod kompletní Chromium a Python sady vyžaduje vlastní výsledek pro aktuální revizi.
- Workflow Quest PCVR nyní spouští i testy syntetické stereogeometrie, které měl ve filtru pull requestů. Příkaz `uv run --locked python -m pytest --noconftest -q -m unit tests/test_quest_geometry.py tests/test_quest_fusion.py tests/test_pcvr_static_contracts.py tests/test_pcvr_guided_presentation.py` ověřil 112 případů na Windows x64. Běh na Ubuntu v GitHub Actions a fyzické ověření Questu mají samostatnou evidenci.
- Na checkoutu `c43e1bc` začaly obě kompletní lokální sady. Příkaz `uv run --locked pytest -q --no-testmon -m 'not browser and not distribution'` se sdíleným prostředím Pythonu skončil po 49 min a 24 s s 3 391 průchody, šesti selháními, 62 přeskočeními a čtyřmi očekávanými selháními. Všech šest selhání se týkalo testů spouštějících druhý server nad živým workspace. Lokální doba běhu nezahrnuje přípravu CI runneru, proto mají Windows joby v CI rozpočet 60 minut. Chromium běh `pytest --no-testmon -m browser` skončil se 108 průchody a osmi selháními na checkoutu, ve kterém během běhu přibyly další commity. Cílená ověření odstraněných příčin mají vlastní výsledky v PR.
- Navazující změny odmítají STEP s volnou geometrií mimo jediný solid, zachovávají `float64` při klasifikaci a doplňování mračna a počítají hustotu s lokálním počátkem. Návrhy PMI jsou jen k posouzení. FreeCAD export zachovává koncový rigidní transform podporovaného jednoho těla. Proběhly testy generování skriptu, spuštění ve FreeCADu zůstává otevřené.
- Na čisté revizi `f8cc3e53ccea7eac8edf9bf57f1ba82203f7d647` lokální `uv run --locked python -m pytest --no-testmon -m browser` s povinným Chromium prošel všemi 116 případy (27 min 2 s). Běh `uv run --locked python -m pytest --no-testmon -m 'not browser and not distribution'` skončil s 3 404 průchody, třemi selháními, 62 přeskočeními a čtyřmi očekávanými selháními (40 min 27 s). Záznam všech tří selhání ukázal, že produkční ochrana kvůli aktuální dostupné RAM odmítla spustit backend. Dotčené testy nyní pevně poskytují údaj o dostupné RAM, aby ověřily hybridní rekonstrukci, obnovu a ochranu před publikací zastaralého kandidáta. Produkční ochrana zůstává funkční.
- Při cíleném běhu tří opravených případů přes `uv run --locked python` a `pytest.main(... --no-testmon ...)` simuloval celý testovací proces 0 MB dostupné RAM a konkrétní fixture poskytla 2 048 MB jen dotčeným testům. Všechny tři prošly na Windows x64 s uzamčeným Pythonem. Tento cílený výsledek má užší rozsah než úplná sada.
- Na `f8cc3e5` prošly také Ruff, Mypy, audit zamčených závislostí, TypeScript, 167 Node testů, 61 Rust testů, 112 syntetických PCVR Python testů a 170 .NET kontrol. Devět cílených GPU testů následovalo po skutečné CUDA operaci na RTX 5070 Ti, PyTorch 2.13.0+cu130 a ovladači 621.24. Zabalený sidecar téže revize prošel kontrolou `/health`, build SHA a ukončením rodiče i procesu dítěte po EOF na místním Windows hostu. [GitHub CI](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46874101256) a [Quest PCVR CI](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46874101309) odmítly spustit svých šest jobů kvůli platbě nebo limitu útraty.
- Nezávislá kontrola dat Part 21 na `c933f2a` odhalila, že OCCT 7.9.3 u mezí rozměrové tolerance vynechal jméno typu. Navazující oprava zapisuje obě meze jako `LENGTH_MEASURE` v milimetrech a při zpětném načtení vyžaduje jejich typ. STEPutils 0.1 ověřil čtyři syntetické AP242 exporty s opravou, včetně vazby PMI na plochy solidu a numerických hodnot. Kontrola odmítla původní netypovaný zápis, mez v metrech i vazbu na vnější válcovou plochu místo díry. Interoperabilita v nezávislém CAD systému a fyzická přejímka zůstávají otevřené.

- Čistá revize `07d999f26259004d4f4f3a6a43e172cd925500df` prošla na Windows x64, Pythonu 3.11.9 a uv 0.11.30 oběma sadami. `uv run --locked python -m pytest -vv --no-testmon -m 'not browser and not distribution'` skončil s 3 406 průchody, 63 přeskočeními, čtyřmi očekávanými selháními a 47 úspěšnými subtesty. `uv run --locked python -m pytest -vv --no-testmon -m browser` s povinným Chromium prošel všemi 116 případy. Oba běhy použily samostatný `--basetemp` na D: po vyčerpání místa na C: při prvním pokusu.
- Pět nativních případů přeskočila úplná sada kvůli přednosti dříve sestavené lokální DLL. Po `cargo build --locked --release --manifest-path crates/scan2cad-geometry-core/Cargo.toml` prošlo `uv run --locked python -m pytest -q -rs --no-testmon` s výběrem foto projekce, clippingu, rasterizace, registrace, řezů a vzdáleností všemi 72 případy. Na stejné revizi prošly Ruff, 33 modulů Mypy, `uv audit --locked`, TypeScript, 167 testů Node, kontrola syntaxe 32 skriptů, Rust fmt/Clippy, 61 testů Rust a Tauri `cargo check`. Samostatný běh devíti GPU regresí následoval po úspěšné výpočetní operaci CUDA na RTX 5070 Ti.
- Při izolovaném spuštění PCVR přes piny workflow chybělo SciPy. Workflow nyní připíná `scipy==1.17.1` z `uv.lock`. `python scripts/verify_pcvr_geometry.py` a 112 vybraných testů `pytest --noconftest -q -m unit` prošly s těmito piny na Windows i v Ubuntu WSL. `dotnet run --project tests/pcvr_guidance/GuidanceChecks.csproj --configuration Release` prošel 170 kontrolami na Windows. Syntetická kontrola stereogeometrie a testy prezentace mají vlastní rozsah.
- Na revizi `07d999f` vznikl Windows AMD64 wheel a instalátor NSIS. Tři případy `tests/test_standalone_distribution.py` ověřily artefakty na místním hostu. Zabalený sidecar odpověděl na `/health`, potvrdil build SHA a po zavření stdin ukončil vlastní strom procesů. Správce schválil integraci na základě lokálního ověření. [GitHub Actions](https://github.com/Harfusha/mesh2cad-studio/actions/runs/46886472896) v této revizi zůstaly zablokované před spuštěním kvůli fakturaci. Na čisté Windows VM je potřeba ověřit instalaci a ukončení stromu procesů s novým připnutým instalačním artefaktem z masteru.

**Stále otevřeno:** kompletní trasování všech S2C požadavků; širší jednotná rekonstrukční pipeline a export; nezávislá validace EvidenceMap, sdílené cache a měření výkonu; Class A CAD a širší výrobní PMI/DFM; sjednocení supervisoru a rozhraní REST/MCP/CLI; dokončení desktopového a PCVR UI, tracking a lifecycle; cílový GPU/Windows/headset a 15 nezávislých fyzických CMM případů. Stav vydání je **NOT_RELEASED**. Podmínky vydání uvádí [soupis mezer](SCAN2CAD_REMAINING_GAPS_2026-12-02.md).

### Následné opravy Studia

- Studio zobrazuje stav úlohy v nadpisu kroku. Čekání ve frontě, pozastavení, přerušení, selhání a zrušení mají vlastní text. Po selhání zůstává počet skutečně dokončených fází a akce pro opakování. Přepínač jazyka má dostupný název také v úzkém okně.
- Při přípravě skenu v úzkém okně zůstává potvrzení u aktuálního kroku. Ve velmi krátkém okně se posouvá stránka. Prohlížečový test nastavuje skutečný zoom Chromium na 200 % a ověřuje přechod z 1 280 × 720 na 640 × 360 CSS pixelů. S vlastními zkratkami prohlížeče nesoupeří kamera 3D náhledu. Přímý pohyb kamerou ukončí animaci nastaveného pohledu.
- Automatická kontrola axe-core 4.10.3 v Chromium po opravě přepínače jazyka nenašla porušení na stránkách Projekty, Nastavení a v přípravě skenu na desktopu i v českém rozložení 390 × 768. Část kontroly kontrastu a chování s asistivními technologiemi vyžaduje ruční ověření.
- Pokud při startu nelze načíst volitelnou nativní knihovnu CadQuery nebo OCP, lokální API oznamuje dotčené funkce jako nedostupné. Subprocesové regrese vkládají `OSError` pro oba vstupy a ověřují výsledek `/api/v1/version`.
- Binární PLY zapisuje hlavičku a souřadnice odděleně a uvádí konečnou mez přesnosti i pro krajní konečnou hodnotu daného formátu. Párové měření `write_binary_ply` proti `51c8d1f` na Windows x64, Python 3.11.9 a NumPy 2.4.6 použilo 1,5 milionu syntetických bodů a pět střídavých opakování. Pro souvislé `float64` klesl medián ze 113,6 na 98,6 ms a špička alokací měřených přes `tracemalloc` z 68,7 na 34,3 MiB. Pro výstup `float32` z obráceného pohledu klesl medián ze 70,2 na 60,2 ms při stejné špičce 34,4 MiB. SHA-256 výstupů byl v obou případech shodný s výchozí verzí. Jde o měření dílčího exportéru.
- Na čisté revizi `dd915e8716e6d58ef404c215657825a4c8dc611f` ve Windows x64 s Pythonem 3.11.9, uv 0.11.30, uzamčeným prostředím a čerstvě sestavenou Rust DLL prošlo `uv run --locked --no-sync python -m pytest -vv --no-testmon -m 'not browser and not distribution'` s 3 418 průchody, 57 přeskočeními, čtyřmi očekávanými selháními a 47 úspěšnými subtesty. Samostatný běh se stejnou konfigurací, `-m browser` a povinným Chromium prošel všemi 121 případy. Prošly také TypeScript, 168 Node testů, kontrola syntaxe 32 skriptů, Ruff, výběr 33 souborů Mypy, audit zamčených závislostí, Rust fmt/Clippy, 61 Rust testů a 170 .NET kontrol Quest guidance. Veškeré uvedené kontroly proběhly lokálně. Přejímka UI v instalovaném desktopu, headset a fyzické měření mají vlastní podmínky.

### Velké skeny a další lokální opravy po PR #6

- Studio odesílá při importu soubor jako `Blob`. Chyba při výměně skenu zachová původní výběr a rozpracované měřítko. Každý import vlastní svůj indikátor průběhu, takže opožděná odpověď nepřekryje stav novějšího importu. Vyhledávač nástrojů má živé oznámení počtu výsledků v angličtině i češtině.
- Import zpracovává náročnou část v jednom workeru pro celý server. Streamování do dočasného souboru a kontrola revize při publikaci zůstávají součástí API. Regrese ověřuje, že kontrola stavu odpoví i během zpracování skenu.
- [`benchmark_large_scan_http.py`](../scripts/benchmark_large_scan_http.py) porovnal `f11924a` a lokální kandidát na Windows, Pythonu 3.11.9 a NumPy 2.4.6. Pět měřených opakování po zahřátí použilo syntetické binární PLY se 100 000 a 500 000 body. Hash vstupu a zobrazených bodů náhledu byl shodný. Medián odezvy kontroly stavu během importu 500 000 bodů klesl z 909,3 na 2,9 ms. Medián importu byl 912,2 a 864,5 ms, medián prvního náhledu 1 273,6 a 975,6 ms. Při 100 000 bodech byla kontrola stavu 268,9 a 2,9 ms, import 270,3 a 286,2 ms, náhled 1 133,8 a 1 026,8 ms. Jde o lokální měření přes ASGI TestClient a skutečný proces náhledu.
- Binární import PLY kopíruje souřadnice přímo do výstupního pole `float64` a kontroluje normály po sloupcích. Na syntetickém vzorku 480 000 bodů odpadly dvě mezilehlé matice po 5,76 MB. Medián izolovaného čtení v deseti měřeních byl 9,92 ms před změnou a 7,35 ms po ní. Náhled nyní používá booleovskou masku i pod hranicí 200 000 bodů. Výsledek porovnání 199 999 bodů byl přesně shodný a medián vzorkování klesl ze 152,49 na 123,17 ms.
- Bodový PLY od 32 MiB pokračuje do stávající CPU rekonstrukce z bodů. Pokud PLY obsahuje plochy, projde kontrolou topologie sítě. Regrese ověřují obě větve i odmítnutí nejednoznačného počtu ploch.
- 3D náhled předpočítává vrcholy prstenců chráněných oblastí a opakovaně používá základ kamery. V izolovaném Chromium 158/WebGL2 SwiftShader scénáři s 5 000 body, 32 chráněnými a 32 neznámými oblastmi trvalo 100 pohybů kamery 550,2 ms před změnou a 448,5 ms po ní. Ověření kontroluje shodu SVG projekce. U samodotazů k-NN nad privátním polem `float64` odpadá druhá kopie pro strom. Měření s PyTorch CUDA na RTX 5070 Ti neprokázalo rychlejší k-NN. Produkční Rust ICP zůstává deaktivován a pokus o sdílení referenčního stromu mezi hypotézami nevykázal zrychlení.
- Unity Editor 6000.5.4f1 dokončil dávkový import a kompilaci C# na čistém archivu `pcvr/` z `f11924a` (`Unity.exe -batchmode -nographics -quit`). Kompilátor ohlásil 0 chyb a 16 varování. Při ukončení editor hlásil varování XR. Play Mode, sestavená aplikace Windows a fyzický Quest vyžadují vlastní ověření.
- Při chybě backendu desktop zobrazí stav a diagnostiku v jazyce otevřené stránky. Výchozí text je anglický. Fokus přejde na tlačítko opakování a zpráva o průběhu používá přístupnou stavovou oblast.

## Další práce v pořadí

1. Uzavřít sémantické trasování S2C a nezávislou multiscan recovery proti konkrétním akceptačním scénářům.
2. Na čistém Windows hostu opravit a přímo ověřit lifecycle backend procesu a přesný instalátor.
3. Dodat autentická kalibrační/CMM data a nezávisle uzavřít 15/15 fyzických případů.
4. Zaznamenat jeden připnutý integrační receipt celého toku v cílové aplikaci/MCP/browseru/desktopu; odděleně ověřit Quest/headset a skutečné GPU dispatch.
5. Teprve podle těchto důkazů měnit release stav. Tato dokumentační konsolidace sama žádnou akceptační bránu nezavírá.

## Ověření původní konsolidace

Původní konsolidace byla dokumentační. Pozdější testy, buildy a benchmarky uvádějí vlastní zdrojové revize a rozsah v příslušných oddílech výše.
