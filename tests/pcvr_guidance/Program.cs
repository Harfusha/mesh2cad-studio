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
Check(!QuestGuidedWorkflow.IsSavedApiStage("scan", 0, "initial"), "A project with no shared stage keeps its locally restored step");
Check(QuestGuidedWorkflow.IsSavedApiStage("scan", 0, "desktop"), "An explicit desktop change to Add scans is applied");
Check(QuestGuidedWorkflow.IsSavedApiStage("inspect_export", 3, "pcvr"), "Saved Review stages can be restored");
Check(!QuestGuidedWorkflow.IsSavedApiStage("cad", 1, "desktop"), "A stage name must match its index");
Check(!QuestGuidedWorkflow.IsSavedApiStage("scan", 4, "desktop"), "An out-of-range index cannot be applied");
Check(!QuestGuidedWorkflow.IsSavedApiStage(null, 0, "desktop"), "A missing stage name cannot be applied");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(project: false)) == "project_first", "Preparation needs a project");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(source: false)) == "select_source", "Preparation needs a source");
Check(QuestGuidedWorkflow.BlockedReason(1, 0, State(scale: false)) == null, "Unscaled scans can enter Prepare");
Check(QuestGuidedWorkflow.BlockedReason(2, 1, State(scale: false)) == "scale_first", "Build never guesses scan units");
Check(QuestGuidedWorkflow.BlockedReason(2, 1, State(scale: true)) == null, "Confirmed source can enter Build");
Check(QuestGuidedWorkflow.BlockedReason(2, 1, State(), stageWritePending: true) == "busy",
    "A stage write must block a second transition until the backend settles it");
Check(QuestGuidedWorkflow.BlockedReason(1, 1, State(), stageWritePending: true) == null,
    "The current stage remains readable during its pending write");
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
Check(QuestGuidedWorkflow.CanControlJob("ADAPTIVE_RECONSTRUCTION", "RUNNING", "pause"), "Adaptive pause is available while running");
Check(QuestGuidedWorkflow.CanControlJob("ADAPTIVE_RECONSTRUCTION", "PAUSED", "resume"), "Adaptive resume is available from the project-scoped route");
Check(QuestGuidedWorkflow.CanControlJob("ADAPTIVE_RECONSTRUCTION", "INTERRUPTED", "resume"), "Interrupted adaptive workflow can resume from its checkpoint");
Check(QuestGuidedWorkflow.CanControlJob("DESIGN_AROUND", "RUNNING", "pause", true), "Mode-selected adaptive jobs can be paused");
Check(QuestGuidedWorkflow.CanControlJob("DESIGN_AROUND", "PAUSED", "resume", true), "Mode-selected adaptive jobs can be resumed");
Check(QuestGuidedWorkflow.CanControlJob("DESIGN_AROUND", "RUNNING", "cancel", true), "Mode-selected adaptive jobs can be cancelled");
Check(!QuestGuidedWorkflow.CanControlJob("ADAPTIVE_RECONSTRUCTION", "CANCEL_REQUESTED", "cancel"), "Adaptive cancellation cannot be requested repeatedly");
Check(QuestGuidedWorkflow.JobIdentityLabel("DESIGN_AROUND", "INTERRUPTED", "part.stl", "wf-123") ==
    "DESIGN_AROUND · Interrupted\npart.stl · wf-123", "Selected adaptive workflow shows scan, status and stable ID");
Check(QuestGuidedWorkflow.JobIdentityLabel("DESIGN_AROUND", "RUNNING", null, "wf-456") ==
    "DESIGN_AROUND · Running\nwf-456", "Workflow without a known scan still shows stable ID and status");
var alignment = new QuestAlignmentControls();
Check(alignment.Head is null, "Missing headset transform remains nullable before Unity wiring");
alignment.SnapRotationToNearest();
alignment.DropToTablePlane();
alignment.ApplyRigidTransform(new UnityEngine.Matrix4x4());
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "DESIGN_AROUND", "resume", true) ==
    "/api/v1/projects/project%2F1/workflows/wf%2F1/resume", "Adaptive resume is project-scoped and escapes IDs");
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "DESIGN_AROUND", "pause", true) ==
    "/api/v1/projects/project%2F1/workflows/wf%2F1/pause", "Mode-selected adaptive pause is project-scoped");
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "DESIGN_AROUND", "cancel", true) ==
    "/api/v1/projects/project%2F1/workflows/wf%2F1/cancel", "Mode-selected adaptive cancel is project-scoped");
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "ADAPTIVE_RECONSTRUCTION", "pause") ==
    "/api/v1/projects/project%2F1/workflows/wf%2F1/pause", "Adaptive pause is project-scoped");
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "ADAPTIVE_RECONSTRUCTION", "cancel") ==
    "/api/v1/projects/project%2F1/workflows/wf%2F1/cancel", "Adaptive cancel is project-scoped");
