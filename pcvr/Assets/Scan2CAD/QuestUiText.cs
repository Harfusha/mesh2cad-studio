using System;
using System.Collections.Generic;
using System.Globalization;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    /// <summary>Local UI preference. Protocol values and diagnostic payloads stay unchanged.</summary>
    public static class QuestUiText
    {
        public const string PreferenceKey = "scan2cad.ui.language";
        private static string language;
        public static event Action Changed;
        public static string Language
        {
            get
            {
                if (language == null) language = NormalizeLanguage(PlayerPrefs.GetString(PreferenceKey, "en"));
                return language;
            }
        }
        public static CultureInfo Culture => CultureInfo.GetCultureInfo(Language == "cs" ? "cs-CZ" : "en-US");
        public static string NormalizeLanguage(string value) => value == "cs" ? "cs" : "en";
        public static void SetLanguage(string value)
        {
            string next = NormalizeLanguage(value);
            bool changed = Language != next;
            language = next;
            PlayerPrefs.SetString(PreferenceKey, next);
            PlayerPrefs.Save();
            if (changed) Changed?.Invoke();
        }
        public static void ToggleLanguage() => SetLanguage(Language == "en" ? "cs" : "en");
        public static string T(string key, params object[] arguments)
        {
            if (!Catalog.TryGetValue(key, out var values))
                throw new ArgumentException("Unknown VR translation key: " + key, nameof(key));
            string value = values[Language == "cs" ? 1 : 0];
            return arguments.Length == 0 ? value : string.Format(Culture, value, arguments);
        }
        public static string Number(float value, string format = "0.##") => value.ToString(format, Culture);
        private static readonly Dictionary<string, string[]> Catalog = new Dictionary<string, string[]>
        {
            { "measurement_tools", new[] { "Measurement tools", "Nástroje měření" } },
            { "other_tools", new[] { "Other tools", "Ostatní nástroje" } },
            { "back_tools", new[] { "Back to tools", "Zpět k nástrojům" } },
            { "measure_span", new[] { "Measure a source span", "Změřit rozměr skenu" } },
            { "measure_radius", new[] { "Probe a physical radius", "Změřit skutečný poloměr" } },
            { "stop_measurement", new[] { "Stop measurement", "Ukončit měření" } },
            { "measurement_help", new[] { "Point at the source and press A to record an endpoint. These checks do not change confirmed scale.", "Namiřte na sken a stiskněte A pro záznam bodu. Tyto kontroly nemění potvrzené měřítko." } },
            { "measurement_source", new[] { "Select a calibrated source scan with Previous / Next model to use measurement tools.", "Pro měření vyberte kalibrovaný zdrojový sken pomocí Předchozího / Dalšího modelu." } },
            { "jig_start", new[] { "Start jig calibration", "Zahájit kalibraci přípravkem" } },
            { "jig_record", new[] { "Record jig probe point", "Zaznamenat bod přípravku" } },
            { "parameter_review", new[] { "Review {0} / {1}: {2} → {3} mm. Confirmation creates a new model version.", "Zkontrolujte {0} / {1}: {2} → {3} mm. Potvrzením vznikne nová verze modelu." } },
            { "cleanup_review", new[] { "Cleanup preview: remove {0} faces; {1} uncertain; {2} protected. Confirm only after checking the preview.", "Náhled čištění: odstranit {0} ploch; {1} nejistých; {2} chráněných. Potvrďte až po kontrole náhledu." } },
            { "cleanup_not_reviewable", new[] { "This cleanup needs clarification. Reject it and revise the selected region.", "Toto čištění vyžaduje upřesnění. Odmítněte ho a upravte vybranou oblast." } },
            { "heatmap_unavailable", new[] { "Distance comparison unavailable. Select a calibrated source and a CAD model.", "Porovnání vzdáleností není dostupné. Vyberte kalibrovaný sken a CAD model." } },
            { "heatmap_changed", new[] { "The selected model changed or point data is invalid. Refresh the comparison.", "Vybraný model se změnil nebo jsou body neplatné. Obnovte porovnání." } },
            { "heatmap_summary", new[] { "Unsigned distance estimate · {0} samples · max {1:0.####} mm · RMS {2:0.####} mm · {3:0.##}% within tolerance", "Odhad vzdálenosti bez znaménka · {0} bodů · max {1:0.####} mm · RMS {2:0.####} mm · {3:0.##}% v toleranci" } },
            { "radius_estimate", new[] { "Ø {0} mm (R {1}) · tracking estimate, not certified", "Ø {0} mm (R {1}) · odhad ze sledování, necertifikováno" } },
            { "radius_help", new[] { "Touch three points on the real circular edge with the probe and press A at each point. The result is a tracking estimate.", "Dotkněte se sondou tří bodů skutečné kruhové hrany a u každého stiskněte A. Výsledkem je odhad ze sledování." } },
            { "jig_origin", new[] { "Touch the jig origin seat with the probe, then record the point. Use the physical calibration jig.", "Dotkněte se sondou výchozího sedla přípravku a zaznamenejte bod. Použijte skutečný kalibrační přípravek." } },
            { "jig_x", new[] { "Touch the jig X-axis seat with the probe, then record the point.", "Dotkněte se sondou sedla osy X přípravku a zaznamenejte bod." } },
            { "jig_y", new[] { "Touch the jig Y-axis seat with the probe, then record the point.", "Dotkněte se sondou sedla osy Y přípravku a zaznamenejte bod." } },
            { "jig_diagonal", new[] { "Touch the diagonal jig seat with the probe, then record the point.", "Dotkněte se sondou diagonálního sedla přípravku a zaznamenejte bod." } },
            { "attention_short", new[] { "Action needs attention · open Technical details", "Akce vyžaduje pozornost · otevřete Technické podrobnosti" } },
            { "export_saved", new[] { "The file was saved on this PC. Its full location is in Technical details.", "Soubor byl uložen na tomto PC. Úplnou cestu najdete v Technických podrobnostech." } },
            { "previous_page", new[] { "Previous page", "Předchozí stránka" } },
            { "next_page", new[] { "Next page", "Další stránka" } },
            { "details_page", new[] { "Technical details · {0}/{1}", "Technické podrobnosti · {0}/{1}" } },
            { "capture_evidence", new[] { "Keep the real part aligned at 1:1 scale. Captured points still require review.", "Udržujte skutečný díl zarovnaný v měřítku 1:1. Nasnímané body bude nutné zkontrolovat." } },
            { "compact_scale", new[] { "Open the workspace to choose the original scan units. Do not guess the scale.", "Otevřete pracovní prostor a vyberte původní jednotky skenu. Měřítko neodhadujte." } },
            { "compact_add", new[] { "Select a source or saved model, then continue. Open the workspace for projects and capture.", "Vyberte sken nebo uložený model a pokračujte. Projekty a snímání najdete v pracovním prostoru." } },
            { "compact_prepare", new[] { "Inspect the scan. Its scale is confirmed; optional cleanup is under More tools.", "Prohlédněte si sken. Měřítko je potvrzené; volitelné čištění najdete v Dalších nástrojích." } },
            { "compact_build", new[] { "Analyze the scan and review the proposal before building your model.", "Analyzujte sken a před vytvořením modelu zkontrolujte návrh." } },
            { "compact_review", new[] { "Inspect uncertain areas before export. The preview is not a certified measurement.", "Před exportem zkontrolujte nejistá místa. Náhled není certifikované měření." } },
            { "open_review", new[] { "Open proposal review", "Otevřít kontrolu návrhu" } },
            { "unverified_observations", new[] { "Captured points · unverified", "Nasnímané body · neověřeno" } },
            { "no_project", new[] { "No project selected", "Není vybraný projekt" } },
            { "point_budget", new[] { "{0}k points", "{0} tis. bodů" } },
            { "object_size_value", new[] { "Object size: {0}", "Velikost dílu: {0}" } },
            { "large_object", new[] { "large", "velký" } },
            { "desk_object", new[] { "desktop", "stolní" } },
            { "working", new[] { "Working…", "Pracuji…" } },
            { "select_units", new[] { "Select scan units", "Vybrat jednotky skenu" } },
            { "add_scans", new[] { "Add scans", "Přidat skeny" } },
            { "prepare", new[] { "Prepare", "Příprava" } },
            { "build", new[] { "Build", "Vytvořit model" } },
            { "review", new[] { "Review & export", "Kontrola a export" } },
            { "step", new[] { "Step {0} of 4 · {1}", "Krok {0} ze 4 · {1}" } },
            { "next", new[] { "Next step", "Další krok" } },
            { "back", new[] { "Back", "Zpět" } },
            { "tools", new[] { "More tools", "Další nástroje" } },
            { "hide_tools", new[] { "Hide tools", "Skrýt nástroje" } },
            { "details", new[] { "Technical details", "Technické podrobnosti" } },
            { "hide_details", new[] { "Hide details", "Skrýt podrobnosti" } },
            { "show_workspace", new[] { "Open workspace", "Otevřít pracovní prostor" } },
            { "compact", new[] { "Compact view", "Kompaktní zobrazení" } },
            { "language", new[] { "English / Čeština", "Čeština / English" } },
            { "pair_first", new[] { "Connect to Scan2CAD on your PC first. Start the VR companion from the desktop app.", "Nejprve se připojte ke Scan2CAD na PC. Spusťte VR aplikaci z desktopové aplikace." } },
            { "project_first", new[] { "Create or open a project on your PC, then refresh the project list.", "Na PC vytvořte nebo otevřete projekt a potom obnovte seznam projektů." } },
            { "scan_first", new[] { "Add a scan on your PC, then refresh. Supported files: PLY, OBJ and STL.", "Přidejte sken na PC a obnovte seznam. Podporované soubory: PLY, OBJ a STL." } },
            { "select_source", new[] { "Select a source scan to prepare it. Use Previous / Next model below.", "Vyberte zdrojový sken pro přípravu. Použijte tlačítka Předchozí / Další model níže." } },
            { "scale_first", new[] { "Confirm the scan units in Prepare before creating a model. Do not guess the scale.", "Před vytvořením modelu potvrďte jednotky skenu v Přípravě. Měřítko neodhadujte." } },
            { "candidate_first", new[] { "Create or select a CAD model before review and export.", "Před kontrolou a exportem vytvořte nebo vyberte CAD model." } },
            { "busy", new[] { "Working… Your project stays open. Please wait for this operation to finish.", "Pracuji… Projekt zůstává otevřený. Počkejte na dokončení této operace." } },
            { "capture_pending", new[] { "Finish live capture or upload your queued photos before changing steps.", "Před změnou kroku dokončete živé snímání nebo nahrajte fotografie ve frontě." } },
            { "review_pending", new[] { "Review or reject the pending change before leaving this step.", "Než opustíte tento krok, zkontrolujte nebo odmítněte čekající změnu." } },
            { "inspection_first", new[] { "Return to model view before preparing, building or reviewing a model.", "Před přípravou, tvorbou nebo kontrolou modelu se vraťte do prohlížení modelu." } },
            { "first_step", new[] { "This is the first step.", "Toto je první krok." } },
            { "choose_units", new[] { "Which units were used when this scan was exported? Choose below, then confirm.", "V jakých jednotkách byl sken exportován? Vyberte je níže a potvrďte." } },
            { "units_selected", new[] { "Selected: {0}. Confirm only if these are the original scan units.", "Vybráno: {0}. Potvrďte pouze tehdy, pokud jde o původní jednotky skenu." } },
            { "confirm_units", new[] { "Confirm {0}", "Potvrdit {0}" } },
            { "millimetres", new[] { "Millimetres (mm)", "Milimetry (mm)" } },
            { "centimetres", new[] { "Centimetres (cm)", "Centimetry (cm)" } },
            { "metres", new[] { "Metres (m)", "Metry (m)" } },
            { "inches", new[] { "Inches (in)", "Palce (in)" } },
            { "scale_ready", new[] { "Scan scale is confirmed. Optional cleanup is under More tools; the original scan is preserved.", "Měřítko skenu je potvrzené. Volitelné čištění najdete v Dalších nástrojích; původní sken zůstává zachovaný." } },
            { "build_hint", new[] { "Analyze the scan, review the proposed model, then confirm to build.", "Analyzujte sken, zkontrolujte navržený model a potvrďte vytvoření." } },
            { "analyze", new[] { "Analyze scan", "Analyzovat sken" } },
            { "confirm_build", new[] { "Confirm proposal & build", "Potvrdit návrh a vytvořit" } },
            { "proposal_hint", new[] { "Check the proposal below. Confirmation starts reconstruction; the result still needs review.", "Zkontrolujte návrh níže. Potvrzením zahájíte rekonstrukci; výsledek bude ještě potřeba zkontrolovat." } },
            { "review_hint", new[] { "Rotate the model and compare uncertain areas with your scan. Export remains subject to the project checks.", "Otočte model a porovnejte nejistá místa se skenem. Export stále podléhá kontrolám projektu." } },
            { "no_model", new[] { "No model selected", "Není vybraný model" } },
            { "model_view", new[] { "Model view", "Prohlížení modelu" } },
            { "physical_capture", new[] { "Physical capture · 1:1", "Snímání skutečného dílu · 1:1" } },
            { "capture_hint", new[] { "Keep the model aligned with the real part. A takes a stereo pair; B uploads queued photos. X starts live capture; Y finishes it.", "Udržujte model zarovnaný se skutečným dílem. A snímá stereo pár; B nahraje fotografie. X spustí živé snímání; Y ho dokončí." } },
            { "model_hint", new[] { "Grips move and resize the preview. Right stick rotates; left stick moves. Left stick click resets the view. Right stick click switches capture / model view.", "Gripy posouvají a mění velikost náhledu. Pravá páčka otáčí; levá posouvá. Klik levé páčky obnoví pohled. Klik pravé páčky přepíná snímání / prohlížení." } },
            { "open_desktop", new[] { "Open desktop Studio", "Otevřít desktopové Studio" } },
            { "refresh_projects", new[] { "Refresh projects", "Obnovit projekty" } },
            { "refresh", new[] { "Refresh model list", "Obnovit seznam modelů" } },
            { "prev_project", new[] { "Previous project", "Předchozí projekt" } },
            { "next_project", new[] { "Next project", "Další projekt" } },
            { "prev_model", new[] { "Previous model", "Předchozí model" } },
            { "next_model", new[] { "Next model", "Další model" } },
            { "reset_view", new[] { "Reset view", "Obnovit pohled" } },
            { "zoom_out", new[] { "Zoom out", "Oddálit" } },
            { "zoom_in", new[] { "Zoom in", "Přiblížit" } },
            { "enter_capture", new[] { "Capture more views", "Doskenovat další pohledy" } },
            { "leave_capture", new[] { "Return to model view", "Zpět k prohlížení modelu" } },
            { "capture_pair", new[] { "Capture a stereo pair", "Sejmout stereo pár" } },
            { "start_live", new[] { "Start live capture", "Spustit živé snímání" } },
            { "finish_live", new[] { "Finish live capture", "Dokončit živé snímání" } },
            { "upload_photos", new[] { "Upload {0} photo pairs", "Nahrát {0} párů fotografií" } },
            { "live_state", new[] { "Live capture · {0} observed points", "Živé snímání · {0} pozorovaných bodů" } },
            { "photo_state", new[] { "{0} stereo pairs waiting to upload", "{0} stereo párů čeká na nahrání" } },
            { "export_step", new[] { "Export STEP", "Exportovat STEP" } },
            { "export_stl", new[] { "Export STL", "Exportovat STL" } },
            { "heatmap", new[] { "Compare scan distances", "Porovnat vzdálenosti skenu" } },
            { "brush", new[] { "Enable cleanup brush", "Zapnout štětec čištění" } },
            { "stop_brush", new[] { "Stop cleanup brush", "Ukončit štětec čištění" } },
            { "brush_hint", new[] { "Paint only unwanted points, then review the cleanup proposal. This does not change the original scan.", "Označte pouze nežádoucí body a potom zkontrolujte návrh čištění. Původní sken se nezmění." } },
            { "cleanup_proposal", new[] { "Review cleanup", "Zkontrolovat čištění" } },
            { "edit_face", new[] { "Edit a model parameter", "Upravit parametr modelu" } },
            { "edit_hint", new[] { "Aim at a parameter-linked face, then hold the trigger and drag. Review the change before confirming.", "Namiřte na plochu spojenou s parametrem, podržte spoušť a táhněte. Před potvrzením zkontrolujte změnu." } },
            { "confirm_change", new[] { "Confirm reviewed change", "Potvrdit zkontrolovanou změnu" } },
            { "reject_change", new[] { "Reject change", "Odmítnout změnu" } },
            { "detail_level", new[] { "Preview detail: {0}", "Detail náhledu: {0}" } },
            { "workflow_next", new[] { "Next background job", "Další úloha na pozadí" } },
            { "workflow_pause", new[] { "Pause selected job", "Pozastavit vybranou úlohu" } },
            { "workflow_resume", new[] { "Resume selected job", "Pokračovat ve vybrané úloze" } },
            { "workflow_cancel", new[] { "Cancel selected job…", "Zrušit vybranou úlohu…" } },
            { "workflow_new", new[] { "Start reconstruction workflow", "Spustit proces rekonstrukce" } },
            { "attention", new[] { "This action needs attention. Open Technical details for the exact reason, then correct the input or retry.", "Tato akce vyžaduje pozornost. V Technických podrobnostech najdete přesný důvod; opravte vstup nebo akci zopakujte." } },
            { "diagnostics_help", new[] { "Technical messages are kept in their original language. Project names and file paths are never translated.", "Technické zprávy zůstávají v původním jazyce. Názvy projektů a cesty k souborům se nepřekládají." } },
            { "calibration_selection_changed", new[] { "The selected scan changed. Choose its units again before confirming.", "Vybraný sken se změnil. Před potvrzením znovu vyberte jeho jednotky." } },
            { "passthrough_help", new[] { "Enable Passthrough over Link in the Meta Quest Link PC app, then try capture again.", "V aplikaci Meta Quest Link na PC zapněte Passthrough over Link a snímání zopakujte." } },
            { "proposal_general", new[] { "Source size: {0} × {1} × {2} mm; {3} sampled points. Model shape is inferred from available surfaces.", "Velikost zdroje: {0} × {1} × {2} mm; {3} vzorkovaných bodů. Tvar modelu se odvozuje z dostupných povrchů." } },
            { "accept_observation", new[] { "Review captured points…", "Zkontrolovat nasnímané body…" } },
            { "heatmap_probe", new[] { "Y: inspect nearest scan sample", "Y: zkontrolovat nejbližší bod skenu" } },
            { "heatmap_empty", new[] { "Distance comparison: no data", "Porovnání vzdáleností: bez dat" } },
            { "heatmap_no_sample", new[] { "No scan sample in probe range", "V dosahu sondy není bod skenu" } },
            { "within_tolerance", new[] { "within tolerance", "v toleranci" } },
            { "outside_tolerance", new[] { "outside tolerance", "mimo toleranci" } },
            { "heatmap_sample", new[] { "Scan sample: {0} · unsigned estimate, not certified", "Bod skenu: {0} · odhad vzdálenosti bez znaménka, necertifikováno" } },
            { "distance_max", new[] { "Maximum unsigned distance", "Největší vzdálenost bez znaménka" } },
            { "distance_nominal", new[] { "Nominal distance", "Jmenovitá vzdálenost" } },
            { "tolerance", new[] { "Tolerance ≤ {0} mm", "Tolerance ≤ {0} mm" } },
            { "caliper_first", new[] { "Initial scan scale\nSelect the known {0} mm span in the scan.\nAim at the first endpoint and press A.", "Počáteční měřítko skenu\nVyberte známý rozměr {0} mm ve skenu.\nNamiřte na první krajní bod a stiskněte A." } },
            { "caliper_second", new[] { "1/2 points selected\nKnown physical span: {0} mm\nAim at its second endpoint and press A.", "Vybrán 1 ze 2 bodů\nZnámý skutečný rozměr: {0} mm\nNamiřte na druhý krajní bod a stiskněte A." } },
            { "caliper_readonly_first", new[] { "Confirmed scan scale\nThis measurement cannot change calibration.\nAim at the first endpoint and press A.", "Potvrzené měřítko skenu\nToto měření nemění kalibraci.\nNamiřte na první krajní bod a stiskněte A." } },
            { "caliper_readonly_second", new[] { "1/2 measured points selected\nAim at the second endpoint; press A for a read-only check.", "Vybrán 1 ze 2 měřených bodů\nNamiřte na druhý krajní bod; stisknutím A pouze zkontrolujete rozměr." } },
            { "radius_points", new[] { "{0}/3 points recorded", "Zaznamenány body: {0}/3" } },
            { "collinear", new[] { "Choose three points that are not on one line.", "Vyberte tři body, které neleží v jedné přímce." } },
            { "undo", new[] { "Undo preview edit", "Vrátit úpravu náhledu" } },
        };
    }
}
