# Přejímka rozhraní Scan2CAD Studio a Quest/PCVR

1. prosince 2026 · Windows · čeština a angličtina

Studio jsem prošel v Chromiu nad lokálním serverem. Uložený soupis pokrývá 25 stavů a 1 274 výskytů ovládacích prvků včetně názvů, dostupnosti a možností výběru. Prvky, které se opakují ve více stavech, mají samostatný řádek pro každý z nich. Ve vzorku jsem nenašel horizontální posun stránky, chybějící názvy viditelných ovládacích prvků ani odkazy ARIA na neexistující prvky. Rozbalené panely sloužily k inventuře. Složitější operace ověřují jednotlivé scénáře.

## Studio

| Obrazovka nebo nástroj | Co bylo prověřeno | Důkaz |
| --- | --- | --- |
| Navigace, jazyk a hledání nástrojů | Hlavní navigace, změna jazyka bez ztráty rozpracované práce, zkratka Ctrl+K, šipky, Enter a Escape, prázdné výsledky, nedostupné nástroje, návrat fokusu | Chromium, CZ a EN, úzké rozložení |
| Projekty | Prázdná knihovna i knihovna s projekty, založení, vyhledávání, otevření a obnovení seznamu, zachování aktivního projektu, opakování po chybě, duplicitní odeslání | Chromium a lokální API. Chyby API byly vyvolány řízeně |
| Pracovní prostor | Čtyři kroky a jejich podmínky, nápověda, panel skenů a verzí, výběr skenu/modelu, načtení uložené verze, návrat do rozpracované práce | Chromium a lokální API |
| Přidání skenů | Výběr souboru, nahrání, změna zdroje, souhrn geometrie, další pohledy, shodné měřítko, náhled zarovnání, ruční posun, potvrzení, zrušení, zachování originálů | Chromium a lokální API. Část kombinací využívá připravené skeny |
| Příprava a měřítko | mm, cm, m a in, vlastní faktor, výpočet ze dvou délek, fyzická reference, neplatná čísla, změna hodnot, klávesnice, potvrzení samostatně před vytvořením modelu | Chromium. Hodnotu měřítka test čte zpět z API |
| Fotky a zarovnání | Referenční fotky, porovnání, editor oblastí, párování bodů, odhad kamery, projekce, kalibrace podle referencí, rámec souřadnic | Porovnání v Chromiu. Inventura a zdrojová kontrola variant. Úplný postup od odhadu kamery po projekci každé oblasti zůstává bez přejímky |
| Čištění | Samostatný sken přípravku, ruční rovina, obdélník a laso, ochrana oblastí a historie značení podle skenu, odlehlé body, zrcadlení a rotační symetrie, před/po, návrat k uloženému návrhu | Chromium, lokální API a řízené scénáře. Inventura každého režimu zvlášť |
| Vytvoření modelu | Průběh, přerušení, pokračování, zrušení, opakování, volba tvaru, parametry, ochranný rám, omezení, vlastní definice CAD a kompilace | Skutečná CPU rekonstrukce a porovnání s uloženým výstupem. Browser scénáře kombinují skutečné běhy a řízené odpovědi. Výpočet na všech kombinacích GPU a tvarů zůstává bez přejímky |
| 3D náhled | Sken, model, porovnání, orientace, reset, foto, měření, vrstvy, barevné mapy, ohraničení neznámých chráněných oblastí, změna výběru a obnovení náhledu | Chromium a izolovaný test WebGL s náhradním kontextem. Nezávislé srovnání ovladačů GPU nebylo součástí ověření |
| Kontrola a export | Stav geometrie, důvod nedostupného schválení, podrobnosti měření, otevřený povrch a chybějící plochy, exporty, obnova modelu po novém otevření, kód modelu a návrhy úprav | Skutečný STEP, stažení a opětovné načtení. Nabídka dalších formátů podle stavu modelu. Ochranu proti opožděné odpovědi asistenta pokrývá řízený scénář |
| Nastavení | Stav a inventář AI, zálohování, terminál, diagnostika, jazyk, malé okno | Chromium. AI scénáře používají řízené odpovědi. Terminál ověřen s vypnutou službou a s reálným lokálním ConPTY. Záloha má vlastní browser scénář |

Katalog nástrojů obsahuje 31 položek. U nástrojů jsem kontroloval otevíraný panel, krok, vstupní podmínky a dostupnost. Stav pro nedostupný nástroj a samotný výpočet mají samostatné scénáře. Základní posouzení přístupnosti zahrnuje názvy, fokus, klávesnici, stavy a šířku 320 px. Tohle ověření neobsahuje přejímku čtečkou obrazovky.

## Quest a PCVR