Check(QuestGuidedWorkflow.WorkflowActionPath("project/1", "wf/1", "REVERSE_ENGINEERING", "cancel") ==
    "/api/v1/workflows/wf%2F1/cancel", "Ordinary workflow lifecycle keeps generic route");
Check(QuestGuidedWorkflow.DesktopStudioPath("") == "/studio/", "Desktop handoff opens Studio without an active project");
Check(QuestGuidedWorkflow.DesktopStudioPath("project/1") == "/studio/?project_id=project%2F1",
    "Desktop handoff preserves the active project and escapes its identifier");
Check(QuestGuidedWorkflow.DesktopStudioPath("project/1", "asset&2") ==
    "/studio/?project_id=project%2F1&asset_id=asset%262", "Desktop handoff preserves the selected source scan");
Check(QuestGuidedWorkflow.DesktopStudioPath("", "asset&2") == "/studio/",
    "Desktop handoff requires a project before forwarding any asset");
Check(QuestGuidedWorkflow.DesktopStudioPath("project/1", candidateId: "model&3") ==
    "/studio/?project_id=project%2F1&candidate_id=model%263", "Desktop handoff preserves the selected CAD model");
bool adaptiveActionRejected = false;
try { QuestGuidedWorkflow.WorkflowActionPath("project", "wf", "DESIGN_AROUND", "delete", true); }
catch (ArgumentException) { adaptiveActionRejected = true; }
Check(adaptiveActionRejected, "Unsupported adaptive action cannot create a route");
Check(QuestGuidedWorkflow.JobStatusKey("AN_UNKNOWN_STATE") == "job_unknown", "Unknown job state stays readable without making up progress");
Check(QuestGuidedWorkflow.JobStatusKey(null) == "job_unknown", "Missing job state stays readable without inventing progress");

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
Check(QuestHudText.ShortLabel("Cafe\u0301", 5) == "Cafe\u0301", "Short combining sequences remain unchanged");
Check(QuestHudText.ShortLabel("🧩A", 3) == "🧩A", "Short surrogate pairs remain unchanged");
Check(QuestHudText.ShortLabel("abcdef", 4) == "abc…", "Long ASCII labels are truncated");

Check(!QuestWorkspaceRefresh.IsBlocking(false, false, true, false, false), "Quiet catalog polling does not block the user's tools or review");
Check(QuestWorkspaceRefresh.IsBlocking(false, false, true, true, false), "Explicit catalog loading retains its operation guard");
Check(QuestWorkspaceRefresh.IsBlocking(true, false, true, false, false), "Quiet polling must never remove an active operation's guard");
Check(QuestWorkspaceRefresh.IsBlocking(false, true, false, false, false), "Project switching remains guarded");
Check(QuestWorkspaceRefresh.IsBlocking(false, false, true, false, true), "A user refresh queued behind a quiet read remains guarded");
Check(QuestWorkspaceRefresh.CanPoll(false, false, false, false, false), "Idle workspace can refresh quietly");
Check(!QuestWorkspaceRefresh.CanPoll(false, false, true, false, false), "Proposal pages do not disappear during background refresh");
Check(!QuestWorkspaceRefresh.CanPoll(false, false, false, true, false), "Dragging and measurement defer catalog application");
Check(!QuestWorkspaceRefresh.CanPoll(false, false, false, false, true), "Pending capture cannot be rebound to another snapshot");
Check(!QuestWorkspaceRefresh.CanPoll(true, false, false, false, false), "An operation defers background refresh");
Check(QuestWorkspaceRefresh.CanAcceptCatalog("p1", "p1", 12, 12, true), "Current idle snapshot can be accepted");
Check(!QuestWorkspaceRefresh.CanAcceptCatalog("p1", "p2", 99, 12, true), "Old project response cannot replace the active project");
Check(!QuestWorkspaceRefresh.CanAcceptCatalog("p1", "p1", 11, 12, true), "Catalog revisions cannot roll back a completed operation");
Check(!QuestWorkspaceRefresh.CanAcceptCatalog("p1", "p1", 12, 12, false), "A tool or proposal opened during the request protects its context");
Check(!QuestWorkspaceRefresh.CanAcceptCatalog("", "", 12, 12, true), "No project is not a valid request identity");
Check(QuestWorkspaceRefresh.IsNextMutationRevision(0, 1), "The first mutation advances revision zero");
Check(QuestWorkspaceRefresh.IsNextMutationRevision(12, 13), "A successful mutation advances exactly one revision");
Check(!QuestWorkspaceRefresh.IsNextMutationRevision(12, 0), "A missing revision must not reset a project");
Check(!QuestWorkspaceRefresh.IsNextMutationRevision(12, 12), "An unchanged revision cannot acknowledge a mutation");
Check(!QuestWorkspaceRefresh.IsNextMutationRevision(12, 14), "An unrelated revision must not acknowledge a mutation");
Check(!QuestWorkspaceRefresh.IsNextMutationRevision(int.MaxValue, int.MinValue), "Revision increments cannot wrap");

