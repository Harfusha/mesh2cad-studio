# Scan2CAD Studio — příručka pro pokročilé

Základní cestu **Add scans → Prepare → Build → Review & export** popisuje
[příručka pro začátečníky](BEGINNER_GUIDE.md). Tato stránka vysvětluje pokročilé
nástroje a jejich hranice. Výchozí UI je anglické, češtinu lze zvolit v horní liště.
Nástroje hledejte přes **Find a tool** (`Ctrl+K`) nebo **More tools for this step**.

## Vstupy, jednotky a souřadné rámce

Studio importuje PLY, OBJ a STL. Fyzické měřítko musí být doložené; souřadnice
skenu, kalibrované milimetry a rámec dílu nejsou zaměnitelné. Náhled, registrace,
měření i rekonstrukce musí používat odpovídající zdroj a jeho kalibraci.

Pevná registrace `SCAN_CALIBRATED → PART_LOCAL` je samostatné potvrzení orientace
a polohy. Uživatelské potvrzení není nezávisle změřená nejistota; ručně zadaný
rámec se tak nesmí prezentovat jako metrologicky ověřený. Změna již uložené pevné
registrace vyžaduje nový import zdroje.

Sdílené konstanty importu jsou 128 MiB na soubor, 500 000 bodů/vrcholů a
2 000 000 trojúhelníků. Konkrétní parser uplatňuje odpovídající limity; například
binární STL může být deterministicky vzorkované. Podporované varianty a podmínky
jsou v [importers.py](../scan2cad_recovery/importers.py); HTTP import používá
stejné limity a kontrolu obsahu v [routes/scans.py](../scan2cad_recovery/routes/scans.py).
Nezaměňujte počet bodů zobrazovaných v náhledu s limitem zdrojového souboru.
Kolečko myši a klávesy `+` / `-` přibližují kameru při práci v 3D náhledu.
Zkratky s `Ctrl` nebo `Cmd` zůstávají k dispozici pro zoom prohlížeče.

## Registrace více pohledů

1. Importujte pohledy stejné součásti a potvrďte jejich jednotky.
2. Vytvořte návrh zarovnání a zkontrolujte překrytí, pozice a případné nejasnosti.
3. Pokud je to potřeba, použijte **Adjust scan positions** a porovnejte upravený
   náhled s předchozí polohou.
4. Potvrďte konkrétní návrh. Potvrzení vytváří odvozený společný zdroj; originální
   skeny zůstávají dostupné.

Registrace používá rigidní transformace, nikoli nezávislé přepočítávání velikosti
jednotlivých dílů. Společné měřítko přenášejte pouze mezi skeny se skutečně shodnou
stupnicí. Nejednoznačné nebo nepřekrývající se části nevytvářejí důkaz společného
zarovnání. U návrhů respektujte aktuální revizi projektu a kontrolní hash;
zastaralý návrh po změně vstupů znovu připravte.

Implementace a kontrakt potvrzení:
[multiscan_workflow.py](../scan2cad_recovery/multiscan_workflow.py) a
[multiscan_registration.py](../scan2cad_recovery/multiscan_registration.py).

Rozpracované adaptivní úlohy lze ovládat v panelu **Continue this project**.
Každý ovládací prvek uvádí zdrojový sken, stav a stabilní část ID workflow;
požadavky na pozastavení nebo zrušení se mohou provést až na bezpečné hranici
výpočetního kroku. Tyto akce nejsou potvrzením fyzické VR přejímky.

## Čištění, stojan a symetrie

Čisticí nástroje umožňují výběr oblastí, odlehlých bodů, odstranění stojanu a
návrhy založené na symetrii. Vždy nejprve porovnejte náhled s původním zdrojem.
Tenké stěny, žebra a hrany mohou připomínat šum; automatický filtr není důvodem je
bez kontroly odstranit.

Chráněné oblasti a změny polohy stojanu zadávejte ve správném kalibrovaném rámci.
Potvrzené čištění vytváří odvozený zdroj. Obnovení rozpracovaného návrhu nebo
otevření dřívějšího zdroje není obecný rollback celé SQLite databáze.

Zrcadlení a rotační doplnění vyjadřují předpoklad o součásti. Dopočtené oblasti
zůstávají odlišené od pozorovaných dat a nesmějí se započítat jako nezávisle
naskenovaný povrch. Podrobnosti:
[scan_cleaning.py](../scan2cad_recovery/scan_cleaning.py),
[cleaning_proposal.py](../scan2cad_recovery/cleaning_proposal.py) a
[symmetry_engine.py](../scan2cad_recovery/symmetry_engine.py).

## Fotografie a kontrola pokrytí

Referenční fotografie lze uchovat v projektu, označit na nich oblasti a spojit
je se skenem přes odpovídající 2D/3D body. Návrh kamery vyžaduje alespoň šest
platných dvojic; rozložení bodů a geometrie scény ovlivňují jednoznačnost řešení.

