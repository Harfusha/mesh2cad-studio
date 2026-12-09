#nullable enable annotations

using System;
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;
using Scan2CAD.PCVR;

namespace Scan2CAD
{
    /// <summary>
    /// Central Guided Workflow Orchestrator for Scan2CAD VR Studio.
    /// Unifies scanning, point cloud cleaning, CAD reconstruction, and metrology
    /// into a cohesive 4-stage pipeline: [1. SCAN] -> [2. CLEAN] -> [3. CAD] -> [4. INSPECT].
    /// Automatically manages tool activation and synchronizes state with the desktop backend.
    /// </summary>
    public class QuestStudioOrchestrator : MonoBehaviour
    {
        public enum StudioStage
        {
            Scan = 0,
            Clean = 1,
            Cad = 2,
            InspectExport = 3
        }

        [Header("Active Stage")]
        [SerializeField] private StudioStage currentStage = StudioStage.Scan;

        [Header("Subsystem References")]
        [SerializeField] private QuestRealtimeStreamer realtimeStreamer;
        [SerializeField] private QuestInHandCapture inHandCapture;
        [SerializeField] private QuestSourceScanOverlay sourceOverlay;
        [SerializeField] private QuestPointBrush pointBrush;
        [SerializeField] private QuestFeatureLineOverlay featureLines;
        [SerializeField] private QuestDirectModeler directModeler;
        [SerializeField] private QuestHeatmapViewer heatmapViewer;
        [SerializeField] private QuestVirtualCaliper caliper;
        [SerializeField] private QuestRadiusGauge radiusGauge;
        [SerializeField] private QuestUndoManager undoManager;
        [SerializeField] private QuestCaptureBridge captureBridge;
        [SerializeField] private QuestVrWorkspace workspace;
        [SerializeField] private QuestWristMenu wristMenu;
        private int stageSyncGeneration;
        private int pendingStageWrites;
        private string lastRejectedStageProject;
        private StudioStage? lastRejectedStage;
        public string? LastBlockedReason { get; private set; }
        public string? StageBlockedReason(StudioStage stage) => workspace == null
            ? "project_first" : QuestGuidedWorkflow.BlockedReason(
                (int)stage, (int)currentStage, workspace.Readiness,
                stageWritePending: pendingStageWrites > 0);

        public StudioStage CurrentStage => currentStage;

        public event Action<StudioStage> OnStageChanged;

        private void Start()
        {
            ApplyStageSubsystems(currentStage);
            StartCoroutine(PollStageFromBackend());
        }

        public void SetStage(StudioStage newStage, bool notifyBackend = true)
        {
            LastBlockedReason = StageBlockedReason(newStage);
            if (LastBlockedReason != null)
            {
                captureBridge?.ReportStatus(QuestUiText.T(LastBlockedReason));
                return;
            }
            if (newStage == currentStage) return;
            if (notifyBackend)
            {
                lastRejectedStageProject = null;
                lastRejectedStage = null;
            }
            StudioStage previousStage = currentStage;
            int generation = ++stageSyncGeneration;
            currentStage = newStage;
            ApplyStageSubsystems(currentStage);
            if (notifyBackend && captureBridge != null)
            {
                StartCoroutine(PostStageToBackend(currentStage, previousStage, generation));
            }
            OnStageChanged?.Invoke(currentStage);
        }

        public void NextStage()
        {
            SetStage((StudioStage)QuestGuidedWorkflow.Next((int)currentStage));
        }

        public void PrevStage()
        {
            SetStage((StudioStage)QuestGuidedWorkflow.Previous((int)currentStage));
        }

        public void ApplyStageSubsystems(StudioStage stage)
        {
            // STAGE 1: SCAN
            bool isScan = stage == StudioStage.Scan;
            if (inHandCapture != null) inHandCapture.enabled = isScan;
            if (sourceOverlay != null) sourceOverlay.gameObject.SetActive(true);

            // STAGE 2: CLEAN
            if (pointBrush != null) pointBrush.enabled = false;

            // STAGE 3: CAD
            bool isCad = stage == StudioStage.Cad;
            if (featureLines != null) featureLines.enabled = isCad || stage == StudioStage.InspectExport;
            if (directModeler != null) directModeler.enabled = isCad;

            // STAGE 4: INSPECT & EXPORT
            if (heatmapViewer != null) heatmapViewer.enabled = false;
            if (caliper != null) caliper.enabled = false;
            if (radiusGauge != null) radiusGauge.enabled = false;

            // Wrist UI reflects this controller; it never independently enables tools.
            wristMenu?.RefreshLabels();
        }

