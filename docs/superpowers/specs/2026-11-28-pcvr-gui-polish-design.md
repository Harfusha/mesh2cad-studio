# Design: Čitelné Scan2CAD PCVR rozhraní

Datum: 2026-11-28  
Stav: návrh k potvrzení

## Záměr

Učinit první obrazovku Scan2CAD VR čitelnou a vizuálně ucelenou v Quest simulátoru i headsetu. Zachovat passthrough, aby fyzický díl a pracovní plocha zůstaly viditelné.

Současný výchozí proužek má 520×165 px a je posunutý od středu; plný panel se otevírá až tlačítkem Tools. UI používá starý vestavěný font, drobné popisky a mnoho anglických názvů.

## Přístupy

1. **Čitelný kompaktní HUD, doporučený.** Větší a vyvážený stavový panel v dolní střední části obrazu; jasně ukáže projekt, fázi, stav a hlavní další krok. Tlačítko Studio otevře celý ovládací panel. Zachová volný pohled na díl.
2. **Plný panel stále otevřený.** Všechny akce jsou ihned vidět; při passthrough ale trvale zakrývá okolí a díl.
3. **Pouze zvětšit stávající proužek.** Nejrychlejší změna, ale neřeší hierarchii, typografii ani matoucí anglické popisky.

Volím přístup 1, protože udrží díl viditelný a přitom opraví problém s drobným, odsunutým UI.

## Návrh

- Ponechat kompaktní režim při spuštění, ale zvětšit jeho čitelnou plochu a umístit ji záměrně blízko středu dolní části výhledu.
- Sestavit hierarchii: Scan2CAD a projekt, aktivní fáze, krátký stav, primární akce a sekundární tlačítko Studio.
- Sjednotit tmavé pozadí, tyrkysovou akcentní barvu, stavy připraveno/probíhá/chyba, okraje, mezery a velikosti tlačítek. Použít čitelný font dostupný v Unity bez nové závislosti.
- Přeložit viditelné fáze, tlačítka a běžné stavy do krátké češtiny. Zachovat přesné chybové kódy a technická varování.
- U plného panelu seskupit ovládání podle fáze a účelu, zlepšit rozestupy a odlišit potvrzovací akce.
- Zachovat vazby tlačítek, OVRInput, workflow, stavové informace a bezpečnostní kontroly. Neměnit rekonstrukční logiku ani geometrii.

## Přijetí

- Výchozí HUD je na snímku ze simulátoru čitelný a není drobným proužkem u okraje.
- Kompaktní režim nepřekryje střed pracovní plochy; plný panel lze otevřít a zavřít ovladačem.
- Viditelné názvy a běžné stavy jsou česky, jednotné a čitelné.
- Existující akce a varování zůstávají napojené na stejné operace.
- Dostupná validace PCVR projektu projde; screenshot simulátoru se zkontroluje. Chování na headsetu zůstává samostatným runtime ověřením.

## Omezení

Simulátor zatím ukazuje téměř černý prostor a malý panel. GUI automatizace vrací nesprávné souřadnice kliknutí a Hub odmítl novou relaci. Po implementaci je potřeba znovu ověřit simulační obraz; skutečný headset nelze prokázat screenshotem editoru.
