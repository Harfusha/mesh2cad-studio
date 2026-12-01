// The runtime owns one guided presentation in editor Play mode and packaged builds.
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureHud : MonoBehaviour
    {
        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestCaptureBridge capture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private QuestSessionBootstrap session;
        [SerializeField] private QuestStudioOrchestrator orchestrator;
        [SerializeField] private QuestPointBrush pointBrush;
        [SerializeField] private QuestDirectModeler directModeler;
        [SerializeField] private QuestHeatmapViewer heatmapViewer;
        [SerializeField] private QuestCalibrationSettings calibrationSettings;
        [SerializeField] private QuestJigCalibrationGuide jigGuide;
        [SerializeField] private QuestVrHudPointer hudPointer;
        [SerializeField] private bool startCompact = true;
        [SerializeField] private float updateInterval = 0.2f;

        private enum Surface { Task, Tools, Navigation, Details }
        private enum Navigation { Models, Steps, Projects }
        private const int ProjectPageSize = 4;

        private readonly List<KeyValuePair<Text, Func<string>>> labels = new List<KeyValuePair<Text, Func<string>>>();
        private readonly List<KeyValuePair<Button, Func<bool>>> conditions = new List<KeyValuePair<Button, Func<bool>>>();
        private readonly List<KeyValuePair<Button, float>> unitButtons = new List<KeyValuePair<Button, float>>();
        private readonly List<GameObject> stageTools = new List<GameObject>();
        private readonly List<GameObject> extraTools = new List<GameObject>();
        private int toolsPage;
        private GameObject symmetryTools;
        private GameObject captureRegionTools, captureRegionEntry;
        private Slider regionBorderOpacity, regionFillOpacity;
        private QuestVirtualCaliper caliper;
        private QuestRadiusGauge radiusGauge;
        private GameObject panel, compactPanel, taskPanel, toolsPanel, navigationPanel, detailsPanel, reviewPanel, unitsPanel;
        private readonly GameObject[] navigationPages = new GameObject[3];
        private readonly Button[] navigationTabs = new Button[3];
        private readonly Button[] surfaceTabs = new Button[4];
        private readonly Button[] projectCards = new Button[ProjectPageSize];
        private readonly string[] displayedProjectIds = new string[ProjectPageSize];
        private readonly Button[] projectActions = new Button[3];
        private readonly Dictionary<string, int> projectStages = new Dictionary<string, int>();
        private int projectFocus, projectActionFocus = -1;
        private bool projectStickEngaged, inspectionModeLastFrame;
        private Text guide, status, compactGuide, compactStatus, details, reviewText;
        private Button primary, compactPrimary, reviewPrimary, previous, next;
        private Button minimize, stopTool, compactStopTool, reviewBack, reviewDiscard;
        private readonly Button[] stepButtons = new Button[4];
        private float nextUpdate;
        private bool hidden, compact;
        private Surface surface;
        private Navigation navigation;
        private float selectedUnitScale;
        private string selectedUnitName = "", unitAssetId = "", unitProjectId = "";
        private int unitRevision = -1;
        private string lastCandidate = "", lastProject = "";
        private bool selectReviewWhenReady, restoreProjectStage;
        private int shownStage = -1;
        private QuestWristMenu wristMenu;
        private readonly List<string> diagnosticPages = new List<string>();
        private int detailsPage;
        private string lastDiagnostics = "", lastCaptureStatus = "", lastWorkspaceStatus = "", feedbackKey = "";
        private float feedbackUntil;
        private readonly List<string> reviewPages = new List<string>();
        private string lastReview = "";
        private int reviewPage, highestReviewPage = -1;
        private bool returnToModelAfterTool;

        private int Stage => orchestrator != null ? (int)orchestrator.CurrentStage : 0;
        private bool Busy => workspace == null || workspace.IsBusy ||
            (capture != null && (capture.IsGuidedOperationRunning || capture.IsOfflineUploading));
        private bool PhysicalCapture => workspace != null && !workspace.IsInspectionMode && Stage == 0;
        private bool HandheldCapture => realtime != null && realtime.HandheldTrackingSelected;
        private bool CapturePending => (realtime != null && realtime.IsSessionActive) ||
            (capture != null && (capture.IsOfflineUploading || capture.FrameCount > 0));
        private bool JigActive => jigGuide != null && (int)jigGuide.CurrentStep >= 1 && (int)jigGuide.CurrentStep <= 4;
        private bool HasSource => workspace != null && workspace.HasSelectedSource;
        public string RecommendedActionLabel => PrimaryLabel();
        public bool RequiresReview => (capture != null && (capture.HasPendingReview || capture.HasPendingAnalysis)) ||
            (workspace != null && workspace.ObservationReviewPending);
        public void RunWristAction() { if (RequiresReview) OpenWorkspace(); else PrimaryAction(); }
        public bool CanRunRecommendedAction => PrimaryEnabled();
        private bool HasCandidate => workspace != null && !string.IsNullOrEmpty(workspace.SelectedCandidateId);
        private bool Measuring => (caliper != null && caliper.enabled) || (radiusGauge != null && radiusGauge.enabled);
        private bool Editing => directModeler != null && directModeler.IsEditArmedOrActive;
        private bool ActiveTool => Measuring || Editing || JigActive || EditingSymmetry || (pointBrush != null && pointBrush.enabled) ||
            (heatmapViewer != null && heatmapViewer.enabled);
        private bool ReviewFullyShown => reviewPages.Count > 0 && highestReviewPage >= reviewPages.Count - 1;
        private bool ReviewVisible => reviewPanel != null && reviewPanel.activeInHierarchy;
        private bool ProjectPickerVisible => !hidden && !compact && surface == Surface.Navigation &&
            navigation == Navigation.Projects && workspace != null && workspace.IsInspectionMode && !RequiresReview;
        public bool CanOpenProjects => workspace != null && workspace.IsInspectionMode && !RequiresReview && !ActiveTool;
        private int ProjectCount => workspace?.ProjectCount ?? 0;
        private int ProjectPage => projectFocus / ProjectPageSize;
        private int ProjectPageCount => Math.Max(1, (ProjectCount + ProjectPageSize - 1) / ProjectPageSize);
        private bool ReconstructionInProgress => Stage == 2 && workspace != null && workspace.IsSelectedScanReconstructing;
        private bool NeedsUnits => Stage == 1 && HasSource && !workspace.SelectedSourceIsCalibrated && !ActiveTool && !Busy;
        private string StageLabel() => QuestUiText.T("step", Stage + 1, QuestUiText.T(QuestGuidedWorkflow.StageKey(Stage)));
        private bool PreviewNeedsRecovery => workspace != null && workspace.IsInspectionMode && workspace.HasPreviewFailure && !RequiresReview;

        private void Awake()
        {
            // UI hierarchy is always built from this code, so the shipping scene cannot
            // retain a different set of actions from the scene generator.
            foreach (Transform child in transform)
            {
                child.gameObject.SetActive(false);
                Destroy(child.gameObject);
            }
            var rect = GetComponent<RectTransform>();
            if (rect != null) rect.sizeDelta = new Vector2(740, 478);
            transform.localPosition = new Vector3(0f, -.19f, .95f);
            transform.localScale = Vector3.one * .0008f;
            BuildPresentation();
            QuestUiText.Changed += RefreshLanguage;
        }

        private void Start()
        {
            compact = startCompact;
            if (orchestrator != null)
            {
                wristMenu = orchestrator.GetComponent<QuestWristMenu>();
                wristMenu?.BindHud(this);
                caliper = orchestrator.GetComponent<QuestVirtualCaliper>();
                radiusGauge = orchestrator.GetComponent<QuestRadiusGauge>();
                caliper?.SetUiPointer(hudPointer);
                radiusGauge?.SetUiPointer(hudPointer);
                orchestrator.GetComponent<QuestUndoManager>()?.SetUiPointer(hudPointer);
            }
            if (pointBrush != null) pointBrush.SetUiPointer(hudPointer);
            if (directModeler != null) directModeler.SetUiPointer(hudPointer);
            if (workspace != null)
            {
                workspace.ModelSelectionChanging += OnModelSelectionChanging;
                workspace.BindInteractionState(() => ProjectPickerVisible || Measuring || Editing || JigActive || EditingSymmetry || EditingCaptureRegion ||
                    (pointBrush != null && pointBrush.enabled));
            }
            ApplyPanelMode();
            RefreshPresentation();
        }

        private void OnDestroy()
        {
            QuestUiText.Changed -= RefreshLanguage;
            if (workspace != null)
            {
                workspace.ModelSelectionChanging -= OnModelSelectionChanging;
                workspace.BindInteractionState(null);
            }
        }
        private void OnModelSelectionChanging(bool preserveHistory = false)
        {
            DeactivateTools();
            if (!preserveHistory && orchestrator != null) orchestrator.GetComponent<QuestUndoManager>()?.ClearHistory();
        }
        private void RefreshLanguage() { lastDiagnostics = ""; RefreshPresentation(); wristMenu?.RefreshLabels(); }

        private void BuildPresentation()
        {
            panel = QuestHudElements.Panel(transform, "Guided workspace", 740, 478, 0, 0);
            compactPanel = QuestHudElements.Panel(transform, "Current task", 640, 250, 0, -66);
            Label(panel.transform, () => "Scan2CAD", 18, -281, 201, 126, 26).color = QuestHudElements.Highlight;
            Label(panel.transform, StageLabel, 18, -31, 201, 350, 26).color = QuestHudElements.Muted;
            Label(panel.transform, ProjectIdentity, 27, -84, 164, 520, 36).fontStyle = FontStyle.Bold;
            minimize = Action(panel.transform, "minimize_hud", ToggleCompact, 279, 181, 133, 52);
            QuestHudElements.Rule(panel.transform, 692, 0, 137);

            taskPanel = BuildSurface("Task");
            Label(taskPanel.transform, TaskHeading, 28, 0, 104, 630, 42).fontStyle = FontStyle.Bold;
            guide = QuestHudElements.Text(taskPanel.transform, "Current instruction", 23, 0, 47, 630, 68);
            guide.alignment = TextAnchor.MiddleLeft;
            status = QuestHudElements.Text(taskPanel.transform, "Readiness", 20, 0, -10, 630, 33);
            status.alignment = TextAnchor.MiddleLeft;
            status.color = QuestHudElements.Highlight;
            stopTool = Action(taskPanel.transform, "stop_tool", StopActiveTool, 222, -108, 182, 56, () => !Busy && !RequiresReview);
            primary = DynamicAction(taskPanel.transform, TaskPrimaryLabel, PrimaryAction, 0, -108, 630, 56, true);

            unitsPanel = QuestHudElements.Container(taskPanel.transform, "Original scan units", 630, 50, 0, -51);
            UnitButton("millimetres", "mm", 1f, -240);
            UnitButton("centimetres", "cm", 10f, -80);
            UnitButton("metres", "m", 1000f, 80);
            UnitButton("inches", "in", 25.4f, 240);

            toolsPanel = BuildSurface("Context tools");
            Label(toolsPanel.transform, ToolsHeading, 26, 0, 104, 630, 36).fontStyle = FontStyle.Bold;
            for (int i = 0; i < 4; i++)
            {
                stageTools.Add(QuestHudElements.Container(toolsPanel.transform, "Stage tools " + i, 636, 220, 0, -22));
                extraTools.Add(QuestHudElements.Container(toolsPanel.transform, "Extended tools " + i, 636, 220, 0, -22));
            }
            BuildContextTools();
            BuildNavigation();

            detailsPanel = BuildSurface("Diagnostics");
            Label(detailsPanel.transform, () => QuestUiText.T("details"), 27, -92, 104, 446, 40).fontStyle = FontStyle.Bold;
            DynamicAction(detailsPanel.transform, () => QuestUiText.Language == "cs" ? "English" : "Čeština",
                QuestUiText.ToggleLanguage, 237, 104, 150, 47);
            details = QuestHudElements.Text(detailsPanel.transform, "Technical messages", 21, 0, 12, 630, 136);
            details.alignment = TextAnchor.UpperLeft;
            Action(detailsPanel.transform, "previous_page", () => { detailsPage = Mathf.Max(0, detailsPage - 1); RefreshPresentation(); },
                -216, -106, 198, 56, () => detailsPage > 0);
            Action(detailsPanel.transform, "refresh_details", () => { lastDiagnostics = ""; RefreshPresentation(); },
                0, -106, 198, 56);
            Action(detailsPanel.transform, "next_page", () => { detailsPage = Mathf.Min(diagnosticPages.Count - 1, detailsPage + 1); RefreshPresentation(); },
                216, -106, 198, 56, () => detailsPage + 1 < diagnosticPages.Count);

            reviewPanel = BuildSurface("Proposal review");
            Label(reviewPanel.transform, () => QuestUiText.T("task_proposal"), 27, -112, 104, 406, 40).fontStyle = FontStyle.Bold;
            var pageCount = Label(reviewPanel.transform, () => reviewPages.Count > 1 ? QuestUiText.T("page_count", reviewPage + 1, reviewPages.Count) : "",
                20, 225, 104, 180, 34);
            pageCount.color = QuestHudElements.Highlight;
            pageCount.alignment = TextAnchor.MiddleRight;
            reviewText = QuestHudElements.Text(reviewPanel.transform, "Complete proposal", 22, 0, 12, 630, 130);
            reviewText.alignment = TextAnchor.UpperLeft;
            reviewBack = Action(reviewPanel.transform, "previous_page", () => ChangeReviewPage(-1), -226, -106, 178, 56,
                () => reviewPage > 0);
            reviewDiscard = Action(reviewPanel.transform, "reject_change", RejectDirectParameterChange, -32, -106, 190, 56,
                () => !Busy);
            reviewPrimary = DynamicAction(reviewPanel.transform, PrimaryLabel, PrimaryAction, 198, -106, 234, 56, true);

            surfaceTabs[0] = DynamicAction(panel.transform, () => QuestUiText.T(RequiresReview ? "proposal_tab" : "task_tab"),
                () => ShowSurface(Surface.Task), -261, -199, 164, 54);
            surfaceTabs[1] = Action(panel.transform, "tools_tab", ToggleTools, -87, -199, 164, 54, () => !RequiresReview);
            surfaceTabs[2] = Action(panel.transform, "navigation_tab", () => ShowSurface(Surface.Navigation), 87, -199, 164, 54, () => !RequiresReview);
            surfaceTabs[3] = Action(panel.transform, "details_tab", ToggleDetails, 261, -199, 164, 54);

            Label(compactPanel.transform, CompactIdentity, 19, 0, 94, 592, 30).color = QuestHudElements.Muted;
            Label(compactPanel.transform, TaskHeading, 27, 0, 59, 592, 37).fontStyle = FontStyle.Bold;
            compactGuide = QuestHudElements.Text(compactPanel.transform, "Next instruction", 21, 0, 9, 592, 58);
            compactGuide.alignment = TextAnchor.MiddleLeft;
            compactStatus = QuestHudElements.Text(compactPanel.transform, "Status", 19, -88, -37, 416, 28);
            compactStatus.alignment = TextAnchor.MiddleLeft;
            compactStatus.color = QuestHudElements.Highlight;
            compactStopTool = Action(compactPanel.transform, "stop_tool", StopActiveTool, 211, -37, 170, 45,
                () => !Busy && !RequiresReview);
            compactPrimary = DynamicAction(compactPanel.transform, PrimaryLabel, PrimaryAction, -92, -85, 408, 55, true);
            Action(compactPanel.transform, "show_workspace", OpenWorkspace, 211, -85, 170, 55);
        }

        private GameObject BuildSurface(string name) =>
            QuestHudElements.Panel(panel.transform, name, 692, 288, 0, -16, inset: true);

        private void BuildNavigation()
        {
            navigationPanel = BuildSurface("Navigation");
            string[] headings = { "models_tab", "steps_tab", "projects_tab" };
            for (int i = 0; i < headings.Length; i++)
            {
                var target = (Navigation)i;
                navigationTabs[i] = target == Navigation.Projects
                    ? Action(navigationPanel.transform, headings[i], OpenProjects, -214 + i * 214, 105, 202, 50, () => CanOpenProjects)
                    : Action(navigationPanel.transform, headings[i],
                        () => { navigation = target; RefreshPresentation(); }, -214 + i * 214, 105, 202, 50);
                navigationPages[i] = QuestHudElements.Container(navigationPanel.transform, headings[i], 640, 206, 0, -35);
            }

            var models = navigationPages[(int)Navigation.Models].transform;
            Label(models, () => workspace != null ? workspace.ModelPositionLabel : QuestUiText.T("no_model"),
                23, -108, 72, 414, 33).fontStyle = FontStyle.Bold;
            Label(models, () => CanAdjustPreview() ? QuestUiText.T("model_grip_hint") : "",
                18, -108, 42, 414, 24).color = QuestHudElements.Muted;
            Action(models, "refresh", () => workspace?.RefreshCatalog(), 214, 66, 202, 42, () => !Busy && workspace.HasProject);
            Action(models, "prev_model", () => BrowseModel(-1), -160, 1, 304, 55, CanBrowseModels);
            Action(models, "next_model", () => BrowseModel(1), 160, 1, 304, 55, CanBrowseModels);
            Action(models, "zoom_out", () => workspace?.ZoomOut(), -214, -64, 202, 55, CanAdjustPreview);
            Action(models, "reset_view", () => workspace?.ResetView(), 0, -64, 202, 55, CanAdjustPreview);
            Action(models, "zoom_in", () => workspace?.ZoomIn(), 214, -64, 202, 55, CanAdjustPreview);

            var steps = navigationPages[(int)Navigation.Steps].transform;
            for (int i = 0; i < 4; i++)
            {
                int target = i;
                stepButtons[i] = DynamicAction(steps, () => QuestUiText.T("stage_nav", target + 1, QuestUiText.T(QuestGuidedWorkflow.StageKey(target))),
                    () => SetStage(target), i % 2 == 0 ? -160 : 160, 63 - i / 2 * 64, 304, 55);
            }
            previous = Action(steps, "back", PrevStage, -160, -65, 304, 55);
            next = Action(steps, "next", NextStage, 160, -65, 304, 55);

            var projects = navigationPages[(int)Navigation.Projects].transform;
            Label(projects, () => QuestUiText.T("project_picker_controls") + (ProjectPageCount > 1
                    ? " · " + QuestUiText.T("page_count", ProjectPage + 1, ProjectPageCount) : ""),
                17, 0, 89, 630, 22).color = QuestHudElements.Muted;
            for (int i = 0; i < projectCards.Length; i++)
            {
                int slot = i;
                projectCards[i] = DynamicAction(projects, () => ProjectCardLabel(ProjectPage * ProjectPageSize + slot),
                    () => OpenProject(ProjectPage * ProjectPageSize + slot), i % 2 == 0 ? -160 : 160,
                    53 - i / 2 * 54, 304, 50, false, CanBrowseProjects);
                var caption = projectCards[i].GetComponentInChildren<Text>(true);
                caption.rectTransform.offsetMin = new Vector2(12, 1);
                caption.rectTransform.offsetMax = new Vector2(-12, -1);
                caption.resizeTextMinSize = 17;
            }
            Label(projects, ProjectPickerMessage, 17, 0, -39, 630, 21).color = QuestHudElements.Highlight;
            DynamicAction(projects, () => "‹", () => ChangeProjectPage(-1), -285, -76, 52, 45, false, () => ProjectPage > 0);
            projectActions[0] = Action(projects, "new_project", CreateProjectFromPicker, -170, -76, 158, 45, CanBrowseProjects);
            projectActions[1] = Action(projects, "refresh_projects", () => workspace?.RefreshProjects(), 0, -76, 172, 45, CanBrowseProjects);
            projectActions[2] = Action(projects, "open_desktop", () => workspace?.OpenFullStudioOnDesktop(), 170, -76, 158, 45);
            DynamicAction(projects, () => "›", () => ChangeProjectPage(1), 285, -76, 52, 45, false, () => ProjectPage + 1 < ProjectPageCount);
        }

        private void BuildContextTools()
        {
            const float left = -160, right = 160, width = 304, height = 55;
            var add = stageTools[0].transform;
            DynamicAction(add, () => QuestUiText.T(PhysicalCapture ? "leave_capture" : "enter_capture"),
                () => { workspace?.ToggleInspectionMode(); OpenWorkspace(); }, left, 53, width, height, false,
                () => workspace != null && workspace.CanChangeMode);
            Action(add, "start_live", () => { StartLive(); OpenWorkspace(); }, right, 53, width, height,
                CanStartLive);
            DynamicAction(add, () => QuestUiText.T(!PhysicalCapture ? (HasSource || HasCandidate ? "symmetry" : "accept_observation") :
                    realtime != null && realtime.UsingHandheldMarker ? "capture_handheld_tag_on" : "capture_handheld_tag"),
                () =>
                {
                    if (PhysicalCapture) { realtime?.ToggleHandheldTracking(true); OpenWorkspace(); }
                    else if (HasSource || HasCandidate) OpenSymmetry();
                    else workspace?.AcceptReviewedObservations();
                }, left, -11, width, height, false,
                () => PhysicalCapture ? !Busy && !CapturePending && realtime != null : workspace != null &&
                    (HasSource || HasCandidate ? workspace.CanInspectSymmetry : workspace.CanReviewObservation));
            DynamicAction(add, () => QuestUiText.T(HandheldCapture && !realtime.UsingHandheldMarker ?
                    "capture_handheld_no_tag_on" : "capture_handheld_no_tag"),
                () => { realtime?.ToggleHandheldTracking(); OpenWorkspace(); }, right, -11, width, height, false,
                () => PhysicalCapture && !Busy && !CapturePending && realtime != null);
            DynamicAction(add, () => QuestUiText.T(CoverageVisible ? "coverage_hide" : "coverage_show"),
                ToggleCoverage, left, -75, width, height, false, () => HasCoverage);
            var captureRegionButton = DynamicAction(add, () => QuestUiText.T(realtime != null &&
                    (realtime.HasCaptureRegion || realtime.HasSavedCaptureRegion)
                    ? "capture_region_active" : "capture_region"), OpenCaptureRegion, right, -75, width, height, false, CanManageCaptureRegion);
            captureRegionEntry = captureRegionButton.gameObject;
            Label(add, () => HasCoverage ? QuestUiText.T("coverage_legend").Replace("\n", "   ·   ") : "",
                16, 0, 94, 630, 22).color = QuestHudElements.Muted;

            captureRegionTools = QuestHudElements.Container(toolsPanel.transform, "Capture region", 636, 286, 0, -22);
            var region = captureRegionTools.transform;
            Label(region, CaptureRegionInstruction, 21, 0, 69, 610, 58);
            regionBorderOpacity = CaptureOpacitySlider(region, true, left);
            regionFillOpacity = CaptureOpacitySlider(region, false, right);
            DynamicAction(region, () => QuestUiText.T(EditingCaptureRegion ? "capture_region_accept" : "capture_region_active"),
                () =>
                {
                    if (EditingCaptureRegion) realtime.AcceptCaptureRegion();
                    else realtime.BeginCaptureRegion(workspace.CaptureHead);
                    RefreshPresentation();
                },
                -210, -75, 200, height, false, () => EditingCaptureRegion ? CanManageCaptureRegion() : CanSetCaptureRegion());
            DynamicAction(region, () => QuestUiText.T(EditingCaptureRegion ? "symmetry_cancel" : "back_tools"),
                CloseCaptureRegion, 0, -75, 200, height, false);
            Action(region, "capture_region_clear", () => { realtime.ClearCaptureRegion(); CloseCaptureRegion(); },
                210, -75, 200, height, () => CanManageCaptureRegion() && !EditingCaptureRegion && realtime.HasSavedCaptureRegion);
            Action(region, "capture_region_align", () =>
            {
                realtime.AlignCaptureRegion(workspace.CaptureHead);
                RefreshPresentation();
            }, -160, -130, 240, height, () => CanManageCaptureRegion() && !EditingCaptureRegion);
            Action(region, "capture_region_reset", () =>
            {
                realtime.AlignCaptureRegion(workspace.CaptureHead, true);
                RefreshPresentation();
            }, 160, -130, 240, height, () => CanManageCaptureRegion() && !EditingCaptureRegion);

            var prepare = stageTools[1].transform;
            DynamicAction(prepare, () => QuestUiText.T(pointBrush != null && pointBrush.enabled ? "stop_brush" : "brush"),
                () => UseTool(ToggleBrush), left, 53, width, height, false,
                () => !Busy && HasSource && workspace.SelectedSourceIsCalibrated);
            Action(prepare, "cleanup_proposal", ProposeBrushCleanup, right, 53, width, height,
                () => !Busy && HasSource && pointBrush != null && pointBrush.enabled && !RequiresReview);
            Action(prepare, "measurement_tools", ToggleToolPage, left, -11, width, height);
            Action(prepare, "symmetry", OpenSymmetry, right, -11, width, height, CanOpenSymmetry);

            var build = stageTools[2].transform;
            DynamicAction(build, () => QuestUiText.T(Editing ? "stop_editing" : "edit_face"),
                () => UseTool(ArmDirectParameterEdit), left, 53, width, height, false,
                () => !Busy && !RequiresReview && HasCandidate && workspace.HasSelectedPreview);
            Action(build, "heatmap", () => UseTool(ShowHeatmap), right, 53, width, height,
                () => !Busy && !RequiresReview && HasCandidate && workspace.HasSelectedPreview);
            DynamicAction(build, () => QuestUiText.T("detail_level", workspace != null ? workspace.LodLabel : ""),
                CycleLod, left, -11, width, height, false, () => !Busy && !RequiresReview);
            Action(build, "background_jobs", ToggleToolPage, right, -11, width, height);
            Action(build, "symmetry", OpenSymmetry, left, -75, width, height, CanOpenSymmetry);

            var review = stageTools[3].transform;
            Action(review, "export_stl", ExportStl, left, 53, width, height, () => !Busy && HasCandidate && workspace.HasSelectedPreview);
            Action(review, "heatmap", () => UseTool(ShowHeatmap), right, 53, width, height, () => !Busy && HasCandidate && workspace.HasSelectedPreview);
            DynamicAction(review, () => QuestUiText.T("detail_level", workspace != null ? workspace.LodLabel : ""),
                CycleLod, left, -11, width, height, false, () => !Busy);
            Action(review, "measurement_tools", ToggleToolPage, right, -11, width, height);
            Action(review, "symmetry", OpenSymmetry, left, -75, width, height, CanOpenSymmetry);

            symmetryTools = QuestHudElements.Container(toolsPanel.transform, "Symmetry tools", 636, 220, 0, -22);
            var symmetry = symmetryTools.transform;
            Label(symmetry, () => workspace?.SymmetryLabel ?? "", 22, 0, 62, 610, 74);
            Action(symmetry, "symmetry_next", () => workspace.NextSymmetry(), left, -11, width, height,
                () => !EditingSymmetry && workspace?.SymmetryCount > 1 && !workspace.SymmetryPending);
            DynamicAction(symmetry, () => QuestUiText.T(EditingSymmetry ? "symmetry_cancel" : "symmetry_edit"),
                () => workspace.ToggleSymmetryEdit(), right, -11, width, height, false,
                () => workspace?.SymmetryCount > 0 && !workspace.SymmetryPending);
            DynamicAction(symmetry, () => QuestUiText.T(EditingSymmetry ? "symmetry_save" : "symmetry_detect"),
                () => { if (EditingSymmetry) workspace.SaveSymmetry(); else workspace.DetectSymmetry(); }, left, -75, width, height, false,
                () => CanOpenSymmetry() && !workspace.SymmetryPending);
            Action(symmetry, "back_tools", CloseSymmetry, right, -75, width, height,
                () => workspace != null && !workspace.SymmetryPending);

            for (int i = 1; i <= 3; i += 2)
            {
                var measurements = extraTools[i].transform;
                Label(measurements, () => CanMeasureSource() ? "" : QuestUiText.T("measurement_source"),
                    18, 0, 87, 630, 25).color = QuestHudElements.Muted;
                DynamicAction(measurements, () => QuestUiText.T(caliper != null && caliper.enabled ? "stop_measurement" : "measure_span"),
                    () => UseTool(ToggleCaliper), left, 53, width, height, false, CanMeasureSource);
                DynamicAction(measurements, () => QuestUiText.T(radiusGauge != null && radiusGauge.enabled ? "stop_measurement" : "measure_radius"),
                    () => UseTool(ToggleRadius), right, 53, width, height, false, CanMeasureSource);
                DynamicAction(measurements, () => QuestUiText.T(JigActive ? "stop_calibration" : "jig_start"),
                    () => UseTool(StartJigCalibration), left, -11, width, height, false, () => !Busy && !RequiresReview);
                Action(measurements, "jig_record", () => jigGuide?.CaptureCurrentProbePoint(), right, -11, width, height,
                    () => !Busy && JigActive);
                DynamicAction(measurements, () => QuestUiText.T("object_size_value",
                    QuestUiText.T(calibrationSettings != null && calibrationSettings.CurrentPresetName == "Large Object" ? "large_object" : "desk_object")),
                    ToggleCalibrationPreset, left, -75, width, height, false, () => !Busy);
                Action(measurements, "back_tools", ToggleToolPage, right, -75, width, height);
            }
            var jobs = extraTools[2].transform;
            var job = Label(jobs, () => workspace != null && workspace.IsJobCancellationArmed
                    ? QuestUiText.T("cancel_job_hint") : workspace != null ? workspace.SelectedJobLabel : QuestUiText.T("no_jobs"),
                20, 0, 69, 630, 61);
            job.color = QuestHudElements.Muted;
            Action(jobs, "workflow_next", () => workspace?.NextWorkflow(), -214, 5, 202, 50,
                () => !Busy && !RequiresReview && workspace != null && workspace.HasMultipleWorkflows);
            Action(jobs, "workflow_pause", () => workspace?.PauseSelectedWorkflow(), 0, 5, 202, 50,
                () => workspace != null && workspace.CanControlSelectedJob("pause"));
            Action(jobs, "workflow_resume", () => workspace?.ResumeSelectedWorkflow(), 214, 5, 202, 50,
                () => workspace != null && workspace.CanControlSelectedJob("resume"));
            DynamicAction(jobs, () => QuestUiText.T(workspace != null && workspace.IsJobCancellationArmed ? "confirm_cancel_job" : "workflow_cancel"),
                () => workspace?.CancelSelectedWorkflow(), -214, -58, 202, height, false,
                () => workspace != null && workspace.CanControlSelectedJob("cancel"));
            Action(jobs, "workflow_new", () => workspace?.StartReverseEngineeringWorkflow(), 0, -58, 222, height,
                () => !Busy && !CapturePending && !RequiresReview && capture != null);
            Action(jobs, "back_tools", ToggleToolPage, 214, -58, 202, height);
        }

        private bool CanAdjustPreview() => !PhysicalCapture && workspace != null && workspace.HasSelectedPreview;
        private bool HasCoverage => PhysicalCapture ? realtime?.HasCoverageOverlay == true :
            workspace?.HasSelectedPreview == true && workspace.Viewport?.HasCoverageOverlay == true;
        private bool CoverageVisible => PhysicalCapture ? realtime?.CoverageOverlayVisible == true :
            workspace?.Viewport?.CoverageOverlayVisible == true;

        private void ToggleCoverage()
        {
            if (PhysicalCapture) realtime?.ToggleCoverageOverlay();
            else workspace?.Viewport?.ToggleCoverageOverlay();
            RefreshPresentation();
        }

        private void UseTool(Action action)
        {
            action();
            if (ActiveTool) OpenWorkspace();
        }

        private bool CanBrowseModels() => !Busy && !RequiresReview && workspace != null && workspace.IsInspectionMode && workspace.AvailableModelCount > 1;
        private bool CanBrowseProjects() => CanOpenProjects && !CapturePending && workspace.CanChangeProject;

        public void OpenProjects()
        {
            if (!CanOpenProjects) return;
            projectFocus = Mathf.Clamp(workspace.ActiveProjectIndex, 0, Math.Max(0, ProjectCount - 1));
            projectActionFocus = ProjectCount == 0 ? 0 : -1;
            projectStickEngaged = true;
            navigation = Navigation.Projects;
            ShowSurface(Surface.Navigation);
        }

        private void OpenProject(int index)
        {
            if (!CanBrowseProjects() || index < 0 || index >= ProjectCount) return;
            // A project list request can finish before the visible buttons have refreshed.
            if (displayedProjectIds[index % ProjectPageSize] != workspace.ProjectIdAt(index))
            { RefreshPresentation(); return; }
            if (index == workspace.ActiveProjectIndex) { OpenWorkspace(); return; }
            if (workspace.OpenProjectAt(index)) RefreshPresentation();
        }

        private void CreateProjectFromPicker()
        {
            if (CanBrowseProjects() && workspace.CreateProject()) RefreshPresentation();
        }

        private void ChangeProjectPage(int delta)
        {
            int page = Mathf.Clamp(ProjectPage + delta, 0, ProjectPageCount - 1);
            projectFocus = page * ProjectPageSize;
            projectActionFocus = -1;
            RefreshPresentation();
        }

        private string ProjectCardLabel(int index)
        {
            if (index >= ProjectCount) return "";
            string name = QuestHudText.ShortLabel(workspace.ProjectNameAt(index), 24);
            if (projectActionFocus < 0 && index == projectFocus) name = "› " + name;
            string progress = workspace.ProjectStatusAt(index);
            string state = index == workspace.ActiveProjectIndex ? QuestUiText.T("project_current") : "";
            if (!string.IsNullOrEmpty(progress)) state = state.Length == 0 ? progress : state + " · " + progress;
            return state.Length == 0 ? name : name + "\n" + QuestHudText.ShortLabel(state, 29);
        }

        private string ProjectPickerMessage()
        {
            if (workspace == null) return "";
            if (capture == null || string.IsNullOrEmpty(capture.BearerToken)) return QuestUiText.T("pair_first");
            if (CapturePending) return QuestUiText.T("capture_pending");
            if (!string.IsNullOrEmpty(workspace.ProjectPickerStatus)) return QuestHudText.ShortLabel(workspace.ProjectPickerStatus, 76);
            if (workspace.IsBusy) return QuestUiText.T("working");
            return ProjectCount == 0 ? QuestUiText.T("projects_empty") : "";
        }
        private void BrowseModel(int direction)
        {
            if (!CanBrowseModels()) return;
            StopActiveTool();
            if (direction < 0) workspace.PreviousModel(); else workspace.NextModel();
        }
        private void UnitButton(string name, string symbol, float value, float x)
        {
            var button = DynamicAction(unitsPanel.transform, () => symbol, () => SelectUnits(name, value), x, 0, 150, 50, false,
                () => !Busy && HasSource && !workspace.SelectedSourceIsCalibrated);
            unitButtons.Add(new KeyValuePair<Button, float>(button, value));
        }
        private void SelectUnits(string name, float value)
        {
            if (Busy || !HasSource || workspace.SelectedSourceIsCalibrated || capture == null) return;
            selectedUnitName = name; selectedUnitScale = value;
            unitAssetId = workspace.SelectedSourceId; unitProjectId = capture.ProjectId;
            unitRevision = capture.CurrentRevision;
            RefreshPresentation();
        }
        private bool UnitSelectionCurrent => selectedUnitScale > 0 && capture != null && workspace != null &&
            unitProjectId == capture.ProjectId && unitAssetId == workspace.SelectedSourceId &&
            unitRevision == capture.CurrentRevision;

        private Slider CaptureOpacitySlider(Transform parent, bool border, float x)
        {
            string key = border ? "capture_region_border_opacity" : "capture_region_fill_opacity";
            float Opacity() => border
                ? (realtime?.CaptureRegion.BorderOpacity ?? QuestCaptureRegion.DefaultBorderOpacity)
                : (realtime?.CaptureRegion.FillOpacity ?? QuestCaptureRegion.DefaultFillOpacity);
            string Caption() => QuestUiText.T(key, Opacity() * 100f);
            var caption = Label(parent, Caption, 21, x, 20, 302, 26);
            var slider = QuestHudElements.Slider(parent, key, x, -18, 290, 42);
            slider.SetValueWithoutNotify(Opacity());
            slider.onValueChanged.AddListener(value =>
            {
                var region = realtime?.CaptureRegion;
                if (region == null) return;
                if (border) region.SetBorderOpacity(value);
                else region.SetFillOpacity(value);
                caption.text = Caption();
            });
            return slider;
        }

        private Text Label(Transform parent, Func<string> text, int size, float x, float y, float width, float height)
        {
            var label = QuestHudElements.Text(parent, "Label", size, x, y, width, height);
            label.alignment = TextAnchor.MiddleLeft;
            labels.Add(new KeyValuePair<Text, Func<string>>(label, text));
            return label;
        }
        private Button Action(Transform parent, string key, Action action, float x, float y, float width,
            float height, Func<bool> enabled = null) => DynamicAction(parent, () => QuestUiText.T(key), action,
                x, y, width, height, false, enabled);
        private Button DynamicAction(Transform parent, Func<string> caption, Action action, float x, float y,
            float width, float height, bool primaryAction = false, Func<bool> enabled = null)
        {
            var button = QuestHudElements.Button(parent, caption(), action, x, y, width, height, primaryAction);
            labels.Add(new KeyValuePair<Text, Func<string>>(button.GetComponentInChildren<Text>(), caption));
            if (enabled != null) conditions.Add(new KeyValuePair<Button, Func<bool>>(button, enabled));
            return button;
        }

        private void Update()
        {
            bool inputFocused = OVRManager.hasInputFocus;
            if (inputFocused && OVRInput.GetDown(OVRInput.RawButton.Start, OVRInput.Controller.LTouch)) TogglePanel();
            if (!inputFocused) projectStickEngaged = true;
            else if (ProjectPickerVisible) UpdateProjectPickerInput();
            else if (EditingCaptureRegion)
            {
                if (OVRInput.GetDown(OVRInput.RawButton.B, OVRInput.Controller.RTouch)) CloseCaptureRegion();
                else if (OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch)) realtime.AcceptCaptureRegion();
                else realtime.UpdateCaptureRegion(workspace.CaptureHead?.parent);
            }
            else if (EditingSymmetry)
            {
                Vector2 move = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick, OVRInput.Controller.LTouch);
                Vector2 tilt = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick, OVRInput.Controller.RTouch);
                if (move.sqrMagnitude < .04f) move = Vector2.zero;
                if (tilt.sqrMagnitude < .04f) tilt = Vector2.zero;
                if (move != Vector2.zero || tilt != Vector2.zero) workspace.MoveSymmetry(move, tilt);
                if (OVRInput.GetDown(OVRInput.RawButton.B, OVRInput.Controller.RTouch)) workspace.ToggleSymmetryEdit();
                else if (OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch)) workspace.SaveSymmetry();
            }
            // Return from physical capture and open Projects are distinct thumbstick presses.
            else if (inspectionModeLastFrame && CanOpenProjects &&
                OVRInput.GetDown(OVRInput.Button.PrimaryThumbstick, OVRInput.Controller.RTouch)) OpenProjects();
            else if (hudPointer == null || !hudPointer.IsPointingAtUI)
            {
                bool a = OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch);
                bool b = OVRInput.GetDown(OVRInput.RawButton.B, OVRInput.Controller.RTouch);
                if (PhysicalCapture)
                {
                    if (b && toolsPage == 3 && surface == Surface.Tools) CloseCaptureRegion();
                    else if (a) CaptureKeyframe();
                    else if (b) UploadOffline();
                    else if (OVRInput.GetDown(OVRInput.RawButton.X, OVRInput.Controller.LTouch)) StartLive();
                    else if (OVRInput.GetDown(OVRInput.RawButton.Y, OVRInput.Controller.LTouch)) FinishLive();
                    else if (OVRInput.GetDown(OVRInput.Button.PrimaryThumbstick, OVRInput.Controller.LTouch))
                        workspace.AdjustPhysicalPlacement();
                }
                else
                {
                    if (b) ControllerBack();
                    else if (a) ControllerAdvance();
                    if (heatmapViewer != null && heatmapViewer.enabled &&
                        OVRInput.GetDown(OVRInput.RawButton.Y, OVRInput.Controller.LTouch))
                        heatmapViewer.ProbeCurrentPoint();
                }
            }
            inspectionModeLastFrame = workspace != null && workspace.IsInspectionMode;
            if (Time.unscaledTime < nextUpdate) return;
            nextUpdate = Time.unscaledTime + updateInterval;
            RefreshPresentation();
        }

        private void UpdateProjectPickerInput()
        {
            if (OVRInput.GetDown(OVRInput.RawButton.B, OVRInput.Controller.RTouch)) { OpenWorkspace(); return; }
            if (OVRInput.GetDown(OVRInput.RawButton.A, OVRInput.Controller.RTouch))
            {
                if (projectActionFocus < 0) OpenProject(projectFocus);
                else if (projectActions[projectActionFocus].interactable) projectActions[projectActionFocus].onClick.Invoke();
                return;
            }
            Vector2 stick = OVRInput.Get(OVRInput.Axis2D.PrimaryThumbstick, OVRInput.Controller.RTouch);
            if (stick.sqrMagnitude < .25f * .25f) projectStickEngaged = false;
            if (projectStickEngaged || Mathf.Max(Mathf.Abs(stick.x), Mathf.Abs(stick.y)) < .65f) return;
            projectStickEngaged = true;
            if (Mathf.Abs(stick.x) > Mathf.Abs(stick.y))
            {
                int delta = stick.x > 0 ? 1 : -1;
                if (projectActionFocus >= 0)
                    projectActionFocus = Mathf.Clamp(projectActionFocus + delta, 0, projectActions.Length - 1);
                else if (ProjectCount > 0)
                {
                    int column = projectFocus % 2;
                    if (column + delta >= 0 && column + delta < 2)
                        projectFocus = Mathf.Min(projectFocus + delta, ProjectCount - 1);
                    else if (ProjectPage + delta >= 0 && ProjectPage + delta < ProjectPageCount)
                    {
                        int row = projectFocus % ProjectPageSize / 2;
                        int target = (ProjectPage + delta) * ProjectPageSize + row * 2 + (delta < 0 ? 1 : 0);
                        projectFocus = Mathf.Min(target, ProjectCount - 1);
                    }
                }
            }
            else if (projectActionFocus >= 0)
            {
                if (stick.y > 0 && ProjectCount > 0) projectActionFocus = -1;
            }
            else
            {
                int slot = projectFocus % ProjectPageSize;
                if (stick.y > 0 && slot >= 2) projectFocus -= 2;
                if (stick.y < 0)
                {
                    if (slot < 2 && projectFocus + 2 < ProjectCount) projectFocus += 2;
                    else projectActionFocus = slot % 2 == 0 ? 0 : 2;
                }
            }
            RefreshPresentation();
        }

        private void ControllerAdvance()
        {
            if (Busy || ActiveTool || !workspace.IsInspectionMode) return;
            if (RequiresReview)
            {
                if (!ReviewVisible) OpenWorkspace();
                return;
            }
            if (!workspace.HasProject && CanOpenProjects) { OpenProjects(); return; }
            if (PreviewNeedsRecovery || (Stage == 0 && (HasSource || HasCandidate) && !workspace.CanReviewObservation) ||
                (Stage == 1 && HasSource && workspace.SelectedSourceIsCalibrated) || (Stage == 2 && HasCandidate))
                PrimaryAction();
        }

        private void ControllerBack()
        {
            if (Busy) return;
            if (toolsPage == 2 && surface == Surface.Tools) { CloseSymmetry(); return; }
            if (ActiveTool && !RequiresReview) { StopActiveTool(); RefreshPresentation(); return; }
            if (!workspace.IsInspectionMode) return;
            if (hidden || surface != Surface.Task) OpenWorkspace();
            else if (!compact && !RequiresReview) ToggleCompact();
        }

        private string Instruction()
        {
            if (capture == null || string.IsNullOrEmpty(capture.BearerToken)) return QuestUiText.T("pair_first");
            if (workspace == null || !workspace.HasProject) return QuestUiText.T("project_first");
            if (Busy) return QuestUiText.T(workspace.IsPreviewLoading ? "loading_preview_hint" : "busy");
            if (RequiresReview) return QuestUiText.T(workspace.ObservationReviewPending ? "observation_review_hint" : "proposal_hint");
            if (PhysicalCapture) return PhysicalCaptureHint();
            if (PreviewNeedsRecovery) return QuestUiText.T("preview_retry_hint");
            if (ReconstructionInProgress) return QuestUiText.T("reconstruction_background_hint");
            if (workspace.IsJobCancellationArmed) return QuestUiText.T("cancel_job_hint");
            if (JigActive) return QuestUiText.T(jigGuide.CurrentStep switch
            {
                QuestJigCalibrationGuide.CalibrationStep.PromptSeat0 => "jig_origin",
                QuestJigCalibrationGuide.CalibrationStep.PromptSeatX => "jig_x",
                QuestJigCalibrationGuide.CalibrationStep.PromptSeatY => "jig_y",
                _ => "jig_diagonal"
            });
            if (!workspace.HasModels) return QuestUiText.T("scan_first");
            if (Stage == 0) return QuestUiText.T(ScanTaskText().Guidance);
            if (radiusGauge != null && radiusGauge.enabled) return QuestUiText.T("radius_help");
            if (caliper != null && caliper.enabled) return QuestUiText.T("measurement_help");
            if (heatmapViewer != null && heatmapViewer.enabled) return QuestUiText.T("heatmap_help");
            if (Stage == 1 && !HasSource) return QuestUiText.T("select_source");
            if (Stage == 1 && !workspace.SelectedSourceIsCalibrated)
                return QuestUiText.T(UnitSelectionCurrent ? "units_selected" : "choose_units",
                    UnitSelectionCurrent ? QuestUiText.T(selectedUnitName) : "");
            if (Stage == 1) return QuestUiText.T(pointBrush != null && pointBrush.enabled ? "brush_hint" : "scale_ready");
            if (Stage == 2) return QuestUiText.T(Editing ? "edit_hint" : HasCandidate ? "model_ready" : "build_hint");
            if (Stage == 3 && !HasCandidate) return QuestUiText.T("candidate_first");
            return QuestUiText.T("review_hint");
        }

        private string PhysicalCaptureHint()
        {
            if (EditingCaptureRegion) return QuestUiText.T("capture_region_draw");
            if (realtime != null && realtime.CaptureRegionNeedsView) return QuestUiText.T("capture_region_no_surface");
            if (realtime != null && realtime.IsAdaptiveCapture && realtime.IsConnected && !realtime.IsTrackingSuspended)
                return QuestUiText.T(realtime.AdaptiveDecision switch
                {
                    "BLUR_REJECTED" => "adaptive_hold_still",
                    "INSUFFICIENT_SURFACE" => "adaptive_show_surface",
                    "REPEATED_VIEW" => "adaptive_change_view",
                    _ => "adaptive_follow_guide",
                });
            if (realtime != null && realtime.IsSessionActive)
                return QuestUiText.T(!HandheldCapture ? "capture_live_hint" :
                    realtime.UsingHandheldMarker
                        ? (realtime.IsTrackingSuspended ? "capture_marker_waiting" : "capture_handheld_live")
                        : (realtime.IsTrackingSuspended ? "capture_features_waiting" : "capture_features_live"));
            if (capture.FrameCount > 0) return QuestUiText.T("capture_save_hint");
            if (!workspace.PhysicalPlacementReady) return QuestUiText.T("capture_overlay_required");
            if (workspace.PhysicalPlacementNeedsRefit) return QuestUiText.T("capture_refit_hint");
            if (realtime != null && realtime.AdaptiveDecision == "NO_ADDITIONS")
                return QuestUiText.T("adaptive_no_additions");
            if (HandheldCapture) return QuestUiText.T(realtime.UsingHandheldMarker ? "capture_handheld_setup" : "capture_features_setup");
            return QuestUiText.T(workspace.PhysicalPlacementLocked ? "capture_realign_hint" : "capture_alignment_hint");
        }

        private string PrimaryLabel()
        {
            if (PhysicalCapture && realtime != null && realtime.IsSessionActive)
                return QuestUiText.T(realtime.IsAdaptiveCapture && realtime.SupportedPoints >= 10 ? "adaptive_review_action" : "finish_live");
            if (Busy) return QuestUiText.T(workspace != null && workspace.IsPreviewLoading ? "loading_preview" : "working");
            if (workspace == null || !workspace.HasProject) return QuestUiText.T(CanOpenProjects ? "projects_tab" : "open_desktop");
            if (!workspace.HasModels) return QuestUiText.T("open_desktop");
            if (PhysicalCapture)
            {
                if (capture != null && capture.FrameCount > 0) return QuestUiText.T("upload_photos", capture.FrameCount / 2);
                if (!workspace.PhysicalPlacementReady) return QuestUiText.T("retry_preview");
                if (workspace.PhysicalPlacementNeedsRefit) return QuestUiText.T("capture_adjust");
                return QuestUiText.T("start_live");
            }
            if (RequiresReview && !ReviewVisible) return QuestUiText.T("open_review");
            if (RequiresReview && !ReviewFullyShown) return QuestUiText.T("continue_review");
            if (PreviewNeedsRecovery) return QuestUiText.T("retry_preview");
            if (workspace != null && workspace.ObservationReviewPending)
                return QuestUiText.T(workspace.IsAdaptiveObservation ? "adaptive_prepare_cad" : "confirm_observation");
            if (capture != null && capture.HasPendingAnalysis) return QuestUiText.T("confirm_build");
            if (capture != null && capture.HasPendingReview) return QuestUiText.T(capture.CanConfirmPendingReview ? "confirm_change" : "reject_change");
            if (JigActive) return QuestUiText.T("jig_record");
            if (Measuring) return QuestUiText.T("stop_measurement");
            if (Editing) return QuestUiText.T("stop_editing");
            if (Stage == 0) return QuestUiText.T(ScanTaskText().Action);
            if (Stage == 1 && HasSource && !workspace.SelectedSourceIsCalibrated)
                return UnitSelectionCurrent ? QuestUiText.T("confirm_units", QuestUiText.T(selectedUnitName)) : QuestUiText.T("select_units");
            if (Stage == 1) return QuestUiText.T(pointBrush != null && pointBrush.enabled ? "cleanup_proposal" : "build");
            if (ReconstructionInProgress) return QuestUiText.T("working");
            if (Stage == 2) return QuestUiText.T(HasCandidate ? "inspect_model_action" : "analyze");
            return QuestUiText.T("export_step");
        }

        private string TaskPrimaryLabel() => NeedsUnits && !UnitSelectionCurrent ? QuestUiText.T("confirm_scan_units") : PrimaryLabel();

        private bool PrimaryEnabled()
        {
            if (PhysicalCapture && realtime != null && realtime.IsSessionActive) return true;
            if (Busy) return false;
            if (PreviewNeedsRecovery) return true;
            if (JigActive) return true;
            if (workspace == null || !workspace.HasProject || !workspace.HasModels) return workspace != null;
            if (PhysicalCapture) return true;
            if (RequiresReview || Measuring || Editing) return true;
            if (ReconstructionInProgress) return false;
            if (Stage == 1) return HasSource;
            if (Stage == 2) return HasCandidate || (HasSource && workspace.SelectedSourceIsCalibrated);
            return Stage != 3 || HasCandidate && workspace.HasSelectedPreview;
        }

        public void PrimaryAction()
        {
            if (!PrimaryEnabled()) return;
            if (PhysicalCapture && realtime != null && realtime.IsSessionActive) { FinishLive(); return; }
            if (workspace == null || !workspace.HasProject || !workspace.HasModels)
            {
                if (CanOpenProjects && !workspace.HasProject) OpenProjects();
                else workspace?.OpenFullStudioOnDesktop();
                return;
            }
            if (PhysicalCapture)
            {
                if (capture != null && capture.FrameCount > 0) UploadOffline();
                else if (!workspace.PhysicalPlacementReady) ReloadSource();
                else if (workspace.PhysicalPlacementNeedsRefit) workspace.AdjustPhysicalPlacement();
                else StartLive();
                return;
            }
            if (RequiresReview && !ReviewVisible) { OpenWorkspace(); return; }
            if (RequiresReview && !ReviewFullyShown)
            { ChangeReviewPage(1); return; }
            if (PreviewNeedsRecovery) { workspace.RetrySelectedPreview(); return; }
            if (workspace.ObservationReviewPending) { workspace.AcceptReviewedObservations(); return; }
            if (capture != null && capture.HasPendingReview)
            { if (capture.CanConfirmPendingReview) ConfirmDirectParameterChange(); else RejectDirectParameterChange(); return; }
            if (JigActive) { jigGuide.CaptureCurrentProbePoint(); return; }
            if (Measuring || Editing) { StopActiveTool(); return; }
            if (capture != null && capture.HasPendingAnalysis) { workspace.AnalyzeAndBuildSelectedScan("GENERAL_ARBITRARY"); return; }
            if (Stage == 0)
            {
                if (workspace.CanReviewObservation) workspace.AcceptReviewedObservations();
                else if (HasSource && workspace.SelectedSourceIsSupplement)
                {
                    SetStage(2);
                    workspace.AnalyzeAndBuildSelectedScan("GENERAL_ARBITRARY");
                }
                else if (HasSource && workspace.SelectedSourceIsCalibrated)
                {
                    workspace.ToggleInspectionMode();
                    OpenWorkspace();
                }
                else if (!HasSource && !HasCandidate) { navigation = Navigation.Models; ShowSurface(Surface.Navigation); }
                else SetStage(HasCandidate ? 3 : 1);
                return;
            }
            if (Stage == 1)
            {
                if (pointBrush != null && pointBrush.enabled) { ProposeBrushCleanup(); return; }
                if (workspace.SelectedSourceIsCalibrated) { SetStage(2); return; }
                if (!UnitSelectionCurrent) { OpenUnits(); return; }
                capture.TriggerInitialCalibration(unitAssetId, unitRevision, selectedUnitScale,
                    sameProject => { if (sameProject) workspace.RefreshCatalog(); });
                selectedUnitScale = 0;
                return;
            }
            if (Stage == 2)
            {
                if (HasCandidate) SetStage(3);
                else workspace.AnalyzeAndBuildSelectedScan("GENERAL_ARBITRARY");
                return;
            }
            ExportStep();
        }

        private void RestoreTaskStage()
        {
            if (orchestrator == null) return;
            int defaultStage = HasCandidate ? 3 : HasSource && !workspace.SelectedSourceIsCalibrated ? 1 : 0;
            int target = !workspace.OpensAtCompletedCandidate && projectStages.TryGetValue(lastProject, out int saved) &&
                QuestGuidedWorkflow.BlockedReason(saved, 0, workspace.Readiness) == null ? saved : defaultStage;
            var stage = (QuestStudioOrchestrator.StudioStage)target;
            if (orchestrator.StageBlockedReason(stage) == null) orchestrator.SetStage(stage, false);
        }

        private void RefreshPresentation()
        {
            if (panel == null) return;
            if (returnToModelAfterTool && !Busy && !RequiresReview && !CapturePending && workspace != null)
            {
                if (!workspace.IsInspectionMode) workspace.ToggleInspectionMode();
                if (workspace.IsInspectionMode) returnToModelAfterTool = false;
            }
            if (capture != null && lastProject != capture.ProjectId)
            {
                lastProject = capture.ProjectId; selectedUnitScale = 0; surface = Surface.Task;
                restoreProjectStage = true;
                selectReviewWhenReady = false;
            }
            if (workspace != null && lastCandidate != workspace.SelectedCandidateId)
            {
                lastCandidate = workspace.SelectedCandidateId;
                selectReviewWhenReady = !string.IsNullOrEmpty(lastCandidate) && Stage == 2;
            }
            if (!Busy && workspace != null && workspace.HasProject)
            {
                if (restoreProjectStage)
                {
                    restoreProjectStage = false;
                    selectReviewWhenReady = false;
                    OnModelSelectionChanging();
                    RestoreTaskStage();
                }
                else if (selectReviewWhenReady)
                {
                    selectReviewWhenReady = false;
                    SetStage(3);
                }
                if (!string.IsNullOrEmpty(lastProject) && QuestGuidedWorkflow.BlockedReason(Stage, 0, workspace.Readiness) == null)
                    projectStages[lastProject] = Stage;
            }
            if (toolsPage == 2 && (shownStage != Stage || surface != Surface.Tools ||
                RequiresReview || workspace == null || !workspace.IsInspectionMode || !workspace.HasSelectedPreview))
            {
                workspace?.CloseSymmetry();
                toolsPage = 0;
            }
            if (toolsPage == 3 && (surface != Surface.Tools || !PhysicalCapture || RequiresReview))
            {
                realtime?.CancelCaptureRegion();
                toolsPage = 0;
            }
            realtime?.ShowCaptureRegion(PhysicalCapture && !RequiresReview);
            if (shownStage != Stage)
            {
                shownStage = Stage;
                toolsPage = 0;
                if (surface != Surface.Navigation || navigation != Navigation.Projects) surface = Surface.Task;
            }
            if (workspace != null) workspace.SetUiContext(hudPointer, Stage == 0);
            if (RequiresReview)
            {
                compact = false;
            }
            UpdateReview();
            bool showReview = RequiresReview && !Busy && surface == Surface.Task;
            taskPanel.SetActive(surface == Surface.Task && !showReview);
            reviewPanel.SetActive(showReview);
            toolsPanel.SetActive(surface == Surface.Tools && !RequiresReview);
            navigationPanel.SetActive(surface == Surface.Navigation && !RequiresReview);
            detailsPanel.SetActive(surface == Surface.Details);
            ApplyPanelMode();
            projectFocus = Mathf.Clamp(projectFocus, 0, Math.Max(0, ProjectCount - 1));
            if (ProjectCount == 0 && projectActionFocus < 0) projectActionFocus = 0;
            if (reviewPanel.activeInHierarchy && reviewPages.Count > 0)
                highestReviewPage = Math.Max(highestReviewPage, reviewPage);
            foreach (var item in labels) if (item.Key != null) item.Key.text = item.Value();
            foreach (var item in conditions) if (item.Key != null) QuestHudElements.SetAvailable(item.Key, item.Value());
            foreach (var item in unitButtons)
                QuestHudElements.SetSelected(item.Key, UnitSelectionCurrent && selectedUnitScale == item.Value);
            for (int i = 0; i < surfaceTabs.Length; i++)
            {
                surfaceTabs[i].gameObject.SetActive(!RequiresReview || i == (int)Surface.Task || i == (int)Surface.Details);
                QuestHudElements.SetSelected(surfaceTabs[i], i == (int)surface);
            }
            var taskTab = (RectTransform)surfaceTabs[(int)Surface.Task].transform;
            var detailsTab = (RectTransform)surfaceTabs[(int)Surface.Details].transform;
            float tabWidth = RequiresReview ? 330 : 164;
            float tabOffset = RequiresReview ? 174 : 261;
            taskTab.anchoredPosition = new Vector2(-tabOffset, -199);
            detailsTab.anchoredPosition = new Vector2(tabOffset, -199);
            taskTab.sizeDelta = detailsTab.sizeDelta = new Vector2(tabWidth, 54);
            for (int i = 0; i < navigationPages.Length; i++)
            {
                navigationPages[i].SetActive(i == (int)navigation);
                QuestHudElements.SetSelected(navigationTabs[i], i == (int)navigation);
            }
            for (int i = 0; i < projectCards.Length; i++)
            {
                int index = ProjectPage * ProjectPageSize + i;
                displayedProjectIds[i] = workspace?.ProjectIdAt(index);
                projectCards[i].gameObject.SetActive(index < ProjectCount);
                QuestHudElements.SetSelected(projectCards[i], projectActionFocus < 0 && index == projectFocus);
            }
            for (int i = 0; i < projectActions.Length; i++)
                QuestHudElements.SetSelected(projectActions[i], projectActionFocus == i);
            guide.text = Instruction();
            if (compactGuide != null) compactGuide.text = CompactInstruction();
            string captureStatus = realtime != null && realtime.IsConnected
                ? (realtime.IsAdaptiveCapture
                    ? QuestUiText.T("adaptive_progress", realtime.UsefulViews, realtime.SupportedPoints)
                    : QuestUiText.T("live_state", realtime.LivePoints.ToString("N0", QuestUiText.Culture)))
                : capture != null && capture.FrameCount > 0
                    ? QuestUiText.T("photo_state", capture.FrameCount / 2)
                    : null;
            status.text = captureStatus ?? ReadinessLabel();
            compactStatus.text = captureStatus ?? (Busy || ReconstructionInProgress || ActiveTool || Stage == 1 && HasSource ? status.text : "");
            if (status.text == TaskHeading()) status.text = compactStatus.text = "";
            bool primaryAvailable = PrimaryEnabled();
            QuestHudElements.SetAvailable(primary, primaryAvailable && (!NeedsUnits || UnitSelectionCurrent));
            QuestHudElements.SetAvailable(compactPrimary, primaryAvailable);
            QuestHudElements.SetAvailable(reviewPrimary, primaryAvailable);
            QuestHudElements.SetAvailable(previous, Stage > 0 && orchestrator != null &&
                orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)(Stage - 1)) == null);
            QuestHudElements.SetAvailable(next, Stage < 3 && orchestrator != null &&
                orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)(Stage + 1)) == null);
            for (int i = 0; i < stepButtons.Length; i++)
            {
                QuestHudElements.SetAvailable(stepButtons[i], orchestrator != null &&
                    orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)i) == null);
                QuestHudElements.SetSelected(stepButtons[i], i == Stage);
                stageTools[i].SetActive(i == Stage && toolsPage == 0);
                extraTools[i].SetActive(i == Stage && toolsPage == 1);
            }
            symmetryTools.SetActive(toolsPage == 2);
            captureRegionTools.SetActive(toolsPage == 3);
            captureRegionEntry.SetActive(PhysicalCapture);
            if (toolsPage == 3 && realtime != null)
            {
                regionBorderOpacity.SetValueWithoutNotify(realtime.CaptureRegion.BorderOpacity);
                regionFillOpacity.SetValueWithoutNotify(realtime.CaptureRegion.FillOpacity);
                regionBorderOpacity.interactable = regionFillOpacity.interactable = EditingCaptureRegion || realtime.HasSavedCaptureRegion;
            }
            string diagnosticText = QuestUiText.T("diagnostics_help") + "\n" +
                (workspace != null ? workspace.ProjectLabel + "\n" + workspace.SelectedModelDetails + "\n" + workspace.SelectedWorkflowLabel : "") + "\n" +
                (capture != null ? capture.LastStatus : "") + "\n" +
                (workspace != null ? workspace.Status : "") + "\n" +
                (realtime != null ? realtime.LastStatus : "");
            UpdateDiagnostics(diagnosticText);
            string raw = capture != null ? capture.LastStatus ?? "" : "";
            string workspaceStatus = workspace != null ? workspace.Status ?? "" : "";
            if (raw != lastCaptureStatus)
            {
                lastCaptureStatus = raw;
                feedbackKey = raw.Contains("FRAME_EMPTY") || raw.Contains("FRAME_BLACK") ? "passthrough_help" :
                    NeedsAttention(raw) ? "attention" : raw.Contains(" saved to ") ? "export_saved" : "";
                feedbackUntil = Time.unscaledTime + 8f;
            }
            if (workspaceStatus != lastWorkspaceStatus)
            {
                lastWorkspaceStatus = workspaceStatus;
                if (NeedsAttention(workspaceStatus)) { feedbackKey = "attention"; feedbackUntil = Time.unscaledTime + 8f; }
            }
            if (PreviewNeedsRecovery)
            {
                status.text = compactStatus.text = QuestUiText.T("preview_unavailable");
                guide.text = compactGuide.text = QuestUiText.T("preview_retry_hint");
            }
            else if (Time.unscaledTime < feedbackUntil && feedbackKey == "passthrough_help")
            {
                status.text = compactStatus.text = QuestUiText.T("attention_short");
                guide.text = compactGuide.text = QuestUiText.T("passthrough_help");
            }
            else if (Time.unscaledTime < feedbackUntil && feedbackKey == "attention")
            {
                status.text = compactStatus.text = QuestUiText.T("attention_short");
                if (!RequiresReview)
                { guide.text = QuestUiText.T("attention"); compactGuide.text = guide.text; }
            }
            else if (Time.unscaledTime < feedbackUntil && feedbackKey == "export_saved")
                status.text = compactStatus.text = QuestUiText.T("export_saved");
            unitsPanel.SetActive(NeedsUnits);
            minimize.gameObject.SetActive(!RequiresReview);
            reviewBack.gameObject.SetActive(reviewPages.Count > 1);
            reviewDiscard.gameObject.SetActive(!ReviewFullyShown || capture == null || !capture.HasPendingReview || capture.CanConfirmPendingReview);
            bool showStop = ActiveTool && !RequiresReview && !Measuring && !Editing;
            stopTool.gameObject.SetActive(showStop);
            compactStopTool.gameObject.SetActive(showStop);
            var primaryRect = (RectTransform)primary.transform;
            primaryRect.anchoredPosition = new Vector2(showStop ? -100 : 0, -108);
            primaryRect.sizeDelta = new Vector2(showStop ? 430 : 630, 56);
            wristMenu?.RefreshLabels();
        }

        private string ProjectIdentity() => QuestHudText.ShortLabel(workspace != null && workspace.HasProject
            ? workspace.DisplayProjectName : QuestUiText.T("no_project"), 34);

        private string TaskHeading() => QuestUiText.T(RequiresReview ? "task_proposal"
            : capture == null || string.IsNullOrEmpty(capture.BearerToken) ? "task_pair"
            : workspace == null || !workspace.HasProject ? "task_project"
            : PhysicalCapture ? "task_capture"
            : JigActive ? "calibration_active"
            : Measuring ? "measurement_active"
            : Editing ? "edit_active"
            : pointBrush != null && pointBrush.enabled ? "brush_active"
            : heatmapViewer != null && heatmapViewer.enabled ? "heatmap"
            : ReconstructionInProgress ? "reconstruction_in_progress"
            : Stage switch { 0 => ScanTaskText().Heading, 1 => "task_prepare", 2 => "task_build", _ => "task_review" });

        private (string Heading, string Guidance, string Action) ScanTaskText()
        {
            if (!workspace.HasModels) return ("task_add_scan", "scan_first", "open_desktop");
            if (workspace.CanReviewObservation && workspace.IsAdaptiveObservation)
                return ("adaptive_proposal", CoverageVisible ? "adaptive_coverage_hint" : "adaptive_proposal_hint", "open_review");
            if (workspace.CanReviewObservation) return ("task_points", "observation_hint", "accept_observation");
            if (HasCandidate) return ("task_selected_model", "selected_model_hint", "inspect_model_action");
            if (HasSource && workspace.SelectedSourceIsSupplement)
                return ("adaptive_cad_source", "adaptive_cad_hint", "build");
            if (HasSource && workspace.SelectedSourceIsCalibrated)
                return ("task_selected_scan", "adaptive_start_hint", "enter_capture");
            if (HasSource) return ("task_selected_scan", "selected_scan_hint", "prepare_scan_action");
            return ("task_scan", "model_hint", "choose_model");
        }

        private string ToolsHeading() => QuestUiText.T(toolsPage == 3 ? "capture_region" : toolsPage == 2 ? "symmetry" : toolsPage == 1
            ? Stage == 2 ? "background_jobs" : "measurement_tools"
            : Stage switch { 0 => "tools_capture", 1 => "tools_prepare", 2 => "tools_build", _ => "tools_review" });

        private string CompactInstruction()
        {
            if (capture == null || string.IsNullOrEmpty(capture.BearerToken)) return QuestUiText.T("pair_first");
            if (Busy) return QuestUiText.T(workspace != null && workspace.IsPreviewLoading ? "loading_preview_hint" : "working");
            if (workspace == null || !workspace.HasProject) return QuestUiText.T("project_first");
            if (!workspace.HasModels) return QuestUiText.T("scan_first");
            if (PhysicalCapture) return PhysicalCaptureHint();
            if (PreviewNeedsRecovery) return QuestUiText.T("preview_retry_hint");
            if (ActiveTool) return Instruction();
            if (ReconstructionInProgress) return QuestUiText.T("reconstruction_background_hint");
            if (Stage == 1 && !workspace.SelectedSourceIsCalibrated) return QuestUiText.T("compact_scale");
            return QuestUiText.T(Stage switch { 0 => ScanTaskText().Guidance, 1 => "compact_prepare", 2 => "compact_build", _ => "compact_review" });
        }

        private string CompactIdentity() => workspace != null && workspace.HasModels
            ? QuestHudText.ShortLabel(workspace.DisplayProjectName, 27) + " · " + QuestHudText.ShortLabel(workspace.SelectedModelLabel, 26)
            : ProjectIdentity();

        private string ReadinessLabel()
        {
            if (Busy) return QuestUiText.T(workspace != null && workspace.IsPreviewLoading ? "loading_preview" : "working");
            if (RequiresReview) return QuestUiText.T("review_before_apply");
            if (PreviewNeedsRecovery) return QuestUiText.T("preview_unavailable");
            if (ReconstructionInProgress) return workspace.SelectedReconstructionLabel;
            if (workspace == null || !workspace.HasProject) return QuestUiText.T("no_project");
            if (workspace.IsJobCancellationArmed) return QuestUiText.T("cancel_job_ready");
            if (JigActive) return QuestUiText.T("jig_progress", jigGuide.CapturedPointCount + 1);
            if (Measuring) return QuestUiText.T("measurement_active");
            if (Editing) return QuestUiText.T("edit_active");
            if (pointBrush != null && pointBrush.enabled) return QuestUiText.T("brush_active");
            if (PhysicalCapture) return QuestUiText.T(workspace.PhysicalPlacementLocked ? "capture_pose_locked" : "physical_capture");
            if (HasSource) return QuestUiText.T(workspace.SelectedSourceIsCalibrated ? "scale_confirmed" : "scale_needed");
            return QuestUiText.T(HasCandidate ? "model_ready_short" : "no_source_selected");
        }

        private void OpenUnits() => OpenWorkspace();

        private void UpdateReview()
        {
            string text = !RequiresReview ? "" : workspace != null && workspace.ObservationReviewPending
                ? QuestUiText.T(workspace.IsAdaptiveObservation ? "adaptive_review_terms" : "observation_review") : capture != null && capture.HasPendingAnalysis
                    ? capture.PendingAnalysisSummary : capture != null && (capture.HasPendingParameterChange || capture.HasPendingCleaningReview)
                        ? capture.PendingChangeSummary : "";
            string context = text.Length == 0 ? "" : (capture != null ? capture.ProjectId + "|" + capture.CurrentRevision : "") + "|" + text;
            if (context != lastReview)
            {
                lastReview = context; reviewPage = 0; highestReviewPage = -1; reviewPages.Clear();
                if (text.Length > 0) reviewPages.AddRange(QuestHudText.Pages(text));
                if (text.Length > 0) surface = Surface.Task;
            }
            reviewText.text = reviewPages.Count == 0 ? "" : reviewPages[reviewPage];
        }

        private void ChangeReviewPage(int delta)
        {
            if (!ReviewVisible) return;
            reviewPage = Mathf.Clamp(reviewPage + delta, 0, Math.Max(0, reviewPages.Count - 1));
            RefreshPresentation();
        }

        private void UpdateDiagnostics(string text)
        {
            if (text != lastDiagnostics && (surface != Surface.Details || lastDiagnostics.Length == 0))
            {
                lastDiagnostics = text; detailsPage = 0; diagnosticPages.Clear();
                diagnosticPages.AddRange(QuestHudText.Pages(text));
            }
            int count = Math.Max(1, diagnosticPages.Count);
            detailsPage = Mathf.Clamp(detailsPage, 0, count - 1);
            details.text = QuestUiText.T("details_page", detailsPage + 1, count) + "\n" +
                (diagnosticPages.Count > 0 ? diagnosticPages[detailsPage] : "");
        }

        private static bool NeedsAttention(string value)
        {
            string lower = value.ToLowerInvariant();
            return lower.Contains("failed") || lower.Contains("rejected") || lower.Contains("invalid") ||
                lower.Contains("cannot") || lower.Contains("could not") || lower.Contains("not ready") || lower.Contains("expired");
        }
        private void ApplyPanelMode()
        {
            if (panel != null) panel.SetActive(!hidden && !compact);
            if (compactPanel != null) compactPanel.SetActive(!hidden && compact);
            // The wrist menu still needs its ray when the main panel is hidden.
            if (hudPointer != null) hudPointer.enabled = true;
        }
        private void ShowSurface(Surface requested)
        {
            if (RequiresReview && (requested == Surface.Tools || requested == Surface.Navigation)) return;
            if (requested == Surface.Navigation && navigation == Navigation.Projects && !CanOpenProjects)
                navigation = Navigation.Models;
            if (surface != requested && requested == Surface.Details) lastDiagnostics = "";
            if (surface != requested && requested == Surface.Tools) toolsPage = 0;
            compact = false;
            hidden = false;
            surface = requested;
            RefreshPresentation();
        }
        public void OpenWorkspace() => ShowSurface(Surface.Task);
        public void ToggleCompact() { if (RequiresReview) return; compact = !compact; hidden = false; RefreshPresentation(); }
        public void TogglePanel() { hidden = !hidden; RefreshPresentation(); }
        public void ToggleTools() => ShowSurface(surface == Surface.Tools ? Surface.Task : Surface.Tools);
        private void ToggleToolPage() { toolsPage = 1 - toolsPage; RefreshPresentation(); }
        private bool EditingCaptureRegion => realtime != null && realtime.IsEditingCaptureRegion;
        private string CaptureRegionInstruction()
        {
            if (EditingCaptureRegion) return QuestUiText.T("capture_region_draw");
            string key = realtime == null ? "capture_region_box_ready" : realtime.CaptureRegionPersistenceState switch
            {
                "loading" => "capture_region_restoring",
                "saving" => "capture_region_saving",
                "legacy" => "capture_region_needs_anchor",
                "failed" => "capture_region_anchor_failed",
                _ => "capture_region_box_ready"
            };
            return QuestUiText.T(key);
        }
        private bool CanManageCaptureRegion() => PhysicalCapture && !Busy && !RequiresReview &&
            workspace != null && workspace.CaptureHead != null && realtime != null && realtime.CanEditCaptureRegion;
        private bool CanSetCaptureRegion() => CanManageCaptureRegion() &&
            capture != null && capture.FrameCount == 0 && workspace.CaptureHead != null && realtime != null && realtime.CanEditCaptureRegion;
        private void OpenCaptureRegion()
        {
            if (!CanManageCaptureRegion()) return;
            toolsPage = 3;
            if (!realtime.HasCaptureRegion && !realtime.HasSavedCaptureRegion && CanSetCaptureRegion())
                realtime.BeginCaptureRegion(workspace.CaptureHead);
            RefreshPresentation();
        }
        private void CloseCaptureRegion()
        {
            if (EditingCaptureRegion) realtime.CancelCaptureRegion();
            toolsPage = 0;
            RefreshPresentation();
        }
        private bool EditingSymmetry => workspace != null && workspace.IsEditingSymmetry;
        private bool CanOpenSymmetry() => workspace != null && workspace.CanInspectSymmetry && !RequiresReview;
        private void OpenSymmetry()
        {
            if (!CanOpenSymmetry()) return;
            StopActiveTool();
            toolsPage = 2;
            workspace.DetectSymmetry();
            RefreshPresentation();
        }
        private void CloseSymmetry()
        {
            workspace?.CloseSymmetry();
            toolsPage = 0;
            RefreshPresentation();
        }
        private bool CanMeasureSource() => !Busy && HasSource && workspace.SelectedSourceIsCalibrated &&
            workspace.IsInspectionMode && workspace.HasSelectedPreview;
        private void ToggleCaliper()
        {
            if (!CanMeasureSource() || caliper == null) return;
            bool enable = !caliper.enabled;
            StopActiveTool();
            caliper.enabled = enable;
            RefreshPresentation();
        }
        private void ToggleRadius()
        {
            if (!CanMeasureSource() || radiusGauge == null) return;
            bool enable = !radiusGauge.enabled;
            StopActiveTool();
            radiusGauge.enabled = enable;
            RefreshPresentation();
        }
        public void ToggleDetails() => ShowSurface(surface == Surface.Details ? Surface.Task : Surface.Details);
        public void SetStage(int stage)
        {
            if (stage != Stage && orchestrator != null &&
                orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)stage) == null) StopActiveTool();
            orchestrator?.SetStage((QuestStudioOrchestrator.StudioStage)stage);
        }
        public void NextStage() => SetStage(QuestGuidedWorkflow.Next(Stage));
        public void PrevStage() => SetStage(QuestGuidedWorkflow.Previous(Stage));
        public void SetStageScan() => SetStage(0);
        public void SetStageClean() => SetStage(1);
        public void SetStageCad() => SetStage(2);
        public void SetStageInspect() => SetStage(3);
        private bool CanStartLive() => PhysicalCapture && !Busy && !CapturePending &&
            workspace.PhysicalPlacementReady && !workspace.PhysicalPlacementNeedsRefit;
        public void StartLive() { if (CanStartLive()) realtime?.StartRealtime(); }
        public void CaptureKeyframe()
        {
            if (!PhysicalCapture || Busy || EditingCaptureRegion) return;
            if (realtime != null && realtime.IsConnected) realtime.CaptureKeyframe();
            else if (HandheldCapture || (realtime != null && realtime.HasCaptureRegion)) StartLive();
            else if (realtime == null || !realtime.IsSessionActive) capture?.CaptureStereoPair();
        }
        public void UploadOffline() { if (PhysicalCapture && !Busy && (realtime == null || !realtime.IsSessionActive)) capture?.UploadCapturedSession(); }
        public void FinishLive() => realtime?.FinishRealtime();
        public void ReloadSource() => sourceOverlay?.LoadOriginalScan();
        public void ConfirmDirectParameterChange()
        {
            if (Busy) return;
            StopBrush();
            capture?.ConfirmDirectParameterChange();
        }
        public void RejectDirectParameterChange()
        {
            if (Busy || capture == null) return;
            if (workspace != null && workspace.ObservationReviewPending) workspace.CancelObservationReview();
            else if (capture.HasPendingAnalysis) capture.RejectAnalysisProposal();
            else { StopBrush(); capture.RejectDirectParameterChange(); }
            RefreshPresentation();
        }
        public void ProposeBrushCleanup()
        {
            if (Busy || RequiresReview || pointBrush == null || !pointBrush.enabled || !HasSource) return;
            capture?.ProposeBrushCleaning(sourceOverlay, pointBrush.BrushRadiusMm);
            StopBrush();
        }
        public void ArmDirectParameterEdit()
        {
            if (Busy || RequiresReview || !HasCandidate || directModeler == null || !workspace.HasSelectedPreview) return;
            bool enable = !Editing;
            StopActiveTool();
            if (enable) directModeler.ArmParameterEdit();
            RefreshPresentation();
        }
        public void ToggleBrush()
        {
            if (pointBrush == null || Busy || RequiresReview || !HasSource || !workspace.SelectedSourceIsCalibrated) return;
            if (pointBrush.enabled) { StopBrush(); return; }
            StopActiveTool();
            if (workspace.IsInspectionMode) workspace.ToggleInspectionMode();
            if (workspace.IsInspectionMode) return;
            sourceOverlay?.LoadOriginalScan();
            if (caliper != null) caliper.enabled = false;
            if (radiusGauge != null) radiusGauge.enabled = false;
            returnToModelAfterTool = false;
            pointBrush.enabled = true;
        }
        private void StopBrush()
        {
            if (pointBrush == null || !pointBrush.enabled) return;
            pointBrush.enabled = false;
            if (workspace != null && !workspace.IsInspectionMode && !CapturePending)
            {
                returnToModelAfterTool = true;
                if (!Busy && !RequiresReview)
                {
                    workspace.ToggleInspectionMode();
                    returnToModelAfterTool = !workspace.IsInspectionMode;
                }
            }
        }
        private void StopActiveTool()
        {
            if (Busy || RequiresReview) return;
            DeactivateTools();
        }
        private void DeactivateTools()
        {
            if (toolsPage == 3)
            {
                realtime?.CancelCaptureRegion();
                toolsPage = 0;
            }
            if (toolsPage == 2)
            {
                workspace?.CloseSymmetry();
                toolsPage = 0;
            }
            StopBrush();
            if (caliper != null) caliper.enabled = false;
            if (radiusGauge != null) radiusGauge.enabled = false;
            directModeler?.CancelEdit();
            if (heatmapViewer != null) heatmapViewer.enabled = false;
            if (JigActive) jigGuide.CancelCalibration();
        }
        public void ShowHeatmap()
        {
            if (heatmapViewer == null || !HasCandidate || Busy || RequiresReview || !workspace.HasSelectedPreview) return;
            if (heatmapViewer.enabled) { heatmapViewer.enabled = false; return; }
            StopActiveTool();
            heatmapViewer.enabled = true;
            heatmapViewer.FetchAndApplyMetrologyReport();
        }
        public void CycleLod() { if (!Busy && !RequiresReview) { StopActiveTool(); workspace?.CycleLod(); } }
        public void ToggleCalibrationPreset() => calibrationSettings?.TogglePreset();
        public void StartJigCalibration()
        {
            if (Busy || RequiresReview || jigGuide == null) return;
            bool start = !JigActive;
            StopActiveTool();
            if (start) jigGuide.StartCalibration();
            RefreshPresentation();
        }
        public void ExportStep() { if (!Busy && HasCandidate && workspace.HasSelectedPreview) capture?.TriggerExport("STEP", workspace.SelectedCandidateId); }
        public void ExportStl() { if (!Busy && HasCandidate && workspace.HasSelectedPreview) capture?.TriggerExport("STL", workspace.SelectedCandidateId); }
    }

    internal static class QuestHudElements
    {
        public static readonly Color Muted = new Color32(181, 200, 217, 255);
        public static readonly Color Highlight = new Color32(165, 219, 251, 255);
        private static readonly Color Ink = new Color32(23, 35, 47, 255);
        private static readonly Color Inset = new Color32(32, 48, 65, 255);
        private static readonly Color Secondary = new Color32(45, 64, 83, 255);
        private static readonly Color Selected = new Color32(54, 91, 123, 255);
        private static readonly Color Foreground = new Color32(243, 249, 253, 255);
        private static readonly Color Unavailable = new Color32(168, 183, 199, 255);
        private static Sprite roundedSurface;

        public static void SetAvailable(Button button, bool available)
        {
            if (button.interactable == available) return;
            button.interactable = available;
            button.GetComponentInChildren<Text>(true).color = !available ? Unavailable
                : button.targetGraphic.color == Highlight ? Ink : Foreground;
        }

        public static void SetSelected(Button button, bool selected) =>
            button.targetGraphic.color = selected ? Selected : Secondary;

        public static GameObject Container(Transform parent, string name, float width, float height, float x, float y)
        {
            var node = new GameObject(name, typeof(RectTransform));
            node.transform.SetParent(parent, false);
            var rect = node.GetComponent<RectTransform>();
            rect.sizeDelta = new Vector2(width, height); rect.anchoredPosition = new Vector2(x, y);
            return node;
        }
        public static GameObject Panel(Transform parent, string name, float width, float height, float x, float y, bool inset = false)
        {
            var node = Container(parent, name, width, height, x, y);
            var surface = Background(node, inset ? Inset : Ink);
            surface.raycastTarget = !inset;
            return node;
        }

        public static void Rule(Transform parent, float width, float x, float y)
        {
            var line = Container(parent, "Divider", width, 2, x, y).AddComponent<Image>();
            line.color = Selected;
            line.raycastTarget = false;
        }

        private static Image Background(GameObject node, Color color)
        {
            if (roundedSurface == null)
            {
                const int size = 40, radius = 15;
                var texture = new Texture2D(size, size, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
                var pixels = new Color32[size * size];
                for (int y = 0; y < size; y++)
                for (int x = 0; x < size; x++)
                {
                    float dx = Mathf.Max(0, Mathf.Abs(x + .5f - size * .5f) - (size * .5f - radius));
                    float dy = Mathf.Max(0, Mathf.Abs(y + .5f - size * .5f) - (size * .5f - radius));
                    float alpha = Mathf.Clamp01(radius + .5f - Mathf.Sqrt(dx * dx + dy * dy));
                    pixels[y * size + x] = new Color32(255, 255, 255, (byte)(alpha * 255));
                }
                texture.SetPixels32(pixels);
                texture.Apply();
                roundedSurface = Sprite.Create(texture, new Rect(0, 0, size, size), new Vector2(.5f, .5f),
                    100, 0, SpriteMeshType.FullRect, Vector4.one * (radius + 1));
            }
            var image = node.AddComponent<Image>();
            image.sprite = roundedSurface;
            image.type = Image.Type.Sliced;
            image.color = color;
            return image;
        }

        public static Text Text(Transform parent, string name, int fontSize, float x, float y, float width, float height)
        {
            var node = Container(parent, name, width, height, x, y);
            var text = node.AddComponent<Text>();
            text.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            if (text.font == null) text.font = Font.CreateDynamicFontFromOSFont("Arial", fontSize);
            text.fontSize = fontSize; text.color = Foreground;
            text.alignment = TextAnchor.MiddleCenter;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            text.verticalOverflow = VerticalWrapMode.Truncate;
            text.raycastTarget = false;
            text.supportRichText = false;
            return text;
        }
        public static Slider Slider(Transform parent, string name, float x, float y, float width, float height)
        {
            var node = Container(parent, name, width, height, x, y);
            Background(node, Secondary);
            float trackWidth = width - 32;
            var range = Container(node.transform, "Range", trackWidth, height, 0, 0).transform;
            Background(Container(range, "Track", trackWidth, 8, 0, 0), Ink).raycastTarget = false;
            var fill = Background(Container(range, "Fill", 0, 8, 0, 0), Highlight);
            fill.raycastTarget = false;
            var handle = Background(Container(range, "Handle", 23, 25, 0, 0), Foreground);
            handle.raycastTarget = false;
            var slider = node.AddComponent<Slider>();
            slider.targetGraphic = handle;
            slider.fillRect = fill.rectTransform;
            slider.handleRect = handle.rectTransform;
            return slider;
        }

        public static Button Button(Transform parent, string label, Action action, float x, float y,
            float width, float height, bool primary = false)
        {
            var node = Container(parent, label, width, height, x, y);
            var background = Background(node, primary ? Highlight : Secondary);
            var button = node.AddComponent<Button>(); button.targetGraphic = background;
            var colors = button.colors;
            colors.normalColor = new Color(.89f, .93f, .98f);
            colors.highlightedColor = Color.white;
            colors.pressedColor = new Color(.66f, .76f, .86f);
            colors.disabledColor = new Color(.39f, .46f, .54f);
            button.colors = colors;
            button.onClick.AddListener(() => action());
            var caption = Text(node.transform, "Label", 22, 0, 0, width, height);
            caption.rectTransform.anchorMin = Vector2.zero;
            caption.rectTransform.anchorMax = Vector2.one;
            caption.rectTransform.offsetMin = new Vector2(12, 4);
            caption.rectTransform.offsetMax = new Vector2(-12, -4);
            caption.resizeTextForBestFit = true; caption.resizeTextMinSize = 19; caption.resizeTextMaxSize = 22;
            if (primary) { caption.color = Ink; caption.fontStyle = FontStyle.Bold; }
            caption.text = label;
            return button;
        }
    }
}
