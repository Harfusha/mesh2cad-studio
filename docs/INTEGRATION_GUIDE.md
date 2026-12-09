# Integrace a rozšiřování Scan2CAD Studio

Tento repozitář obsahuje současnou aplikaci: Python backend, Studio UI, Windows
desktop a PCVR klienta. Název Python balíčku `scan2cad-recovery-module` neznamená,
že máte soubory portovat do chybějícího staršího ZIP nebo jiného React projektu.
Historické předávací dokumenty popisují tehdejší stav; nejsou postupem pro změny
aktuální aplikace.

Před úpravou čtěte [AGENTS.md](../AGENTS.md). Pro mapu modulů použijte
[ARCHITECTURE.md](ARCHITECTURE.md), pro stav implementace
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Vstupní body

| Rozhraní | Aktuální vstupní bod | Účel |
|---|---|---|
| HTTP a Studio | `scan2cad-recovery` / `python -m scan2cad_recovery.server` | Lokální FastAPI služba a `/studio/` |
| Rekonstrukční CLI | `scan2cad-reconstruct` / `python -m scan2cad_recovery.cli` | Dávková rekonstrukce do nového výstupního adresáře |
| Řízení úloh CLI | `scan2cad-workflow` / `python -m scan2cad_recovery.workflow_cli` | Pause, resume a cancel existující úlohy přes běžící lokální server |
| MCP | `scan2cad-mcp` / `python -m scan2cad_recovery.mcp_server` | Samostatný proces MCP; výchozí transport `stdio` |
| Audit úložiště | `scan2cad-audit` | Kontrola lokálního pracovního prostoru |
| Záloha/obnova | `scan2cad-workspace-backup` | `create`, `verify`, `restore` |
| Release kontroly | `scan2cad-release-gate` | Kontroly a evidence vydání |
| Windows desktop | `src-tauri/` + zabalený `scan2cad-server.exe` | Tauri 1.x shell se spravovaným sidecarem |
| PCVR | `pcvr/` | Samostatný Windows/OpenXR klient se spojením na lokální backend |

Konzolové skripty deklaruje [pyproject.toml](../pyproject.toml). Frozen launcher
v [launcher.py](../scan2cad_recovery/launcher.py) rozlišuje serverové a
rekonstrukční volání; přepínač `--mcp` v něm není. MCP nespouštějte jako
`scan2cad-server.exe --mcp`.

## Sdílené prostředí a data

Uzamčená cesta používá Windows AMD64, Python 3.11 a `uv` 0.11.30.
Z kořene checkoutu:

```powershell
uv sync --locked --python 3.11 --extra test
uv run --locked python -m scan2cad_recovery.server --data-dir ./.local-workspace --port 8765
```

MCP spusťte jako samostatný proces se **stejným datovým adresářem**,
pokud má pracovat s projekty otevřenými v GUI:

```powershell
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

Relativní cesty se vyhodnocují vůči pracovnímu adresáři procesu. U konfigurace
externího agenta použijte absolutní cestu nebo nastavte pracovní adresář výslovně.
Společný resolver je [data_paths.py](../scan2cad_recovery/data_paths.py);
`SCAN2CAD_DATA_DIR` poskytuje environment override a výchozí cesta je
`~/.scan2cad-recovery`. Nové integrační vstupy mají použít tento resolver.

## HTTP integrace

Server naslouchá na `127.0.0.1`; výchozí port `0` vybere volný port.
Pro automatizaci zpracujte startovní JSON `LISTEN_SOCKET_BOUND` nebo nastavte
pevný `--port`. `GET /health` kontroluje dostupnost procesu;
`GET /api/v1/version` ověřuje také autentizovaný přístup a identitu API.

API používá token ze `--token`, `SCAN2CAD_SESSION_TOKEN` nebo náhodně vytvořený
token. Programový klient jej posílá jako `Authorization: Bearer …`. Studio získá
HttpOnly session cookie po otevření `/studio/`; token nepatří do URL ani logu.
Zápisy s cookie vyžadují odpovídající `Origin`; nepřebírejte browser cookie do
externího klienta jako náhradu explicitní autentizace.

Aktuální schéma lze číst na `/openapi.json`. Interaktivní stránka `/docs` může
potřebovat vlastní frontendové zdroje; pro izolovaný provoz se spoléhejte na
JSON schéma a repozitář, nikoli na dostupnost externích assetů dokumentačního UI.

Rozhraní jsou v [api.py](../scan2cad_recovery/api.py) a
[routes/](../scan2cad_recovery/routes/). Při přidávání endpointu použijte existující
`ApiContext`, doménové služby a autentizační kontrolu. Nezavádějte paralelní
projektové úložiště ani druhou implementaci stejné doménové operace.

## MCP integrace

Klient spouští MCP proces přes `stdio`; nevolá HTTP server s domnělým
`--mcp` přepínačem. Po připojení načtěte `tools/list` a zavolejte
`scan2cad_server_status`. Názvy a schémata poskytuje běžící
[mcp_server.py](../scan2cad_recovery/mcp_server.py);
[MCP_CAPABILITY_MATRIX.md](MCP_CAPABILITY_MATRIX.md) je navigační přehled.

Při importu souboru mimo workspace nastavte `SCAN2CAD_ALLOWED_FILE_ROOTS` pro
proces MCP; více kořenů na Windows oddělujte středníkem. Soubor musí být dostupný
na stejném počítači. Příklad a přesné hranice najdete v
[MCP referenci](MCP_CAPABILITY_MATRIX.md#start-and-connect).

Přímý MCP nástroj `smart_gpu_reconstruct_scan` uzamkne schválený výstupní
adresář po dobu celého výpočtu. Současný pokus do stejného adresáře vrátí
`status=ERROR`, `error=OUTPUT_BUSY`; po skončení prvního pokusu lze požadavek
zopakovat. Pomocný adresář `.scan2cad-workflow-locks` zůstává ve výstupu.
Chyba `OUTPUT_LOCK_RELEASE_FAILED` znamená, že odemčení neproběhlo bez chyby;
výsledek takového volání nepovažujte za potvrzený úspěch.

Pokračování workflow uchovává `project_id`, `asset_id`, `workflow_id`,
`question_id` a aktuální revizi podle odpovědi nástroje. Při neúplných údajích
vyřešte vrácenou otázku a pokračujte ve stejném workflow. Přidání dalšího skenu
nevytváří automaticky potvrzenou registraci ani kalibraci.

Požadavek na první model může autorizovat vytvoření kandidáta ke kontrole.
Nenahrazuje potvrzení chybějícího fyzického měřítka, následné významné změny ani
výslovné schválení hashově navázaného B-Rep přes `cad_confirm`.

## CLI integrace

Úplné parametry aktuální verze získáte přímo z parseru:

```powershell
uv run --locked python -m scan2cad_recovery.cli --help
uv run --locked python -m scan2cad_recovery.workflow_cli --help
uv run --locked python -m scan2cad_recovery.workspace_backup --help
```

Rekonstrukční CLI podporuje skeny PLY/OBJ/STL a CAD IR JSON. Výstupní adresář
nesmí existovat. U skenu vyžaduje explicitní `--confirm-scale` a
`--confirm-cad`; CAD IR JSON nevyžaduje potvrzení měřítka skenu.
Hodnoty `--scale-mm-per-source-unit` a `--reference-id` musí popisovat skutečně
ověřený vstup. Potvrzovací přepínače nejsou důkazem fyzické správnosti a automat
je nemá přidávat jen proto, aby odstranil chybu parseru.

Volba `--adaptive` spouští adaptivní workflow. Podporované rodiny, exportní
přepínače a výsledkové kontrakty ověřte v
[cli.py](../scan2cad_recovery/cli.py); neodvozujte je z historických ukázek.
CLI běží jednorázově. Při běžném přerušení před publikací `--smart-gpu`
uklidí pracovní složku a výstupní adresář nevytvoří. Již publikovaný výstup
může uživatel převzít jako celek. Pro trvalou obnovu a řízení úloh použijte
rozhraní odpovídající typu workflow podle [matice MCP a REST](MCP_CAPABILITY_MATRIX.md).

Existující serverovou úlohu lze ovládat také samostatným CLI. Použijte port z
hlášení serveru `LISTEN_SOCKET_BOUND`, ID existující úlohy a token předejte v
proměnné prostředí `SCAN2CAD_SESSION_TOKEN`; token nevkládejte do příkazového
řádku. Po nastavení proměnných `$port` a `$workflowId` například použijte:

```powershell
scan2cad-workflow --endpoint "http://127.0.0.1:$port" pause $workflowId
scan2cad-workflow --endpoint "http://127.0.0.1:$port" resume $workflowId
scan2cad-workflow --endpoint "http://127.0.0.1:$port" cancel $workflowId
# Adaptivní pokračování vyžaduje také ID projektu:
scan2cad-workflow --endpoint "http://127.0.0.1:$port" --project $projectId resume $workflowId
```

Klient vyžaduje číselnou loopback IP adresu a nepoužívá proxy ani přesměrování.
Předává odpověď serveru: stav `PAUSE_REQUESTED` ještě nepotvrzuje dokončené
pozastavení. Obecné workflow routes odmítnou adaptivní pause/resume/cancel.
Adaptivní ovládání PCVR používá projektové REST routes; pause/cancel se dokončí
po dosažení checkpointu pipeline. CLI používá `--project <pid>` pro adaptivní
pause, resume i cancel. MCP používá stejné nástroje `workflow_pause`,
`workflow_resume` a `workflow_cancel` s `project_id` a `workflow_id`. Tyto
příkazy neobnovují jednorázový proces `scan2cad-reconstruct`.

MCP server spravuje projektové workflow záznamy lokálně. Pro konkrétní
`SMART_GPU_RECONSTRUCTION` předejte do MCP nástroje `workflow_pause`,
`workflow_resume` nebo `workflow_cancel` také `workflow_id`; toto cílené řízení
se předá běžícímu Studio API, které vlastní jediný worker a jeho scheduler.
Pro adaptivní workflow stejná trojice nástrojů ověří projekt a typ a použije
projektové route; nepodporované typy odmítne bez změny stavu.
MCP proces proto potřebuje stejné dvě proměnné prostředí: `SCAN2CAD_API_ENDPOINT`
nastavte na loopback origin včetně portu z hlášení `LISTEN_SOCKET_BOUND` a
`SCAN2CAD_SESSION_TOKEN` na odpovídající bearer token. Token nevkládejte do
MCP konfigurace sdílené s repozitářem. Bez konfigurace, při neshodě projektu
nebo pro jiný typ workflow MCP řízení odmítne bez změny stavu. Volání bez
`workflow_id` si ponechává původní projektový rozsah pro podporované guided
workflow.

Při odmítnutí zjednodušení `--smart-gpu` vypíše na stderr JSON s `status=REFUSED`,
důvodem `SIMPLIFICATION_DEVIATION_TOO_HIGH`, otázkou a limitem počtu ploch. Příkaz
vrátí kód 2 bez publikace výsledku. REST vrátí stejný důvod v odpovědi HTTP 422
nebo v uloženém výsledku asynchronní úlohy. MCP jej vrací jako `REVIEW_REQUIRED`.

## Revize, migrace a rozšiřování

Při zápisech dodržujte `expected_revision`, transakce a hashové vazby na
zdrojové soubory. Konflikt revize řešte opětovným načtením stavu a novým návrhem;
automatické opakování s přepsanou revizí může potvrdit jiná data.

Změna databázového schématu patří do explicitní jednorázové migrace.
Běžné otevření staršího neprázdného úložiště může vrátit
`DATABASE_SCHEMA_MIGRATION_REQUIRED`. Po zastavení všech zapisujících procesů
a vytvoření zálohy použijte:

```powershell
uv run --locked python scripts/migrate_project_store.py "C:/path/to/workspace"
```

Skript očekává existující `project.sqlite` v uvedeném adresáři. Migrace je
konkrétní cesta podporovaná [store.py](../scan2cad_recovery/store.py), nikoli
obecná kompatibilita s libovolným starým ZIP nebo databází.

Geometrii a dlouhé výpočty zapojujte přes existující služby a workery.
Zachovejte původní skeny, rozlišení pozorovaného/neznámého povrchu a ověřování
výstupů. Pro UI rozšiřujte `web/` a současné EN/CS katalogy; aplikace nepoužívá
React. Změna kontraktu má v jednom PR aktualizovat implementaci, příslušné testy
a veřejný návod. Rozsah kontrol a příkazy udržuje [AGENTS.md](../AGENTS.md).

