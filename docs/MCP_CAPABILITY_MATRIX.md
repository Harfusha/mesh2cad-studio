# Scan2CAD: dostupnost funkcí přes MCP

Stav inventáře ověřen 21. listopadu 2026. MCP je rozhraní pro hlavní tok práce s projektem; není zrcadlem všech REST endpointů ani náhradou vizuálního Studia. Expozice nástroje v této relaci sama o sobě nedokládá úspěšný celý tok.

Inventář této relace nyní obsahuje také `multiscan_propose`, `multiscan_status`, `multiscan_preview`, `multiscan_adjust`, `multiscan_confirm`, `manual_fixture_region_propose`, `fixture_removal_propose`, `symmetry_repair_propose` a `scan_cleaning_*`. Jejich samostatné volání i navazující tok přes potvrzení, kandidáta a validaci je nutné ověřit před tvrzením, že je funkce plně dostupná agentovi.

## Hlavní tok

| Funkce | Studio | REST API | MCP | Poznámka |
|---|---|---|---|---|
| Import PLY, OBJ, STL | Ano | Ano | `scan_import`, `project_add_scan`, `scan_to_cad` | `scan_import` založí projekt; další sken přidá `project_add_scan` s aktuální revizí. MCP čte místní cestu dostupnou procesu. |
| Vizuální fotografie k projektu | Ano, galerie ve Studio | Ano | `project_add_reference_photo`, `project_list_reference_photos`, `project_read_reference_photo`, `project_inspect_reference_photo_markings` | Agent může číst hashově ověřenou fotku nebo spustit lokální vision čtení značek. Výsledek vyžaduje lidské potvrzení a nikdy nemění CAD ani měřítko; opakované přidání stejného souboru je idempotentní. |
| Analýza skenu a rozměrů | Ano | Ano | `scan_assess`, `project_list_observations`, `geometry_*` | Zjištění tvaru je návrh, ne potvrzený záměr. |
| Otevřené hrany skenu | Ano, v náhledu | Ano | `scan_boundary_preview` | U STL a OBJ vrací počet hran a nejvýše 256 bodů ve vstupních jednotkách nebo potvrzených mm. U PLY hlásí nedostupnou analýzu; body nepopisují celý zakrytý povrch. |
| Měřítko | Ano | Ano | `scan_to_cad`, `question_get_pending`, `question_resolve`, `scan_set_scale` | Neznámé jednotky se nehádají. `scan_to_cad` vrací uloženou otázku s ID a vazbou na sken; odpověď aktualizuje revizi projektu pro bezpečné pokračování. |
| Projekt a obnova práce | Ano | Ano | `project_list`, `project_get_context`, `project_get_events` | MCP vrací nedávné události v dávce, nikoli živý stream. |
| Otázky a odpovědi | Ano | Ano | `scan_to_cad`, `question_get_pending`, `question_resolve` | Otázka obsahuje ID, projekt i sken. Odpověď zůstává ve stejném projektu a připraví revizi pro obnovení práce. |
| Návrh a registrace rámce | Pokročilé | Ano | `frame_propose_alignment`, `frame_register`, `frame_get` | PCA návrh může být nejednoznačný. Zápis vyžaduje potvrzení a aktuální revizi. |
| Registrace více skenů | Pokročilé | Ano | `multiscan_propose`, `multiscan_status`, `multiscan_preview`, `multiscan_adjust`, `multiscan_confirm` | Inventář nástrojů je dostupný v této relaci; úplné zarovnání, práce s nejistotou, potvrzení a vznik odvozeného skenu zůstávají k end-to-end ověření. |
| Tvorba a úprava kandidáta | Ano | Ano | `scan_to_cad`, `cad_copilot_propose`, `cad_rebuild`, `cad_set_parameter`, `cad_compile_ir` | Copilot je v MCP vázaný na výslovně zvoleného kandidáta a vrací pouze návrh. `cad_rebuild` volejte až po potvrzení uživatelem. |
| Rozpoznání opakovaného výstupu | Ano | Ano, `GET .../cad/candidates` | Zdroj rozšiřuje `cad_list_candidates` o `geometry_comparisons` | Porovnává pouze přesnou shodu SHA-256 `model.stl`; jiný hash nedokazuje změnu tvaru. Tato relace MCP stále vrací starou odpověď bez pole `geometry_comparisons`; nasazení ani živý tok nejsou ověřené. |
| Geometrické podmínky | Pokročilé | Ano | `project_list_constraints`, `project_add_constraint`, `constraint_solve` | Omezení neověřují úplnost skenu ani fyzickou vůli. |
| Validace kandidáta | Ano | Ano | `cad_validate` | Ověřuje CAD geometrii; není to schválení k výrobě. |
| Výslovné potvrzení kandidáta | Ano | Ano | `cad_confirm` | Potvrdí jen hash právě ověřeného platného BREP. Uložení je auditní událost; potvrzení není certifikace ani schválení výroby. |
| Soubory a exporty | Ano | Ano | `cad_get_artifact`, `cad_export_bundle`, `cad_export_dxf`, `cad_export_metrology_report` | Výstup je místní cesta. Metrologický přehled vyžaduje uložená data odchylek a není certifikát. |
| Bezpečné čištění skenu a souměrnost | Ano, volitelné | Ano | `manual_fixture_region_propose`, `fixture_removal_propose`, `scan_cleaning_resume`, `scan_cleaning_status`, `scan_cleaning_confirm`, `symmetry_repair_propose` | Nástroje jsou v inventáři této relace. Návrh stojanu a souměrnosti, neznámé oblasti, uživatelské potvrzení a nový ověřený kandidát se stále musí ověřit jako celý živý tok. |

