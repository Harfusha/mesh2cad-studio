# Dokumentace Scan2CAD Studio

Tento rozcestník odděluje návody k současné aplikaci od specifikací, plánů a
výsledků jednotlivých ověření. Aktuální příručky byly porovnány se zdrojem
`9dcfd89e9aaa433d65576adea5b6d0635c099592` dne 1. prosince 2026.

Produkt **Scan2CAD Studio** je vyvíjen v repozitáři `Harfusha/mesh2cad-studio`.
Python distribuce se stále jmenuje `scan2cad-recovery-module`; nejde o samostatný
modul, který je potřeba přesouvat do nějakého dalšího projektu.

## Začněte podle svého cíle

| Potřebuji | Dokument |
|---|---|
| Spustit aplikaci a pochopit její rozsah | [Hlavní README](../README.md) |
| Vytvořit první model | [Příručka pro začátečníky](BEGINNER_GUIDE.md) |
| Pracovat s registrací, fotografiemi, parametry a exporty | [Příručka pro pokročilé](EXPERT_GUIDE.md) |
| Spustit nebo sestavit Windows desktop | [Windows instalace a ověření](WINDOWS_CLEAN_INSTALL_GUIDE.md) |
| Vyřešit chybu, migraci nebo zálohu | [Řešení potíží a FAQ](TROUBLESHOOTING_AND_FAQ.md) |
| Připojit agenta nebo jiného klienta | [Integrace](INTEGRATION_GUIDE.md) a [MCP reference](MCP_CAPABILITY_MATRIX.md) |
| Nastavit Quest / PCVR | [PCVR README](../pcvr/README.md) |
| Porozumět PCVR protokolu a chování | [Realtime technická reference](QUEST_PCVR_REALTIME.md) |
| Připravit hardwarovou přejímku VR | [Přejímací matice PCVR](QUEST_PCVR_ACCEPTANCE.md) |
| Vyvíjet a ověřovat změny | [Vývojářský návod](DEVELOPMENT.md) a [AGENTS.md](../AGENTS.md) |

## Současné technické reference

Aktuální technický přehled je v [hlavním stavovém dokumentu](SCAN2CAD_MASTER_STATUS.md);
jediný backlog je v [živém plánu](PLAN.md). Detailní mezery a akceptační důkazy
[zůstávají datovaným podkladem](SCAN2CAD_REMAINING_GAPS_2026-12-02.md), nikoli dalším backlogem.
Ostatní datované plány a reporty zůstávají historickými důkazy ke svým revizím.

| Dokument | Co popisuje |
|---|---|
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | Současné implementované hranice a známá omezení; odděluje existující kód od provedeného ověření. |
| [Cíl sjednocení desktop/PCVR a přísné typové kontroly](superpowers/specs/2026-12-03-unified-studio-strict-quality-design.md) | Specifikace původních požadavků; současný stav a otevřené kroky sledují [živý plán](PLAN.md) a [stav implementace](IMPLEMENTATION_STATUS.md). |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Backend, projektová data, adaptivní rekonstrukce, desktop, MCP a PCVR podle skutečných modulů. |
| [SCAN2CAD_PRODUCT_SPEC.md](SCAN2CAD_PRODUCT_SPEC.md) | Produktové požadavky a principy; požadavek není dokladem hotové implementace. |
| [MODULAR_INSTALLER_ARCHITECTURE.md](MODULAR_INSTALLER_ARCHITECTURE.md) | Skutečný build Tauri 1, Python sidecar, nativní geometrii a distribuční artefakty. |
| [OFFLINE_MODELS_MANIFEST.md](OFFLINE_MODELS_MANIFEST.md) | Lokální modelové profily, detekci runtime a omezení; netvrdí, co má uživatel nainstalované. |
| [studio-copy-guide.md](studio-copy-guide.md) | Styl a EN/CS terminologii současného rozhraní. |
| [DEPENDENCY_MANIFEST.json](DEPENDENCY_MANIFEST.json) a [LICENSE_INVENTORY.md](LICENSE_INVENTORY.md) | Generovaný přehled ze zdrojových manifestů; nejde o úplný release SBOM ani právní audit. |

### Kde ověřit přesný kontrakt

