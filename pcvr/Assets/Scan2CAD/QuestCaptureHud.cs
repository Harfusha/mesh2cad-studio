// Minimal cockpit in passthrough: physical environment stays visible.
// The panel is head-locked at the edge of the field of view, not a VR room.
using UnityEngine;
using UnityEngine.UI;

namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureHud : MonoBehaviour
    {
        [SerializeField] private QuestRealtimeStreamer realtime;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private Text workspaceLabel;
        [SerializeField] private Text modelLabel;
        [SerializeField] private Text workflowLabel;
        [SerializeField] private QuestCaptureBridge capture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private QuestSessionBootstrap session;
        [SerializeField] private QuestStudioOrchestrator orchestrator;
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
            if (OVRInput.GetDown(OVRInput.Button.Start)) TogglePanel();
            if (Time.unscaledTime < nextUpdate) return;
            nextUpdate = Time.unscaledTime + updateInterval;
            if (title != null) title.text = "SCAN2CAD STUDIO | PCVR";
            if (stageLabel != null && orchestrator != null)
            {
                stageLabel.text = "STAGE " + ((int)orchestrator.CurrentStage + 1) + "/4: " +
                    orchestrator.CurrentStage.ToString().ToUpperInvariant();
            }
            if (compactStatus != null)
            {
                string mode = workspace != null && workspace.IsInspectionMode
                    ? "INSPECT" : "CAPTURE";
                string subject = workspace != null
                    ? workspace.SelectedModelLabel : "No model";
                string state = realtime != null && realtime.IsConnected
                    ? "LIVE " + realtime.LivePoints.ToString("N0") + " points"
                    : capture != null && capture.IsOfflineUploading
                        ? "Uploading offline stereo photos..."
                        : capture != null && capture.FrameCount > 0
                            ? "Offline " + (capture.FrameCount / 2) + " pairs | B: Upload"
                            : "Ready";
                compactStatus.text = "Scan2CAD | " + mode +
                    "\n" + subject + " | " + state;
            }
            if (workspaceLabel != null && workspace != null)
                workspaceLabel.text = (workspace.IsInspectionMode ? "INSPECT | " : "CAPTURE | ") +
                    workspace.ProjectLabel + "\n" + workspace.Status;
            if (modelLabel != null && workspace != null)
                modelLabel.text = "Model: " + workspace.SelectedModelLabel +
                    "\n" + workspace.SelectedModelStatus;
            if (workflowLabel != null && workspace != null)
                workflowLabel.text = "Workflow: " + workspace.SelectedWorkflowLabel +
                    " | Proposals: " + workspace.AnalysisProposalCount +
                    " | Questions: " + workspace.PendingQuestions;
            if (status != null)
            {
                status.text = realtime != null
                    ? (realtime.IsConnected ? "LIVE  " : "READY  ") + realtime.LastStatus +
                      "\nStereo points: " + realtime.LivePoints.ToString("N0") +
                      (capture != null && capture.FrameCount > 0
                          ? "\nOffline pairs queued: " + (capture.FrameCount / 2) : "") +
                      (capture != null && (workspace == null || !workspace.IsInspectionMode)
                          ? "\n" + capture.CameraStatus : "")
                    : "Capture service not connected";
            }
            if (advice != null)
            {
                advice.text = workspace != null && workspace.IsInspectionMode
                    ? "X/Y: previous/next model | Right stick: rotate | Left: move\n" +
                      "Grip: move/two-hand scale | Triggers: zoom | Click stick: reset\n" +
                      "Right-stick click: capture mode | Menu: hide interface"
                    : "A: Capture stereo pair | B: Upload offline photos\n" +
                      "X: Start live | Y: Finish | Right-stick click: inspect\n" +
                      "Stereo observations are NOT verified CAD geometry.";
                if (capture != null && !string.IsNullOrEmpty(capture.LastStatus) &&
                    !capture.LastStatus.StartsWith("Captured"))
                    advice.text += "\n" + capture.LastStatus;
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

        public void SetStageScan() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Scan);
        public void SetStageClean() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Clean);
        public void SetStageCad() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.Cad);
        public void SetStageInspect() => orchestrator?.SetStage(QuestStudioOrchestrator.StudioStage.InspectExport);
        public void NextStage() => orchestrator?.NextStage();
        public void PrevStage() => orchestrator?.PrevStage();

        public void TogglePanel()
        {
            hidden = !hidden;
            ApplyPanelMode();
        }
    }
}