Před projekcí zkontrolujte reprojekční chybu a upozornění a potvrďte konkrétní
návrh polohy kamery. Potvrzení se váže na vstupy, revizi a hash; po jejich změně
nelze použít staré schválení. Projekce anotací označuje pozorované a nejisté
oblasti, sama nevytváří schválený CAD ani nedokazuje přesnost skeneru.
Viz [photo_pose_review.py](../scan2cad_recovery/photo_pose_review.py) a
[photo_projection.py](../scan2cad_recovery/photo_projection.py).

## CAD kandidáti, úpravy a výstupy

Rozlišujte parametrického kandidáta s historií, otevřený povrch a tessellovanou
reprezentaci. Podporovaná operace v CAD compileru neznamená, že ji systém umí
spolehlivě automaticky rozpoznat z libovolného skenu.

Při úpravě podporovaného kandidáta otevřete návrh změny a zkontrolujte konkrétní
parametry. Potvrzení vytváří potomského kandidáta. Synchronizovaný výběr mezi
stromem prvků, CAD plochou a bodem skenu vyžaduje známou vazbu, jednotky a rámec;
u nejednoznačné plochy nebo čistě síťového výstupu nemusí být dostupný.

Stahujte jen artefakty připojené ke konkrétní verzi. STEP může obsahovat různé
reprezentace; STL je síť a DXF je 2D výstup. Přiložený Python soubor nebo CAD IR
posuzujte podle jeho skutečného obsahu. Zkontrolujte výsledky geometrické validace
i odchylky vůči skenu. Stav `VALID_BREP` sám o sobě není výrobní schválení ani
fyzická certifikace.

U SMART rekonstrukce může po změně hranice nebo topologie při shlukování voxelů
následovat jeden pokus o kvadrickou redukci na CPU. Pokus používá původní síť a
stejné kontroly geometrie. Když projde, `mesh_simplification` v CAD IR a validaci
uvádí použitý backend a důvod přechodu. Výsledný STEP stále vyžaduje kontrolu.

## CPU, CUDA a lokální modely

SMART úlohu lze pozastavit nebo zrušit během tvorby tělesa i STEP validace;
ostatní fáze zastaví na bezpečné hranici. **Resume job** použije poslední
platný checkpoint, pokud je dostupný, jinak začne ze zdroje. Přerušená fáze
se při pokračování provede znovu a sama o sobě nepublikuje kandidáta.

Windows GPU extra používá PyTorch/CUDA. CadQuery/OpenCASCADE pracuje na CPU;
Rust geometry core zrychluje vybrané výpočty na CPU. Aktuální distribuční lock je
Windows/Python 3.11 s volitelným zdrojovým extra `gpu` a PyTorch CUDA 13.0.
Scheduler obsahuje detekci MPS/Metal; ta sama neznamená podporovaný macOS release
ani ověřenou akceleraci všech výpočtů na Apple Silicon.

Runtime kontrola zjišťuje použitelnost CUDA. Scheduler používá rezervace VRAM
pro spolupracující procesy a u podporovaných operací může zvolit CPU. Neřídí
alokace libovolné jiné hry, Ollamy ani ostatních aplikací, takže rezervace
negarantuje, že nikdy nedojde k vyčerpání paměti. Rozhodující je report konkrétní
operace. `SCAN2CAD_FORCE_CPU=1` slouží k vynucení CPU tam, kde je tato runtime
politika respektovaná.

Lokální jazykový nebo vision model je oddělená volitelná součást. Nastavení UI
nabízí kontrolu dostupnosti; registrace modelu není důkaz jeho instalace či
ověřeného digestu. Případná nedostupnost nebo explicitně odmítnutý model se musí
zobrazit ve výsledku. Viz [offline modely](OFFLINE_MODELS_MANIFEST.md),
[gpu_runtime.py](../scan2cad_recovery/gpu_runtime.py) a
[gpu_scheduler.py](../scan2cad_recovery/gpu_scheduler.py).

## MCP a automatizace

MCP používá samostatný entry point. Z kořene připraveného checkoutu:

```powershell
uv run --locked python -m scan2cad_recovery.mcp_server --transport stdio --data-dir ./.local-workspace
```

Ekvivalentním instalovaným příkazem je `scan2cad-mcp`. Zabalený launcher
`scan2cad-server.exe` nemá přepínač `--mcp`; nesměrujte jím klienta MCP.
Pro sdílení projektů s GUI nastavte stejný datový adresář.

Začněte nástrojem `scan2cad_server_status`, ověřte identitu běžícího modulu a
použijte jeho skutečné `tools/list` schéma. K dostupným cestám patří
`scan_import`, `scan_set_scale`, `multiscan_propose`, `multiscan_confirm`,
`scan_to_cad`, `cad_validate`, `cad_confirm` a `cad_get_artifact`.
Schválení, parametry a revize vždy vycházejí z kontraktu daného nástroje; agent
nesmí automaticky potvrdit domnělé měřítko nebo změnu kandidáta.

Úplný průvodce schopnostmi je v [MCP_CAPABILITY_MATRIX.md](MCP_CAPABILITY_MATRIX.md).
Pro integraci HTTP, CLI a nových modulů použijte
[INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md). Quest/PCVR má
[samostatný návod](../pcvr/README.md) i vlastní akceptaci.