        private IEnumerator PostStageToBackend(StudioStage stage, StudioStage previousStage, int generation)
        {
            if (captureBridge == null || string.IsNullOrEmpty(captureBridge.ProjectId)) yield break;
            pendingStageWrites++;
            string requestedProject = captureBridge.ProjectId;
            string stageName = stage switch
            {
                StudioStage.Scan => "scan",
                StudioStage.Clean => "clean",
                StudioStage.Cad => "cad",
                StudioStage.InspectExport => "inspect_export",
                _ => "scan"
            };
            string json = "{\"stage\":\"" + stageName + "\",\"stage_index\":" + (int)stage + ",\"source\":\"pcvr\"}";
            string url = captureBridge.LoopbackBackend.TrimEnd('/') + "/api/v1/projects/" +
                         UnityWebRequest.EscapeURL(requestedProject) + "/studio/stage";

            using (var req = new UnityWebRequest(url, UnityWebRequest.kHttpVerbPOST))
            {
                byte[] bodyRaw = System.Text.Encoding.UTF8.GetBytes(json);
                req.uploadHandler = new UploadHandlerRaw(bodyRaw);
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
                req.timeout = 5;
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success &&
                    QuestWorkspaceRefresh.IsCurrentStageRequest(requestedProject, captureBridge.ProjectId, generation, stageSyncGeneration))
                {
                    currentStage = previousStage;
                    ApplyStageSubsystems(previousStage);
                    captureBridge.ReportStatus("Stage sync failed (HTTP " + req.responseCode + "); previous stage restored.");
                    OnStageChanged?.Invoke(previousStage);
                }
            }
            pendingStageWrites--;
        }

        private IEnumerator PollStageFromBackend()
        {
            string observedProject = null;
            while (enabled)
            {
                yield return new WaitForSecondsRealtime(2f);
                if (captureBridge == null || string.IsNullOrEmpty(captureBridge.ProjectId) || pendingStageWrites > 0) continue;

                string requestedProject = captureBridge.ProjectId;
                if (requestedProject != observedProject)
                {
                    observedProject = requestedProject;
                    lastRejectedStageProject = null;
                    lastRejectedStage = null;
                }
                int generation = stageSyncGeneration;
                string url = captureBridge.LoopbackBackend.TrimEnd('/') + "/api/v1/projects/" +
                             UnityWebRequest.EscapeURL(requestedProject) + "/studio/stage";
                using (var req = UnityWebRequest.Get(url))
                {
                    req.downloadHandler = new DownloadHandlerBuffer();
                    req.SetRequestHeader("Authorization", "Bearer " + captureBridge.BearerToken);
                    req.timeout = 5;
                    yield return req.SendWebRequest();
                    if (req.result != UnityWebRequest.Result.Success || captureBridge == null ||
                        captureBridge.ProjectId != requestedProject || generation != stageSyncGeneration || pendingStageWrites > 0)
                    {
                        continue;
                    }

                    StudioStageSnapshot snapshot = JsonUtility.FromJson<StudioStageSnapshot>(req.downloadHandler.text);
                    if (snapshot == null || snapshot.project_id != requestedProject ||
                        !TryParseStage(snapshot, out StudioStage stage) || stage == currentStage)
                    {
                        continue;
                    }

                    if (StageBlockedReason(stage) != null)
                    {
                        if (lastRejectedStageProject != requestedProject || lastRejectedStage != stage)
                        {
                            SetStage(stage, notifyBackend: false);
                            lastRejectedStageProject = requestedProject;
                            lastRejectedStage = stage;
                        }
                        continue;
                    }

                    lastRejectedStageProject = null;
                    lastRejectedStage = null;
                    SetStage(stage, notifyBackend: false);
                }
            }
        }

        private static bool TryParseStage(StudioStageSnapshot snapshot, out StudioStage stage)
        {
            stage = (StudioStage)snapshot.stage_index;
            string expectedName = stage switch
            {
                StudioStage.Scan => "scan",
                StudioStage.Clean => "clean",
                StudioStage.Cad => "cad",
                StudioStage.InspectExport => "inspect_export",
                _ => null
            };
            return expectedName != null && snapshot.stage == expectedName;
        }

        [Serializable]
        private sealed class StudioStageSnapshot
        {
            public string project_id;
            public string stage;
            public int stage_index;
        }
    }
}
