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

        private readonly List<KeyValuePair<Text, Func<string>>> labels = new List<KeyValuePair<Text, Func<string>>>();
        private readonly List<KeyValuePair<Button, Func<bool>>> conditions = new List<KeyValuePair<Button, Func<bool>>>();
        private readonly List<GameObject> stageTools = new List<GameObject>();
        private readonly List<GameObject> extraTools = new List<GameObject>();
        private int toolsPage;
        private QuestVirtualCaliper caliper;
        private QuestRadiusGauge radiusGauge;
        private GameObject panel, compactPanel, toolsPanel, detailsPanel;
        private Text guide, status, compactGuide, compactStatus, details;
        private Button primary, compactPrimary, previous, next;
        private readonly Button[] stepButtons = new Button[4];
        private float nextUpdate;
        private bool hidden, compact, toolsOpen, detailsOpen;
        private float selectedUnitScale;
        private string selectedUnitName = "", unitAssetId = "", unitProjectId = "";
        private int unitRevision = -1;
        private string lastCandidate = "", lastProject = "";
        private bool selectReviewWhenReady, restoreProjectStage;
        private int shownStage = -1;
        private QuestWristMenu wristMenu;
        private readonly List<string> diagnosticPages = new List<string>();
        private int detailsPage;
        private string lastDiagnostics = "", lastFeedback = "";
        private float feedbackUntil;

        private int Stage => orchestrator != null ? (int)orchestrator.CurrentStage : 0;
        private bool Busy => workspace == null || workspace.IsBusy ||
            (capture != null && (capture.IsGuidedOperationRunning || capture.IsOfflineUploading));
        private bool PhysicalCapture => workspace != null && !workspace.IsInspectionMode && Stage == 0;
        private bool CapturePending => (realtime != null && realtime.IsSessionActive) ||
            (capture != null && (capture.IsOfflineUploading || capture.FrameCount > 0));
        private bool JigActive => jigGuide != null && (int)jigGuide.CurrentStep >= 1 && (int)jigGuide.CurrentStep <= 4;
        private bool HasSource => workspace != null && workspace.HasSelectedSource;
        public string RecommendedActionLabel => PrimaryLabel();
        public bool RequiresReview => capture != null && (capture.HasPendingReview || capture.HasPendingAnalysis);
        public void RunWristAction() { if (RequiresReview) OpenWorkspace(); else PrimaryAction(); }
        public bool CanRunRecommendedAction => PrimaryEnabled();
        private bool HasCandidate => workspace != null && !string.IsNullOrEmpty(workspace.SelectedCandidateId);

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
            if (rect != null) rect.sizeDelta = new Vector2(900, 840);
            transform.localPosition = new Vector3(0f, -.12f, .95f);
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
            }
            if (pointBrush != null) pointBrush.SetUiPointer(hudPointer);
            if (directModeler != null) directModeler.SetUiPointer(hudPointer);
            ApplyPanelMode();
            RefreshPresentation();
        }

        private void OnDestroy() => QuestUiText.Changed -= RefreshLanguage;
        private void RefreshLanguage() { RefreshPresentation(); wristMenu?.RefreshLabels(); }

        private void BuildPresentation()
        {
            panel = QuestHudElements.Panel(transform, "Guided workspace", 900, 840, 0, 0);
            compactPanel = QuestHudElements.Panel(transform, "Current task", 780, 260, 0, -330);
            Label(panel.transform, () => "Scan2CAD · " + (workspace != null ? workspace.DisplayProjectName : QuestUiText.T("no_project")),
                22, -135, 375, 580, 60);
            Action(panel.transform, "language", QuestUiText.ToggleLanguage, 300, 375, 220, 56);
            for (int i = 0; i < 4; i++)
            {
                int target = i;
                stepButtons[i] = DynamicAction(panel.transform,
                    () => (target + 1) + ". " + QuestUiText.T(QuestGuidedWorkflow.StageKey(target)),
                    () => SetStage(target), -330 + i * 220, 304, 208, 64);
            }
            Label(panel.transform, () => QuestUiText.T("step", Stage + 1,
                QuestUiText.T(QuestGuidedWorkflow.StageKey(Stage))), 27, 0, 241, 840, 42);
            guide = QuestHudElements.Text(panel.transform, "Current instruction", 22, 0, 176, 832, 94);
            status = QuestHudElements.Text(panel.transform, "Readiness", 20, 0, 107, 832, 40);
            status.color = new Color(.57f, .87f, .81f);
            primary = DynamicAction(panel.transform, PrimaryLabel, PrimaryAction, 0, 35, 640, 70, true);
            previous = Action(panel.transform, "back", PrevStage, -290, -47, 240, 56);
            Action(panel.transform, "compact", ToggleCompact, 0, -47, 260, 56);
            next = Action(panel.transform, "next", NextStage, 290, -47, 240, 56);
            Action(panel.transform, "prev_model", () => workspace?.PreviousModel(), -290, -117, 270, 56,
                CanBrowseModels);
            Action(panel.transform, "reset_view", () => workspace?.ResetView(), 0, -117, 260, 56,
                () => !PhysicalCapture && workspace != null && workspace.HasModels);
            Action(panel.transform, "next_model", () => workspace?.NextModel(), 290, -117, 270, 56,
                CanBrowseModels);
            DynamicAction(panel.transform, () => QuestUiText.T(toolsOpen ? "hide_tools" : "tools"),
                ToggleTools, -220, -187, 410, 56);
            DynamicAction(panel.transform, () => QuestUiText.T(detailsOpen ? "hide_details" : "details"),
                ToggleDetails, 220, -187, 410, 56);

            toolsPanel = QuestHudElements.Container(panel.transform, "Context tools", 860, 190, 0, -300);
            detailsPanel = QuestHudElements.Container(panel.transform, "Diagnostics", 850, 190, 0, -302);
            details = QuestHudElements.Text(detailsPanel.transform, "Technical messages", 20, 0, 22, 840, 136);
            details.alignment = TextAnchor.UpperLeft;
            Action(detailsPanel.transform, "previous_page", () => { detailsPage = Mathf.Max(0, detailsPage - 1); RefreshPresentation(); },
                -220, -73, 410, 46, () => detailsPage > 0);
            Action(detailsPanel.transform, "next_page", () => { detailsPage = Mathf.Min(diagnosticPages.Count - 1, detailsPage + 1); RefreshPresentation(); },
                220, -73, 410, 46, () => detailsPage < diagnosticPages.Count - 1);
            for (int i = 0; i < 4; i++)
            {
                stageTools.Add(QuestHudElements.Container(toolsPanel.transform, "Step " + i + " tools", 860, 190, 0, 0));
                extraTools.Add(QuestHudElements.Container(toolsPanel.transform, "Step " + i + " additional tools", 860, 190, 0, 0));
            }
            BuildContextTools();

            compactStatus = QuestHudElements.Text(compactPanel.transform, "Step", 24, 0, 88, 730, 40);
            compactStatus.color = new Color(.57f, .87f, .81f);
            compactGuide = QuestHudElements.Text(compactPanel.transform, "Next instruction", 22, 0, 29, 730, 76);
            compactPrimary = DynamicAction(compactPanel.transform, PrimaryLabel, PrimaryAction, -142, -79, 410, 64, true);
            Action(compactPanel.transform, "show_workspace", ToggleCompact, 230, -79, 285, 64);
        }

        private void BuildContextTools()
        {
            var add = stageTools[0].transform;
            Action(add, "prev_project", () => workspace?.PreviousProject(), -290, 63, 270, 54, CanBrowseProjects);
            Action(add, "refresh_projects", () => workspace?.RefreshProjects(), 0, 63, 270, 54, CanBrowseProjects);
            Action(add, "next_project", () => workspace?.NextProject(), 290, 63, 270, 54, CanBrowseProjects);
            DynamicAction(add, () => QuestUiText.T(PhysicalCapture ? "leave_capture" : "enter_capture"),
                () => workspace?.ToggleInspectionMode(), -290, -1, 270, 54);
            Action(add, "start_live", StartLive, 0, -1, 270, 54,
                () => PhysicalCapture && !Busy && !CapturePending);
            Action(add, "accept_observation", () => workspace?.AcceptReviewedObservations(), 290, -1, 270, 54,
                () => !Busy && !PhysicalCapture);
            Action(add, "open_desktop", () => workspace?.OpenFullStudioOnDesktop(), -145, -65, 410, 54);
            Action(add, "refresh", () => workspace?.RefreshCatalog(), 290, -65, 270, 54, () => !Busy);

            var prepare = stageTools[1].transform;
            UnitButton(prepare, "millimetres", 1f, -325, 63);
            UnitButton(prepare, "centimetres", 10f, -108, 63);
            UnitButton(prepare, "metres", 1000f, 108, 63);
            UnitButton(prepare, "inches", 25.4f, 325, 63);
            DynamicAction(prepare, () => QuestUiText.T(pointBrush != null && pointBrush.enabled ? "stop_brush" : "brush"),
                ToggleBrush, -220, -1, 410, 54, false,
                () => !Busy && HasSource && workspace.SelectedSourceIsCalibrated);
            Action(prepare, "cleanup_proposal", ProposeBrushCleanup, 220, -1, 410, 54,
                () => !Busy && HasSource && pointBrush != null && pointBrush.enabled && !capture.HasPendingReview);
            Action(prepare, "measurement_tools", ToggleToolPage, -220, -65, 410, 54);
            Action(prepare, "reject_change", RejectDirectParameterChange, 220, -65, 410, 54,
                () => capture != null && capture.HasPendingReview && !Busy);

            var build = stageTools[2].transform;
            Action(build, "edit_face", ArmDirectParameterEdit, -220, 63, 410, 54, () => !Busy && HasCandidate);
            Action(build, "reject_change", RejectDirectParameterChange, 220, 63, 410, 54,
                () => capture != null && (capture.HasPendingReview || capture.HasPendingAnalysis) && !Busy);
            Action(build, "workflow_next", () => workspace?.NextWorkflow(), -290, -1, 270, 54);
            Action(build, "workflow_pause", () => workspace?.PauseSelectedWorkflow(), 0, -1, 270, 54, () => !Busy);
            Action(build, "workflow_resume", () => workspace?.ResumeSelectedWorkflow(), 290, -1, 270, 54, () => !Busy);
            Action(build, "workflow_cancel", () => workspace?.CancelSelectedWorkflow(), -220, -65, 410, 54, () => !Busy);
            Action(build, "other_tools", ToggleToolPage, 220, -65, 410, 54);

            var review = stageTools[3].transform;
            Action(review, "export_stl", ExportStl, -220, 63, 410, 54, () => !Busy && HasCandidate);
            Action(review, "heatmap", ShowHeatmap, 220, 63, 410, 54, () => !Busy && HasCandidate);
            Action(review, "zoom_out", () => workspace?.ZoomOut(), -290, -1, 270, 54);
            Action(review, "reset_view", () => workspace?.ResetView(), 0, -1, 270, 54);
            Action(review, "zoom_in", () => workspace?.ZoomIn(), 290, -1, 270, 54);
            DynamicAction(review, () => QuestUiText.T("detail_level", workspace != null ? workspace.LodLabel : ""),
                CycleLod, -220, -65, 410, 54, false, () => !Busy);
            Action(review, "measurement_tools", ToggleToolPage, 220, -65, 410, 54);

            for (int i = 1; i <= 3; i += 2)
            {
                var measurements = extraTools[i].transform;
                DynamicAction(measurements, () => QuestUiText.T(caliper != null && caliper.enabled ? "stop_measurement" : "measure_span"),
                    ToggleCaliper, -220, 63, 410, 54, false, CanMeasureSource);
                DynamicAction(measurements, () => QuestUiText.T(radiusGauge != null && radiusGauge.enabled ? "stop_measurement" : "measure_radius"),
                    ToggleRadius, 220, 63, 410, 54, false, CanMeasureSource);
                Action(measurements, "jig_start", StartJigCalibration, -220, -1, 410, 54, () => !Busy);
                Action(measurements, "jig_record", () => jigGuide?.CaptureCurrentProbePoint(), 220, -1, 410, 54,
                    () => !Busy && jigGuide != null && (int)jigGuide.CurrentStep >= 1 && (int)jigGuide.CurrentStep <= 4);
                DynamicAction(measurements, () => QuestUiText.T("object_size_value",
                    QuestUiText.T(calibrationSettings != null && calibrationSettings.CurrentPresetName == "Large Object" ? "large_object" : "desk_object")),
                    ToggleCalibrationPreset, -220, -65, 410, 54, false, () => !Busy);
                Action(measurements, "back_tools", ToggleToolPage, 220, -65, 410, 54);
            }
            var jobs = extraTools[2].transform;
            Action(jobs, "workflow_new", () => workspace?.StartReverseEngineeringWorkflow(), -220, 63, 410, 54,
                () => !Busy && !CapturePending && capture != null && !capture.HasPendingReview && !capture.HasPendingAnalysis);
            Action(jobs, "confirm_change", ConfirmDirectParameterChange, 220, 63, 410, 54,
                () => !Busy && capture != null && capture.HasPendingReview);
            Action(jobs, "open_desktop", () => workspace?.OpenFullStudioOnDesktop(), -220, -1, 410, 54);
            Action(jobs, "refresh", () => workspace?.RefreshCatalog(), 220, -1, 410, 54, () => !Busy);
            DynamicAction(jobs, () => QuestUiText.T("detail_level", workspace != null ? workspace.LodLabel : ""),
                CycleLod, -220, -65, 410, 54, false, () => !Busy);
            Action(jobs, "back_tools", ToggleToolPage, 220, -65, 410, 54);
        }

        private bool CanBrowseModels() => !Busy && !RequiresReview && workspace != null && workspace.IsInspectionMode && workspace.HasModels;
        private bool CanBrowseProjects() => !Busy && !PhysicalCapture && !CapturePending &&
            capture != null && !capture.HasPendingReview && !capture.HasPendingAnalysis;
        private void UnitButton(Transform parent, string name, float value, float x, float y)
        {
            Action(parent, name, () => SelectUnits(name, value), x, y, 205, 54,
                () => !Busy && HasSource && !workspace.SelectedSourceIsCalibrated);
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

        private Text Label(Transform parent, Func<string> text, int size, float x, float y, float width, float height)
        {
            var label = QuestHudElements.Text(parent, "Label", size, x, y, width, height);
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
            if (OVRInput.GetDown(OVRInput.Button.Start)) TogglePanel();
            if (hudPointer == null || !hudPointer.IsPointingAtUI)
            {
                if (PhysicalCapture)
                {
                    if (OVRInput.GetDown(OVRInput.Button.One)) CaptureKeyframe();
                    if (OVRInput.GetDown(OVRInput.Button.Two)) UploadOffline();
                    if (OVRInput.GetDown(OVRInput.Button.Three)) StartLive();
                    if (OVRInput.GetDown(OVRInput.Button.Four)) FinishLive();
                }
                else if (heatmapViewer != null && heatmapViewer.enabled && OVRInput.GetDown(OVRInput.Button.Four))
                    heatmapViewer.ProbeCurrentPoint();
            }
            if (Time.unscaledTime < nextUpdate) return;
            nextUpdate = Time.unscaledTime + updateInterval;
            RefreshPresentation();
        }

        private string Instruction()
        {
            if (capture == null || string.IsNullOrEmpty(capture.BearerToken)) return QuestUiText.T("pair_first");
            if (workspace == null || !workspace.HasProject) return QuestUiText.T("project_first");
            if (Busy) return QuestUiText.T("busy");
            if (capture.HasPendingAnalysis) return QuestUiText.T("proposal_hint") + "\n" + capture.PendingAnalysisSummary;
            if (capture.HasPendingReview) return capture.PendingChangeSummary;
            if (JigActive) return QuestUiText.T(jigGuide.CurrentStep switch
            {
                QuestJigCalibrationGuide.CalibrationStep.PromptSeat0 => "jig_origin",
                QuestJigCalibrationGuide.CalibrationStep.PromptSeatX => "jig_x",
                QuestJigCalibrationGuide.CalibrationStep.PromptSeatY => "jig_y",
                _ => "jig_diagonal"
            });
            if (PhysicalCapture) return QuestUiText.T("capture_hint");
            if (!workspace.HasModels) return QuestUiText.T("scan_first");
            if (Stage == 0) return QuestUiText.T("model_hint");
            if (radiusGauge != null && radiusGauge.enabled) return QuestUiText.T("radius_help");
            if (caliper != null && caliper.enabled) return QuestUiText.T("measurement_help");
            if (toolsPage == 1 && (Stage == 1 || Stage == 3) && !HasSource) return QuestUiText.T("measurement_source");
            if (Stage == 1 && !HasSource) return QuestUiText.T("select_source");
            if (Stage == 1 && !workspace.SelectedSourceIsCalibrated)
                return QuestUiText.T(UnitSelectionCurrent ? "units_selected" : "choose_units",
                    UnitSelectionCurrent ? QuestUiText.T(selectedUnitName) : "");
            if (Stage == 1) return QuestUiText.T(pointBrush != null && pointBrush.enabled ? "brush_hint" : "scale_ready");
            if (Stage == 2) return QuestUiText.T(HasCandidate ? "edit_hint" : "build_hint");
            if (Stage == 3 && !HasCandidate) return QuestUiText.T("candidate_first");
            return QuestUiText.T("review_hint");
        }

        private string PrimaryLabel()
        {
            if (PhysicalCapture && realtime != null && realtime.IsSessionActive) return QuestUiText.T("finish_live");
            if (Busy) return QuestUiText.T("working");
            if (workspace == null || !workspace.HasProject || !workspace.HasModels) return QuestUiText.T("open_desktop");
            if (PhysicalCapture)
            {
                if (realtime != null && realtime.IsSessionActive) return QuestUiText.T("finish_live");
                if (capture != null && capture.FrameCount > 0) return QuestUiText.T("upload_photos", capture.FrameCount / 2);
                return QuestUiText.T("capture_pair");
            }
            if (capture != null && capture.HasPendingAnalysis) return QuestUiText.T("confirm_build");
            if (capture != null && capture.HasPendingReview) return QuestUiText.T(capture.CanConfirmPendingReview ? "confirm_change" : "reject_change");
            if (JigActive) return QuestUiText.T("jig_record");
            if (Stage == 0) return QuestUiText.T(HasCandidate ? "review" : "prepare");
            if (Stage == 1 && HasSource && !workspace.SelectedSourceIsCalibrated)
                return UnitSelectionCurrent ? QuestUiText.T("confirm_units", QuestUiText.T(selectedUnitName)) : QuestUiText.T("select_units");
            if (Stage == 1) return QuestUiText.T(pointBrush != null && pointBrush.enabled ? "cleanup_proposal" : "build");
            if (Stage == 2) return QuestUiText.T(HasCandidate ? "review" : "analyze");
            return QuestUiText.T("export_step");
        }

        private bool PrimaryEnabled()
        {
            if (PhysicalCapture && realtime != null && realtime.IsSessionActive) return true;
            if (Busy) return false;
            if (JigActive) return true;
            if (workspace == null || !workspace.HasProject || !workspace.HasModels) return workspace != null;
            if (PhysicalCapture) return true;
            if (capture != null && (capture.HasPendingAnalysis || capture.HasPendingReview)) return true;
            if (Stage == 1) return HasSource && (workspace.SelectedSourceIsCalibrated || UnitSelectionCurrent);
            if (Stage == 2) return HasCandidate || (HasSource && workspace.SelectedSourceIsCalibrated);
            return Stage != 3 || HasCandidate;
        }

        public void PrimaryAction()
        {
            if (!PrimaryEnabled()) return;
            if (workspace == null || !workspace.HasProject || !workspace.HasModels) { workspace?.OpenFullStudioOnDesktop(); return; }
            if (PhysicalCapture)
            {
                if (realtime != null && realtime.IsSessionActive) FinishLive();
                else if (capture != null && capture.FrameCount > 0) UploadOffline();
                else CaptureKeyframe();
                return;
            }
            if (capture != null && capture.HasPendingReview)
            { if (capture.CanConfirmPendingReview) ConfirmDirectParameterChange(); else RejectDirectParameterChange(); return; }
            if (JigActive) { jigGuide.CaptureCurrentProbePoint(); return; }
            if (capture != null && capture.HasPendingAnalysis) { workspace.AnalyzeAndBuildSelectedScan("GENERAL_ARBITRARY"); return; }
            if (Stage == 0) { SetStage(HasCandidate ? 3 : 1); return; }
            if (Stage == 1)
            {
                if (pointBrush != null && pointBrush.enabled) { ProposeBrushCleanup(); return; }
                if (workspace.SelectedSourceIsCalibrated) { SetStage(2); return; }
                if (!UnitSelectionCurrent) { capture?.ReportStatus(QuestUiText.T("calibration_selection_changed")); return; }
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

        private void RefreshPresentation()
        {
            if (panel == null) return;
            if (capture != null && lastProject != capture.ProjectId)
            {
                lastProject = capture.ProjectId; selectedUnitScale = 0; toolsOpen = false; detailsOpen = false;
                restoreProjectStage = true;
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
                    orchestrator?.SetStage((QuestStudioOrchestrator.StudioStage)(HasCandidate ? 3 : HasSource ? 1 : 0), false);
                }
                else if (selectReviewWhenReady)
                {
                    selectReviewWhenReady = false;
                    SetStage(3);
                }
            }
            if (shownStage != Stage)
            {
                shownStage = Stage; toolsPage = 0; toolsOpen = Stage == 1 && HasSource && !workspace.SelectedSourceIsCalibrated;
                detailsOpen = false;
            }
            if (capture != null && (capture.HasPendingAnalysis || capture.HasPendingReview))
            {
                compact = false;
                if (capture.HasPendingReview) toolsOpen = true;
            }
            foreach (var item in labels) if (item.Key != null) item.Key.text = item.Value();
            foreach (var item in conditions) if (item.Key != null) item.Key.interactable = item.Value();
            guide.fontSize = capture != null && capture.HasPendingAnalysis ? 20 : 22;
            guide.text = Instruction();
            if (compactGuide != null) compactGuide.text = CompactInstruction();
            string model = workspace != null && workspace.HasModels ? workspace.SelectedModelLabel : QuestUiText.T("no_model");
            status.text = realtime != null && realtime.IsConnected
                ? QuestUiText.T("live_state", realtime.LivePoints.ToString("N0", QuestUiText.Culture))
                : capture != null && capture.FrameCount > 0
                    ? QuestUiText.T("photo_state", capture.FrameCount / 2)
                    : QuestUiText.T(PhysicalCapture ? "physical_capture" : "model_view") + " · " + model;
            compactStatus.text = QuestUiText.T("step", Stage + 1, QuestUiText.T(QuestGuidedWorkflow.StageKey(Stage)));
            primary.interactable = compactPrimary.interactable = PrimaryEnabled();
            previous.interactable = Stage > 0 && orchestrator != null &&
                orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)(Stage - 1)) == null;
            next.interactable = Stage < 3 && orchestrator != null &&
                orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)(Stage + 1)) == null;
            for (int i = 0; i < stepButtons.Length; i++)
            {
                stepButtons[i].interactable = orchestrator != null &&
                    orchestrator.StageBlockedReason((QuestStudioOrchestrator.StudioStage)i) == null;
                stepButtons[i].GetComponent<Image>().color = i == Stage
                    ? QuestHudElements.Accent : QuestHudElements.Secondary;
                stageTools[i].SetActive(i == Stage && toolsPage == 0);
                extraTools[i].SetActive(i == Stage && toolsPage == 1);
            }
            string diagnosticText = QuestUiText.T("diagnostics_help") + "\n" +
                (capture != null ? capture.LastStatus : "") + "\n" +
                (workspace != null ? workspace.Status : "") + "\n" +
                (realtime != null ? realtime.LastStatus : "");
            UpdateDiagnostics(diagnosticText);
            string raw = capture != null ? capture.LastStatus ?? "" : "";
            string feedback = raw + " | " + (workspace != null ? workspace.Status : "");
            if (feedback != lastFeedback) { lastFeedback = feedback; feedbackUntil = Time.unscaledTime + 8f; }
            if (raw.Contains("FRAME_EMPTY") || raw.Contains("FRAME_BLACK"))
            {
                status.text = QuestUiText.T("attention_short");
                guide.text = compactGuide.text = QuestUiText.T("passthrough_help");
            }
            else if (Time.unscaledTime < feedbackUntil && (NeedsAttention(raw) || NeedsAttention(workspace != null ? workspace.Status ?? "" : "")))
            {
                status.text = QuestUiText.T("attention_short");
                if (capture == null || (!capture.HasPendingReview && !capture.HasPendingAnalysis))
                { guide.text = QuestUiText.T("attention"); compactGuide.text = guide.text; }
            }
            else if (raw.Contains(" saved to ")) status.text = QuestUiText.T("export_saved");
            toolsPanel.SetActive(toolsOpen && !detailsOpen);
            detailsPanel.SetActive(detailsOpen);
            ApplyPanelMode();
            wristMenu?.RefreshLabels();
        }

        private string CompactInstruction()
        {
            if (Busy) return QuestUiText.T("working");
            if (workspace == null || !workspace.HasProject) return QuestUiText.T("project_first");
            if (!workspace.HasModels) return QuestUiText.T("scan_first");
            if (PhysicalCapture) return QuestUiText.T("capture_evidence");
            if (Stage == 1 && !workspace.SelectedSourceIsCalibrated) return QuestUiText.T("compact_scale");
            return QuestUiText.T(Stage switch { 0 => "compact_add", 1 => "compact_prepare", 2 => "compact_build", _ => "compact_review" });
        }

        private void UpdateDiagnostics(string text)
        {
            if (text != lastDiagnostics)
            {
                lastDiagnostics = text; detailsPage = 0; diagnosticPages.Clear();
                var lines = new List<string>();
                foreach (string sourceLine in text.Replace("\r", "").Split('\n'))
                {
                    if (sourceLine.Length == 0) { lines.Add(""); continue; }
                    for (int at = 0; at < sourceLine.Length; at += 78)
                        lines.Add(sourceLine.Substring(at, Math.Min(78, sourceLine.Length - at)));
                }
                for (int first = 0; first < lines.Count; first += 4)
                    diagnosticPages.Add(string.Join("\n", lines.GetRange(first, Math.Min(4, lines.Count - first))));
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
        public void OpenWorkspace() { compact = false; hidden = false; RefreshPresentation(); }
        public void ToggleCompact() { compact = !compact; hidden = false; RefreshPresentation(); }
        public void TogglePanel() { hidden = !hidden; ApplyPanelMode(); }
        public void ToggleTools() { toolsOpen = !toolsOpen; toolsPage = 0; detailsOpen = false; RefreshPresentation(); }
        private void ToggleToolPage() { toolsPage = 1 - toolsPage; RefreshPresentation(); }
        private bool CanMeasureSource() => !Busy && HasSource && workspace.SelectedSourceIsCalibrated && workspace.IsInspectionMode;
        private void ToggleCaliper()
        {
            if (!CanMeasureSource() || caliper == null) return;
            caliper.enabled = !caliper.enabled;
            if (radiusGauge != null) radiusGauge.enabled = false;
        }
        private void ToggleRadius()
        {
            if (!CanMeasureSource() || radiusGauge == null) return;
            radiusGauge.enabled = !radiusGauge.enabled;
            if (caliper != null) caliper.enabled = false;
        }
        public void ToggleDetails() { detailsOpen = !detailsOpen; RefreshPresentation(); }
        public void SetStage(int stage) { orchestrator?.SetStage((QuestStudioOrchestrator.StudioStage)stage); }
        public void NextStage() => orchestrator?.NextStage();
        public void PrevStage() => orchestrator?.PrevStage();
        public void SetStageScan() => SetStage(0);
        public void SetStageClean() => SetStage(1);
        public void SetStageCad() => SetStage(2);
        public void SetStageInspect() => SetStage(3);
        public void StartLive() { if (PhysicalCapture && !Busy) realtime?.StartRealtime(); }
        public void CaptureKeyframe()
        {
            if (!PhysicalCapture || Busy) return;
            if (realtime != null && realtime.IsConnected) realtime.CaptureKeyframe();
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
            if (capture.HasPendingAnalysis) capture.RejectAnalysisProposal();
            else { StopBrush(); capture.RejectDirectParameterChange(); }
        }
        public void ProposeBrushCleanup() { if (!Busy) capture?.ProposeBrushCleaning(sourceOverlay, pointBrush != null ? pointBrush.BrushRadiusMm : 25f); }
        public void ArmDirectParameterEdit() { if (!Busy) directModeler?.ArmParameterEdit(); }
        public void ToggleBrush()
        {
            if (pointBrush == null || Busy || !HasSource || !workspace.SelectedSourceIsCalibrated) return;
            if (pointBrush.enabled) { StopBrush(); return; }
            if (workspace.IsInspectionMode) workspace.ToggleInspectionMode();
            if (workspace.IsInspectionMode) return;
            sourceOverlay?.LoadOriginalScan();
            if (caliper != null) caliper.enabled = false;
            if (radiusGauge != null) radiusGauge.enabled = false;
            pointBrush.enabled = true;
        }
        private void StopBrush()
        {
            if (pointBrush == null || !pointBrush.enabled) return;
            pointBrush.enabled = false;
            if (workspace != null && !workspace.IsInspectionMode && !CapturePending)
                workspace.ToggleInspectionMode();
        }
        public void ShowHeatmap()
        {
            if (heatmapViewer == null || !HasCandidate || Busy) return;
            heatmapViewer.enabled = true;
            heatmapViewer.FetchAndApplyMetrologyReport();
        }
        public void CycleLod() => workspace?.CycleLod();
        public void ToggleCalibrationPreset() => calibrationSettings?.TogglePreset();
        public void StartJigCalibration() => jigGuide?.StartCalibration();
        public void ExportStep() { if (!Busy && HasCandidate) capture?.TriggerExport("STEP", workspace.SelectedCandidateId); }
        public void ExportStl() { if (!Busy && HasCandidate) capture?.TriggerExport("STL", workspace.SelectedCandidateId); }
    }

    internal static class QuestHudElements
    {
        public static readonly Color Accent = new Color(.12f, .46f, .4f);
        public static readonly Color Secondary = new Color(.13f, .2f, .28f);
        public static GameObject Container(Transform parent, string name, float width, float height, float x, float y)
        {
            var node = new GameObject(name, typeof(RectTransform));
            node.transform.SetParent(parent, false);
            var rect = node.GetComponent<RectTransform>();
            rect.sizeDelta = new Vector2(width, height); rect.anchoredPosition = new Vector2(x, y);
            return node;
        }
        public static GameObject Panel(Transform parent, string name, float width, float height, float x, float y)
        {
            var node = Container(parent, name, width, height, x, y);
            node.AddComponent<Image>().color = new Color(.025f, .045f, .07f, .94f);
            return node;
        }
        public static Text Text(Transform parent, string name, int fontSize, float x, float y, float width, float height)
        {
            var node = Container(parent, name, width, height, x, y);
            var text = node.AddComponent<Text>();
            text.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
            if (text.font == null) text.font = Font.CreateDynamicFontFromOSFont("Arial", fontSize);
            text.fontSize = fontSize; text.color = Color.white;
            text.alignment = TextAnchor.MiddleCenter;
            text.horizontalOverflow = HorizontalWrapMode.Wrap;
            text.verticalOverflow = VerticalWrapMode.Truncate;
            text.raycastTarget = false;
            text.supportRichText = false;
            return text;
        }
        public static Button Button(Transform parent, string label, Action action, float x, float y,
            float width, float height, bool primary = false)
        {
            var node = Container(parent, label, width, height, x, y);
            var background = node.AddComponent<Image>(); background.color = primary ? Accent : Secondary;
            var button = node.AddComponent<Button>(); button.targetGraphic = background;
            var colors = button.colors; colors.highlightedColor = new Color(.65f, .88f, 1f);
            colors.disabledColor = new Color(.55f, .58f, .62f, .75f); button.colors = colors;
            button.onClick.AddListener(() => action());
            Text(node.transform, "Label", 22, 0, 0, width - 24, height - 12).text = label;
            return button;
        }
    }
}
