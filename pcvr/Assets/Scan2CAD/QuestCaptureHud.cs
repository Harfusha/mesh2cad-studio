// Minimal cockpit in passthrough: physical environment stays visible.
// The panel is head-locked at the edge of the field of view, not a VR room.
using UnityEngine;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureHud : MonoBehaviour
    {
        private const string PassthroughLinkAdvice =
            "Zapněte Beta -> Passthrough over Link v Meta Quest Link PC aplikaci.";

        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private Text workspaceLabel;
        [SerializeField] private Text modelLabel;
        [SerializeField] private Text workflowLabel;
        [SerializeField] private QuestCaptureBridge capture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private QuestSessionBootstrap session;
        [SerializeField] private QuestStudioOrchestrator orchestrator;
        [SerializeField] private QuestPointBrush pointBrush;
        [SerializeField] private QuestDirectModeler directModeler;
        [SerializeField] private QuestHeatmapViewer heatmapViewer;
        [SerializeField] private QuestCalibrationSettings calibrationSettings;
        [SerializeField] private QuestJigCalibrationGuide jigGuide;
        [SerializeField] private Text stageLabel;
        [SerializeField] private Text title;
        [SerializeField] private Text status;
        [SerializeField] private Text advice;
        [SerializeField] private GameObject panel;
        [SerializeField] private GameObject compactPanel;
        [SerializeField] private Text compactStatus;
        [SerializeField] private QuestVrHudPointer hudPointer;
        [SerializeField] private bool startCompact = true;
        [SerializeField] private float updateInterval = 0.2f;

        private float nextUpdate;
        private bool hidden;
        private bool compact;

        private void Start()
        {
            compact = startCompact;
            ApplyPanelMode();
        }

        private void ApplyPanelMode()
        {
            if (panel != null) panel.SetActive(!hidden && !compact);
            if (compactPanel != null) compactPanel.SetActive(!hidden && compact);
            if (hudPointer != null) hudPointer.enabled = !hidden;
        }

        public void ToggleCompact()
        {
            compact = !compact;
            ApplyPanelMode();
        }

        private void Update()
        {
            // Controllers are available even when UI ray interaction isn't configured.
            if (workspace == null || !workspace.IsInspectionMode)
            {
                // Exactly ONE component owns controller buttons in capture
                // mode. AlignmentControls only manipulates the transform.
                // Without this guard A could encode two pairs in one frame.
                if (OVRInput.GetDown(OVRInput.Button.One)) CaptureKeyframe();
                if (OVRInput.GetDown(OVRInput.Button.Two)) UploadOffline();
                if (OVRInput.GetDown(OVRInput.Button.Three)) StartLive();
                if (OVRInput.GetDown(OVRInput.Button.Four)) FinishLive();
            }
            else if (OVRInput.GetDown(OVRInput.Button.Four))
            {
                heatmapViewer?.ProbeCurrentPoint();
            }
            if (OVRInput.GetDown(OVRInput.Button.Start)) TogglePanel();
            if (Time.unscaledTime < nextUpdate) return;
            nextUpdate = Time.unscaledTime + updateInterval;
            if (title != null) title.text = "SCAN2CAD STUDIO | PCVR";
            if (stageLabel != null && orchestrator != null)
            {
                string stageName;
                switch (orchestrator.CurrentStage)
                {
                    case QuestStudioOrchestrator.StudioStage.Scan: stageName = "SNÍMÁNÍ"; break;
                    case QuestStudioOrchestrator.StudioStage.Clean: stageName = "ČIŠTĚNÍ"; break;
                    case QuestStudioOrchestrator.StudioStage.Cad: stageName = "MODELOVÁNÍ CAD"; break;
                    default: stageName = "KONTROLA A EXPORT"; break;
                }
                string lodInfo = workspace != null ? "  ·  LOD " + workspace.LodLabel : "";
                string presetInfo = calibrationSettings != null ? "  ·  " + calibrationSettings.CurrentPresetName : "";
                stageLabel.text = "KROK " + ((int)orchestrator.CurrentStage + 1) + "/4  ·  " +
                    stageName + lodInfo + presetInfo;
            }
            if (compactStatus != null)
            {
                string mode = workspace != null && workspace.IsInspectionMode
                    ? "PROHLÍDKA" : "SNÍMÁNÍ";
                string subject = workspace != null
                    ? workspace.SelectedModelLabel : "Bez vybraného modelu";
                string state = realtime != null && realtime.IsConnected
                    ? "ŽIVĚ  ·  " + realtime.LivePoints.ToString("N0") + " bodů"
                    : capture != null && capture.IsOfflineUploading
                        ? "Nahrávají se offline snímky…"
                        : capture != null && capture.FrameCount > 0
                            ? "Offline: " + (capture.FrameCount / 2) + " párů  ·  B = nahrát"
                            : "Připraveno";
                string presetInfo = calibrationSettings != null ? " [" + (calibrationSettings.CurrentPresetName == "Large Object" ? "LRG" : "DSK") + "]" : "";
                compactStatus.text = "SCAN2CAD  ·  " + mode + "  ·  LOD " + (workspace != null ? workspace.LodLabel : "50k") + presetInfo +
                    "\n" + subject + " | " + state;
            }
            if (workspaceLabel != null && workspace != null)
                workspaceLabel.text = (workspace.IsInspectionMode ? "PROHLÍDKA  ·  " : "SNÍMÁNÍ  ·  ") +
                    workspace.ProjectLabel + "\n" + workspace.Status;
            if (modelLabel != null && workspace != null)
                modelLabel.text = "MODEL  ·  " + workspace.SelectedModelLabel +
                    "\n" + workspace.SelectedModelStatus;
            if (workflowLabel != null && workspace != null)
                workflowLabel.text = "POSTUP  ·  " + workspace.SelectedWorkflowLabel +
                    "  ·  Návrhy: " + workspace.AnalysisProposalCount +
                    "  ·  Dotazy: " + workspace.PendingQuestions;
            if (status != null)
            {
                status.text = realtime != null
                    ? (realtime.IsConnected ? "ŽIVĚ  ·  " : "PŘIPRAVENO  ·  ") + realtime.LastStatus +
                      "\nStereo body: " + realtime.LivePoints.ToString("N0") +
                      (capture != null && capture.FrameCount > 0
                          ? "\nOffline páry ve frontě: " + (capture.FrameCount / 2) : "") +
                      (capture != null && (workspace == null || !workspace.IsInspectionMode)
                          ? "\n" + capture.CameraStatus : "")
                    : "Služba snímání není připojena";
            }
            if (advice != null)
            {
                advice.text = workspace != null && workspace.IsInspectionMode
                    ? "X/Y: předchozí/další model  ·  Pravá páčka: otočit  ·  Levá: posun\n" +
                      "Grip: posun/měřítko  ·  Spouště: přiblížení  ·  Klik páčky: reset\n" +
                      "Klik pravé páčky: snímání  ·  Menu: skrýt rozhraní"
                    : "A: snímat stereo pár  ·  B: nahrát offline snímky\n" +
                      "X: živé snímání  ·  Y: dokončit  ·  Klik pravé páčky: prohlídka\n" +
                      "Stereo pozorování nejsou ověřená CAD geometrie.";
                if (capture != null && !string.IsNullOrEmpty(capture.LastStatus) &&
                    !capture.LastStatus.StartsWith("Captured"))
                    advice.text += "\n" + capture.LastStatus;
                if (capture != null && capture.LastStatus != null &&
                    (capture.LastStatus.Contains("PASSTHROUGH_LEFT_FRAME_EMPTY") ||
                     capture.LastStatus.Contains("PASSTHROUGH_RIGHT_FRAME_EMPTY") ||
                     capture.LastStatus.Contains("PASSTHROUGH_LEFT_FRAME_BLACK") ||
                     capture.LastStatus.Contains("PASSTHROUGH_RIGHT_FRAME_BLACK")))
                    advice.text = PassthroughLinkAdvice + "\n" + advice.text;
                if (orchestrator != null &&
                    orchestrator.CurrentStage == QuestStudioOrchestrator.StudioStage.Clean &&
                    pointBrush != null)
                    advice.text += "\n" + pointBrush.LastStatus;
                if (orchestrator != null &&
                    orchestrator.CurrentStage == QuestStudioOrchestrator.StudioStage.InspectExport)
                    advice.text += "\nMapa odchylek není dostupná: report není navázán na vrcholy zobrazené sítě.";
                if (directModeler != null && directModeler.IsInteracting)
                    advice.text += "\n" + directModeler.LastStatus;
                else if (directModeler != null && directModeler.LastStatus != "No direct edit committed.")
                    advice.text += "\n" + directModeler.LastStatus;
            }
        }

        public void StartLive()
        {
            if (workspace != null && workspace.IsInspectionMode) return;
            realtime?.StartRealtime();
        }

        public void CaptureKeyframe()
        {
            if (workspace != null && workspace.IsInspectionMode) return;
            if (realtime != null && realtime.IsConnected)
                realtime.CaptureKeyframe();
            else if (realtime == null || !realtime.IsSessionActive)
                capture?.CaptureStereoPair();
        }

        public void UploadOffline()
        {
            if (workspace != null && workspace.IsInspectionMode) return;
            if (realtime != null && realtime.IsSessionActive) return;
            capture?.UploadCapturedSession();
        }

        public void FinishLive() => realtime?.FinishRealtime();
        public void ReloadSource() => sourceOverlay?.LoadOriginalScan();
        public void ConfirmDirectParameterChange() => capture?.ConfirmDirectParameterChange();
        public void RejectDirectParameterChange() => capture?.RejectDirectParameterChange();
        public void ProposeBrushCleanup() => capture?.ProposeBrushCleaning(
            sourceOverlay, pointBrush != null ? pointBrush.BrushRadiusMm : 25f);
        public void ArmDirectParameterEdit() => directModeler?.ArmParameterEdit();

        public void SetStageScan() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Scan);
        public void SetStageClean() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Clean);
        public void SetStageCad() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Cad);
        public void SetStageInspect() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.InspectExport);

        public void CycleLod() => workspace?.CycleLod();
        public void ToggleCalibrationPreset() => calibrationSettings?.TogglePreset();
        public void StartJigCalibration() => jigGuide?.StartCalibration();
        public void ExportStep() => capture?.TriggerExport("STEP", workspace != null ? workspace.SelectedCandidateId : "");
        public void ExportStl() => capture?.TriggerExport("STL", workspace != null ? workspace.SelectedCandidateId : "");
        public void NextStage() => orchestrator?.NextStage();
        public void PrevStage() => orchestrator?.PrevStage();

        public void TogglePanel()
        {
            hidden = !hidden;
            ApplyPanelMode();
        }
    }
}
