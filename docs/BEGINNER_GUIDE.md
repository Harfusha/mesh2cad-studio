# Scan2CAD — Příručka pro začátečníky (Beginner Guide)

Tento průvodce vás provede základním pracovním postupem v aplikaci **Scan2CAD Studio** od prvního importu skenu až po export parametrického CAD modelu ve formátu STEP (§S2C-131).

---

## 1. Tři kroky k prvnímu CAD modelu

### Krok 1: Nahrání skenu (Upload)
1. Spusťte Scan2CAD Studio (přes ikonu na ploše nebo zástupce v nabídce Start).
2. Na úvodní obrazovce vyberte možnost **Nový projekt** (New Project).
3. Přetáhněte (Drag & Drop) nebo vyberte soubor skenu:
   - Podporované formáty: **PLY** (binární/ASCII), **STL**, **OBJ**.
   - Maximální velikost souboru: 128 MiB (až 500 000 bodů nebo 2 000 000 trojúhelníků).
4. Sken se okamžitě zobrazí ve 3D náhledu. Originální soubor zůstává neměnný (immutable).

### Krok 2: Měřítko a kalibrace (Scale & Calibrate)
1. Scan2CAD nikdy nehádá fyzické rozměry. Pokud sken nemá explicitně ověřené jednotky, systém vás vyzve k potvrzení měřítka.
2. Zvolte známou vzdálenost na součásti (např. referenční prvek nebo celkovou délku v mm).
3. Zadejte hodnotu a potvrďte. Všechny vnitřní výpočty pracují v **milimetrech (mm)**.

### Krok 3: Rekonstrukce a export (Reconstruct & Export)
1. Klikněte na **Spustit rekonstrukci** (Run Reconstruction).
2. Systém automaticky analyzuje geometrické entity (roviny, válce, otvory, obrysy).
3. Po dokončení se zobrazí **Kandidát ke kontrole** s klasifikací stavu:
   - `VALID_BREP`: Uzavřené těleso (solid), připraveno k potvrzení.
   - `OPEN_SURFACE`: Otevřená skořepina (vyžaduje kontrolu nebo doplnění).
4. Po schválení kandidáta klikněte na **Exportovat STEP** (`model.step`). Model je plně kompatibilní s běžnými CAD systémy (SolidWorks, Inventor, Fusion 360, FreeCAD).

---

## 2. Rozhraní aplikace (Basic Mode)

Scan2CAD Studio nabízí zjednodušený režim pro základní úlohy:
- **3D Viewer**: Otáčení (levé tlačítko myši), posun (pravé tlačítko myši / Shift + myš), zoom (kolečko myši).
- **Stavový panel**: Zobrazuje název projektu, revizi, počet nahraných skenů a stav validace.
- **Výsledkové karty**: Zobrazují objem součásti v mm³, počet solidů a výsledek přenosu (roundtrip).

---

## 3. Časté dotazy začátečníků

- **Co znamená stav OPEN_SURFACE?**  
  Sken neobsahuje kompletní uzavřený povrch (chybí např. spodní strana). Model lze vyexportovat pro kontrolu, ale nejedná se o plnohodnotné těleso (solid).
- **Proč systém vyžaduje potvrzení měřítka?**  
  Různé skenery ukládají data v různých jednotkách (mm, cm, palce, metry). Scan2CAD chrání uživatele před výrobou dílů ve špatné velikosti (fail-closed princip).
- **Kde jsou uložena má data?**  
  Data projektů se ukládají lokálně do uživatelského profilu: `%USERPROFILE%\.scan2cad-recovery`. Data nikdy neopouštějí váš počítač.