string[] modelIds = { "source-a", "source-b", "candidate-1" };
Check(QuestWorkspaceRefresh.ResolveSelection(modelIds, "source-b", null, "source-a") == 1, "Catalog refresh preserves current selection by ID");
Check(QuestWorkspaceRefresh.ResolveSelection(modelIds, "source-b", "candidate-1", "source-a") == 2, "Completed build selects its returned candidate");
Check(QuestWorkspaceRefresh.ResolveSelection(modelIds, "removed-source", null, "source-b") == 1, "Removed model falls back to the bound source");
Check(QuestWorkspaceRefresh.ResolveSelection(modelIds, "source-b", "not-yet-listed", "source-a") == 1, "A delayed candidate never arbitrarily changes selection");
Check(QuestWorkspaceRefresh.ResolveSelection(Array.Empty<string>(), "removed", null, null) == 0, "Empty catalogs have a stable empty selection");

var previewState = new QuestPreviewState();
int previewRequest = previewState.Begin("p1", "source-a", "source_units");
Check(previewState.Phase == QuestPreviewPhase.Loading, "Loading has explicit presentation state");
Check(!previewState.Complete(previewRequest, "p2", "source-a", "source_units", true), "Preview response cannot cross projects");
Check(!previewState.Complete(previewRequest, "p1", "source-b", "source_units", true), "Preview response cannot cross selected models");
Check(!previewState.Complete(previewRequest, "p1", "source-a", "mm", true), "Changed source scale invalidates the old preview");
Check(previewState.Complete(previewRequest, "p1", "source-a", "source_units", false), "A failed current request is recoverable");
Check(previewState.Phase == QuestPreviewPhase.Failed, "A blank failed preview never claims to be ready");
int retryRequest = previewState.Begin("p1", "source-a", "source_units");
Check(!previewState.Complete(previewRequest, "p1", "source-a", "source_units", true), "A late prior request cannot finish the retry");
Check(previewState.Complete(retryRequest, "p1", "source-a", "source_units", true), "Successful retry becomes ready");
Check(previewState.Phase == QuestPreviewPhase.Ready, "Only a current successful preview is ready");
Check(!previewState.Complete(retryRequest, "p1", "source-a", "source_units", false), "Duplicate completion cannot erase a ready model");
Check(!previewState.Matches("p1", "source-a", "mm"), "Background scale changes require a matching reload");
previewState.Clear();
Check(previewState.Phase == QuestPreviewPhase.Empty, "Selection changes clear prior geometry state");
Check(!previewState.IsCurrent(retryRequest, "p1", "source-a", "source_units"), "Clearing selection invalidates the previous request");
Check(QuestWorkspaceRefresh.IsCurrentStageRequest("p1", "p1", 4, 4), "Current stage request may roll back its own failed transition");
Check(!QuestWorkspaceRefresh.IsCurrentStageRequest("p1", "p2", 4, 4), "Previous project's stage failure cannot move the new project");
Check(!QuestWorkspaceRefresh.IsCurrentStageRequest("p1", "p1", 3, 4), "An older stage failure cannot overwrite a newer stage");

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
(typeof(QuestUiText).GetField("language", BindingFlags.NonPublic | BindingFlags.Static)
    ?? throw new InvalidOperationException("Language cache field is missing")).SetValue(null, null);
