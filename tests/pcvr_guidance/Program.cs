using Scan2CAD.PCVR;
using System.Globalization;
using System.Reflection;

int assertions = 0;
void Check(bool condition, string description)
{
    assertions++;
    if (!condition) throw new InvalidOperationException(description);
}
QuestWorkflowReadiness State(bool project = true, bool source = true, bool candidate = false,
    bool scale = true, bool busy = false, bool capturing = false, bool review = false, bool inspecting = true)
    => new(project, source, candidate, scale, busy, capturing, review, inspecting);

for (int stage = 0; stage < 4; stage++)
{
    Check(QuestGuidedWorkflow.Previous(stage) >= 0, "Back must never wrap before Add scans");
    Check(QuestGuidedWorkflow.Next(stage) <= 3, "Next must never wrap past Review");
    Check(QuestGuidedWorkflow.BlockedReason(stage, stage, State(busy: true)) == null,
        "The current step must remain readable during work");
    for (int target = 0; target < 4; target++)
    {
        if (target == stage) continue;
        Check(QuestGuidedWorkflow.BlockedReason(target, stage, State(busy: true)) == "busy",
            "Navigation must not bypass an in-flight operation");
        Check(QuestGuidedWorkflow.BlockedReason(target, stage, State(capturing: true)) == "capture_pending",
            "Queued capture data must block navigation");
        Check(QuestGuidedWorkflow.BlockedReason(target, stage, State(review: true)) == "review_pending",
            "Pending changes must stay reviewable");
    }
}
Check(QuestGuidedWorkflow.Previous(0) == 0, "Back at first step stays at first step");
Check(QuestGuidedWorkflow.Next(3) == 3, "Next at final step stays at final step");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(project: false)) == "project_first", "Preparation needs a project");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(source: false)) == "select_source", "Preparation needs a source");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(scale: false)) == null, "Unscaled scans can enter Prepare");
Check(QuestGuidedWorkflow.BlockedReason(2, 1, State(scale: false)) == "scale_first", "Build never guesses scan units");
Check(QuestGuidedWorkflow.BlockedReason(2, 1, State(scale: true)) == null, "Confirmed source can enter Build");
Check(QuestGuidedWorkflow.BlockedReason(3, 2, State(candidate: false)) == "candidate_first", "Stage visits are not completion");
Check(QuestGuidedWorkflow.BlockedReason(3, 0, State(source: false, candidate: true)) == null, "Saved model opens directly in Review");
Check(QuestGuidedWorkflow.BlockedReason(2, 3, State(source: false, candidate: true)) == null, "Saved CAD can be edited");
for (int target = 1; target <= 3; target++)
    Check(QuestGuidedWorkflow.BlockedReason(target, 0, State(candidate: true, inspecting: false)) == "inspection_first",
        "Physical capture and virtual editing remain distinct");

Check(QuestGuidedWorkflow.ModeBlockedReason(State(busy: true)) == "busy", "Mode cannot change during an operation");
Check(QuestGuidedWorkflow.ModeBlockedReason(State(review: true)) == "review_pending", "Mode cannot hide a proposal under review");
Check(QuestGuidedWorkflow.ModeBlockedReason(State(capturing: true, inspecting: false)) == "capture_pending", "Queued capture is kept before model view");
Check(QuestGuidedWorkflow.ModeBlockedReason(State(source: false)) == "capture_source", "Capture needs the explicitly selected source");
Check(QuestGuidedWorkflow.ModeBlockedReason(State(scale: false)) == "scale_first", "Capture never guesses physical scale");
Check(QuestGuidedWorkflow.ModeBlockedReason(State(source: false, scale: false, inspecting: false)) == null,
    "Returning to model view needs no additional source selection");
Check(QuestGuidedWorkflow.ModeBlockedReason(State()) == null, "Ready calibrated source can enter capture");

