# Scan2CAD Studio — příručka pro začátečníky

Scan2CAD Studio převádí sken na CAD kandidáta, který následně zkontrolujete.
Výsledkem může být parametrické těleso, otevřený povrch nebo tessellovaný STEP.
Přípona `.step` sama o sobě neznamená editovatelný solid ani schválení pro výrobu.

Pro instalaci nebo spuštění ze zdrojů použijte
[průvodce Windows](WINDOWS_CLEAN_INSTALL_GUIDE.md). Stejné Studio lze otevřít v
nativním desktopu i v prohlížeči připojeném k lokální službě.

## Orientace v rozhraní

Výchozí jazyk nového nastavení je **English**. Přepínačem **Language** v horní
liště zvolíte **Čeština**; uložená volba se použije při příštím otevření ve stejném
prostředí. Následující návod používá anglické názvy z výchozího rozhraní.

| Místo | Co zde najdete |
|---|---|
| **Projects** | Vytvoření, vyhledání a otevření projektu pro konkrétní součást |
| **Workspace** | 3D náhled a čtyři kroky průvodce |
| **Sources & versions** | Zdrojové skeny, uložené modely a rozpracované návrhy |
| **More tools for this step** | Pokročilé nástroje dostupné v právě otevřeném kroku |
| **Find a tool** / **Ctrl+K** | Vyhledání nástroje bez procházení všech panelů |
| **Settings** | Nastavení a ověření dostupnosti lokálního AI asistenta |

Vytvořte projekt pomocí **Create project**. Pro další práci lze otevřít již
uložený sken nebo kandidáta; původní sken není potřeba znovu importovat.
V panelu **Continue this project** najdete rozpracované adaptivní úlohy podle
názvu skenu a stavu. Podle stavu lze běh pozastavit, obnovit nebo zrušit;
během odesílání požadavku jsou ovládací prvky dané úlohy dočasně vypnuté.

## 1. Add scans — přidejte sken

1. Zvolte **Choose a scan or drop it here** a vyberte `.ply`, `.obj` nebo `.stl`.
2. Počkejte na dokončení importu a zkontrolujte náhled i rozměry. Limit souboru je
   128 MiB; další limity geometrie a stav služby může aplikace uvést u importu.
3. Více pohledů stejné součásti lze přidat do jednoho projektu. Před pokračováním
   zkontrolujte jejich zarovnání v **Review scan alignment**. Teprve
   **Confirm alignment & continue** vytvoří odvozený společný zdroj.

Původní soubory se zachovávají. Náhled může používat zjednodušené zobrazení;
chybějící část v náhledu není automaticky důkazem, že se ztratila v originálu.
Podrobnosti a limity vstupů uvádí [technická příručka](EXPERT_GUIDE.md).

## 2. Prepare — potvrďte měřítko

Vyberte jednotky použité při exportu ze skeneru: **mm**, **cm**, **m** nebo **in**.
Potom zkontrolujte velikost dílu a potvrďte **Confirm scale & continue**.

Pokud používáte **Use a measured dimension**, pole přijímá **milimetry na
jednotku skenu**, nikoli samotnou skutečnou délku. Například vzdálenost 10 jednotek
ve skenu, kterou jste změřili jako 100 mm, znamená koeficient `100 / 10 = 10`.
Doplňte popis fyzicky ověřené reference. Přibližný odhad velikosti nenahrazuje
kalibraci.

V úzkém okně se nejprve zobrazí aktuální krok. Tlačítka **Show 3D view** a
**Back to current step** přepnou mezi náhledem a úlohou bez změny zdrojů.
Pokud se výměna skenu nezdaří, zůstane vybraný původní sken a rozpracované
měřítko. Po chybě můžete vybrat soubor znovu.

V doplňkových zdrojích lze připojit referenční fotografie a další skeny.
Fotografie v tomto průvodci slouží jako vizuální reference; samy neurčují měřítko
ani nemění geometrii. Při přidání dalších skenů potvrďte společné měřítko pouze
tehdy, když skutečně používají stejnou stupnici.

Čištění skenu a doplnění symetrie jsou volitelné návrhy ke kontrole. Nechte
neznámá nebo zakrytá místa označená jako neznámá; dopočtená plocha není měření.

## 3. Build — vytvořte kandidáta

Spusťte sestavení pomocí **Build model**. Sledujte průběh jednotlivých fází a
případné otázky k chybějícím údajům. Zpřístupněná tlačítka umožňují úlohu pozastavit,
zrušit nebo zkusit znovu.

**Build queued** označuje čekání ve frontě. Při **Build failed** zkontrolujte
důvod a pomocí **Retry build** spusťte nový pokus.
Pokud zjednodušení změnilo hranici, strukturu sítě nebo mezeru mezi jejími
částmi, zkuste ověřenou síť s menším počtem ploch a zachovanými detaily.

Pozastavení nebo zrušení může chvíli trvat. Úloha se zastaví bezpečně.
**Resume job** pokračuje z posledního uloženého kroku, pokud je dostupný;
jinak zpracování začne znovu ze zdrojových dat. Před opakováním po chybě
zkontrolujte zobrazený důvod a aktuální zdroje projektu.

## 4. Review & export — zkontrolujte a exportujte

1. Porovnejte **Scan** a **Model** ve 3D náhledu.
2. Otevřete **Quality checks** a **Measurement details**. Zkontrolujte typ
   reprezentace, stav měření, odchylky a chybějící oblasti.
3. Stáhněte dostupný výstup v části **Export**. Nabídka závisí na artefaktech
   konkrétního kandidáta; ne každý kandidát má všechny formáty.
4. Výstup otevřete v cílovém CAD programu nebo sliceru a ověřte jednotky,
   rozměry a očekávanou geometrii.

**OPEN_SURFACE** znamená otevřený povrch, který nelze považovat za uzavřené B-Rep
těleso pro výrobu. Ani validní uzavřené těleso nepotvrzuje shodu s fyzickou
součástí. Výpočetní metrologie a vizuální kontrola nenahrazují nezávislé měření.

Volitelný asistent může navrhnout změnu rozměrů podporovaného kandidáta. Nejprve
zkontrolujte **Change proposal**; až **Confirm and create a new candidate**
vytvoří novou verzi. Dostupnost asistenta závisí na lokálním modelu a podporovaném
typu kandidáta.

## Uložení práce, záloha a další postup

Projekty jsou v lokálním pracovním adresáři. Výchozí cesta je
`%USERPROFILE%\.scan2cad-recovery` na Windows, ale nastavení `SCAN2CAD_DATA_DIR`
nebo parametr `--data-dir` ji mohou změnit. U ukázky s
`--data-dir ./.local-workspace` jsou data v daném checkoutu.

Před zálohováním dokončete nebo zastavte běžící úlohy. Nástroj **Back up all
projects** stahuje archiv celého pracovního prostoru; tato GUI záloha není
šifrovaná. Obnova se provádí offline příkazem do nového adresáře po zastavení
serveru. Postup najdete v [řešení potíží a zálohách](TROUBLESHOOTING_AND_FAQ.md).

Pro pokročilé úpravy pokračujte [příručkou pro experty](EXPERT_GUIDE.md).
Pro Quest/PCVR použijte samostatný [PCVR návod](../pcvr/README.md); běžný browser
náhled není headsetová aplikace.