První návrh z otevřené sítě se může uložit jako `OPEN_SURFACE`: hranice a topologie se ověřují a díry se automaticky neuzavírají. Odchylka po případném zjednodušení je vzorkovaný odhad. Pokud bezpečné zachování podkladu nelze ověřit, návrh se nepublikuje. Fotografie se při výpočtu povrchu automaticky nevyhodnocují.

Orientační bodový náhled rotačního doplnění odhaduje výšku a poloměr shodou mediánů dostupných sektorů; sektor s hustším vzorkováním nemá vyšší váhu. Jde o náhled odvozených bodů, nikoli o obecnou rekonstrukci rotačního profilu nebo důkaz souměrnosti.

U návrhu odstranění stojanu lze zadat nebo přes `scan_cleaning_resume` změnit `excluded_regions`: nejvýše 32 oblastí se středem `center: [x, y, z]` a kladným `radius`, vše v potvrzených milimetrech rámce zdrojového skenu dílu. Chráněné body a dotčené plochy se vyloučí. `mesh_review.after_preview` je omezený vzorek výsledku a nových otevřených hran; shoda ploch i spojení přesně shodných vrcholů jsou předpoklady. Výběr ploch nezohledňuje jednotlivá vyloučení bodů. Pro vytvoření podle ploch agent předá `confirmed: true` a přesný `mesh_mask_sha256` ze zkontrolovaného návrhu; při změně návrhu nebo revize se potvrzení odmítne.

Každý výsledek `scan_cleaning_resume` určený ke kontrole nese `proposal_sha256` a `proposal_revision`. `scan_cleaning_confirm` vyžaduje jejich přesné hodnoty i aktuální `expected_revision`; změněný návrh, chybějící hash nebo zastaralá revize kandidáta nevytvoří. `mesh_mask_sha256` zůstává navíc povinný pro potvrzení výběru ploch.

Bez samostatného skenu stojanu lze použít `manual_fixture_cut_suggest` k orientačnímu návrhu hranice podle zesíleného konce a `manual_fixture_cut_propose` k náhledu zadané roviny. Jde o ruční výběr části skenu, nikoli rozpoznání stojanu: výběr může obsahovat díl. Plochy dotýkající se hranice nebo chráněné oblasti se ponechají; zakrytý povrch zůstává neznámý. `scan_cleaning_resume` změní bod, směr nebo chráněné oblasti. Nový kandidát vznikne pouze po výslovném potvrzení přesné `mesh_mask_sha256` návrhu; původní sken a starší kandidáti zůstávají zachováni. Automatický návrh může při nejednoznačnosti vrátit otázku.