| Otázka | Zdroj pravdy |
|---|---|
| Python verze, extras, konzolové příkazy a pytest markery | [pyproject.toml](../pyproject.toml), [uv.lock](../uv.lock) |
| Verze produktu a runtime/release stav | [release_manifest.py](../scan2cad_recovery/release_manifest.py) a manifest konkrétního běžícího procesu |
| HTTP route a request schéma | Běžící `/openapi.json`, [api.py](../scan2cad_recovery/api.py), [routes/](../scan2cad_recovery/routes/) a [contracts.py](../scan2cad_recovery/contracts.py) |
| MCP jména, argumenty a schopnosti | `tools/list` běžícího procesu, `scan2cad_server_status`, [mcp_server.py](../scan2cad_recovery/mcp_server.py) |
| Sdílené datové umístění a migrace | [data_paths.py](../scan2cad_recovery/data_paths.py), [store.py](../scan2cad_recovery/store.py), [migrační skript](../scripts/migrate_project_store.py) |
| Frontend build a kontrolované soubory | [package.json](../package.json), [tsconfig.json](../tsconfig.json), [tsconfig.build.json](../tsconfig.build.json) |
| Skutečné CI kroky | [ci.yml](../.github/workflows/ci.yml), [pcvr-geometry.yml](../.github/workflows/pcvr-geometry.yml) |
| Windows a PCVR balíčkování | [Windows build](../scripts/build_windows_dist.ps1), [PCVR build](../scripts/build_pcvr_windows.ps1), aktuální Tauri/Unity manifesty |

Uložený OpenAPI soubor, testový kontrakt či starý výpis MCP je snapshot. Při
neshodě nejprve ověřte identitu procesu a checkoutu; neshodu neopravujte pouhým
přepsáním důkazu bez změny a ověření příslušné implementace.

## Plány, auditní záznamy a evidence

Následující soubory zachovávají historii. Jejich datum, revize, prostředí a rozsah
jsou součástí tvrzení. Nadpis „current“, checkbox nebo počet úspěšných testů uvnitř
staršího záznamu nepopisuje automaticky dnešní `master`.

| Záznam | Jak jej používat |
|---|---|
| [PLAN.md](PLAN.md) | Jediný živý plán: zbývající práce a nezávislé přejímky. |
| [Historický registr](SCAN2CAD_COMPLETION_PLAN.md) | Datované požadavky a řádkové odkazy; není aktivní backlog. |
| [SCAN2CAD_AUDIT_TRACEABILITY.md](SCAN2CAD_AUDIT_TRACEABILITY.md) | Trasování S2C požadavků k implementaci a jednotlivým ověřením. |
| [AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md](AUDIT_FINDINGS_AND_REQUIREMENTS_REGISTRY.md) | Registr konkrétní auditované revize a jejích následných oprav/experimentů. |
| [RELEASE_EVIDENCE.md](RELEASE_EVIDENCE.md) | Důkazy jednotlivých běhů; nerozhoduje o stavu libovolného pozdějšího binárního souboru. |
| [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md), [FINAL_COMPLETION_PLAN.md](FINAL_COMPLETION_PLAN.md), [Stage 6 handoff](../README_STAGE6_HANDOFF.md) | Historické mapy a předání. Staré architektury a příkazy v nich nejsou současným návodem. |
| [Baseline z 16. listopadu](SCAN2CAD_AUDIT_BASELINE_2026-11-16.md) | Historické prostředí a výsledky tohoto běhu. |
| [UI evidence z 29. listopadu](evidence/finished-workflows-2026-11-29/README.md) | Syntetické browser scénáře a snímky rozhraní s konkrétním rozsahem. |
| [Archiv](archive/README.md) | Původní, záměrně nezměněné specifikace a plány. |

Stejné pravidlo platí pro `AUDIT*_AGENT_REMAINING.md`, starší `TEST_REPORT*`, etapové `*_STAGE*.md`,
datované `SCAN2CAD_*AUDIT*`, `ADAPTIVE_RECONSTRUCTION_COMPLETION_REPORT.md` a
návrhy v `superpowers/plans/` či `superpowers/specs/`. Tyto dokumenty mohou obsahovat
už vyřešené úkoly i stále platné požadavky; neslouží jako instalační příručky.
`MASTER_SPEC_v10_UNCHANGED.md` a původní archivní plán zůstávají historickými vstupy,
ne potvrzením, že jsou všechny popsané funkce dostupné.

## Údržba dokumentace

Změna veřejného chování má ve stejném PR aktualizovat příslušný aktuální návod.
Příkazy udržujte na jednom určeném místě a z auditů na ně odkazujte. Změna MCP
registrací musí aktualizovat jeho inventář i kontraktové kontroly. Generované
přehledy opravujte přes jejich generátor, aby příští běh nevrátil staré tvrzení.

U výsledku ověření vždy uveďte příkaz, revizi/pracovní strom, prostředí a skutečný
výsledek včetně přeskočených částí. Zdrojová kontrola, syntetický test, test na
vývojovém hostu, čistá Windows instalace a fyzická přejímka jsou různé důkazy.
Oprava dokumentace sama o sobě žádnou z těchto bran neuzavírá.