foreach (string kind in new[] { "REVERSE_ENGINEERING", "SMART_GPU_RECONSTRUCTION" })
{
    Check(QuestGuidedWorkflow.CanControlJob(kind, "RUNNING", "pause"), "A running job can pause");
    Check(!QuestGuidedWorkflow.CanControlJob(kind, "RUNNING", "resume"), "A running job cannot resume again");
    Check(QuestGuidedWorkflow.CanControlJob(kind, "PAUSED", "resume"), "A paused job can resume");
    Check(!QuestGuidedWorkflow.CanControlJob(kind, "PAUSE_REQUESTED", "pause"), "A pause request cannot be duplicated");
    foreach (string terminal in new[] { "COMPLETED", "CANCELLED", "FAILED_TERMINAL" })
        foreach (string action in new[] { "pause", "resume", "cancel" })
            Check(!QuestGuidedWorkflow.CanControlJob(kind, terminal, action), "Completed jobs expose no invalid controls");
}
Check(QuestGuidedWorkflow.CanControlJob("SMART_GPU_RECONSTRUCTION", "INTERRUPTED", "resume"), "Recoverable reconstruction can resume");
Check(!QuestGuidedWorkflow.CanControlJob("REVERSE_ENGINEERING", "INTERRUPTED", "resume"), "Generic job resume follows its API contract");
Check(!QuestGuidedWorkflow.CanControlJob("SMART_GPU_RECONSTRUCTION", "CANCEL_REQUESTED", "cancel"), "Stop requests cannot be sent repeatedly");
Check(!QuestGuidedWorkflow.CanControlJob("REVERSE_ENGINEERING", null, "cancel"), "Missing jobs are not actionable");
Check(QuestGuidedWorkflow.JobStatusKey("AN_UNKNOWN_STATE") == "job_unknown", "Unknown job state stays readable without making up progress");

string review = "Original dimension: 123.45 → 147.25 mm. Příliš žluťoučký kůň.\nFeature: " + new string('a', 110) + " 🧩\nOriginal source is preserved.";
var pages = QuestHudText.Pages(review);
string Significant(string value) => new(value.Where(character => !char.IsWhiteSpace(character)).ToArray());
Check(pages.Count > 1, "Long proposal must have reachable pages");
Check(Significant(string.Join("", pages)) == Significant(review), "Pagination preserves every dimension, identifier and Czech character");
foreach (string page in pages)
{
    var lines = page.Split('\n');
    Check(lines.Length <= 4, "A review page fits the available text rows");
    foreach (string line in lines)
    {
        Check(line.Length <= 40, "Long feature IDs must wrap within the panel");
        Check(line.Length == 0 || !char.IsHighSurrogate(line[^1]), "Wrapping must not break a surrogate pair");
    }
}
Check(QuestHudText.Pages("").Count == 1, "An empty diagnostic still has a stable page");
Check(QuestHudText.ShortLabel("  My scan\nfinal  ") == "My scan final", "Breadcrumbs cannot inject additional rows");
Check(QuestHudText.ShortLabel("🧩🧩🧩🧩🧩", 4) == "🧩🧩🧩…", "Friendly identity truncation respects grapheme boundaries");

CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("cs-CZ");
Check(QuestUiText.Language == "en", "Fresh preference must be English even on a Czech OS");
Check(QuestUiText.T("prepare") == "Prepare", "English catalog must be selected");
int localeChanges = 0;
QuestUiText.Changed += () => localeChanges++;
QuestUiText.SetLanguage("cs");
Check(QuestUiText.Language == "cs" && QuestUiText.T("prepare") == "Příprava", "Czech switch must be live");
Check(UnityEngine.PlayerPrefs.GetString(QuestUiText.PreferenceKey, "") == "cs", "Only explicit choice is persisted");
Check(QuestUiText.Number(12.5f) == "12,5", "Display formatting follows UI locale");
QuestUiText.SetLanguage("cs");
Check(localeChanges == 1, "Unchanged preference must not rebuild the UI");
QuestUiText.SetLanguage("invalid");
Check(QuestUiText.Language == "en", "Unsupported stored values normalize to English");
Check(QuestUiText.Number(12.5f) == "12.5", "English formatting is independent of OS culture");
Check(QuestUiText.T("step", 2, QuestUiText.T("prepare")) == "Step 2 of 4 · Prepare", "Interpolation must remain stable");
UnityEngine.PlayerPrefs.SetString(QuestUiText.PreferenceKey, "cs");
typeof(QuestUiText).GetField("language", BindingFlags.NonPublic | BindingFlags.Static).SetValue(null, null);
Check(QuestUiText.Language == "cs", "Explicit language survives a new application session");
UnityEngine.PlayerPrefs.SetString(QuestUiText.PreferenceKey, "broken");
typeof(QuestUiText).GetField("language", BindingFlags.NonPublic | BindingFlags.Static).SetValue(null, null);
Check(QuestUiText.Language == "en", "Corrupt persisted preference must not prevent startup");
Console.WriteLine($"Passed {assertions} production guidance/locale assertions. Unity/headset validation remains separate.");