Zrcadlový návrh může pro STL/OBJ vrátit `mesh_review` se vzorkem odražených ploch. Kontrola konzervativně vynechá možné překryvy a chráněné oblasti a porovná omezený vzorek povrchu; skóre shody není jistota ani měření. `PREVIEW_ONLY` nelze potvrdit jako CAD. Pokud je měřítko potvrzené, shoda dostačující a výsledná síť má nejvýše 25 000 ploch, `REVIEW_REQUIRED` obsahuje porovnání a `mesh_mask_sha256` pro výslovné potvrzení; doplněný povrch je odhad a nenaskenovaná místa zůstávají neznámá. Vstup může mít nejvýše dva miliony ploch; nad 20 000 se před návrhem zjednoduší jen při zachování topologie, otevřených hran a chráněných ploch. Návrh se pak znovu kontroluje proti původní síti a odchylka zjednodušení je pouze odhad ze vzorku. Při změně měřítka je nutné připravit nový návrh.

`symmetry_repair_propose(mode="MIRROR_CROSS")` navrhne dvě kolmé zrcadlové roviny a porovná čtyři části jejich odrazy; nejde o předpoklad čtvrtotáčkové rotační souměrnosti. Vrací střed, směry, počty a orientační shodu jednotlivých částí. Agent může návrh upravit přes `scan_cleaning_resume` pomocí `cross_origin`, `normal_u`, `normal_v` a chráněných oblastí. Při slabé shodě nebo nevyvážených částech vrátí otázku. **Společný model všech čtyř částí tento režim zatím nevytváří.**

Pole `consensus` počítá jednoznačně spárované čtveřice vzorků ze všech čtyř částí a vrací omezený náhled jejich mediánu. Body bez jednoznačného protějšku zůstávají nezpracované; chráněné oblasti se do návrhu nezahrnují. Jde o orientační vzorky, nikoli opravenou síť nebo důkaz chybějícího povrchu. Pole `repair_available` zůstává `false`.

Pokud se jednoznačně shodují tři části a ve čtvrté chybí odpovídající vzorek, `partial_group_count` a omezené `partial_preview_points` označí pouze možné umístění. Může jít o záměrnou asymetrii či zakrytý povrch; tyto body se nevkládají do sítě a nejsou důkazem povrchu. Chráněné zdrojové i cílové oblasti návrh vylučují.

## Funkce dostupné jen ve Studiu nebo přes API

| Funkce | Dostupnost | Stav |
|---|---|---|
| Interaktivní 3D náhled skenu a CAD překryvu | Studio a API náhled | MCP vrací ověřené cesty k souborům, ne 3D ovládání. |
| Živý proud událostí | API stream | MCP nabízí stránkovaný `project_get_events`. |
| Založení a řízení workflow | Studio a API | `workflow_create`, `workflow_get_status`, `workflow_pause`, `workflow_resume`, `workflow_cancel`. Primární tok stále začíná přes `scan_to_cad`. |
| Správa AI modelů a obecná interpretace skenu | Studio a API | Nejsou přímými MCP nástroji. MCP zpřístupňuje pozorování projektu a návrh rekonstrukce, ne obecnou správu modelů; dostupnost místního modelu tím není zaručena. |
| Návrh opravy parametrů CAD | Studio a MCP | `cad_repair_propose` vrací pouze návrh. Při chybějících nebo neplatných rozměrech vyžádá doplnění; kandidát nemění ani nestaví. Aplikace návrhu vyžaduje potvrzené rozměry a samostatné `cad_rebuild`. |
| Záloha celého pracovního prostoru | API a CLI | MCP ji nenabízí; export zahrnuje všechny projekty a vyžaduje samostatnou kontrolu cíle a ochrany archivu. |
| Integrovaný terminál Studia | Studio a lokální API WebSocket | Není MCP nástroj. Kódovací agent používá vlastní schválený terminál. |

## Ověřené hranice

- MCP běží jako lokální stdio proces. Pro sdílení projektů musí Studio i MCP dostat stejnou cestu `--data-dir`.
- MCP exporty zůstávají na místním disku a vracejí cestu, identifikátor kandidáta a SHA-256.
- Rozsah MCP nástrojů není úplná parita REST API. Tabulka výše označuje aktuální rozdíly; API-only funkce se nemají vydávat za dostupné v MCP.
- Zelená B-Rep validace potvrzuje jen geometrickou validitu uloženého CAD modelu. Neznamená nezávislou kontrolu rozměrů, fyzickou certifikaci ani souhlas uživatele s výrobou.