Unity 6000.5.4f1 vykreslilo 40 kombinací. Každý ze čtyř kroků má v obou jazycích kontrolu dvou stránek nástrojů, diagnostiky, kompaktního panelu a zápěstní nabídky. Soupis zachycuje 504 výskytů tlačítek ve stavech dostupné a nedostupné. Pro každý výskyt editor ověřil popisek a barvu podle stavu tlačítka. V daných stavech žádný z měřených textů nepřesáhl výšku své plochy.

| Krok nebo plocha | Prověřené prvky |
| --- | --- |
| Přidání zdrojů | Výběr projektu, obnovení katalogu, přechod do Studia, vstup do snímání, živé a offline snímání, potvrzení pozorování |
| Příprava | Volba jednotek, potvrzení měřítka, čištění štětcem, ochrana povrchu, měření, poloměr, snímání bodu a kalibrace přípravkem |
| Vytvoření modelu | Analýza, akce pro návrh, přechod do kontroly, úprava plochy, detail náhledu, fronta úloh, potvrzení zásahu do úlohy |
| Kontrola a export | Přepínání skenu a modelu, orientace, přiblížení, měření, mapa odchylek, export STEP/STL |
| Kompaktní a zápěstní panel | Popisek kroku, dostupnost hlavní akce, otevření pracovního prostoru, vrácení úpravy, jazyk, návrat do plného panelu |
| Diagnostika a schválení | Stránkování, návrat k návrhu, podmínky pro potvrzení po zobrazení obsahu, oddělení od jiného projektu a revize |

Stav tlačítek a textů je z editoru se syntetickým projektem. Část ovládacích podmínek pokrývá 80 statických testů PCVR. Výběr projektu, katalog, náhledy, pozorování a snímání na straně serveru pokrývá 30 integračních testů Quest API. V Unity prošlo i otevření návrhu schovaného za diagnostikou bez posunu stránky nebo změny návrhu. V prostředí se fyzický Quest neobjevil. Přejímka kamer, passthrough, párování, ovládání laserem, gest, fyzické kalibrace a spuštěného klienta Quest/PCVR zůstává otevřená podle protokolu v [QUEST_PCVR_ACCEPTANCE.md](QUEST_PCVR_ACCEPTANCE.md).

## Opravené nedostatky

| Zjištění | Oprava |
| --- | --- |
| Úprava délky po výpočtu nechala k potvrzení původní faktor. | Změna vstupu zruší dřívější výpočet. Ručně zadaný faktor se zachová. |
| Pole terminálu působilo připraveně před připojením. Chyba se přepsala na stav odpojení. | Pole a tlačítko se zpřístupní po připojení. Selhání zůstane čitelné a obsahuje další krok. Stav a popisek se překládají. |
| Pole asistenta a editor Pythonu spoléhaly na zástupný text. Předvolby měřítka neměly název skupiny. | Doplněné názvy ovládacích prvků a vazba skupiny na popisek fungují v obou jazycích. |
| Přehled otevřeného povrchu opakoval nadpis. Samostatný důvod nedostupného schválení neuváděl typ geometrie. | Přehled říká, kde chybí podklady a jak pokračovat. Důvod schválení i popis skriptu fungují samostatně. |
| Nápověda při hledání popisovala jen klávesnici. | Kratší text pokrývá přímý výběr i klávesnici. |
| Tlačítka VR odlišovala nedostupnou akci hlavně pozadím. | Ztlumený popisek mění stav spolu s tlačítkem v plném, kompaktním i zápěstním panelu. |

## Důkazy a omezení

- Závěrečný běh v Chromiu prošel celý. Z 116 scénářů prošlo 79 v sadě průvodce, projektů a uložených modelů a 37 v sadě specializovaných nástrojů. Bez selhání a bez přeskakování.
- První běh z původních 115 scénářů měl 109 průchodů, pět selhání a jedno přeskočení. Přeskočený test WebGL potřeboval cestu k dostupnému Chromiu. Dva dočasné výpadky čekání na nahrání skenu a návrh čištění se v závěrečném běhu neopakovaly.
- 168 JavaScript testů, 80 statických testů PCVR, 30 integračních testů Quest API, TypeScript kontrola a kontrola mezer v diffu.
- `studio-controls.csv` obsahuje ovládací prvky viditelné v každém zachyceném stavu. `browser-inventory.json` přidává skryté prvky, předvolby výběru a kontrolu odkazů ARIA. `quest-matrix.txt` obsahuje stav každé akce v matici Unity. Snímky obrazovek doplňují průchod Studiem i panely VR.
- Ukázková geometrie pochází ze syntetických skenů. Přesnost na fyzickém dílu, odezva skutečného lokálního modelu AI a interakce v headsetu zatím nemají přejímku.