Check(QuestUiText.Language == "cs", "Explicit language survives a new application session");
UnityEngine.PlayerPrefs.SetString(QuestUiText.PreferenceKey, "broken");
(typeof(QuestUiText).GetField("language", BindingFlags.NonPublic | BindingFlags.Static)
    ?? throw new InvalidOperationException("Language cache field is missing")).SetValue(null, null);
Check(QuestUiText.Language == "en", "Corrupt persisted preference must not prevent startup");

var sessionEnvironmentNames = new[]
{
    "SCAN2CAD_SESSION_TOKEN",
    "SCAN2CAD_PCVR_PROJECT",
    "SCAN2CAD_PCVR_ASSET",
    "SCAN2CAD_PCVR_CANDIDATE",
    "SCAN2CAD_PCVR_REVISION",
};
var previousSessionEnvironment = sessionEnvironmentNames
    .Select(Environment.GetEnvironmentVariable)
    .ToArray();
try
{
    Environment.SetEnvironmentVariable("SCAN2CAD_SESSION_TOKEN", "session-token");
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_CANDIDATE", null);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT", "project-0123456789abcdef01234567");
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", "asset-0123456789abcdef01234567");
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_REVISION", "13");
    var linkedCapture = new QuestCaptureBridge();
    StartSession(linkedCapture);
    Check(linkedCapture.Token == "session-token", "Bootstrap must configure the session secret");
    Check(linkedCapture.ProjectId == "project-0123456789abcdef01234567" &&
        linkedCapture.ProjectRevision == 13, "Bootstrap must hand off the selected project revision");
    Check(linkedCapture.AssetId == "asset-0123456789abcdef01234567" &&
        linkedCapture.AssetRevision == 13, "Bootstrap must bind the selected source to that revision");

    var validProject = "project-0123456789abcdef01234567";
    var validAsset = "asset-0123456789abcdef01234567";
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT", validProject);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", validAsset);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_REVISION", "0");
    var zeroRevisionCapture = new QuestCaptureBridge();
    StartSession(zeroRevisionCapture);
    Check(zeroRevisionCapture.ProjectId == validProject && zeroRevisionCapture.ProjectRevision == 0 &&
        zeroRevisionCapture.AssetId == validAsset && zeroRevisionCapture.AssetRevision == 0,
        "Zero revision remains valid under the shared unsigned Tauri contract");

    const string validCandidate = "cad-0123456789abcdef01234567";
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", null);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_CANDIDATE", validCandidate);
    var candidateCapture = new QuestCaptureBridge();
    StartSession(candidateCapture);
    Check(candidateCapture.ProjectId == validProject && candidateCapture.ProjectRevision == 0 &&
        candidateCapture.DesktopCandidateId == validCandidate && candidateCapture.AssetId == null,
        "Bootstrap must bind the selected CAD model to the project without configuring a capture source");
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", validAsset);
    var conflictingCapture = new QuestCaptureBridge();
    StartSession(conflictingCapture);
    Check(conflictingCapture.ProjectId == null && conflictingCapture.AssetId == null &&
        conflictingCapture.DesktopCandidateId == null, "Bootstrap rejects simultaneous source and CAD selections");
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_CANDIDATE", null);

    foreach (var invalidHandoff in new[]
    {
        (Project: "project-invalid", Asset: validAsset, Revision: "13"),
        (Project: validProject, Asset: "asset-0123456789ABCDEF01234567", Revision: "13"),
        (Project: validProject, Asset: validAsset, Revision: "-1"),
        (Project: validProject, Asset: validAsset, Revision: "2147483648")
    })
    {
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT", invalidHandoff.Project);
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", invalidHandoff.Asset);
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_REVISION", invalidHandoff.Revision);
        var rejectedCapture = new QuestCaptureBridge();
        StartSession(rejectedCapture);
        Check(rejectedCapture.Token == "session-token" && rejectedCapture.ProjectId == null &&
            rejectedCapture.AssetId == null, "Invalid desktop handoff must leave project selection to VR");
    }

    foreach (var partialHandoff in new (string? Project, string? Asset, string? Revision)[]
    {
        (validProject, null, "13"),
        (null, validAsset, "13"),
        (validProject, validAsset, null)
    })
    {
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT", partialHandoff.Project);
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", partialHandoff.Asset);
        Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_REVISION", partialHandoff.Revision);
        var partialCapture = new QuestCaptureBridge();
        StartSession(partialCapture);
        Check(partialCapture.Token == "session-token" && partialCapture.ProjectId == null &&
            partialCapture.ProjectRevision == null && partialCapture.AssetId == null &&
            partialCapture.AssetRevision == null,
            "Incomplete desktop handoff must not partially select a VR project or asset");
    }

    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_PROJECT", null);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_ASSET", null);
    Environment.SetEnvironmentVariable("SCAN2CAD_PCVR_REVISION", null);
    var chooserCapture = new QuestCaptureBridge();
    StartSession(chooserCapture);
    Check(chooserCapture.Token == "session-token", "VR project chooser still needs a backend session");
    Check(chooserCapture.ProjectId == null && chooserCapture.AssetId == null,
        "Missing optional handoff must leave project selection to the VR workspace");
}
finally
{
    for (var index = 0; index < sessionEnvironmentNames.Length; index++)
        Environment.SetEnvironmentVariable(sessionEnvironmentNames[index], previousSessionEnvironment[index]);
}

void StartSession(QuestCaptureBridge capture)
{
    var bootstrap = new QuestSessionBootstrap();
    (typeof(QuestSessionBootstrap).GetField("capture", BindingFlags.Instance | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException("Session bootstrap capture field is missing"))
        .SetValue(bootstrap, capture);
    (typeof(QuestSessionBootstrap).GetMethod("Start", BindingFlags.Instance | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException("Session bootstrap Start method is missing"))
        .Invoke(bootstrap, null);
}

var markerConfig = new QuestMarkerConfig();
Check(!markerConfig.IsConfigured, "Marker calibration is unavailable without an explicit scene setup");
try
{
    markerConfig.CreateSettings();
    throw new InvalidOperationException("Unconfigured marker calibration unexpectedly succeeded");
}
catch (InvalidOperationException exception) when (exception.Message == "Align marker anchor and part in the scene first")
{
    Check(true, "Unconfigured marker calibration fails closed");
}
SetMarkerField(markerConfig, "enabledForCapture", true);
SetMarkerField(markerConfig, "aprilTagId", 42);
SetMarkerField(markerConfig, "printedMarkerSideMm", 40f);
SetMarkerField(markerConfig, "markerAnchor", new UnityEngine.Transform());
SetMarkerField(markerConfig, "scannedObject", new UnityEngine.Transform());
var markerSettings = markerConfig.CreateSettings();
Check(markerSettings.id == 42 && markerSettings.size_mm == 40f &&
    markerSettings.object_to_marker is { Length: 16 }, "Configured marker serializes its explicit calibration");

var calibrationSettings = new QuestCalibrationSettings();
Check(calibrationSettings.CurrentPresetName == "Desk Scanning" &&
    calibrationSettings.minDepthMeters == 0.15f && calibrationSettings.maxDepthMeters == 1.20f,
    "Calibration starts with desk-scanning defaults");
calibrationSettings.ApplyPresetLargeObject();
Check(calibrationSettings.CurrentPresetName == "Large Object" &&
    calibrationSettings.minDepthMeters == 0.25f && calibrationSettings.maxDepthMeters == 1.80f &&
    !calibrationSettings.clipTablePlane, "Large-object preset updates depth and clipping");
calibrationSettings.TogglePreset();
Check(calibrationSettings.CurrentPresetName == "Desk Scanning" &&
    calibrationSettings.minDepthMeters == 0.15f && calibrationSettings.maxDepthMeters == 0.85f &&
    calibrationSettings.clipTablePlane, "Preset toggle restores desk-scanning values");

void SetMarkerField(QuestMarkerConfig marker, string name, object value)
{
    (typeof(QuestMarkerConfig).GetField(name, BindingFlags.Instance | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException($"Marker configuration field {name} is missing"))
        .SetValue(marker, value);
}

var history = new Scan2CAD.QuestUndoManager();
var brush = new Scan2CAD.QuestPointBrush();
var overlay = new QuestSourceScanOverlay();
SetBrushField(history, "workspace", new QuestVrWorkspace());
SetBrushField(brush, "scanOverlay", overlay);
SetBrushField(brush, "undoManager", history);
SetBrushField(brush, "brushTipTransform", new UnityEngine.Transform());

int cadUndos = 0;
history.RecordAction("CAD parameter", () => cadUndos++, () => cadUndos--);
BrushFrame(true);
BrushFrame(false);
Check(overlay.GetErasedIndices().SetEquals(new[] { 1 }), "Brush edits the loaded preview");
overlay.Reload();
Check(history.Undo() && cadUndos == 1 && overlay.GetErasedIndices().Count == 0,
    "Reloaded preview must skip stale brush undo and keep CAD history");
Check(history.Redo() && cadUndos == 0, "The remaining CAD action can still be redone");

history.ClearHistory();
BrushFrame(true);
BrushFrame(false);
Check(history.Undo() && overlay.GetErasedIndices().Count == 0,
    "Undo on the same preview restores the saved mask");
overlay.Reload();
Check(!history.CanRedo && !history.Redo() && overlay.GetErasedIndices().Count == 0,
    "Redo from an earlier preview must not erase points");

history.ClearHistory();
BrushFrame(true);
overlay.Reload();
BrushFrame(true);
BrushFrame(false);
Check(!history.CanUndo && overlay.GetErasedIndices().Count == 0,
    "A held stroke must end at preview replacement");
BrushFrame(true);
BrushFrame(false);
Check(history.CanUndo && overlay.GetErasedIndices().SetEquals(new[] { 1 }),
    "A new gesture can edit the replacement preview");

history.ClearHistory();
overlay.Reload();
brush.SetMode(Scan2CAD.QuestPointBrush.BrushMode.Select);
BrushFrame(true);
BrushFrame(false);
Check(overlay.GetSelectedIndices().SetEquals(new[] { 1 }) && history.CanUndo,
    "Selection edits record history on the active preview");
overlay.Reload();
Check(!history.CanUndo && !history.Undo() && overlay.GetSelectedIndices().Count == 0,
    "Undo from an earlier preview must not select points");

void BrushFrame(bool held)
{
    OVRInput.IndexTriggerHeld = held;
    (typeof(Scan2CAD.QuestPointBrush).GetMethod("Update", BindingFlags.Instance | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException("Point brush Update method is missing"))
        .Invoke(brush, null);
}

void SetBrushField(object component, string name, object value)
{
    (component.GetType().GetField(name, BindingFlags.Instance | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException($"Brush fixture field {name} is missing"))
        .SetValue(component, value);
}

const string HeatmapHeader =
    "ply\nformat ascii 1.0\nelement vertex 2\n" +
    "property float x\nproperty float y\nproperty float z\n" +
    "property uchar red\nproperty uchar green\nproperty uchar blue\n" +
    "element face 0\nproperty list uchar int vertex_indices\nend_header\n";
const string FirstHeatmapPoint = "1.25 -2.5 3 255 0 128\n";
var heatmap = QuestHeatmapPly.Parse(HeatmapHeader + FirstHeatmapPoint + "0 2 -3 0 255 0\n", 2);
Check(heatmap.Points.SequenceEqual(new float[] { 1.25f, -2.5f, 3f, 0f, 2f, -3f }),
    "Heatmap preserves point positions and order");
Check(heatmap.Colors.Length == 2 && heatmap.Colors[0].r == 1f && heatmap.Colors[0].g == 0f &&
    heatmap.Colors[0].b == 128f / 255f && heatmap.Colors[0].a == 1f && heatmap.Colors[1].g == 1f,
    "Heatmap preserves sRGB channels");
foreach (string secondPoint in new[] { "", "malformed\n", "0 0 NaN 0 0 0\n", "0 0 0 256 0 0\n" })
{
    bool parsed = false;
    try
    {
        QuestHeatmapPly.Parse(HeatmapHeader + FirstHeatmapPoint + secondPoint, 2);
        parsed = true;
    }
    catch (FormatException) { }
    Check(!parsed, "A heatmap with a bad last vertex cannot expose its valid prefix");
}

Console.WriteLine($"Passed {assertions} production guidance, locale, brush, and heatmap assertions. Unity/headset validation remains separate.");
